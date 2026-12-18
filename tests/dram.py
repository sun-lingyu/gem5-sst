"""Check the generated timing configuration and reconcile the two traffic units."""

import csv
import json
import re
from string import Template
from pathlib import Path


def verify_memory(case, graph, model):
    ram = next(c for c in graph["components"] if c["name"] == "ram")
    p = ram["params"]
    assert ram["type"] == "memHierarchy.MemController"
    assert p["backing"] == "malloc" and p["backing_init_zero"] == "True"
    assert p["exclusive_cpu"] == "True" and int(p["addr_range_end"]) == (512 << 20) - 1
    assert p["clock"] == {"LPDDR5X_9600": "1200MHz", "LPDDR5_6400": "800MHz"}[model]
    backend = next(b for b in ram["subcomponents"] if b["slot_name"] == "backend")
    assert backend["type"] == "memHierarchy.ramulator2"
    params = backend["params"]
    assert params["mem_size"] == "512MiB"
    assert params["request_width"] == p["request_width"] == "32"
    config = case / "ramulator2.yaml"
    assert Path(params["configFile"]).name == config.name
    source = Path(__file__).resolve().parents[1] / "configs/ramulator2/lpddr5.yaml.in"
    assert config.read_text() == Template(source.read_text()).substitute(preset=model, ranks=2)

    # The GenericDRAM totals count successful admissions. Controller-local
    # per-channel counters may also include attempts that had to be retried.
    output = (case / "console.log").read_text()
    totals = dict(re.findall(
        r"^  (total_num_(?:read|write|other)_requests|memory_system_cycles): (\d+)$",
        output, re.M
    ))
    reads = int(totals["total_num_read_requests"])
    writes = int(totals["total_num_write_requests"])
    cycles = int(totals["memory_system_cycles"])
    assert int(totals["total_num_other_requests"]) == 0
    with (case / "sst_stats.csv").open() as stream:
        stats = {
            row["StatisticName"]: row
            for row in csv.DictReader(stream, skipinitialspace=True)
            if row["ComponentName"] == "ram"
        }
    assert cycles == int(stats["total_cycles"]["Sum.u64"]) > 0
    # The end timestamp in ps must fall between consecutive controller edges.
    assert graph["program_options"]["timebase"] == "1ps"
    period = {"LPDDR5X_9600": 833, "LPDDR5_6400": 1250}[model]
    end = int(stats["total_cycles"]["SimTime"])
    assert cycles * period <= end < (cycles + 1) * period, (case, end, cycles, period)
    lines = {}
    for command in ("GetS", "GetX", "GetSX", "Write", "PutM"):
        lines[command] = int(stats["requests_received_" + command]["Sum.u64"])
        completed = int(stats["latency_" + command]["Count.u64"])
        assert completed == lines[command], (case, command, completed, lines)
    # These CPU workloads send whole cache lines to the backed controller.
    assert reads == 2 * (lines["GetS"] + lines["GetX"] + lines["GetSX"]) > 0, (case, reads, lines)
    assert writes == 2 * (lines["PutM"] + lines["Write"]), (case, writes, lines)
    if case.name == "exclusive_stress":
        assert lines["PutM"] == json.loads((case / "slc.json").read_text())["dirty_writebacks"] > 0
    lat = stats["latency_GetS"]
    metrics = dict(
        model=model, clock=p["clock"], memory_cycles=cycles, period_ps=period,
        read_bursts=reads, write_bursts=writes, accepted_bytes=32 * (reads + writes),
        dirty_line_writebacks=lines["PutM"], write_lines=lines["Write"],
        min_read_cycles=int(lat["Min.u64"]), max_read_cycles=int(lat["Max.u64"]),
        rejected_issue_cycles=int(stats["cycles_attempted_issue_but_rejected"]["Sum.u64"]),
    )
    (case / "dram.json").write_text(json.dumps(metrics, indent=2) + "\n")
