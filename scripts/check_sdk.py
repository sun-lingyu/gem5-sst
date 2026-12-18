"""Recompile the adapter against just the observed subset of gem5 headers."""

import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile


def dependencies(args, cwd, path):
    subprocess.run([*args, "-M", "-MF", path], cwd=cwd, check=True)
    names = path.read_text().replace(chr(92) + "\n", " ").split(":", 1)[1]
    return [Path(os.path.abspath(cwd / name)) for name in shlex.split(names)]


def main():
    gem5 = Path(os.environ["GEM5_ROOT"]).absolute()
    db = json.loads(Path("build/adapter/compile_commands.json").read_text())
    out = Path(tempfile.mkdtemp(prefix="sdk-", dir=Path("build").resolve()))
    include = out / "include"
    hashes = {}
    checks = []
    for entry in db:
        if not entry["file"].endswith(".cc"):
            continue
        args = shlex.split(entry["command"])
        pos = args.index("-o")
        del args[pos : pos + 2]
        args.remove("-c")
        cwd = Path(entry["directory"])
        name = Path(entry["file"]).stem
        provider = "/src/backends/upstream/" in Path(entry["file"]).as_posix()
        for path in dependencies(args, cwd, out / (name + ".d")):
            if not path.is_relative_to(gem5):
                continue
            if not provider:
                raise RuntimeError(f"{name} leaked an upstream include: {path}")
            rel = path.relative_to(gem5)
            dest = include / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, dest)
            hashes[str(rel)] = hashlib.sha256(dest.read_bytes()).hexdigest()
        checks.append(
            (name, cwd, [a.replace(f"-I{gem5}/", f"-I{include}/") for a in args])
        )
    if not hashes:
        raise RuntimeError(
            "No gem5 dependencies found. Rebuild with matching GEM5_ROOT."
        )
    (out / "sha256.json").write_text(
        json.dumps(hashes, sort_keys=True, indent=2) + "\n"
    )
    for name, cwd, args in checks:
        deps = dependencies(args, cwd, out / (name + "-sdk.d"))
        if any(p.is_relative_to(gem5) for p in deps):
            raise RuntimeError(f"{name} still uses the original tree")
        subprocess.run([*args, "-c", "-o", out / (name + ".o")], cwd=cwd, check=True)
    print("PASS", len(hashes), "gem5 headers in", out)


if __name__ == "__main__":
    main()
