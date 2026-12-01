"""Extract and rebuild Mask of the Rose display resources by occurrence."""
import argparse
import base64
import csv
import io
import json
import re
import struct
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

import UnityPy

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT.parents[1] / "Tools/localization"))
from workflow_resource_occurrences import ResourceResolver, export_occurrences

SOURCE = PROJECT / "mask-of-the-rose_text.csv"
MAPPING = SOURCE.with_suffix(".mapping.json")
BUNDLE_DIR = Path("StreamingAssets/aa/StandaloneWindows64")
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


def collect_ink(document, change):
    def walk(node, path):
        if isinstance(node, dict):
            for key, value in node.items():
                walk(value, (*path, key))
            return
        if not isinstance(node, list):
            return
        scene = str(path[2]) if len(path) > 2 and path[1] == 2 else ""
        for index, item in enumerate(node):
            if isinstance(item, (list, dict)):
                walk(item, (*path, index))
                continue
            if not isinstance(item, str) or not item.startswith("^"):
                continue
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
            if INK_ARGUMENT.findall(source) != INK_ARGUMENT.findall(replacement):
                raise ValueError(f"Ink command arguments changed at {pointer((*path, index))}")
            if source != replacement:
                node[index] = "^" + original[:start] + replacement + original[end:]

    walk(document["root"], ("root",))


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
    if not output or not changes:
        return []
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        plan = Path(temp) / "changes.json"
        plan.write_text(json.dumps(changes, ensure_ascii=False), encoding="utf-8")
        subprocess.run(["pwsh", "-NoProfile", "-File", str(PROJECT / "tools/managed_text.ps1"),
                        "-GameData", str(game_data.resolve()), "-Changes", str(plan),
                        "-Output", str(output.resolve())], check=True)
    return sorted({f'Managed/{x["assembly"]}' for x in changes})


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


def update_catalog(game_data, output, generated):
    """Update size and CRC settings for the rebuilt local bundles only."""
    catalog_relative = BUNDLE_DIR.parent / "catalog.json"
    catalog = json.loads((game_data / catalog_relative).read_text(encoding="utf-8-sig"))
    extra = base64.b64decode(catalog["m_ExtraDataString"])
    entries = bytearray(base64.b64decode(catalog["m_EntryDataString"]))
    count, = struct.unpack_from("<I", entries)
    if len(entries) != 4 + 28 * count:
        raise ValueError("Unexpected Addressables catalog layout")
    changes = {Path(name).name: (output / name).stat().st_size
               for name in generated if name.endswith(".bundle")}
    patched = {}
    updated = set()
    for i in range(count):
        entry = 4 + 28 * i
        internal, _, _, _, data = struct.unpack_from("<5i", entries, entry)
        filename = catalog["m_InternalIds"][internal].rsplit("\\", 1)[-1]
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
        resolver.finish()
        update_catalog(args.game_data, staging, generated)
        staging.rename(args.output)
    print(json.dumps({"files": generated}, ensure_ascii=False))


if __name__ == "__main__":
    main()
