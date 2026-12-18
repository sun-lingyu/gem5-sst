"""Run a self-contained preset with the same recording path as the test suite."""

import argparse
import json
from pathlib import Path
import re
import tempfile

from report import report
from run import ROOT, run
from validate_five import validate


def check(case, cfg, workload):
    if cfg["NUM_CORES"] == "5":
        validate(case, conflicts=workload == "conflicts")
        return
    log = (case / "console.log").read_text()
    bridge = json.loads((case / "bridge.json").read_text())
    assert bridge["exit_code"] == 0 and bridge["max_request_time_skew_ps"] == 0, bridge
    assert "FAIL" not in log
    if workload == "checksum":
        assert re.search(r"CHECKSUM actual=(\d+) expected=\1 PASS", log)
    else:
        assert sorted(
            re.findall(r"CORE_RESULT core=(\d+) .*?errors=0 .*? PASS", log)
        ) == list("0123")
        assert (
            f'MULTICORE_RESULT cores=4 mode={cfg["WORKLOAD_MODE"]} total_errors=0 PASS'
            in log
        )


def main():
    if not __debug__:
        raise RuntimeError("Disable Python optimization for validation")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("example", type=Path, help=argparse.SUPPRESS)
    parser.add_argument(
        "workload", nargs="?", help="Run one named workload (default: all)"
    )
    args = parser.parse_args()
    # The JSON subset of YAML 1.2 needs no extra Python packages.
    config = json.loads((args.example / "config.yaml").read_text())
    programs = config.pop("programs")
    if args.workload and args.workload not in programs:
        parser.error("Choose one of " + ", ".join(programs))
    if not (ROOT / "bin/libslctest.so").is_file():
        parser.error("Build the examples with scripts/build.sh first")
    results = ROOT / "results"
    results.mkdir(exist_ok=True)
    batch = Path(tempfile.mkdtemp(prefix=args.example.name + "-", dir=results))
    for workload, program in programs.items():
        if args.workload and workload != args.workload:
            continue
        cfg = {k: str(v) for k, v in config.items()}
        cfg["PROGRAM"] = str(ROOT / "bin" / program)
        run(batch, workload, cfg)
        case = batch / workload
        report(case, {})
        check(case, cfg, workload)
        print("PASS", args.example.name, workload, case, flush=True)


if __name__ == "__main__":
    main()
