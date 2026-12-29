"""Exercise the inspector on the project's trusted X86 gem5 build and two strip levels."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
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
    assert data["schema"] == 2 and "## L3 layout evidence" in text
    assert all(name in text for name in data["layout"]["fields"])
    assert data["verdict"] in text and data["sha256"] in text and not data["runtime_tested"]
    guide = "docs/reading-vendor-reports.md"
    assert (ROOT / guide).is_file()
    link = f"[How to read this report](https://github.com/sun-lingyu/gem5-sst/blob/main/{guide})"
    assert text.count(link) == 1 and link in text.split("## Build and packaging")[0]
    assert all((dest / name).is_file() for name in ("sections.txt", "exports.txt", "versions.txt"))
    return dest, data


def verify_runtime(library, info, args, work):
    """Exercise only our own altered test image. Never enroll it as a runtime profile."""
    guard = ROOT / "experiments/binary-gem5/profile.py"
    refused = subprocess.run([sys.executable, "-B", guard, "--runtime", library],
                             text=True, capture_output=True)
    assert refused.returncode and "Unreviewed gem5 runtime image" in refused.stderr
    if args.kernel:
        cmd = [sys.executable, "-B", ROOT / "scripts/vendor/validate.py", library,
               "--kernel", args.kernel, "-j", str(args.jobs)]
        for mode in ("default", "mixed"):
            cmd.extend(["--baseline-" + mode, getattr(args, "baseline_" + mode)])
        output = subprocess.check_output(cmd, text=True)
        print(output, flush=True)
        path = Path(output.splitlines()[0].split("Runtime directory ", 1)[1])
    else:
        path = args.runtime_report
    report = json.loads((path / "report.json").read_text())
    assert report["runtime_tested"] and report["verdict"] == "RUNTIME VERIFIED", path
    assert report["profile"] == "unreviewed" and report["phase"] == "done"
    for key in ("sha256", "image_sha256", "build_id", "layout"):
        assert report[key] == info[key], key
    assert report["init_accesses"] > 0 and report["smoke"]["bridge"]["exit_code"] == 0
    for mode in ("default", "mixed"):
        cases = report["cases"][mode]
        assert len(cases) == 15
        for name, item in cases.items():
            assert not item["different_groups"], (name, item["different_groups"])
            assert (path / mode / name / "comparison.md").is_file()
    link = Path(os.path.relpath(path / "report.md", work)).as_posix()
    with (work / "comparison.md").open("a") as stream:
        stream.write(f"\n[Isolated L4 validation]({link}) matched all 30 upstream cases. "
                     "The regular runtime profile still refused this image.\n")
    print("PASS changed build ID, strict runtime refusal and 30 exact L4 comparisons", path)


def verify(work, paths, docker, args):
    rows = ["# gem5 static inspection comparison", "",
            "| Packaging | DWARF | .symtab | .dynsym | Exports | Profile | L3 | Verdict |",
            "|---|---|---|---|---:|---|---|---|"]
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
        layout = data["layout"]
        assert layout["status"] == "MATCH" and layout["counts"]["MATCH"] == 25, layout
        assert all(f["evidence"] and f["observed"] == f["expected"] for f in layout["fields"].values())
        if docker:
            assert data["verdict"] == "STATIC MATCH", data["findings"]
        link = Path(os.path.relpath(dest / "report.md", work)).as_posix()
        rows.append(f"| [{label}]({link}) | {debug} | {symtab} | True | "
                    f"{data['symbols']['count']} | {data['profile']} | {layout['status']} | {data['verdict']} |")
    assert len({r["sha256"] for r in reports}) == 3
    for other in reports[1:]:
        for key in ("symbols", "dependencies", "verdict", "build_id", "layout"):
            assert other[key] == reports[0][key], key
    assert reports[1]["image_sha256"] == reports[2]["image_sha256"]
    # A private build with identical code can have a different ELF image.
    # Change only the GNU build ID note on a temporary copy.
    variant = paths[-1].with_name("different-id.so")
    note = variant.with_suffix(".note")
    subprocess.run(["objcopy", "--dump-section", f".note.gnu.build-id={note}",
                    paths[-1], variant], check=True)
    raw = bytearray(note.read_bytes())
    assert raw.endswith(bytes.fromhex(reports[-1]["build_id"]))
    raw[-1] ^= 1
    note.write_bytes(raw)
    subprocess.run(["objcopy", "--update-section", f".note.gnu.build-id={note}",
                    paths[-1], variant], check=True)
    dest, data = inspect(variant, docker, expected=3, strict=True)
    print("Different build ID", data["verdict"], data["profile"], dest, flush=True)
    assert data["profile"] == "unreviewed" and data["verdict"] == "REVIEW"
    assert data["image_sha256"] != reports[-1]["image_sha256"]
    assert data["build_id"] != reports[-1]["build_id"]
    assert data["layout"] == reports[-1]["layout"]
    assert data["symbols"] == reports[-1]["symbols"]
    link = Path(os.path.relpath(dest / "report.md", work)).as_posix()
    rows.append(f"| [New build ID]({link}) | False | False | True | "
                f"{data['symbols']['count']} | unreviewed | MATCH | REVIEW |")
    rows.extend(["", "All four layouts match. The changed build ID gives an unreviewed image. "
                 "The input hashes and evidence are in each static report.", ""])
    (work / "comparison.md").write_text("\n".join(rows))
    if args.kernel or args.runtime_report:
        verify_runtime(variant, data, args, work)


def main():
    if not __debug__:
        raise RuntimeError("Run this check without Python optimization")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("--native", action="store_true", help="Check host dependencies instead")
    runtime = parser.add_mutually_exclusive_group()
    runtime.add_argument("--kernel", type=Path, help="Also run the altered image in KVM")
    runtime.add_argument("--runtime-report", type=Path, help="Check a completed L4 directory")
    parser.add_argument("--baseline-default", type=Path)
    parser.add_argument("--baseline-mixed", type=Path)
    parser.add_argument("-j", "--jobs", type=int, default=4)
    args = parser.parse_args()
    if args.kernel and not (args.baseline_default and args.baseline_mixed):
        parser.error("--kernel requires both upstream baselines for this exact comparison")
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
        verify(work, paths, not args.native, args)
        # Negative controls never load a library. A valid but unrelated shared
        # object should get a review report even when strict mode returns 3.
        src = Path(tmp) / "other.c"
        src.write_text("int unrelated(void) { return 1; }\n")
        other = Path(tmp) / "other.so"
        subprocess.run(["cc", "-shared", "-fPIC", src, "-o", other], check=True)
        unrelated, mismatch = inspect(other, not args.native, expected=3, strict=True)
        assert mismatch["verdict"] == "REVIEW"
        assert mismatch["symbols"]["checks"]["imports"]["missing"]
        assert mismatch["layout"]["status"] == "UNKNOWN"
        assert mismatch["layout"]["counts"]["UNKNOWN"] == 25
        inspect(src, False, expected=1)

        # A minimal exported accessor with a deliberate offset difference.
        # This synthetic fixture is only inspected, never linked or loaded.
        asm = Path(tmp) / "changed.s"
        name = "_ZNK4gem55Event4whenEv"
        asm.write_text(f".text\n.globl {name}\n.type {name},@function\n{name}:\n"
                       f"    mov 32(%rdi), %rax\n    ret\n.size {name},.-{name}\n")
        changed = asm.with_suffix(".so")
        subprocess.run(["cc", "-shared", "-nostdlib", "-s", asm, "-o", changed], check=True)
        dest, report = inspect(changed, not args.native, expected=3, strict=True)
        field = report["layout"]["fields"]["Event._when"]
        assert report["layout"]["status"] == field["status"] == "MISMATCH"
        assert field["expected"] == 24 and field["observed"] == 32
        assert report["verdict"] == "REVIEW"
        print("Shifted Event._when", field["status"], dest, flush=True)
        with (work / "comparison.md").open("a") as summary:
            summary.write("\n## Negative controls\n\n")
            for label, directory, data in (("Unrelated", unrelated, mismatch), ("Shifted", dest, report)):
                link = Path(os.path.relpath(directory / "report.md", work)).as_posix()
                summary.write(f"- [{label}]({link}) returned {data['layout']['status']} and REVIEW\n")
    print("PASS packaging, unknown image, layout change, unrelated library and invalid input", work / "comparison.md")


if __name__ == "__main__":
    main()
