#!/usr/bin/env python3
import configparser
import json
import os
import pathlib
import re
import sys

if not __debug__:
    raise RuntimeError("Validation requires assertions. Disable Python optimization.")
batch = pathlib.Path(sys.argv[1])
runs = {}
for name in ("concurrent", "sharing", "large", "small", "depth1", "slow", "mixed"):
    d = batch / ("multicore_" + name)
    log = (d / "console.log").read_text()
    assert "FAIL" not in log, name
    b = json.loads((d / "bridge.json").read_text())
    s = json.loads((d / "slc.json").read_text())
    assert b["exit_code"] == 0 and b["max_request_time_skew_ps"] == 0, (name, b)
    # The mixed endpoint changes overlap. Its short concurrent workload
    # peaks at seven credits, while the sharing workload fills all eight.
    mixed = json.loads((d / "run.json").read_text())["config"].get("SLC_MIXED") == "1"
    if "--runtime-validation" in sys.argv:
        depth = 1 if name == "depth1" else 8
        assert 0 < b["max_outstanding"] <= depth, (name, b)
    elif name == "depth1":
        assert b["max_outstanding"] == 1, (name, b)
    elif name == "concurrent":
        assert b["max_outstanding"] == (7 if mixed else 8), (name, b)
    elif mixed and name == "sharing":
        assert b["max_outstanding"] == 8, (name, b)
    else:
        assert 1 < b["max_outstanding"] <= 8, (name, b)
    assert s["policy"] == "exclusive" and s["clean_drops"] == 0, (name, s)
    assert s["read_bypasses"] + s["promotions"] == s["reads"], name
    c = configparser.ConfigParser()
    c.read(d / "config.ini")
    cpus = [n for n in c.sections() if re.fullmatch(r"system.cpu\d+", n)]
    assert cpus == ["system.cpu" + str(i) for i in range(4)], cpus
    for i in range(4):
        cpu = "system.cpu" + str(i)
        assert c[cpu]["icache_port"] == f"system.l1i{i}.cpu_side"
        assert c[cpu]["dcache_port"] == f"system.l1d{i}.cpu_side"
        for kind in ("i", "d"):
            cache = f"system.l1{kind}{i}"
            assert c[cache].getboolean("writeback_clean")
            assert c[cache]["mem_side"].startswith("system.l2bus.cpu_side_ports[")
    assert c["system.l2bus"]["mem_side_ports"] == "system.l2.cpu_side"
    assert c["system.l3bus"]["mem_side_ports"] == "system.l3.cpu_side"
    for cache in ("system.l2", "system.l3"):
        assert c[cache].getboolean("writeback_clean")
    external = c["system.external"]
    if os.environ.get("GEM5_BACKEND") == "binary-experiment":
        assert external["type"] == "OutgoingRequestBridge"
        assert external["physical_address_ranges"] == "0:536870912"
        assert external["port"] == "system.membus.mem_side_ports[8]"
        assert "BINARY_BACKEND init_accesses=" in log
    else:
        assert external["type"] == "ExternalSlave"
        assert external["port_type"] == "sst_slc"
    mappings = json.loads((d / "shared_mapping.json").read_text())
    assert len(mappings) == 4 and len({x["pid"] for x in mappings}) == 4
    assert all(
        x["physical"] == 0x10000000 and x["virtual"] == 0x100000000 and x["cacheable"]
        for x in mappings
    )
    stats = {}
    for line in (d / "stats.txt").read_text().splitlines():
        a = line.split()
        if len(a) > 1:
            try:
                stats[a[0]] = float(a[1])
            except ValueError:
                pass
    insts = [int(stats[f"system.cpu{i}.commitStats0.numInsts"]) for i in range(4)]
    assert all(x > 10000 for x in insts), (name, insts)
    if name == "mixed":
        checks = re.findall(r"CHECKSUM actual=(\d+) expected=(\d+) PASS", log)
        assert len(checks) == 4 and all(a == e for a, e in checks), (name, checks)
        assert len({x["program"] for x in mappings}) == 2
        workers = []
    else:
        workers = re.findall(
            r"CORE_RESULT core=(\d+) checks=(\d+) errors=(\d+) checksum=(\d+) handoffs=(\d+) migration_rounds=(\d+) PASS",
            log,
        )
        assert len(workers) == 4 and {int(w[0]) for w in workers} == set(range(4)), (
            name,
            workers,
        )
        assert all(int(w[1]) >= 8192 and int(w[2]) == 0 for w in workers), name
        assert "total_errors=0 PASS" in log, name
        assert stats["system.l2bus.snoop_filter.hitMultiRequests"] > 0, name
        if name != "concurrent":
            assert all(int(w[4]) == 32 for w in workers), name
        if name not in ("concurrent", "sharing"):
            assert all(int(w[5]) == 3 for w in workers), name
            assert s["shared_dirty_writebacks"] > 0, name
        if name in ("large", "depth1", "slow"):
            for field in (
                "shared_dirty_promotions",
                "shared_promoted_writebacks",
                "shared_ram_rereads",
            ):
                assert s[field] > 0, (name, field, s)
    runs[name] = {
        "bridge": b,
        "slc": s,
        "instructions_per_core": insts,
        "l1_multi_holder_requests": stats.get(
            "system.l2bus.snoop_filter.hitMultiRequests", 0
        ),
        "worker_results": workers,
    }
assert runs["depth1"]["bridge"]["retries"] > 0
if "--runtime-validation" not in sys.argv:
    assert runs["slow"]["bridge"]["exit_tick"] > runs["large"]["bridge"]["exit_tick"]
    assert runs["large"]["slc"]["promotions"] > runs["small"]["slc"]["promotions"]
(batch / "multicore_validation.json").write_text(
    json.dumps({"passed": True, "cores": 4, "runs": runs}, indent=2) + "\n"
)
print(
    "MULTICORE VALIDATION PASS: seven cases, four active cores, private L1/shared L2/L3, actual shared pages, dirty data, retries and mixed programs"
)
