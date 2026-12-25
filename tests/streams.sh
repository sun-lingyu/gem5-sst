#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p results
dir=$(mktemp -d "$PWD/results/streams-XXXXXXXX")
echo "$dir"
if env -u WRITE_ALLOCATE_MODE scripts/run.sh >"$dir/missing.log" 2>&1; then
    echo "Expected a missing write allocation mode to fail" >&2
    exit 1
fi
grep -q "Set WRITE_ALLOCATE_MODE" "$dir/missing.log"
export WRITE_ALLOCATE_MODE=fetch_on_write
export WORKLOAD_MODE=sharing NUM_CORES=4 SLC_POLICY=exclusive
RESULT_DIR="$dir/shared" scripts/run.sh --stream-config configs/shared-bypass.streams
RESULT_DIR="$dir/all" SLC_STREAM_CONFIG=$'version 3\ncpu_default 0' scripts/run.sh
RESULT_DIR="$dir/partition" WRITE_ALLOCATE_MODE=write_validate SLC_STREAM_CONFIG="version 3
partition 9 ways=0x3 quota=24
stream 1 partition=9 priority=128 read=always write=all
stream 2 partition=9 priority=64 read=always write=all
cpu_default 1
range 1 0x10000000 0x1000000 2" scripts/run.sh
python3 -B - "$dir" <<'PY'
from pathlib import Path
import csv, json, sys
for name, key in [('shared',0), ('all',0)]:
    d = Path(sys.argv[1]) / name
    with (d/'cpu-streams.csv').open() as f:
        rows = {int(row['stream']): {k:int(v) for k,v in row.items()} for row in csv.DictReader(f)}
    r = rows[key]
    if not (r['requests'] == r['completed'] == r['bypass_requests'] > 0 and
            r['allocations'] == r['hits'] == r['misses'] == 0 and
            r['controller_write_bytes'] and r['clean_drops']):
        raise ValueError(r)
    if name == 'shared' and not rows[1]['allocations']:
        raise ValueError('Expected ordinary cacheable traffic outside the range')
    if 'MULTICORE_RESULT cores=4 mode=sharing total_errors=0 PASS' not in (d/'console.log').read_text():
        raise ValueError('Shared-page verification failed')
    (d/'comparison.md').write_text(f'# {name} bypass\n\nFour-core sharing passed. Stream {key} bypassed '
        f"{r['requests']} requests with no allocations. See [counters](cpu-streams.csv), "
        "[regions](cpu.streams) and [log](console.log).\n")
d = Path(sys.argv[1]) / "partition"
with (d/"partition-occupancy.csv").open() as table:
    part, = list(csv.DictReader(table))
with (d/"cpu-streams.csv").open() as table:
    rows = {int(r["stream"]): r for r in csv.DictReader(table)}
components = json.loads((d/"sst-config.json").read_text())["components"]
cache = next(c for c in components if c["name"] == "shared_slc")
if cache["params"]["write_allocate_mode"] != "write_validate":
    raise ValueError("SLC hardware mode was not propagated")
if part["partition"] != "9" or int(part["peak_resident_lines"]) != 24:
    raise ValueError(part)
if not all(int(rows[sid]["requests"]) > 0 for sid in (1, 2)):
    raise ValueError(rows)
if sum(int(r["resident_lines"]) for r in rows.values()) != int(part["resident_lines"]):
    raise ValueError("Partition and stream occupancy disagree")
if "MULTICORE_RESULT cores=4 mode=sharing total_errors=0 PASS" not in (d/"console.log").read_text():
    raise ValueError("Shared partition data check failed")
(d/"comparison.md").write_text("# Shared partition\n\nFour-core sharing passed with two streams and a "
    "combined peak of 24 lines. See [partition](partition-occupancy.csv), "
    "[streams](cpu-streams.csv), [config](cpu.streams) and [log](console.log).\n")
print("PASS stream bypass, partition quota and shared memory")
PY
