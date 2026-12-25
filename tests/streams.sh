#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p results
dir=$(mktemp -d "$PWD/results/streams-XXXXXXXX")
echo "$dir"
export WORKLOAD_MODE=sharing NUM_CORES=4 SLC_POLICY=exclusive
RESULT_DIR="$dir/shared" scripts/run.sh --stream-config configs/shared-bypass.streams
RESULT_DIR="$dir/all" SLC_STREAM_CONFIG=$'version 2\ncpu_default 0' scripts/run.sh
python3 -B - "$dir" <<'PY'
from pathlib import Path
import csv, sys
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
print("PASS stream bypass and shared memory")
PY
