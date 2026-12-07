"""Extract and rebuild Mask of the Rose display resources by occurrence."""
import argparse
import base64
import csv
import hashlib
import io
import json
import re
import struct
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

import UnityPy

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT.parents[1] / "Tools/localization"))
from workflow_resource_occurrences import ResourceResolver, export_occurrences

SOURCE = PROJECT / "mask-of-the-rose_text.csv"
MAPPING = SOURCE.with_suffix(".mapping.json")
BUNDLE_DIR = Path("StreamingAssets/aa/StandaloneWindows64")
BACKSTORY_BUNDLE = BUNDLE_DIR / "backstories_assets_all.bundle"
AUTOSAVE_BUNDLE = BUNDLE_DIR / "scenes_scenes_assets/scenes/title/autosavemessage.unity.bundle"
AUTOSAVE_OBJECT = ("CAB-51152359b307bae92aa5dbf61973b5f2", 45)
AUTOSAVE_TEXT = (
    "This game uses an auto-save feature. The save icon will appear in the top-right corner of the screen when saving.\n"
    "Please do not quit the game or turn off your system when this icon is displayed."
)
AUTOSAVE_TRANSLATION = "本游戏会自动存档。存档时，屏幕右上角会显示存档图标。\n图标显示期间，请勿退出游戏或关闭设备。"
WORDS = re.compile(r"[A-Za-z]")
KEY = re.compile(r"[A-Za-z0-9]+(?:[._/-][A-Za-z0-9_-]+)+|[a-z]+(?:[A-Z][A-Za-z0-9]*)+")
INK_KEY = re.compile(r"(?:[A-Z][a-z0-9]+){2,}|[A-Z_]{3,}")
SPEAKERS = (
    "Me", "Griz", "Rachel", "Milton", "Barqujin", "Archie", "Theophilus", "David",
    "Horatia", "Harjit", "Southwark", "Pages", "ClayLodger", "Ferret", "Phoebe",
    "Ivy", "Virginia", "May", "Judge", "Barrister", "Algernon", "RatKing",
    "PolythremeHat", "MurderCrow", "TentacledEntrepreneur", "Drownie", "PlayerStandin",
)
PREFIX = re.compile(
    r"(?:\s*(?:\$\$[^$\r\n]*\$\$|\$[A-Z][A-Za-z]+\$|<\$>|</\$>|(?:"
    + "|".join(SPEAKERS) + r"):|\[(?:General)\])\s*)+"
)
MACHINE = {
    "RecallThePast", "BuildAStory", "ChangeOutfit", "HeadOutside", "Back", "Black",
    "CONTINUE", "Parliament", "Court", "Streets", "BrassConsulate", "LoiteringOutside",
}
INK_MACHINE_CALLS = {
    "LoadScene", "LoadSceneWithChars", "Log", "DebugLog", "_DebugLog", "_Assert",
    "_AcquireToken", "_IsCommissionComplete", "_IsCommissionPending", "_DoesPlayerKnowToken",
    "_IsTokenAssignedToSlot", "TestableCommissionMatch", "SetCharacterMoodPose",
}
INK_SCENE_CALLS = {"LoadScene", "LoadSceneWithChars", "LoadSceneZoomedTo"}
MAP_GOALS_THREAD = ["/ev", "thread", {"->": "map_goals"}]
CANONICAL_SCENE = "zh_canonical_scene"
COMMISSION_SUFFIX = "grizIsObject"
CANONICAL_COMMISSION_SUFFIX = "zh_canonical_commission_suffix"
INK_INTERNAL_ARGUMENTS = {
    "IsDisplayNameKnown", "PairedCensusTaker", "_GetTokenAssignedToSlot", "_PatchSupercommissionsExternal",
    "_PatchWellKnownTokensExternal", "_SilentlyAcquireToken", "_SilentlyUnlearnToken",
}
INK_INTERNAL_ASSIGNMENTS = {
    "chosenGoal", "chosenPose", "connectionName", "davidStance", "harjitStance", "seductionVariant",
    COMMISSION_SUFFIX,
}
SUMMARY_SECTION_IDS = {"Cameo", "NameAndTitle", "Backstory", "HeartsDesire"}
INTERNAL_CHOICE_KNOTS = {"attic_menu", "map_standard", "map_test", "map_forcethrough"}
CHOICE_METADATA = re.compile(r"(?<!\$)\$(?!\$)([^$\r\n]+)\$(?!\$)(?= )")
DISPLAYED_CONDITION_VARIABLES = {"davidForm", "grizForm", "ivyForm", "pagesRequest", "playerTitle"}
MATCH_LOCALIZED_VALUE = "zh_match_displayed_condition"
CHARACTER_FORMS = {
    "archieForm", "grizForm", "harjitForm", "rachelForm", "davidForm",
    "ivyForm", "ferretForm", "miltonForm", "horatiaForm", "southwarkForm",
}
CODEX_CHARACTER_NAMES = {
    "Archie": "阿奇", "Barqujin": "巴尔库金", "Barrister": "大律师",
    "David": "戴维", "Ferret": "费雷特", "Griz": "格里兹", "Harjit": "哈吉特",
    "Horatia": "霍拉蒂娅", "Ivy": "艾薇", "Judge": "法官", "May": "梅",
    "Milton": "米尔顿", "Phoebe": "菲比", "Rachel": "蕾切尔", "Virginia": "弗吉尼娅",
}
INK_MACHINE_VARIABLES = {
    "currentCommission", "nextScene", "nextTheme", "sceneName", "actor", "matchAssignment",
}
INK_ARGUMENT = re.compile(
    r"(?<![\w:])(?:silent:(?:true|false)|move:immediate|"
    r"look:(?:lr|rl|(?=$))|(?:pos|pose):[A-Za-z0-9.,+-]*)"
)
COLUMNS = {
    "location-log-names": (1,), "census-data": (2,), "outfit-expansions": (2,),
    "location-names": (2,), "sigil-descriptions": (2,), "achievements": (1, 2),
    "storycrafting-tutorial-interpolation": (2,), "location-descriptions": (2,),
    "commission-descriptions": (2,), "supercommission-titles": (2,), "fragments": (2,),
}
PLACEHOLDER = re.compile(r"\{\s*[^{}\s]+\s*\}|<[^<>\r\n]+>|\$\$[^$\r\n]*\$\$")
UI_PLACEHOLDERS = {
    "New Text", "Sample Text", "Button", "Label", "Text Label", "Placeholder",
    "Text Sample", "Option A", "Option B", "Option C", "Lorem Ipsum", "wibble",
    "AA", "Choice textasdasd",
}
KEY_LABELS = {"Tab", "Space", "Ent", "Esc", "PgUp", "PgDn", "F8", "VSync"}
UI_FIELDS = {
    "AtticHubStorycraftingLoader": {"_exitLabel"},
    "Backstory": {"_title"},
    "FullscreenToggle": {"_trueText", "_falseText"},
    "Notebook": {"_goBackChoiceText"},
    "PauseMenuReportABugChoice": {"_keyboardText", "_noKeyboardText"},
    "PlatformAwareText": {"_standaloneContent", "_consoleContent"},
    "PreferenceBooleanToggle": {"_trueText", "_falseText"},
    "SigilData": {"_title", "_description", "_metatext"},
    "StorycraftingLoader": {"_exitLabel"},
}
UI_FIELD_NAMES = set().union(*UI_FIELDS.values(), {"m_text", "m_Text"})


