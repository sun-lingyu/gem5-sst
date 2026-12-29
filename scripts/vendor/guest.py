"""Guest supervisor. Only the simulation runs under each case's disposable UID."""

import base64
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from compare_runs import digests, measurements, normalize_ports
import run


ROOT = run.ROOT
RESULTS = ROOT / "results"
PROBES = ("exclusive_stress", "exclusive_nine_control", "exclusive_depth1")


def send(stage, **values):
    raw = json.dumps(dict(stage=stage, **values), separators=(",", ":")).encode()
    if len(raw) > 65536:
        raise ValueError("Oversize guest record")
    print("L4DATA", base64.b64encode(raw).decode("ascii"), flush=True)


def initialize():
    dest = RESULTS / "init"
    dest.mkdir()
    config = run.settings("exclusive_small")
    env = dict(os.environ, **config, SLC_MSHRS="16", RESULT_DIR=str(dest))
    command = ["scripts/env.sh", "init"]
    with (dest / "console.log").open("w") as log:
        subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, env=env, check=True)
    output = (dest / "console.log").read_text()
    version = (dest / "gem5-version.txt").read_text().strip()
    count = re.search(r"BINARY_BACKEND init_accesses=(\d+)", output)
    assert version == "25.1.0.1" and count and int(count[1]) > 0 and "GEM5_EXIT" not in output
    send("init", version=version, accesses=int(count[1]),
         sha256=hashlib.sha256(Path(os.environ["GEM5_LIBRARY"]).read_bytes()).hexdigest())


def simulate(batch, name):
    case = batch / name
    try:
        run.run(batch, name)
    except RuntimeError:
        status = json.loads((case / "run.json").read_text())["exit_status"]
        if status in (124, 137):
            raise subprocess.TimeoutExpired(name, 900)
        raise subprocess.CalledProcessError(status, "sst") from None
    if json.loads((case / "bridge.json").read_text())["exit_code"] != 0:
        raise AssertionError("Guest program failed")
    data = measurements(case)
    bridge, cache = data["bridge.json"], data["slc.json"]
    output = (case / "console.log").read_text()
    assert "BINARY_BACKEND init_accesses=" in output and "FAIL" not in output
    if batch.name == "smoke":
        assert bridge["read_requests"] and bridge["write_requests"]
    if name.startswith("exclusive_") or name == "multicore_mixed":
        checks = re.findall(r"CHECKSUM actual=(\d+) expected=\1 PASS", output)
        expected = ["7917215744"] if name == "exclusive_stress" else ["3421753344"]
        if name == "multicore_mixed":
            expected = ["3421753344", "7917215744"] * 2
        assert sorted(checks) == sorted(expected), (name, checks)
    if name == "exclusive_stress":
        assert all(cache[k] > 0 for k in ("dirty_promotions", "dirty_writebacks", "clean_admissions"))
    if name == "exclusive_depth1":
        assert bridge["retries"] > 0
    # These two labels differ between upstream and the binary adapter.
    # Unknown stat names affect comparability only.
    try:
        normalize_ports(data, name)
    except ValueError:
        pass
    return dict(name=name, bridge=bridge, slc=cache, dram=data["dram.json"],
                run=data["run.json"], guest=data["guest"], hashes=digests(data))


def group(batch, names):
    pool = ThreadPoolExecutor(max_workers=int(os.environ["JOBS"]))
    try:
        tasks = {pool.submit(simulate, batch, name): name for name in names}
        # Keep the workers' progress lines separate from serial evidence.
        results = []
        for task in as_completed(tasks):
            try:
                results.append(task.result())
            except Exception as error:
                error.case = tasks[task]
                raise
        return results
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def matrix(mode):
    os.environ["SLC_MIXED"] = "1" if mode == "mixed" else "0"
    batch = RESULTS / mode
    batch.mkdir(exist_ok=True)
    names = [n for n in run.CASES if mode == "mixed" or n not in PROBES]
    for record in group(batch, names):
        send(mode, **record)
    for check in ("validate_exclusive", "validate_multicore", "validate_five"):
        subprocess.run([sys.executable, "-B", f"tests/{check}.py", batch, "--runtime-validation"],
                       check=True)
    send("validated", mode=mode)


def main():
    if not __debug__ or "l4vm=1" not in Path("/proc/cmdline").read_text().split():
        raise RuntimeError("Expected an isolated validation guest")
    initialize()
    smoke = RESULTS / "smoke"
    smoke.mkdir()
    send("smoke", **simulate(smoke, "exclusive_small"))
    default = RESULTS / "default"
    default.mkdir()
    for record in group(default, PROBES):
        send("protocol", **record)
    matrix("default")
    matrix("mixed")
    send("complete")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        send("failure", error=type(error).__name__, code=getattr(error, "returncode", None),
             case=getattr(error, "case", None))
        os._exit(1)
