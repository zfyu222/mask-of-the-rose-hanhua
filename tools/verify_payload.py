"""Read the localized Unity files back and check every mapped field against the approved CSV."""
import argparse
import csv
import io
import json
import subprocess
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

import UnityPy

from localize import (
    AUTOSAVE_BUNDLE, AUTOSAVE_TEXT, AUTOSAVE_TRANSLATION, BACKSTORY_BUNDLE, MAPPING,
    PROJECT, SOURCE, autosave_object, backstory_fields, backstory_plan, collect_ink, ink_internal_string,
    texture_targets,
)


def load_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.reader(handle))
    if any(len(row) != 1 for row in rows):
        raise ValueError(f"Not a one-column translation CSV: {path}")
    return [row[0] for row in rows]


def position(parts, document):
    for part in parts:
        decoded = part.replace("~1", "/").replace("~0", "~")
        document = document[int(decoded) if isinstance(document, list) else decoded]
    return document


def object_map(path, keys):
    result = {}
    for obj in UnityPy.load(str(path)).objects:
        key = obj.assets_file.name, obj.path_id
        if key in keys:
            if key in result:
                raise ValueError(f"Duplicate Unity object in {path}: {key}")
            result[key] = obj
    if result.keys() != keys:
        raise ValueError(f"Mapped object missing from {path}: {keys - result.keys()}")
    return result


def body_value(obj):
    if obj.type.name == "MonoBehaviour":
        return obj.read_typetree()
    if obj.type.name != "TextAsset":
        raise ValueError(f"Unexpected mapped body type: {obj.type.name}")
    text = obj.read().m_Script
    if text.lstrip().startswith('{"inkVersion":'):
        return json.loads(text)
    return text


def check_ink_control_arguments(original, localized):
    counts = Counter()

    def expression_start(node, cursor):
        if node[cursor - 1] == "thread":
            cursor -= 1
        depth = 0
        for index in range(cursor - 1, -1, -1):
            if node[index] == "/ev":
                depth += 1
            elif node[index] == "ev":
                depth -= 1
                if depth == 0:
                    return index
        raise ValueError("Missing Ink argument expression")

    def visit(node, path):
        if isinstance(node, dict):
            for key, value in node.items():
                visit(value, [*path, key])
        elif isinstance(node, list):
            for index, value in enumerate(node):
                if isinstance(value, str) and (
                    value.startswith(("^@", "^>>"))
                    or path[:3] == ["root", 2, "SetCharacterMoodPositioned"] and value.startswith("^")
                ):
                    translated = position([str(key) for key in path], localized)
                    if translated[index] != value:
                        raise ValueError(f"Ink command changed at {path}/{index}")
                    category = "ink_command_fragments" if value.startswith(("^@", "^>>")) else "character_command_values"
                    counts[category] += 1
                    continue
                if value == {"->": "map_goals"}:
                    category, width = "map_travel_arguments", 8
                    args = node[index - width:index]
                    if args[::3] != ["str", "str", "/ev"] or args[-1] != "thread":
                        raise ValueError(f"Unexpected map travel arguments at {path}/{index}")
                elif value == {"f()": "UnlockLocation"}:
                    category, width = "location_unlock_arguments", 4
                    args = node[index - width:index]
                    if args[::2] != ["str", "/str"] or not isinstance(args[-1], dict) or "^var" not in args[-1]:
                        raise ValueError(f"Unexpected location unlock arguments at {path}/{index}")
                elif isinstance(value, dict) and value.get("temp=") == "grizIsObject":
                    category, width = "commission_suffix_assignments", 4
                    args = node[index - width:index]
                    if args[:1] != ["str"] or args[2:] != ["/str", "/ev"]:
                        raise ValueError(f"Unexpected commission suffix at {path}/{index}")
                elif value == {"f()": "SetCharacterMoodPositioned"}:
                    category, width = "character_pose_arguments", 4
                    args = node[index - width:index]
                elif value == {"->": "rachel_reward"}:
                    category, width = "reward_commission_arguments", index - expression_start(node, index)
                    args = node[index - width:index]
                elif value == {"->": "react_to_rejection"}:
                    if node[index - 5:index - 4] != ["str"] or node[index - 3:index] != ["/str", "/ev", "thread"]:
                        raise ValueError(f"Unexpected novel rejection arguments at {path}/{index}")
                    start = expression_start(node, index)
                    translated = position([str(key) for key in path], localized)
                    if translated[start:index - 5] != node[start:index - 5]:
                        raise ValueError(f"Novel rejection commission changed at {path}/{index}")
                    counts["reward_commission_arguments"] += 1
                    continue
                else:
                    if isinstance(value, (list, dict)):
                        visit(value, [*path, index])
                    continue
                translated = position([str(key) for key in path], localized)
                if translated[index - width:index] != args:
                    raise ValueError(f"{category} changed at {path}/{index}")
                counts[category] += 1

    visit(original, [])
    expected = {"map_travel_arguments", "location_unlock_arguments", "commission_suffix_assignments",
                "ink_command_fragments", "character_command_values", "character_pose_arguments",
                "reward_commission_arguments"}
    if counts.keys() != expected:
        raise ValueError(f"Missing checks for {expected - counts.keys()}")
    return counts