def pointer(path):
    return "/" + "/".join(str(part).replace("~", "~0").replace("/", "~1") for part in path)


def display(text):
    remaining = PLACEHOLDER.sub("", text).strip()
    return bool(WORDS.search(remaining))


def ink_control_literal(source, node, index):
    if KEY.fullmatch(source) or INK_KEY.fullmatch(source) or source in MACHINE:
        return True
    after = node[index + 1:index + 32]
    if after[:1] != ["/str"]:
        return False
    if after[:2] in (["/str", "=="], ["/str", "!="]):
        return True
    for offset, item in enumerate(after[1:], 1):
        if isinstance(item, dict):
            if item.get("f()") in INK_MACHINE_CALLS or item.get("x()") in INK_MACHINE_CALLS:
                return True
            if "*" in item or "->" in item:
                break
        if item == "/ev":
            assignment = after[offset + 1] if offset + 1 < len(after) else None
            return isinstance(assignment, dict) and (
                assignment.get("VAR=") in INK_MACHINE_VARIABLES
                or assignment.get("temp=") in INK_MACHINE_VARIABLES
            )
        if item == "\n":
            break
    return False


def ink_map_scene_argument(node, index):
    # The map passes the scene and music as literals to a thread, which stores
    # them for the scene load after the wardrobe choice.
    after = node[index + 2:index + 8]
    return after[:1] == ["str"] and after[2:3] == ["/str"] and after[3:6] == MAP_GOALS_THREAD


