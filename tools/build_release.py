"""Build a redistributable VCDIFF release from the verified Windows Steam payload."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import tempfile
import zipfile

PROJECT = Path(__file__).resolve().parents[1]
WORKSPACE = PROJECT.parents[1]
HELPERS = WORKSPACE / ".agents/skills/game-release-patch/scripts"
GAME_DATA = "Mask of the Rose_Data"
EXE = "Mask of the Rose.exe"
GAME_VERSION = "Steam build 20303873"
PLATFORM = "Windows"
XDELTA_SHA256 = "d48f7651d86b78fdca397057b46601f89131f37219675df736db70af44ec3379"
XDELTA_RELEASE = "https://github.com/jmacd/xdelta/releases/tag/v3.2.2"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write(path, value, encoding="utf-8"):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding=encoding)


def sha(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def shared_packager():
    spec = importlib.util.spec_from_file_location("release_packager", HELPERS / "create_release_patch.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def generate_install_script():
    template = (HELPERS / "player_installer.ps1").read_text(encoding="utf-8-sig")
    fragment = (PROJECT / "tools/player_delta.ps1").read_text(encoding="utf-8-sig").strip()
    replacements = {
        "        $newPaths=@{}": "        $staged = StageReleasePayload\n        $newPaths=@{}",
        "    if ($Action -eq 'install') {": fragment + "\n    if ($Action -eq 'install') {",
        "            if((Digest (Within $root $file.archive_path)) -ne $file.sha256) { throw '补丁文件不完整，请重新解压。' }\n": "",
        "            CopyChecked (Within $root $file.archive_path) (Within $root $file.path) $file.sha256":
            "            if ($staged.ContainsKey($file.path)) {\n"
            "                CopyChecked $staged[$file.path] (Within $root $file.path) $file.sha256\n"
            "            } elseif ((Digest (Within $root $file.path)) -ne $file.sha256) {\n"
            "                throw '游戏文件在安装期间发生变化。'\n"
            "            }",
        "finally { if($lock) { $lock.Dispose() } }":
            "finally { try { RemoveReleaseStage } finally { if($lock) { $lock.Dispose() } } }",
    }
    for old, new in replacements.items():
        if template.count(old) != 1:
            raise ValueError("Shared installer template no longer matches: " + old)
        template = template.replace(old, new)
    return template


def materialize(delta_exe, old, new, computed, scratch):
    env = {key: value for key, value in os.environ.items() if key.upper() != "XDELTA"}
    shutil.copyfile(old, scratch / "source.bin")
    shutil.copyfile(new, scratch / "target.bin")
    subprocess.run([str(delta_exe), "-e", "-A", "-B", "134217728", "-s", "source.bin", "target.bin",
                    "patch.bin"], cwd=scratch, check=True, env=env)
    subprocess.run([str(delta_exe), "-d", "-s", "source.bin", "patch.bin", "restored.bin"],
                   cwd=scratch, check=True, env=env)
    if sha(scratch / "restored.bin") != sha(new):
        raise ValueError(f"VCDIFF failed to reproduce {new.name}")
    shutil.move(scratch / "patch.bin", computed)
    for name in ("source.bin", "target.bin", "restored.bin"):
        (scratch / name).unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("payload", "originals", "release-links", "xdelta-zip", "xdelta-license"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("--release-date", required=True)
    parser.add_argument("--changes", help="Player-facing changes for this version")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--stage-only", action="store_true",
                        help="Build and verify the encoded payload in a temporary local project directory")
    args = parser.parse_args()
    shared = shared_packager()
    links = read(args.release_links)
    rows = read(args.payload / "install-manifest.json")["files"]
    pairs = [(args.payload / row["path"], PurePosixPath(GAME_DATA, row["path"])) for row in rows]
    shared.check_custom_quality(PROJECT, pairs, GAME_VERSION, PLATFORM)
    dispatch = PROJECT / "Dispatch"
    version = shared.next_version(dispatch, "玫瑰假面")
    if version != "1.0" and not (args.changes or "").strip():
        parser.error("--changes is required for an update")
    zip_name = f"玫瑰假面_子非鱼汉化{version}.zip"
    archive = dispatch / zip_name
    stage = PROJECT / "_work/release-replay-stage" if args.stage_only else dispatch / "Files"
    if not args.stage_only and not args.dry_run and (stage.exists() or archive.exists()):
        raise FileExistsError("The release staging directory or this ZIP already exists")
    for source, relative in pairs:
        row = next(record for record in rows if record["path"] == relative.relative_to(GAME_DATA).as_posix())
        if sha(source) != row["payload"]:
            raise ValueError(f"Verified payload changed: {relative}")
        if row["original"] and sha(args.originals / row["path"]) != row["original"]:
            raise ValueError(f"Original no longer matches: {relative}")
        if not row["original"] and relative.as_posix() != GAME_DATA + "/Managed/MaskOfTheRose.Localization.dll":
            raise ValueError(f"Unexpected standalone payload: {relative}")
    if sha(args.xdelta_zip) != XDELTA_SHA256:
        raise ValueError("Unexpected xdelta release archive")
    print(f"{zip_name} | {len(rows)} install targets | {sum(bool(row['original']) for row in rows)} deltas")
    if args.dry_run:
        return
    if not args.stage_only:
        if not all(links.get(x) for x in ("download_url", "mirror_url", "share_name")):
            raise ValueError("Missing this game's download links")
        if not links.get("feedback_omitted_by_request") and not all(links.get(x) for x in ("feedback_url", "feedback_name")):
            raise ValueError("Missing this game's feedback link")

    encoded = PROJECT / "_work/release-delta"
    encoded.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="mask-release-", dir=encoded) as temp:
        scratch = Path(temp)
        with zipfile.ZipFile(args.xdelta_zip) as package:
            name, = (p for p in package.namelist() if PurePosixPath(p).name == "xdelta3.exe")
            decoder = scratch / "xdelta3.exe"
            decoder.write_bytes(package.read(name))
        files = []
        for row, (source, relative) in zip(rows, pairs):
            original = row["original"]
            member = f"汉化文件/{relative}" + (".vcdiff" if original else "")
            cached = encoded / f'{row["payload"]}-{original or "new"}'
            if not cached.is_file() and original:
                materialize(decoder, args.originals / row["path"], source, cached, scratch)
            patch = cached if original else source
            files.append(({"path": relative.as_posix(), "archive_path": member,
                "sha256": row["payload"], "source_sha256": original, "archive_sha256": sha(patch),
                "size": patch.stat().st_size}, patch))
        stage.mkdir()
        for entry, patch in files:
            out = stage / entry["archive_path"]
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(patch, out)
        helper = stage / "汉化工具"
        helper.mkdir()
        shutil.copyfile(decoder, helper / decoder.name)
        shutil.copyfile(args.xdelta_license, helper / "xdelta-LICENSE.txt")
        (helper / "xdelta-NOTICE.txt").write_text(f"Xdelta 3.2.2. Copyright Joshua MacDonald. Apache-2.0.\n{XDELTA_RELEASE}\n", encoding="utf-8")
        (helper / "patch.ps1").write_text(generate_install_script(), encoding="utf-8-sig")
        write(helper / "config.json", {
            "exe": EXE, "exe_sha256": sha(PROJECT / "Game" / EXE), "steam_app_id": "1769980",
            "strict_original_hashes": True, "decoder_sha256": sha(decoder),
            "originals": [{"path": entry["path"], "sha256": entry["source_sha256"]}
                          for entry, _ in files if entry["source_sha256"]], "legacy": [],
        }, "utf-8-sig")
        for action, label in (("install", "安装汉化"), ("uninstall", "卸载汉化")):
            (stage / f"{label}.cmd").write_text(
                '@echo off\nchcp 65001 >nul\npowershell.exe -NoProfile -ExecutionPolicy Bypass '
                f'-File "%~dp0汉化工具\\patch.ps1" -Action {action}\npause\n', encoding="utf-8", newline="\r\n")
        auxiliary = [{"path": path.relative_to(stage).as_posix(), "sha256": sha(path), "size": path.stat().st_size}
                     for path in sorted([*helper.iterdir(), *stage.glob("*.cmd")])]
        write(stage / "PATCH_MANIFEST.json", {"archive": zip_name, "version": version, "created": args.release_date,
              "files": [entry for entry, _ in files], "auxiliary": auxiliary, "install_mode": "vcdiff"})
        if args.stage_only:
            return
        guide = argparse.Namespace(
            title="[子非鱼Ai汉化]《玫瑰假面》/《Mask of the Rose》",
            steam_url="https://store.steampowered.com/app/1769980/", **links,
            introduction="《玫瑰假面》是一款结合恋爱、社交模拟和推理的视觉小说。你在坠入地下的维多利亚伦敦担任人口普查员，通过换装、对话和走访结交居民。你可以用故事编排重组动机和线索，在遇害者本人的协助下追查谋杀，也可以专心撮合朋友或寻找自己的恋情。",
            install="将补丁解压到 Mask of the Rose.exe 所在文件夹，双击“安装汉化.cmd”，然后从 Steam 启动游戏。",
            upgrade="将新版补丁覆盖解压到同一目录，双击“安装汉化.cmd”。",
            uninstall="双击“卸载汉化.cmd”。",
            platform=PLATFORM, game_version=GAME_VERSION,
            coverage="简体中文剧情、界面、物品、故事编排，以及部分标题、徽章和招牌贴图。",
            release_date=args.release_date, changes=args.changes or "首次发布",
        )
        note = shared.make_guide(guide, version, shared.previous_changelog(dispatch, "玫瑰假面", version))
        _, _, note_body = note.split("\n", 2)
        note = f"{guide.title}\n{note_body.lstrip()}"
        if links.get("feedback_omitted_by_request"):
            note = note.replace("\n下载与反馈\n", "\n下载\n", 1)
        if version == "1.0":
            note = note.removesuffix(f"- v1.0（{guide.release_date}）：首次发布\n") + "- v1.0：首次发布\n"
        (stage / "补丁说明.txt").write_text(note, encoding="utf-8-sig")
        sums = {p.relative_to(stage).as_posix(): sha(p) for p in sorted(stage.rglob("*")) if p.is_file()}
        (stage / "SHA256SUMS.txt").write_text("".join(f"{value}  {name}\n" for name, value in sorted(sums.items())), encoding="utf-8")
        with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as package:
            for name in sorted([*sums, "SHA256SUMS.txt"]):
                package.write(stage / name, name)


if __name__ == "__main__":
    main()
