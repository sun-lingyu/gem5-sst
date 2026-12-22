"""Exercise the inspector on the project's trusted X86 gem5 build and two strip levels."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "scripts/vendor/inspect.sh"


def inspect(path, docker, expected=0, strict=False):
    args = [TOOL] + (["--docker"] if docker else []) + [path]
    if strict:
        args.append("--strict")
    p = subprocess.run(args, capture_output=True, text=True)
    if p.returncode != expected:
        raise RuntimeError(f"{path.name} returned {p.returncode}\n{p.stdout}\n{p.stderr}")
    if expected == 1:
        return
    prefix = "Host report directory " if docker else "Report directory "
    dest = Path(next(s[len(prefix):] for s in p.stdout.splitlines() if s.startswith(prefix)))
    data = json.loads((dest / "report.json").read_text())
    text = (dest / "report.md").read_text()
    assert data["verdict"] in text and data["sha256"] in text and not data["runtime_tested"]
    guide = "docs/reading-vendor-reports.md"
    assert (ROOT / guide).is_file()
    link = f"[How to read this report](https://github.com/sun-lingyu/gem5-sst/blob/main/{guide})"
    assert text.count(link) == 1 and link in text.split("## Build and packaging")[0]
    assert all((dest / name).is_file() for name in ("sections.txt", "exports.txt", "versions.txt"))
    return dest, data


def verify(work, paths, docker):
    rows = ["# gem5 static inspection comparison", "",
            "| Packaging | DWARF | .symtab | .dynsym | Exports | Profile | Verdict |",
            "|---|---|---|---|---:|---|---|"]
    reports = []
    for label, library, debug, symtab in zip(
        ("Original", "No debug", "Stripped"), paths, (True, False, False), (True, True, False)
    ):
        dest, data = inspect(library, docker)
        print(label, data["verdict"], data["profile"], dest, flush=True)
        reports.append(data)
        assert (data["debug_info"], data["symtab"], data["dynsym"]) == (debug, symtab, True)
        assert data["symbols"]["count"] > 0
        assert all(not v["missing"] for v in data["symbols"]["checks"].values())
        assert data["dependencies"] and any(d["required"] for d in data["dependencies"])
        assert data["profile"] == ("original" if debug else "stripped"), data["profile"]
        if docker:
            assert data["verdict"] == "STATIC MATCH", data["findings"]
        link = Path(os.path.relpath(dest / "report.md", work)).as_posix()
        rows.append(f"| [{label}]({link}) | {debug} | {symtab} | True | "
                    f"{data['symbols']['count']} | {data['profile']} | {data['verdict']} |")
    assert len({r["sha256"] for r in reports}) == 3
    for other in reports[1:]:
        for key in ("symbols", "dependencies", "verdict", "build_id"):
            assert other[key] == reports[0][key], key
    assert reports[1]["image_sha256"] == reports[2]["image_sha256"]
    rows.extend(["", "The three files have different SHA-256 values. Defined dynamic names "
                 "and direct dependency checks agree. No simulation was run.", ""])
    (work / "comparison.md").write_text("\n".join(rows))


def main():
    if not __debug__:
        raise RuntimeError("Run this check without Python optimization")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("--native", action="store_true", help="Check host dependencies instead")
    args = parser.parse_args()
    os.umask(0o077)
    parent = ROOT / "results"
    parent.mkdir(exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="vendor-validation-", dir=parent))
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        original = args.original.resolve(strict=True)
        paths = [original]
        for mode in ("strip-debug", "strip-all"):
            out = Path(tmp) / f"{mode}.so"
            subprocess.run(["objcopy", "--" + mode, original, out], check=True)
            paths.append(out)
        verify(work, paths, not args.native)
        # Negative controls never load a library. A valid but unrelated shared
        # object should get a review report even when strict mode returns 3.
        src = Path(tmp) / "other.c"
        src.write_text("int unrelated(void) { return 1; }\n")
        other = Path(tmp) / "other.so"
        subprocess.run(["cc", "-shared", "-fPIC", src, "-o", other], check=True)
        _, mismatch = inspect(other, False, expected=3, strict=True)
        assert mismatch["verdict"] == "REVIEW"
        assert mismatch["symbols"]["checks"]["imports"]["missing"]
        inspect(src, False, expected=1)
    print("PASS three packaging levels, unreviewed library and invalid input", work / "comparison.md")


if __name__ == "__main__":
    main()