def ink_scene_argument(node, index):
    if index == 0 or node[index - 1] != "str" or node[index + 1:index + 2] != ["/str"]:
        return False
    if ink_map_scene_argument(node, index) or node[index + 2:index + 5] == MAP_GOALS_THREAD:
        return True
    for item in node[index + 2:]:
        if isinstance(item, dict):
            if item.get("f()") in INK_SCENE_CALLS:
                return True
            if any(key in item for key in ("*", "->", "->t->")):
                break
        elif isinstance(item, list) or item in ("/ev", "pop", "\n"):
            break
    return False


def ink_string_assignment(node, index):
    if index == 0 or node[index - 1] != "str" or node[index + 1:index + 2] != ["/str"]:
        return None
    following = node[index + 2:index + 4]
    if following[:1] == ["/ev"]:
        following = following[1:]
    if following and isinstance(following[0], dict):
        return following[0].get("VAR=", following[0].get("temp="))
    return None


def ink_reward_commission_argument(node, index):
    if index == 0 or node[index - 1] != "str":
        return False
    depth = 1
    for end in range(index + 1, len(node)):
        token = node[end]
        if token == "str":
            depth += 1
        elif token == "/str":
            depth -= 1
            if depth == 0:
                after = node[end + 1:end + 3]
                if after == ["/ev", {"->": "rachel_reward"}]:
                    return True
                return node[end + 1:end + 2] == ["str"] and (
                    node[end + 3:end + 7] == ["/str", "/ev", "thread", {"->": "react_to_rejection"}]
                )
    return False


def ink_internal_string(node, index, knot=""):
    if knot in {"TitleMood", "SetCharacterMoodPositioned"}:
        return True
    for previous in range(index - 1, -1, -1):
        item = node[previous]
        if item == "\n":
            break
        if isinstance(item, str) and item.startswith("^@"):
            if item.startswith("^@char "):
                return True
            break
    if knot in INTERNAL_CHOICE_KNOTS and node[index + 1:index + 2] == ["/str"]:
        return True
    if ink_reward_commission_argument(node, index):
        return True
    if index == 0 or node[index - 1] != "str" or node[index + 1:index + 2] != ["/str"]:
        return False
    if knot == "character_creation_summary" and node[index].removeprefix("^") in SUMMARY_SECTION_IDS:
        return True
    if ink_scene_argument(node, index):
        return True
    if node[index + 3:index + 4] == [{"f()": "SetCharacterMoodPositioned"}]:
        return True
    call = node[index + 3:index + 4]
    reference = node[index + 2:index + 3]
    if (call == [{"f()": "UnlockLocation"}] and reference
            and isinstance(reference[0], dict) and "^var" in reference[0]):
        return True
    assignment = ink_string_assignment(node, index)
    if assignment in INK_INTERNAL_ASSIGNMENTS or assignment in CHARACTER_FORMS:
        return True
    following = node[index + 2:index + 3]
    if following and isinstance(following[0], dict):
        call = following[0].get("f()", following[0].get("x()"))
        return call in INK_INTERNAL_ARGUMENTS
    return False


def add_displayed_condition_matcher(knots, comparisons, aliases):
    matched = defaultdict(set)
    for variable_and_value, sites in comparisons.items():
        translations = aliases.get(variable_and_value)
        if not translations:
            continue
        _, value = variable_and_value
        matched[value].update(translations)
        for node, index in sites:
            node[index] = {"f()": MATCH_LOCALIZED_VALUE}
    if not matched:
        return
    if MATCH_LOCALIZED_VALUE in knots:
        raise ValueError("Duplicate localized condition matcher")

    # Keep both original and localized values usable by existing saves.
    matcher = [{"temp=": "expected"}, {"temp=": "actual"}, "ev",
               {"VAR?": "actual"}, {"VAR?": "expected"}, "=="]
    for expected, translations in sorted(matched.items()):
        matcher.extend([{"VAR?": "expected"}, "str", expected, "/str", "=="])
        for offset, translated in enumerate(sorted(translations)):
            matcher.extend([{"VAR?": "actual"}, "str", translated, "/str", "=="])
            if offset:
                matcher.append("||")
        matcher.extend(["&&", "||"])
    matcher.extend(["/ev", "~ret", {"#f": 1}])
    knots[MATCH_LOCALIZED_VALUE] = matcher


