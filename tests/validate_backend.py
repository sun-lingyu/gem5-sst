"""Reject silent fallback and verify StandardMem accounting for each CPU run."""

import csv
import json
from pathlib import Path
import sys

from dram import verify_memory


def check(case):
    assert (case / "gem5-version.txt").read_text().strip() == "25.1.0.1", case
    cfg = json.loads((case / "run.json").read_text())["config"]
    bridge = json.loads((case / "bridge.json").read_text())
    cache = json.loads((case / "slc.json").read_text())
    graph = (case / "sst-config.json").read_text()
    topology = json.loads(graph)
    assert topology["program_options"]["timebase"] == "1ps"
    cpu = next(c for c in topology["components"] if c["name"] == "cpu_cluster")
    assert int(cpu["params"]["depth"]) == int(cfg["BRIDGE_DEPTH"])
    assert 0 < bridge["max_outstanding"] <= int(cfg["BRIDGE_DEPTH"])
    for component in (
        "memHierarchy.Cache",
        "memHierarchy.standardInterface",
        "memHierarchy.MemController",
    ):
        assert component in graph, (case, component)
    assert (
        cache["backend"] == "memHierarchy.Cache"
        and cache["policy"] == cfg["SLC_POLICY"]
    )
    assert cache["standardmem_sent"] == cache["standardmem_completed"] > 0
    assert cache["pending"] == 0 and bridge["max_request_time_skew_ps"] == 0
    assert (
        cache["standardmem_completed"] + cache["control_notices"] == bridge["requests"]
    )
    verify_memory(case, topology, cfg["DRAM_MODEL"])
    params = next(
        item["params"]
        for item in topology["components"]
        if item["name"] == "shared_slc"
    )
    if cfg["SLC_POLICY"] == "nine":
        assert params["cache_type"] == "inclusive" and params["L1"] == "1"
        assert params["functional_cpu"] == "True"
        with (case / "sst_stats.csv").open() as stream:
            stats = {
                row["StatisticName"]: int(row["Sum.u64"])
                for row in csv.DictReader(stream, skipinitialspace=True)
                if row["ComponentName"] == "shared_slc"
                and row["StatisticName"]
                in {"CacheHits", "CacheMisses", "stateEvent_GetS_M"}
            }
        assert (
            stats["CacheHits"] + stats["CacheMisses"] == cache["standardmem_completed"]
        )
        assert stats["stateEvent_GetS_M"] > 0 and stats["CacheMisses"] > 0
        assert "promotions" not in cache
        assert cache["reads"] == bridge["read_requests"] > 0
        assert cache["writes"] == bridge["write_requests"] > 0
        return
    if cfg.get("SLC_MIXED") == "1":
        assert params["cache_type"] == "mixed" and params["L1"] == "1"
        assert int(params["mixed_split"]) == 12 << 30
    else:
        assert params["cache_type"] == "exclusive" and params["L1"] == "0"
    assert cache["dirty_responses"] == cache["dirty_promotions"]
    assert (
        cache["clean_admissions"]
        + cache["dirty_admissions"]
        + cache["upper_copy_bypasses"]
        == bridge["write_requests"]
    )
    assert cache["promotions"] + cache["read_bypasses"] == bridge["read_requests"]
    assert (
        cache["invariant_checks"]
        == bridge["read_requests"]
        + cache["clean_admissions"]
        + cache["dirty_admissions"]
    )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Disable Python optimization for validation")
    for record in Path(sys.argv[1]).glob("*/run.json"):
        check(record.parent)
    print("PASS memory backend identity and request accounting")
