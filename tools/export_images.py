"""Export Unity textures for the shared image-text pipeline."""
import argparse
import json
import re
from pathlib import Path

import UnityPy


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game_data", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    images = args.output / "images"
    images.mkdir()
    bundles = args.game_data / "StreamingAssets/aa/StandaloneWindows64"
    assets = [*sorted(args.game_data.glob("*.assets")), *sorted(bundles.glob("*.bundle"))]
    metadata = {}
    skipped = []
    errors = []
    for asset in assets:
        relative = asset.relative_to(args.game_data).as_posix()
        try:
            environment = UnityPy.load(str(asset))
        except Exception as exc:
            errors.append({"asset": relative, "error": str(exc)})
            continue
        for obj in environment.objects:
            if obj.type.name != "Texture2D":
                continue
            source = {"asset": relative, "serialized_file": obj.assets_file.name,
                      "path_id": obj.path_id}
            try:
                texture = obj.read()
                source["texture_name"] = texture.m_Name
                if (not texture.m_Width or not texture.m_Height or
                        min(texture.m_Width, texture.m_Height) < 8 or
                        asset.name.startswith("fonts&materials") or
                        re.search(r"\bsdf(?: atlas)?\b", texture.m_Name, re.I)):
                    skipped.append(source)
                    continue
                image = texture.image
                name = re.sub(r"[^A-Za-z0-9_-]+", "_", texture.m_Name)[:90]
                filename = f"{len(metadata):05d}_{name}.png"
                image.save(images / filename, compress_level=1)
                metadata[filename] = source
            except Exception as exc:
                errors.append({**source, "error": str(exc)})
    for name, data in (("provenance", metadata), ("skipped", skipped), ("errors", errors)):
        (args.output / f"{name}.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Textures exported: {len(metadata)}, skipped: {len(skipped)}, errors: {len(errors)}")
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