def add_string_lookup(knots, name, pairs):
    if name in knots:
        raise ValueError(f"Duplicate Ink string lookup: {name}")
    code = [{"temp=": "value"}]
    for source, translated in sorted(pairs.items()):
        code.append(["ev", {"VAR?": "value"}, "str", "^" + source, "/str", "==", "/ev",
                     {"->": ".^.b", "c": True},
                     {"b": ["\n", "ev", "str", "^" + translated, "/str", "/ev", "~ret", None]}])
    code.extend(["ev", {"VAR?": "value"}, "/ev", "~ret", {"#f": 1}])
    knots[name] = code


def patch_character_name_consumers(knots, saved_forms, command_forms):
    codex = knots["GetAbbreviatedDisplayNameForCharacter"][-4][1]["b"]
    if codex[1:5] != ["ev", {"VAR?": "characterId"}, "/ev", "~ret"]:
        raise ValueError("Unexpected character list name lookup")
    codex[2] = [codex[2], {"f()": "zh_codex_name"}, None]
    add_string_lookup(knots, "zh_codex_name", CODEX_CHARACTER_NAMES)
    name = knots["Name"][-4][1]["b"]
    if name[-10:] != [
        "str", "ev", {"VAR?": "actor"}, "out", "/ev", "/str", "/ev", "~ret",
        {"->": "Name.14"}, None,
    ]:
        # The fallback converts the actor list item to a display string.
        raise ValueError("Unexpected dialogue name lookup")
    name[-4] = [{"f()": "GetAbbreviatedDisplayNameForCharacter"}, "/ev", None]
    if saved_forms:
        add_string_lookup(knots, "zh_canonical_character_form", saved_forms)
        for node, index in command_forms:
            # Ink can store the model as a list item as well as a string.
            # Preserve the original output conversion before testing aliases.
            node[index] = ["str", "ev", node[index], "out", "/ev", "/str",
                           {"f()": "zh_canonical_character_form"}, None]


