import sys
import os
import json
import m5
from m5.objects import *
from _m5 import core

# Check the library loaded by the embedded interpreter, including prebuilt
# and isolated binary runs. The source checkout alone cannot identify it.
if core.gem5Version != "25.1.0.1":
    raise RuntimeError(
        f"Expected gem5 25.1.0.1, loaded {core.gem5Version}. "
        "Check GEM5_ROOT and GEM5_LIBRARY and rebuild the CPU adapter."
    )
with open(os.path.join(m5.options.outdir, "gem5-version.txt"), "w") as f:
    print(core.gem5Version, file=f)

asymmetric = os.environ.get("CPU_PROFILE") == "asymmetric-5core"
cores = int(os.environ.get("NUM_CORES", "5" if asymmetric else "4"))
if asymmetric and cores != 5:
    raise ValueError("asymmetric-5core requires five physical cores")
if cores < 1:
    raise ValueError("NUM_CORES must be positive")
system = System()
system.clk_domain = SrcClockDomain(clock="1GHz", voltage_domain=VoltageDomain())
system.mem_mode = "timing"
system.mem_ranges = [AddrRange("512MiB")]
# Private SE page allocation stays below 256 MiB. The explicitly mapped
# shared physical range [256, 272) MiB cannot alias private process pages.
system.address_space = SimpleMemory(range=AddrRange("256MiB"), null=True)
system.cache_line_size = 64
system.cpu = [X86TimingSimpleCPU(cpu_id=i) for i in range(cores)]


def cache(size, assoc, lat):
    return Cache(
        size=size,
        assoc=assoc,
        tag_latency=lat,
        data_latency=lat,
        response_latency=lat,
        mshrs=8,
        tgts_per_mshr=8,
        write_buffers=8,
    )


# The five-core preset models one prime core with its own L2. The other
# four cores share the L3 directly. L1 capacities and associativity are model inputs.
l1_size = "64KiB" if asymmetric else "4KiB"
l1_ways = 4 if asymmetric else 2
system.l1i = [cache(l1_size, l1_ways, 1) for _ in range(cores)]
system.l1d = [cache(l1_size, l1_ways, 1) for _ in range(cores)]
system.l2 = cache("2MiB", 8, 4) if asymmetric else cache("16KiB", 4, 4)
# 16,384 sets x 12 ways x 64 bytes gives exactly 12 MiB.
system.l3 = cache("12MiB", 12, 10) if asymmetric else cache("64KiB", 8, 10)
if os.environ.get("SLC_POLICY", "exclusive") == "exclusive":
    for c in list(system.l1i) + list(system.l1d) + [system.l2, system.l3]:
        c.writeback_clean = True

system.l2bus = L2XBar()
system.l3bus = L2XBar()
system.membus = SystemXBar()
if asymmetric:
    system.prime_clock = SrcClockDomain(
        clock="2.75GHz", voltage_domain=system.clk_domain.voltage_domain
    )
    system.big_clock = SrcClockDomain(
        clock="2.27GHz", voltage_domain=system.clk_domain.voltage_domain
    )
    system.l2.clk_domain = system.prime_clock
    system.l2bus.clk_domain = system.prime_clock
    system.membus.snoop_filter.max_capacity = "32MiB"

system.l2.cpu_side = system.l2bus.mem_side_ports
system.l2.mem_side = system.l3bus.cpu_side_ports
system.l3.cpu_side = system.l3bus.mem_side_ports
system.l3.mem_side = system.membus.cpu_side_ports

programs = json.loads(os.environ.get("CPU_PROGRAMS", "null"))
if programs is None:
    programs = [sys.argv[1]] * cores
if len(programs) != cores:
    raise ValueError("CPU_PROGRAMS must contain one executable path per core")
system.workload = SEWorkload.init_compatible(programs[0])
for i, cpu in enumerate(system.cpu):
    if asymmetric:
        cpu.clk_domain = system.prime_clock if i == 0 else system.big_clock
        system.l1i[i].clk_domain = cpu.clk_domain
        system.l1d[i].clk_domain = cpu.clk_domain
    downstream = system.l3bus if asymmetric and i > 0 else system.l2bus
    cpu.icache_port = system.l1i[i].cpu_side
    cpu.dcache_port = system.l1d[i].cpu_side
    system.l1i[i].mem_side = downstream.cpu_side_ports
    system.l1d[i].mem_side = downstream.cpu_side_ports
    cpu.mmu.itb.walker.port = downstream.cpu_side_ports
    cpu.mmu.dtb.walker.port = downstream.cpu_side_ports
    cpu.createInterruptController()
    cpu.interrupts[0].pio = system.membus.mem_side_ports
    cpu.interrupts[0].int_requestor = system.membus.cpu_side_ports
    cpu.interrupts[0].int_responder = system.membus.mem_side_ports
    cpu.workload = Process(
        pid=100 + i,
        cmd=[programs[i], str(i), str(cores), os.environ.get("WORKLOAD_MODE", "all")],
    )
    cpu.createThreads()

if os.environ.get("GEM5_BACKEND") == "binary-experiment":
    system.external = OutgoingRequestBridge(physical_address_ranges=system.mem_ranges)
else:
    system.external = ExternalSlave(
        port_type="sst_slc", port_data="cpu_memory", addr_ranges=system.mem_ranges
    )
system.external.port = system.membus.mem_side_ports
system.system_port = system.membus.cpu_side_ports
root = Root(full_system=False, system=system)
m5.instantiate()
# This is a real cacheable shared mapping, not separate copies of one buffer.
mappings = []
for i, cpu in enumerate(system.cpu):
    cpu.workload[0].map(0x100000000, 0x10000000, 16 * 1024 * 1024, True)
    mappings.append(
        {
            "core": i,
            "pid": 100 + i,
            "virtual": 0x100000000,
            "physical": 0x10000000,
            "bytes": 16 * 1024 * 1024,
            "cacheable": True,
            "program": programs[i],
        }
    )
with open(os.path.join(m5.options.outdir, "shared_mapping.json"), "w") as f:
    json.dump(mappings, f, indent=2)
