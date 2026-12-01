"""Install a verified local payload with original-file backups and rollback."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

DATA = "Mask of the Rose_Data"
MANIFEST = "install-manifest.json"
ROOT_ASSETS = {"globalgamemanagers.assets", "resources.assets", "sharedassets0.assets"}


def sha256(path):
    if not path.is_file():
        return None
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def safe_path(root, relative):
    relative = Path(relative)
    allowed = (len(relative.parts) == 1 and relative.name in ROOT_ASSETS
               or len(relative.parts) > 1 and relative.parts[0] in ("Managed", "StreamingAssets"))
    if relative.is_absolute() or relative.drive or ".." in relative.parts or not allowed:
        raise ValueError(f"Unexpected payload path: {relative}")
    result = root / relative
    if not result.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"Payload path escapes its destination: {relative}")
    return result


def write_manifest(payload, game_data):
    manifest = payload / MANIFEST
    if manifest.exists():
        raise FileExistsError(manifest)
    records = []
    for file in sorted(payload.rglob("*")):
        if not file.is_file():
            continue
        relative = file.relative_to(payload).as_posix()
        target = safe_path(game_data, relative)
        original = sha256(target)
        modified = sha256(file)
        if original != modified:
            records.append({"path": relative, "original": original, "payload": modified})
    if not records:
        raise ValueError("No changed payload files")
    manifest.write_text(json.dumps({"version": 1, "files": records}, indent=2) + "\n", encoding="utf-8")


def check_not_running():
    tasklist = Path(os.environ["SystemRoot"]) / "System32/tasklist.exe"
    result = subprocess.run([str(tasklist), "/NH", "/FO", "CSV", "/FI",
                             "IMAGENAME eq Mask of the Rose.exe"],
                            capture_output=True, check=True)
    if b'"Mask of the Rose.exe"' in result.stdout:
        raise RuntimeError("Close Mask of the Rose before changing installed files.")


def atomic_copy(source, target, expected):
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as temp:
        staged = Path(temp.name)
    try:
        shutil.copyfile(source, staged)
        if sha256(staged) != expected:
            raise IOError(f"Staged content did not match manifest: {target}")
        os.replace(staged, target)
    finally:
        staged.unlink(missing_ok=True)


def apply(payload, game_data, backup, restore=False):
    manifest = json.loads((payload / MANIFEST).read_text(encoding="utf-8"))
    if manifest["version"] != 1:
        raise ValueError("Unsupported payload version")
    backup.mkdir(parents=True, exist_ok=True)
    lock = backup / ".install.lock"
    with lock.open("x"):
        pass
    try:
        apply_locked(manifest["files"], payload, game_data, backup, restore)
    finally:
        lock.unlink()


def apply_locked(records, payload, game_data, backup, restore):
    check_not_running()
    staged = []
    seen = set()
    for row in records:
        relative = row["path"]
        target = safe_path(game_data, relative)
        key = os.path.normcase(str(target.resolve()))
        if key in seen:
            raise ValueError(f"Duplicate install target: {relative}")
        seen.add(key)
        source = safe_path(payload, relative)
        original = safe_path(backup, relative)
        old_hash, new_hash = row["original"], row["payload"]
        current = sha256(target)
        if current not in (old_hash, new_hash) or sha256(source) != new_hash:
            raise ValueError(f"Local file or patch does not match the manifest: {relative}")
        if old_hash and sha256(original) != old_hash:
            if current != old_hash or original.exists():
                raise ValueError(f"Original backup cannot be verified: {relative}")
            original.parent.mkdir(parents=True, exist_ok=True)
            atomic_copy(target, original, old_hash)
        staged.append((target, source, original, current, old_hash, new_hash))
    check_not_running()
    touched = []
    try:
        for target, source, original, current, old_hash, new_hash in staged:
            if sha256(target) != current:
                raise ValueError(f"Local file changed during preflight: {target}")
            desired = old_hash if restore else new_hash
            if current == desired:
                continue
            if desired is None:
                target.unlink()
            else:
                atomic_copy(original if restore else source, target, desired)
            touched.append((target, source, original, current, old_hash))
            if sha256(target) != desired:
                raise IOError(f"Installation verification failed: {target}")
    except Exception:
        for target, source, original, current, old_hash in reversed(touched):
            if current is None:
                target.unlink(missing_ok=True)
            else:
                atomic_copy(original if current == old_hash else source, target, current)
        raise
    print(json.dumps({"restored" if restore else "installed": len(staged), "changed": len(touched)}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("manifest", "install", "restore"))
    parser.add_argument("--game", type=Path, required=True)
    parser.add_argument("--payload", type=Path, required=True)
    parser.add_argument("--backup", type=Path)
    args = parser.parse_args()
    game_data = args.game.resolve(strict=True) / DATA
    if not (game_data / "boot.config").is_file():
        parser.error("Game data directory is missing")
    if args.action == "manifest":
        write_manifest(args.payload, game_data)
        return
    if not args.backup:
        parser.error("install and restore require --backup")
    apply(args.payload, game_data, args.backup, restore=args.action == "restore")


if __name__ == "__main__":
    main()