def collect_ink(document, change):
    comparisons = defaultdict(list)
    aliases = defaultdict(set)
    saved_forms = {}
    saved_scenes = {}
    saved_commission_suffixes = {}
    scene_reads = []
    command_forms = []
    commission_reads = []
    edited = False

    def walk(node, path):
        nonlocal edited
        if isinstance(node, dict):
            for key, value in node.items():
                walk(value, (*path, key))
            return
        if not isinstance(node, list):
            return
        scene = str(path[2]) if len(path) > 2 and path[1] == 2 else ""
        for index, item in enumerate(node):
            if isinstance(item, (list, dict)):
                if isinstance(item, dict) and (
                    item.get("VAR?") == "nextScene"
                    or (scene in INK_SCENE_CALLS and item.get("VAR?") == "sceneName"
                        and node[index + 1:index + 2] == [{"f()": "SceneVariation"}])
                ):
                    scene_reads.append((node, index))
                if isinstance(item, dict) and item.get("VAR?") == COMMISSION_SUFFIX:
                    commission_reads.append((node, index))
                if (scene == "SetCharacterMoodPositioned" and isinstance(item, dict)
                        and item.get("VAR?") in CHARACTER_FORMS | {"actorForm"}
                        and node[index + 1:index + 2] == ["out"]):
                    command_forms.append((node, index))
                walk(item, (*path, index))
                continue
            if not isinstance(item, str) or not item.startswith("^"):
                continue
            if index >= 2 and node[index - 1] == "str" and node[index + 1:index + 3] == ["/str", "=="]:
                operand = node[index - 2]
                name = operand.get("VAR?") if isinstance(operand, dict) else None
                if name in DISPLAYED_CONDITION_VARIABLES:
                    comparisons[name, item].append((node, index + 2))
            original = item[1:]
            candidate = original.strip()
            if not candidate or candidate.startswith(("@", ">>")) or scene.lower().startswith((
                "debug_", "test_", "_debug"
            )):
                continue
            marker = PREFIX.match(original)
            start = marker.end() if marker else len(original) - len(original.lstrip())
            end = len(original.rstrip())
            source = original[start:end]
            if not display(source):
                continue
            before = node[index - 1] if index else None
            if before == "str":
                if ink_control_literal(source, node, index):
                    continue
            elif not marker and KEY.fullmatch(source):
                continue
            if source in MACHINE and (scene in {"attic_menu", "exit_map", "map_forcethrough"}
                                      or scene.lower().endswith("avail")):
                continue
            if marker and marker.group().strip().endswith(":"):
                speaker = marker.group().strip().removesuffix(":")
            else:
                speaker = ""
            replacement = change(pointer((*path, index)), source, scene=scene,
                                 speaker=speaker,
                                 text_type="Ink dialogue" if speaker else "Ink display text",
                                 note="An Ink text fragment. Preserve interpolation tokens and rich text.")
            edited |= replacement != source
            assignment = ink_string_assignment(node, index)
            if (replacement != source and before == "str" and node[index + 1:index + 2] == ["/str"]
                    and ink_map_scene_argument(node, index)):
                if saved_scenes.setdefault(replacement, source) != source:
                    raise ValueError(f"Ambiguous saved scene: {replacement}")
            if assignment == COMMISSION_SUFFIX and replacement != source:
                if saved_commission_suffixes.setdefault(replacement, source) != source:
                    raise ValueError(f"Ambiguous saved commission suffix: {replacement}")
            if assignment in CHARACTER_FORMS and replacement != source:
                if saved_forms.setdefault(replacement, source) != source:
                    raise ValueError(f"Ambiguous saved character model: {replacement}")
                if assignment in DISPLAYED_CONDITION_VARIABLES:
                    aliases[assignment, item].add("^" + replacement)
            # Consume legacy mapping rows while preserving runtime identifiers.
            if ink_internal_string(node, index, scene):
                continue
            if INK_ARGUMENT.findall(source) != INK_ARGUMENT.findall(replacement):
                raise ValueError(f"Ink command arguments changed at {pointer((*path, index))}")
            if CHOICE_METADATA.findall(original) != CHOICE_METADATA.findall(original[:start] + replacement + original[end:]):
                raise ValueError(f"Ink choice metadata changed at {pointer((*path, index))}")
            if source != replacement:
                translated = "^" + original[:start] + replacement + original[end:]
                node[index] = translated
                if assignment in DISPLAYED_CONDITION_VARIABLES:
                    aliases[assignment, item].add(translated)

    walk(document["root"], ("root",))
    knots = document["root"][2]
    if edited:
        # The game stores the title selected in the localized character creator.
        aliases["playerTitle", "^comrade"].add("^同志")
    add_displayed_condition_matcher(knots, comparisons, aliases)
    if edited:
        patch_character_name_consumers(knots, saved_forms, command_forms)
    if saved_scenes:
        add_string_lookup(knots, CANONICAL_SCENE, saved_scenes)
        for node, index in scene_reads:
            node[index] = [node[index], {"f()": CANONICAL_SCENE}, None]
    if saved_commission_suffixes:
        add_string_lookup(knots, CANONICAL_COMMISSION_SUFFIX, saved_commission_suffixes)
        for node, index in commission_reads:
            node[index] = [node[index], {"f()": CANONICAL_COMMISSION_SUFFIX}, None]


def parse_text_asset(text, name, change):
    if name == "introduction":
        document = json.loads(text)
        edited = False

        def change_ink(*args, **kwargs):
            nonlocal edited
            result = change(*args, **kwargs)
            edited |= result != args[1]
            return result

        collect_ink(document, change_ink)
        return json.dumps(document, ensure_ascii=False, separators=(",", ":")) if edited else text
    if name in ("titles", "forenames", "Credits"):
        output = []
        for index, line in enumerate(text.splitlines(keepends=True)):
            body = line.rstrip("\r\n")
            prefix = "\ufeff" if body.startswith("\ufeff") else ""
            value = body.removeprefix(prefix)
            if name == "Credits" and value.startswith(("#", "*")):
                prefix += value[0]
                value = value[1:]
            if value.strip() and not value.startswith("//") and display(value):
                value = change(f"/line/{index}", value,
                               text_type="credits" if name == "Credits" else "character creation name")
            output.append(prefix + value + line[len(body):])
        return "".join(output)
    columns = COLUMNS.get(name)
    if name.startswith("backup-") or name.endswith("-old"):
        return text
    if columns is None and "expansion-grammar" not in name and name != "archie_expansion_grammar":
        return text
    bom = "\ufeff" if text.startswith("\ufeff") else ""
    rows = list(csv.reader(io.StringIO(text.removeprefix(bom), newline="")))
    edited = False
    for index, row in enumerate(rows):
        if not row or row[:3] == ["table_id", "tags", "text"]:
            continue
        for column in columns or (2,):
            if column >= len(row) or not display(row[column]):
                continue
            original = row[column]
            row[column] = change(f"/row/{index}/{column}", original, text_type=name,
                                 note="Table key: " + ", ".join(row[:column]))
            edited |= row[column] != original
    if not edited:
        return text
    output = io.StringIO(newline="")
    csv.writer(output, lineterminator="\r\n" if "\r\n" in text else "\n").writerows(rows)
    result = output.getvalue()
    return bom + (result if text.endswith(("\n", "\r")) else result.rstrip("\r\n"))


