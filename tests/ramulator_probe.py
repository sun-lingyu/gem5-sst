"""Drive the shared StandardMem probes with a backed LPDDR5X controller."""

import os
from pathlib import Path
from string import Template
import sst

sst.setProgramOption("timebase", "1ps")
endpoint = os.environ["TEST_CPU_ENDPOINT"] == "1"
probe = sst.Component("probe", "victimtest.Probe")
probe.addParam("endpoint", endpoint)
interface = probe.setSubComponent("memory", "memHierarchy.standardInterface")
cache = sst.Component("victims", "memHierarchy.Cache")
cache.addParam("stream_config", "version 3\npartition 65535 ways=all quota=max\nstream 65535 partition=65535 priority=128 read=always write=always")
cache.addParams(dict(
    cache_type="inclusive" if endpoint else "exclusive",
    L1=int(endpoint), functional_cpu=endpoint, coherence_protocol="none",
    cache_frequency="1GHz", access_latency_cycles=3, cache_line_size=64,
    cache_size="256B", associativity=1, replacement_policy="lru", mshr_num_entries=2,
))
ram = sst.Component("ram", "memHierarchy.MemController")
ram.addParams(dict(
    clock="1200MHz", backing="malloc", backing_init_zero=True, exclusive_cpu=True,
    request_width=32, addr_range_end=(1 << 20) - 1,
))
config = Path(os.environ["PROBE_OUT"]) / "ramulator2.yaml"
template = Template(Path("configs/ramulator2/lpddr5.yaml.in").read_text())
config.write_text(template.substitute(preset="LPDDR5X_9600", ranks=2))
backend = ram.setSubComponent("backend", "memHierarchy.ramulator2")
backend.addParams(dict(mem_size="1MiB", configFile=str(config), request_width=32))
sst.Link("up").connect((interface, "lowlink", "1ns"), (cache, "highlink", "1ns"))
# Keep the dirty writeback in flight until the conflicting read reaches the cache.
sst.Link("down").connect((cache, "lowlink", "10ns"), (ram, "highlink", "10ns"))
