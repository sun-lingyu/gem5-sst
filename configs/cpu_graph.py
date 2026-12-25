"""Compose a CPU endpoint with a local cache or an external system fabric."""
import os
from pathlib import Path
import sst

root = Path(__file__).resolve().parents[1]


def create_cpu_port(out, *, exclusive=True):
    profile = os.environ.get("CPU_PROFILE", "baseline")
    if profile not in ("baseline", "asymmetric-5core"):
        raise ValueError(f"Unknown CPU_PROFILE: {profile}")
    asymmetric = profile == "asymmetric-5core"
    cpu = sst.Component("cpu_cluster", "slctest.Gem5")
    cpu.addParams(
        {
            "script": str(root / "configs/cpu/upstream.py"),
            "program": os.environ.get(
                "PROGRAM", str(root / "bin" / ("multicore5" if asymmetric else "multicore"))
            ),
            "outdir": str(out),
            "depth": os.environ.get("BRIDGE_DEPTH", "8"),
        }
    )
    cpu.addParam("exclusive", exclusive)
    return cpu.setSubComponent("memory", "memHierarchy.standardInterface")


def create_cpu(out):
    asymmetric = os.environ.get("CPU_PROFILE") == "asymmetric-5core"
    policy = os.environ.get("SLC_POLICY", "exclusive")
    if policy not in ("exclusive", "nine"):
        raise ValueError("Unknown SLC_POLICY")
    exclusive = policy == "exclusive"
    mixed = exclusive and os.environ.get("SLC_MIXED") == "1"
    capacity = int(os.environ.get("SLC_BYTES", 12 * 1024 * 1024 if asymmetric else 32768))
    if capacity <= 0 or capacity % 256:
        raise ValueError("SLC capacity must be a positive multiple of 256 bytes")
    interface = create_cpu_port(out, exclusive=exclusive)
    if os.environ.get("SLC_STREAM_UPDATES"):
        updates = sst.Component("slc_updates", "memHierarchy.streamUpdates")
        updates.addParam("schedule", os.environ["SLC_STREAM_UPDATES"])
    slc = sst.Component("shared_slc", "memHierarchy.Cache")
    slc.addParams(
        {
            "cache_type": "exclusive" if exclusive else "inclusive",
            "L1": 0 if exclusive else 1,
            "functional_cpu": not exclusive,
            "coherence_protocol": "none",
            "cache_frequency": "1GHz",
            "access_latency_cycles": 10,
            "cache_line_size": 64,
            "cache_size": f"{capacity}B",
            "associativity": 4,
            "replacement_policy": os.environ.get("SLC_REPLACEMENT", "lru"),
            "write_allocate_mode": os.environ["WRITE_ALLOCATE_MODE"],
            "stream_config": os.environ.get("SLC_STREAM_CONFIG", ""),
            **{key: int(os.environ[key.upper()]) for key in
               ("rrpv_bits", "drrip_leader_sets", "drrip_psel_bits", "brrip_throttle", "replacement_seed")
               if key.upper() in os.environ},
            "mshr_num_entries": int(os.environ.get("SLC_MSHRS", "16")),
        }
    )
    if mixed:
        # Exercise the system controller against the same CPU-only fixtures.
        slc.addParams({"cache_type": "mixed", "mixed_split": 12 << 30, "L1": 1})
    sst.Link("cpu_to_slc").connect((interface, "lowlink", "1ns"), (slc, "highlink", "1ns"))
    return slc
