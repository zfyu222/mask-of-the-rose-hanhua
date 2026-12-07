"""Compare original and localized Ink branches using the game's Ink runtime."""
import argparse
import json
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import UnityPy


BUNDLE = Path("StreamingAssets/aa/StandaloneWindows64/content_assets_all.bundle")
PROJECT_XML = """<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <OutputType>Exe</OutputType>
    <TargetFramework>net8.0</TargetFramework>
  </PropertyGroup>
  <ItemGroup>
    <Reference Include="Ink-Libraries"><HintPath>Ink-Libraries.dll</HintPath></Reference>
  </ItemGroup>
</Project>
"""


def compiled_story(data_dir):
    objects = UnityPy.load(str(data_dir / BUNDLE)).objects
    for obj in objects:
        if obj.type.name == "TextAsset":
            asset = obj.read()
            if asset.m_Name == "introduction":
                return asset.m_Script
    raise ValueError(f"Missing introduction TextAsset in {data_dir / BUNDLE}")


def entry_knots(document):
    root = document["root"]
    named = root[2]
    diverts = set()
    references = set()
    functions = set()
    pending = [root]
    while pending:
        item = pending.pop()
        if isinstance(item, list):
            pending.extend(item)
        elif isinstance(item, dict):
            pending.extend(item.values())
            for operator, destinations in (
                ("->", diverts), ("->t->", diverts), ("^->", references), ("f()", functions)
            ):
                destination = item.get(operator)
                if isinstance(destination, str):
                    destinations.add(destination.split(".", 1)[0])
    return sorted(
        name for name in named.keys() & (diverts | references)
        if isinstance(named[name], list) and named[name]
        and not name.lower().startswith(("debug_", "test_", "_debug", "_test"))
        and (name in diverts or name not in functions)
        and not (isinstance(named[name][0], dict) and "temp=" in named[name][0])
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original", required=True, type=Path)
    parser.add_argument("--payload", required=True, type=Path)
    parser.add_argument("--ink-runtime", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--profile", action="append", help="Date counter, optionally with season, e.g. 18:yule")
    args = parser.parse_args()
    profiles = list(dict.fromkeys(args.profile or ["2", "18:yule", "35:rose"]))
    if any(not re.fullmatch(r"[0-9]+(?::(?:confessions|yule|rose))?", profile) for profile in profiles):
        parser.error("Profiles must be a date counter with an optional Ink season")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        source = compiled_story(args.original)
        entries = entry_knots(json.loads(source))
        if not entries:
            raise ValueError("No named Ink entry points found")
        (work / "original.json").write_text(source, encoding="utf-8")
        (work / "localized.json").write_text(compiled_story(args.payload), encoding="utf-8")
        (work / "entries.json").write_text(json.dumps(entries), encoding="utf-8")
        (work / "InkFlowAudit.csproj").write_text(PROJECT_XML, encoding="utf-8")
        shutil.copyfile(args.ink_runtime, work / "Ink-Libraries.dll")
        shutil.copyfile(Path(__file__).with_name("ink_flow_audit.cs"), work / "InkFlowAudit.cs")
        subprocess.run(["dotnet", "build", "--nologo", "-c", "Release", "-o", str(work / "build")],
                       cwd=work, check=True)

        def run(profile):
            differences = output / f"differences-{profile.replace(':', '-')}.jsonl"
            result = subprocess.run(
                ["dotnet", "build/InkFlowAudit.dll", "original.json", "localized.json",
                 "entries.json", profile, str(differences)],
                cwd=work, capture_output=True, encoding="utf-8", check=True,
            )
            return json.loads(result.stdout)

        with ThreadPoolExecutor(max_workers=min(3, len(profiles))) as executor:
            reports = list(executor.map(run, profiles))
    report_path = output / "flow-audit.json"
    report = json.dumps(reports, ensure_ascii=False, indent=2)
    report_path.write_text(report + "\n", encoding="utf-8")
    print(report)
    if any(row["outcomes"].get("differences") for row in reports):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
