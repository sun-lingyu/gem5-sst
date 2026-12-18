"""Check the five-core topology and both bundled workloads."""

import configparser
import json
from pathlib import Path
import re
import sys

if not __debug__:
    raise RuntimeError("Disable Python optimization for validation")


def validate(d, *, conflicts):
    config = configparser.ConfigParser()
    config.read(d / "config.ini")
    bridge = json.loads((d / "bridge.json").read_text())
    slc = json.loads((d / "slc.json").read_text())
    log = (d / "console.log").read_text()
    assert bridge["exit_code"] == 0 and bridge["max_request_time_skew_ps"] == 0, bridge
    assert "FAIL" not in log and slc["policy"] == "exclusive"
    assert int(config["system.l2"]["size"]) == 2 * 1024**2
    assert int(config["system.l3"]["size"]) == 12 * 1024**2
    # gem5 rounds the 2.75 GHz and 2.27 GHz periods to whole picoseconds.
    assert config.getint("system.prime_clock", "clock") == 364
    assert config.getint("system.big_clock", "clock") == 441
    for i in range(5):
        cpu = config[f"system.cpu{i}"]
        assert cpu["clk_domain"] == (
            "system.prime_clock" if i == 0 else "system.big_clock"
        )
        for kind in "id":
            l1 = config[f"system.l1{kind}{i}"]
            assert int(l1["size"]) == 65536
            expected = "system.l2bus" if i == 0 else "system.l3bus"
            assert l1["mem_side"].startswith(expected + ".cpu_side_ports[")
    if conflicts:
        assert sorted(re.findall(r"CONFLICT core=(\d+) PASS", log)) == list("01234")
        assert slc["dirty_promotions"] > 0 and slc["hits"] > 0
    else:
        assert "MULTICORE_RESULT cores=5 mode=all total_errors=0 PASS" in log
        assert sorted(
            re.findall(r"CORE_RESULT core=(\d+) .*?errors=0 .*? PASS", log)
        ) == list("01234")


if __name__ == "__main__":
    batch = Path(sys.argv[1])
    validate(batch / "asymmetric-5core", conflicts=False)
    validate(batch / "asymmetric-5core-conflicts", conflicts=True)
    print("PASS asymmetric-5core shared data and conflict workloads")