def include_ui(obj, key, value):
    if key in {"m_text", "m_Text"}:
        clean = value.strip()
        return (clean not in UI_PLACEHOLDERS and clean not in KEY_LABELS and len(clean) > 1 and display(value)
                and not value.lstrip().startswith(("Lorem ipsum", "lorem ipsum")))
    if key not in UI_FIELD_NAMES or not display(value):
        return False
    script = obj.parse_as_object(check_read=False).m_Script.deref_parse_as_object()
    return key in UI_FIELDS.get(script.m_ClassName, ())


def process_assets(game_data, callback, output=None, textures=None):
    asset_paths = [*sorted(game_data.glob("*.assets")), *sorted((game_data / BUNDLE_DIR).glob("*.bundle"))]
    generated = []
    for asset in asset_paths:
        relative = asset.relative_to(game_data)
        environment = UnityPy.load(str(asset))
        changed = False
        for obj in environment.objects:
            location = f"{relative.as_posix()}#{obj.assets_file.name}/{obj.path_id}"
            if obj.type.name == "TextAsset":
                content = obj.read()
                name = content.m_Name
                transform = lambda path, text, **context: callback(
                    location + path, text, group=f"TextAsset/{name}", **context)
                if output:
                    replacement = parse_text_asset(content.m_Script, name, transform)
                    if replacement != content.m_Script:
                        content.m_Script = replacement
                        content.save()
                        changed = True
                else:
                    parse_text_asset(content.m_Script, name, transform)
            elif obj.type.name == "MonoBehaviour" and obj.serialized_type.nodes:
                nodes = obj.serialized_type.nodes
                if not any(n.m_Name in UI_FIELD_NAMES for n in nodes.m_Children):
                    continue
                tree = obj.read_typetree()
                edited = False
                for key, original in tree.items():
                    if not isinstance(original, str) or not include_ui(obj, key, original):
                        continue
                    translated = callback(location + "/" + key, original, group="Unity UI",
                                          scene=asset.stem, text_type="Unity UI")
                    if translated != original:
                        tree[key] = translated
                        edited = True
                if edited:
                    obj.save_typetree(tree)
                    changed = True
            elif textures and obj.type.name == "Texture2D" and location in textures:
                from core import load_image, pixel_hash

                texture = obj.read()
                image_id, file = textures.pop(location)
                if pixel_hash(texture.image.convert("RGBA")) != image_id:
                    raise ValueError(f"Original texture changed: {location}")
                image = load_image(file)
                if image.size != (texture.m_Width, texture.m_Height):
                    raise ValueError(f"Texture dimensions changed: {location}")
                texture.set_image(image, target_format=4, mipmap_count=max(1, texture.m_MipCount))
                texture.save()
                changed = True
        if changed:
            target = output / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            container = environment.file
            target.write_bytes(container.save(packer="lz4") if asset.suffix == ".bundle" else container.save())
            generated.append(relative.as_posix())
    if textures:
        raise ValueError(f"Missing texture targets: {list(textures)}")
    return generated


def process_managed(game_data, callback, output=None):
    source_path = PROJECT / "tools/managed_targets.json"
    changes = []
    for item in json.loads(source_path.read_text(encoding="utf-8-sig")):
        source = item["source"]
        stripped = source.strip()
        location = f'Managed/{item["assembly"]}#{item["token"]}/{item["index"]}'
        result = callback(location, stripped, group="Managed UI", scene=item["method"],
                          text_type="Runtime interface")
        if source.strip() != result:
            left = len(source) - len(source.lstrip())
            end = len(source.rstrip())
            changes.append({**item, "translation": source[:left] + result + source[end:]})
    if output is None:
        return []
    attic_hub = Path("Managed/Failbetter.AtticHub.dll")
    (output / attic_hub.parent).mkdir(parents=True, exist_ok=True)
    if changes:
        with tempfile.TemporaryDirectory() as temp:
            plan = Path(temp) / "changes.json"
            plan.write_text(json.dumps(changes, ensure_ascii=False), encoding="utf-8")
            subprocess.run(["pwsh", "-NoProfile", "-File", str(PROJECT / "tools/managed_text.ps1"),
                            "-GameData", str(game_data.resolve()), "-Changes", str(plan),
                            "-Output", str(output.resolve())], check=True)
    subprocess.run(["pwsh", "-NoProfile", "-File", str(PROJECT / "tools/attic_state_guards.ps1"),
                    "-Source", str(game_data / attic_hub), "-Output", str(output / attic_hub)], check=True)
    return sorted({f'Managed/{x["assembly"]}' for x in changes} | {attic_hub.as_posix()})


