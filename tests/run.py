"""Run isolated SE simulations and check the original single/multicore contracts."""

from concurrent.futures import ThreadPoolExecutor
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from validate_backend import check as check_backend

ROOT = Path(__file__).resolve().parents[1]
CASES = {
    "multicore_concurrent": dict(WORKLOAD_MODE="concurrent"),
    "multicore_sharing": dict(WORKLOAD_MODE="sharing"),
    "multicore_large": {},
    "multicore_small": dict(SLC_BYTES=32768),
    "multicore_depth1": dict(BRIDGE_DEPTH=1),
    "multicore_slow": dict(DRAM_MODEL="LPDDR5_6400"),
    "multicore_mixed": dict(
        CPU_PROGRAMS=json.dumps(["bin/memory", "bin/exclusive"] * 2)
    ),
    "exclusive_small": {},
    "exclusive_large": dict(SLC_BYTES=524288),
    "exclusive_slow": dict(DRAM_MODEL="LPDDR5_6400"),
    "exclusive_depth1": dict(BRIDGE_DEPTH=1),
    "exclusive_stress": dict(PROGRAM="exclusive", SLC_BYTES=524288),
    "exclusive_nine_control": dict(SLC_POLICY="nine", SLC_BYTES=524288),
    "asymmetric-5core": {},
    "asymmetric-5core-conflicts": dict(PROGRAM="conflicts"),
}


def settings(name):
    five = name.startswith("asymmetric-5core")
    single = name.startswith("exclusive")
    cfg = dict(
        CPU_PROFILE="asymmetric-5core" if five else "baseline",
        NUM_CORES=5 if five else 1 if single else 4,
        SLC_BYTES=12582912 if five else 32768 if single else 524288,
        SLC_POLICY="exclusive",
        WRITE_ALLOCATE_MODE="fetch_on_write",
        DRAM_MODEL="LPDDR5X_9600",
        BRIDGE_DEPTH=8,
        PROGRAM="multicore5" if five else "memory" if single else "multicore",
        WORKLOAD_MODE="all",
    )
    cfg.update(CASES[name])
    cfg["PROGRAM"] = str(ROOT / "bin" / cfg["PROGRAM"])
    return {key: str(value) for key, value in cfg.items()}


def run(batch, name, cfg=None):
    dest = batch / name
    output = None if cfg is not None else subprocess.DEVNULL
    if cfg is None:
        cfg = settings(name)
    if os.environ.get("SLC_MIXED") == "1" and cfg["SLC_POLICY"] == "exclusive":
        cfg["SLC_MIXED"] = "1"
    cfg["SLC_MSHRS"] = os.environ.get("SLC_MSHRS", "16")
    env = os.environ.copy()
    env.pop("CPU_PROGRAMS", None)
    env.update(cfg, RESULT_DIR=str(dest))
    inputs = (
        json.loads(cfg["CPU_PROGRAMS"]) if "CPU_PROGRAMS" in cfg else [cfg["PROGRAM"]]
    )
    hashes = {
        str(path): hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
        for path in [*inputs, "configs/ramulator2/lpddr5.yaml.in", "dependencies/patches/lpddr5.patch"]
    }
    print("Running", name, flush=True)
    result = subprocess.run([ROOT / "scripts/run.sh"], cwd=ROOT, env=env, stdout=output)
    if dest.is_dir():
        (dest / "run.json").write_text(
            json.dumps(
                dict(config=cfg, sha256=hashes, exit_status=result.returncode), indent=2
            )
            + "\n"
        )
    if result.returncode:
        raise RuntimeError(f"{name} failed. See {dest}/console.log")
    check_backend(dest)
    print("Finished", name, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-j", "--jobs", type=int, default=1)
    parser.add_argument("--mixed", action="store_true", help="Use the mixed endpoint for Exclusive cases")
    args = parser.parse_args()
    os.environ["SLC_MIXED"] = "1" if args.mixed else "0"
    (ROOT / "results").mkdir(exist_ok=True)
    batch = Path(tempfile.mkdtemp(prefix="regression-", dir=ROOT / "results"))
    print("Results", batch, flush=True)
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        list(pool.map(lambda name: run(batch, name), CASES))
    for script in [
        "validate_exclusive",
        "validate_multicore",
        "validate_five",
        "report",
    ]:
        subprocess.run(
            [sys.executable, "-B", ROOT / "tests" / (script + ".py"), batch], check=True
        )
    print("PASS", len(CASES), "cases in", batch)


if __name__ == "__main__":
    main()
