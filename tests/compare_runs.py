"""Compare two complete CPU regressions, excluding host timing and memory use."""

import argparse
import hashlib
import json
from pathlib import Path
import re

from run import CASES

HOST_STATS = {"hostSeconds", "hostTickRate", "hostMemory", "hostInstRate", "hostOpRate"}


def measurements(case):
    files = ("run.json", "shared_mapping.json", "bridge.json", "slc.json", "dram.json")
    data = {name: json.loads((case / name).read_text()) for name in files}
    if data["run.json"]["exit_status"] != 0 or data["bridge.json"]["exit_code"] != 0:
        raise ValueError(f"Unsuccessful run in {case}")
    for name in ("sst_stats.csv", "ramulator2.yaml"):
        data[name] = (case / name).read_bytes()
    stats = (case / "stats.txt").read_text().splitlines()
    data["stats.txt"] = [
        row for row in stats if row.strip() and row.split()[0] not in HOST_STATS
    ]
    data["guest"] = [
        row
        for row in (case / "console.log").read_text().splitlines()
        if row.startswith(
            ("CORE_RESULT ", "MULTICORE_RESULT ", "CHECKSUM ", "CONFLICT ")
        )
    ]
    n = int(data["run.json"]["config"]["NUM_CORES"])
    if not data["guest"]:
        raise ValueError(f"Missing guest output in {case}")
    for metric in ("numCycles", "commitStats0.numInsts"):
        pattern = re.compile(r"^system\.cpu\d*\." + re.escape(metric) + r"\s+\d+")
        if sum(bool(pattern.match(row)) for row in stats) != n:
            raise ValueError(f"Missing {metric} in {case}")
    return data


def normalize_ports(data, name):
    # The outgoing port omits the terminal ".port" in these two labels.
    # Keep values, spacing, descriptions and every other row intact.
    for key in ("pktCount", "pktSize"):
        label = f"system.membus.{key}_system.l3.mem_side_port::system.external"
        rows = data["stats.txt"]
        matches = [i for i, line in enumerate(rows) if line.split()[0] == label]
        if len(matches) != 1:
            raise ValueError(f"Expected one {label} in {name}")
        i = matches[0]
        rows[i] = label + ".port" + rows[i][len(label):]


def digests(data):
    """Bounded summary of the exact fields used in the binary comparison."""
    def encode(value):
        if isinstance(value, bytes):
            return value
        return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return {name: hashlib.sha256(encode(value)).hexdigest() for name, value in data.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument(
        "--binary-port", action="store_true",
        help="Compare upstream against the binary experiment with two renamed bus counters",
    )
    args = parser.parse_args()
    if args.before.samefile(args.after):
        parser.error("Supply two distinct batches")
    mismatches = {}
    for name in CASES:
        old = measurements(args.before / name)
        new = measurements(args.after / name)
        if args.binary_port:
            normalize_ports(new, name)
        changed = [key for key in old if old[key] != new[key]]
        if changed:
            mismatches[name] = changed
        print(name, ", ".join(changed) if changed else "MATCH")
    if mismatches:
        raise SystemExit(f"Different results in {len(mismatches)} cases")
    print(f"PASS {len(CASES)} cases with identical simulated results")


if __name__ == "__main__":
    main()
