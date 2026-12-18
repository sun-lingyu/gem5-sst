import os
from pathlib import Path
from string import Template
import sst

root = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(root / "configs"))
from cpu_graph import create_cpu

profile = os.environ.get("CPU_PROFILE", "baseline")
out = Path(os.environ.get("RESULT_DIR", str(root / "results" / profile))).resolve()
out.mkdir(parents=True, exist_ok=True)
sst.setProgramOption("output-json", str(out / "sst-config.json"))
sst.setProgramOption("timebase", "1ps")
slc = create_cpu(out)
model = os.environ.get("DRAM_MODEL", "LPDDR5X_9600")
clocks = {"LPDDR5X_9600": "1200MHz", "LPDDR5_6400": "800MHz"}
if model not in clocks:
    raise ValueError(f"Unknown DRAM_MODEL: {model}")
# Model two ranks of four 16-Gibit x16 devices. Only the low 512 MiB
# are routed to the CPU. The controller holds the actual guest bytes.
dram_config = out / "ramulator2.yaml"
template = Template((root / "configs/ramulator2/lpddr5.yaml.in").read_text())
dram_config.write_text(template.substitute(preset=model, ranks=2))
burst = 32
controller = sst.Component("ram", "memHierarchy.MemController")
controller.addParams(
    {
        "clock": clocks[model],
        "backing": "malloc",
        "backing_init_zero": True,
        "request_width": burst,
        "addr_range_end": (512 << 20) - 1,
        "exclusive_cpu": True,
    }
)
memory = controller.setSubComponent("backend", "memHierarchy.ramulator2")
memory.addParams(
    {"mem_size": "512MiB", "configFile": str(dram_config), "request_width": burst}
)
sst.Link("slc_to_ram").connect((slc, "lowlink", "1ns"), (controller, "highlink", "1ns"))
sst.setStatisticLoadLevel(3)
sst.setStatisticOutput("sst.statOutputCSV", {"filepath": str(out / "sst_stats.csv")})
sst.enableAllStatisticsForAllComponents()