def texture_targets(patch, inventory, translated):
    sys.path.insert(0, str(PROJECT.parents[1] / "Tools/image_text"))
    from core import digest, read_json

    patch = patch.resolve()
    manifest = read_json(patch / "IMAGE_PATCH_MANIFEST.json")
    expected = manifest.get("translation_csv_sha256", manifest.get("translation_sha256"))
    if (manifest.get("mode"), manifest.get("status"), manifest["visual_review"]["status"]) != (
        "texture", "ready_for_engine_adapter", "static_pass"
    ) or digest(translated.read_bytes()) != expected:
        raise ValueError("An approved texture payload bound to the current translation is required")
    images = {item["image_id"]: item for item in read_json(inventory)["images"]}
    targets = {}
    for entry in manifest["files"]:
        image_id = entry["image_id"]
        path = (patch / entry["path"]).resolve()
        if not path.is_relative_to(patch) or digest(path.read_bytes()) != entry["sha256"]:
            raise ValueError(f"Approved texture file changed: {path}")
        for source in images[image_id]["sources"]:
            item = source["provenance"]
            key = f'{item["asset"]}#{item["serialized_file"]}/{item["path_id"]}'
            if key in targets:
                raise ValueError(f"Duplicate texture modification: {key}")
            targets[key] = image_id, path
    return targets


def autosave_object(bundle_path):
    environment = UnityPy.load(str(bundle_path))
    obj, = (reader for reader in environment.objects
            if (reader.assets_file.name, reader.path_id) == AUTOSAVE_OBJECT and reader.type.name == "MonoBehaviour")
    return environment, obj


def patch_autosave(game_data, output):
    environment, obj = autosave_object(game_data / AUTOSAVE_BUNDLE)
    tree = obj.read_typetree()
    if tree["m_text"] != AUTOSAVE_TEXT:
        raise ValueError("Unexpected autosave notice source")
    tree["m_text"] = AUTOSAVE_TRANSLATION
    obj.save_typetree(tree)
    target = output / AUTOSAVE_BUNDLE
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(environment.file.save(packer="lz4"))
    return AUTOSAVE_BUNDLE.as_posix()


def backstory_fields(bundle_path):
    environment = UnityPy.load(str(bundle_path))
    descriptions = {}
    for obj in environment.objects:
        if obj.type.name != "MonoBehaviour" or not obj.serialized_type.nodes:
            continue
        if not any(field.m_Name == "_lockedContent" for field in obj.serialized_type.nodes.m_Children):
            continue
        tree = obj.read_typetree()
        for field in ("_content", "_lockedContent"):
            if tree[field]:
                descriptions[obj.assets_file.name, obj.path_id, field] = (obj, tree)
    return environment, descriptions


def backstory_plan(original_descriptions):
    rows = json.loads((PROJECT / "tools/backstory_text_zh.json").read_text(encoding="utf-8"))
    translations = {}
    for row in rows:
        key = row["file"], row["path_id"], row["field"]
        _, tree = original_descriptions[key]
        source = tree[row["field"]]
        if (key in translations or tree["_id"] != row["id"]
                or hashlib.sha256(source.encode("utf-8")).hexdigest() != row["source_sha256"]):
            raise ValueError(f"Backstory source has changed: {key}")
        translation = row["translation"]
        if (source.count("\n") != translation.count("\n")
                or re.findall(r"<[^>]*>", source) != re.findall(r"<[^>]*>", translation)):
            raise ValueError(f"Backstory markup has changed: {key}")
        translations[key] = translation
    if translations.keys() != original_descriptions.keys():
        raise ValueError("Backstory translations do not cover the original resource")
    return translations


def patch_backstory_descriptions(source, target):
    environment, descriptions = backstory_fields(source)
    for key, localized in backstory_plan(descriptions).items():
        _, _, field = key
        obj, tree = descriptions[key]
        tree[field] = localized
        obj.save_typetree(tree)
    target.write_bytes(environment.file.save(packer="lz4"))