def check_body(source_asset, built_asset, keys, counts, backstory_overrides):
    originals = object_map(source_asset, set(keys))
    localized = object_map(built_asset, set(keys))
    for key, fields in keys.items():
        old = body_value(originals[key])
        new = body_value(localized[key])
        row_tables = None
        line_tables = None
        for selector, source, target in fields:
            desc = selector.split("/")
            if desc[0] == "root":
                parent = position(desc[:-1], old)
                index = int(desc[-1])
                old_value = parent[index]
                new_value = position(desc, new)
                # Extraction kept the original Ink marker, speaker and trailing space.
                start = old_value.rfind(source)
                if start < 1 or not old_value.startswith("^") or old_value[start + len(source):].strip():
                    raise ValueError(f"Unexpected original Ink shape for {selector}")
                knot = desc[2] if len(desc) > 2 and desc[1] == "2" else ""
                if ink_internal_string(parent, index, knot):
                    wanted = old_value
                else:
                    wanted = old_value[:start] + target + old_value[start + len(source):]
                category = "ink"
            elif desc[0] == "row":
                if row_tables is None:
                    row_tables = [list(csv.reader(io.StringIO(x.removeprefix("\ufeff"), newline=""))) for x in (old, new)]
                    if len(row_tables[0]) != len(row_tables[1]):
                        raise ValueError(f"Changed CSV row count for {key}")
                row, column = map(int, desc[1:])
                old_value = row_tables[0][row][column]
                new_value = row_tables[1][row][column]
                if old_value != source:
                    raise ValueError(f"Unexpected original CSV field for {selector}")
                wanted = target
                category = "table"
                row_tables[0][row][column] = wanted
            elif desc[0] == "line":
                if line_tables is None:
                    line_tables = [x.splitlines(keepends=True) for x in (old, new)]
                old_value = line_tables[0][int(desc[1])]
                new_value = line_tables[1][int(desc[1])]
                start = old_value.rfind(source)
                if start < 0:
                    raise ValueError(f"Unexpected original line for {selector}")
                wanted = old_value[:start] + target + old_value[start + len(source):]
                category = "line"
                line_tables[0][int(desc[1])] = wanted
            else:
                if old[selector] != source:
                    raise ValueError(f"Unexpected original UI field for {selector}")
                new_value = new[selector]
                wanted = target
                category = "serialized_ui"
                old[selector] = wanted
            if new_value != wanted:
                raise ValueError(f"Read-back mismatch in {built_asset.name} {key} {selector}")
            counts[category] += 1
        if isinstance(old, dict) and "inkVersion" in old:
            counts.update(check_ink_control_arguments(old, new))
            expected = {"/" + selector: target for selector, _, target in fields}
            collect_ink(old, lambda pointer, source, **context: expected[pointer])
            if old != new:
                raise ValueError(f"Compiled Ink, including unmapped control flow, differs in {built_asset.name} {key}")
        elif isinstance(old, dict):
            old.update(backstory_overrides.get(key, {}))
            if old != new:
                raise ValueError(f"Unmapped Unity fields changed in {built_asset.name} {key}")
        if row_tables and row_tables[0] != row_tables[1]:
            raise ValueError(f"Unmapped table fields changed in {built_asset.name} {key}")
        if line_tables and line_tables[0] != line_tables[1]:
            raise ValueError(f"Unmapped lines changed in {built_asset.name} {key}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original", type=Path, required=True)
    parser.add_argument("--payload", type=Path, required=True)
    parser.add_argument("--translated", type=Path, required=True)
    parser.add_argument("--image-patch", type=Path, required=True)
    parser.add_argument("--image-inventory", type=Path, required=True)
    parser.add_argument("--image-translated", type=Path, required=True)
    args = parser.parse_args()
    original_rows, translated_rows = map(load_rows, (SOURCE, args.translated))
    mapping = json.loads(MAPPING.read_text(encoding="utf-8"))["records"]
    if len(original_rows) != len(translated_rows) or len(original_rows) != len(mapping):
        raise ValueError("Source, translation and mapping row counts differ")
    counts = Counter()
    groups = defaultdict(lambda: defaultdict(list))
    managed_targets = {
        (r["assembly"], r["token"], r["index"]): r
        for r in json.loads((PROJECT / "tools/managed_targets.json").read_text(encoding="utf-8-sig"))
    }
    managed = []
    for row, source, target in zip(mapping, original_rows, translated_rows):
        name, locator = row["resource"].split("#", 1)
        if name.startswith("Managed/"):
            token, index = map(int, locator.split("/"))
            item = managed_targets[Path(name).name, token, index]
            old = item["source"]
            if old.strip() != source:
                raise ValueError(f"Unexpected managed source for {name}")
            managed.append({**item, "translation": old[:len(old)-len(old.lstrip())] + target + old[len(old.rstrip()):]})
            continue
        file, identifier, selector = locator.split("/", 2)
        groups[name][file, int(identifier)].append((selector, source, target))
    _, original_descriptions = backstory_fields(args.original / BACKSTORY_BUNDLE)
    descriptions = backstory_plan(original_descriptions)
    backstory_overrides = defaultdict(dict)
    for (serialized, path_id, field), translation in descriptions.items():
        backstory_overrides[serialized, path_id][field] = translation
    for name, fields in groups.items():
        original = args.original / name
        built = args.payload / name
        overrides = backstory_overrides if Path(name) == BACKSTORY_BUNDLE else {}
        check_body(original, built if built.is_file() else original, fields, counts, overrides)
    image_targets = texture_targets(args.image_patch, args.image_inventory, args.image_translated)
    from core import load_image, pixel_hash
    images = defaultdict(dict)
    for location, (_, png) in image_targets.items():
        asset, locator = location.split("#", 1)
        file, identifier = locator.split("/", 1)
        images[asset][file, int(identifier)] = png
    for asset, values in images.items():
        for key, obj in object_map(args.payload / asset, set(values)).items():
            actual = obj.read().image.convert("RGBA")
            if pixel_hash(actual) != pixel_hash(load_image(values[key])):
                raise ValueError(f"Texture pixel mismatch in {asset}: {key}")
            counts["texture_objects"] += 1
    if len(managed) != len(managed_targets):
        raise ValueError("Incomplete managed verifier scope")
    with tempfile.TemporaryDirectory() as temporary:
        expected = Path(temporary) / "managed-ui.json"
        expected.write_text(json.dumps(managed, ensure_ascii=False), encoding="utf-8")
        verified = subprocess.run(["pwsh", "-NoProfile", "-File", str(PROJECT / "tools/verify_managed.ps1"),
            "-Payload", str(args.payload.resolve()), "-Expected", str(expected)], capture_output=True,
            text=True, encoding="utf-8")
        if verified.returncode:
            raise ValueError(verified.stderr.strip())
    _, original_notice = autosave_object(args.original / AUTOSAVE_BUNDLE)
    _, patched_notice = autosave_object(args.payload / AUTOSAVE_BUNDLE)
    old_notice = original_notice.read_typetree()
    if old_notice["m_text"] != AUTOSAVE_TEXT:
        raise ValueError("Unexpected original autosave notice")
    old_notice["m_text"] = AUTOSAVE_TRANSLATION
    if patched_notice.read_typetree() != old_notice:
        raise ValueError("Autosave notice readback failed")
    counts["autosave_notice"] = 1
    _, patched_descriptions = backstory_fields(args.payload / BACKSTORY_BUNDLE)
    for key, translation in descriptions.items():
        field = key[-1]
        _, original_tree = original_descriptions[key]
        _, patched_tree = patched_descriptions[key]
        if patched_tree["_id"] != original_tree["_id"] or patched_tree[field] != translation:
            raise ValueError(f"Backstory readback failed: {key}")
        counts["backstory_descriptions"] += 1
    report = dict(counts)
    report.update(json.loads(verified.stdout))
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
