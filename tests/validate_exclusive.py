#!/usr/bin/env python3
import json, pathlib, re, configparser
import sys

if not __debug__:
    raise RuntimeError("Validation requires assertions. Disable Python optimization.")
batch = pathlib.Path(sys.argv[1])
runs = {}
for name in ("small", "large", "slow", "depth1", "stress", "nine_control"):
    d = batch / ("exclusive_" + name)
    log = (d / "console.log").read_text()
    assert re.search(r"CHECKSUM actual=(\d+) expected=\1 PASS", log), name
    b = json.loads((d / "bridge.json").read_text())
    s = json.loads((d / "slc.json").read_text())
    assert b["exit_code"] == 0 and b["max_request_time_skew_ps"] == 0, (name, b)
    c = configparser.ConfigParser()
    c.read(d / "config.ini")
    if name != "nine_control":
        assert s["policy"] == "exclusive"
        assert s["read_bypasses"] + s["promotions"] == s["reads"], (name, s)
        assert s["clean_drops"] == 0 and s["invariant_checks"] > 0, (name, s)
        for obj in ("system.l1i", "system.l1d", "system.l2", "system.l3"):
            assert c[obj].getboolean("writeback_clean"), obj
    else:
        assert s["policy"] == "nine"
    runs[name] = {"bridge": b, "slc": s}
if "--runtime-validation" not in sys.argv:
    assert runs["large"]["slc"]["promotions"] > runs["small"]["slc"]["promotions"]
    assert runs["slow"]["bridge"]["exit_tick"] > runs["small"]["bridge"]["exit_tick"]
assert runs["large"]["slc"]["clean_admissions"] > 0
assert runs["large"]["slc"]["dirty_promotions"] > 0
assert runs["depth1"]["bridge"]["retries"] > 0
s = runs["stress"]["slc"]
assert (
    s["dirty_promotions"] > 0
    and s["dirty_writebacks"] > 0
    and s["clean_admissions"] > 0
), s
(batch / "exclusive_validation.json").write_text(
    json.dumps({"passed": True, "runs": runs}, indent=2) + "\n"
)
print(
    "EXCLUSIVE VALIDATION PASS: six runs, ownership monitor, clean spills, dirty promotion+eviction, data, retry"
)