def update_catalog(game_data, output, generated):
    """Update size and CRC settings for the rebuilt local bundles only."""
    catalog_relative = BUNDLE_DIR.parent / "catalog.json"
    catalog = json.loads((game_data / catalog_relative).read_text(encoding="utf-8-sig"))
    extra = base64.b64decode(catalog["m_ExtraDataString"])
    entries = bytearray(base64.b64decode(catalog["m_EntryDataString"]))
    count, = struct.unpack_from("<I", entries)
    if len(entries) != 4 + 28 * count:
        raise ValueError("Unexpected Addressables catalog layout")
    changes = {Path(name).relative_to(BUNDLE_DIR).as_posix(): (output / name).stat().st_size
               for name in generated if name.endswith(".bundle")}
    patched = {}
    updated = set()
    for i in range(count):
        entry = 4 + 28 * i
        internal, _, _, _, data = struct.unpack_from("<5i", entries, entry)
        filename = catalog["m_InternalIds"][internal].replace("\\", "/").rpartition("/StandaloneWindows64/")[2]
        if filename not in changes or data < 0:
            continue
        identity = (filename, data)
        if identity not in patched:
            if extra[data] != 7:
                raise ValueError(f"Unexpected Addressables options type for {filename}")
            position = data + 1
            for _ in range(2):
                position += 1 + extra[position]
            size, = struct.unpack_from("<I", extra, position)
            options = json.loads(extra[position + 4:position + 4 + size].decode("utf-16-le"))
            if "m_Crc" not in options or options.get("m_UseUWRForLocalBundles"):
                raise ValueError(f"Unsupported bundle request for {filename}")
            options["m_Crc"] = 0
            options["m_BundleSize"] = changes[filename]
            payload = json.dumps(options, ensure_ascii=False, separators=(",", ":")).encode("utf-16-le")
            patched[identity] = len(extra)
            extra += extra[data:position] + struct.pack("<I", len(payload)) + payload
        struct.pack_into("<i", entries, entry + 16, patched[identity])
        updated.add(filename)
    if updated != changes.keys():
        raise ValueError(f"Missing catalog entries: {changes.keys() - updated}")
    if updated:
        catalog["m_ExtraDataString"] = base64.b64encode(extra).decode("ascii")
        catalog["m_EntryDataString"] = base64.b64encode(entries).decode("ascii")
        (output / catalog_relative).write_text(
            json.dumps(catalog, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        generated.append(catalog_relative.as_posix())


def extract(game_data):
    rows = []
    contexts = {}
    counts = Counter()

    def collect(resource, source, **context):
        rows.append({"resource": resource, "source": source})
        counts[context["group"]] += 1
        contexts[str(len(rows))] = {"resource": resource, **{k: v for k, v in context.items() if v}}
        return source

    process_assets(game_data, collect)
    process_managed(game_data, collect)
    count = export_occurrences(rows, SOURCE, MAPPING)
    SOURCE.with_suffix(".context.json").write_text(
        json.dumps(contexts, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"rows": count, "groups": counts}, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["extract", "repack"])
    parser.add_argument("--game-data", type=Path, default=PROJECT / "Game/Mask of the Rose_Data")
    parser.add_argument("--translated", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--image-patch", type=Path)
    parser.add_argument("--image-inventory", type=Path)
    parser.add_argument("--image-translated", type=Path)
    args = parser.parse_args()
    if args.action == "extract":
        extract(args.game_data)
        return
    if not args.translated or not args.output or args.output.exists():
        parser.error("repack requires --translated and a new --output directory")
    image_args = (args.image_patch, args.image_inventory, args.image_translated)
    if any(image_args) and not all(image_args):
        parser.error("image patch, inventory, and translation must be provided together")
    textures = texture_targets(*image_args) if all(image_args) else None
    resolver = ResourceResolver(SOURCE, args.translated, mapping_path=MAPPING)
    def translate(key, source, **_):
        return resolver.resolve(key, source)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".repack-", dir=args.output.parent) as temp:
        staging = Path(temp) / "payload"
        staging.mkdir()
        generated = process_assets(args.game_data, translate, staging, textures)
        generated += process_managed(args.game_data, translate, staging)
        patch_backstory_descriptions(staging / BACKSTORY_BUNDLE, staging / BACKSTORY_BUNDLE)
        generated.append(patch_autosave(args.game_data, staging))
        resolver.finish()
        update_catalog(args.game_data, staging, generated)
        staging.rename(args.output)
    print(json.dumps({"files": generated}, ensure_ascii=False))


if __name__ == "__main__":
    main()
