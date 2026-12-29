"""Produce one local, evidence-linked comparison in each completed case directory."""

import json
from pathlib import Path
import re
import sys


def load(path):
    return json.loads(path.read_text())


def report(case, reference):
    run = load(case / "run.json")
    cfg = run["config"]
    version_file = case / "gem5-version.txt"
    version = version_file.read_text().strip() if version_file.exists() else "(version unavailable)"
    if cfg["SLC_POLICY"] == "nine":
        # The old NINE implementation used different allocation and timing rules.
        reference = {}
    stats = (case / "stats.txt").read_text()
    cycles = dict(re.findall(r"^(system\.cpu\d*)\.numCycles\s+(\d+)", stats, re.M))
    inst = {
        k: int(v)
        for k, v in re.findall(
            r"^(system\.cpu\d*\.commitStats0\.numInsts)\s+(\d+)", stats, re.M
        )
    }
    metrics = {name: load(case / name) for name in ("bridge.json", "slc.json", "dram.json")}
    timing = re.search(rb"Duration: +([0-9.]+) s\b", (case / "console.log").read_bytes())
    duration = timing[1].decode() + " s" if timing else "N/A"
    metrics["committed_instructions"] = inst
    if len(cycles) != int(cfg["NUM_CORES"]) or len(inst) != len(cycles):
        raise ValueError(f"Incomplete per-core statistics in {case}")
    lines = [
        f"# {case.name}",
        "",
        f'gem5 {version} with '
        f'{cfg["NUM_CORES"]} X86TimingSimpleCPU cores in SE mode with {cfg["CPU_PROFILE"]} settings and memHierarchy.Cache. '
        f'SLC policy {cfg["SLC_POLICY"]}, {cfg["SLC_BYTES"]} bytes, Ramulator 2 {cfg["DRAM_MODEL"]}, '
        f'{cfg["BRIDGE_DEPTH"]} bridge credits. SST timebase 1 ps. Workload mode {cfg["WORKLOAD_MODE"]}.',
        "",
        "The interval runs from the gem5 stats reset after startup to the exit event. "
        "Bridge timestamps use picoseconds. The table counts transactions at the external port and the selected cache. "
        "Native Mali cycles and hardware counters are unavailable and not comparable for this CPU-only workload.",
        "",
        "The DRAM totals cover the SST run through the final drain. Each accepted burst transfers 32 bytes. "
        "Write completion means queue acceptance. Resident dirty cache lines are not flushed at guest exit.",
        "",
        f"SST total wall time was {duration}. This excludes container startup and report generation.",
        "",
        "## Simulated CPU cycles",
        "",
        *[f"- {k} ran for {v} cycles." for k, v in sorted(cycles.items())],
        "",
        "## Counters",
        "",
        "The historical column uses the archived SST 14.1 CPU suite. Changes to executable builds, "
        "guest arguments or paths can change the measured traffic. N/A indicates no corresponding measurement.",
        "",
        "| Group | Counter | Current | Historical | Difference |",
        "|---|---|---:|---:|---:|",
    ]
    for key, data in metrics.items():
        for name, value in data.items():
            old = reference.get(key, {}).get(name)
            delta = (
                value - old
                if isinstance(value, int) and isinstance(old, int)
                else "N/A"
            )
            lines.append(
                f'| {key} | {name} | {value} | {old if old is not None else "N/A"} | {delta} |'
            )
    if (case / "sst_stats.csv").exists():
        lines += ["", "[SST component statistics](sst_stats.csv)"]
    lines += ["", "## Inputs and evidence", ""]
    for name, digest in run["sha256"].items():
        lines.append(f"- `{name}` with SHA256 `{digest}`")
    lines += [
        "",
        "[Invocation and digests](run.json) · [gem5 configuration](config.ini) · [SST graph](sst-config.json) · [Physical mappings](shared_mapping.json)",
        "",
        "[Console](console.log) · [CPU statistics](stats.txt) · [Bridge](bridge.json) · [SLC](slc.json) · [DRAM](dram.json) · [Ramulator settings](ramulator2.yaml)",
    ]
    (case / "comparison.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    references = load(Path(__file__).parent / "reference/sst14.json")
    batch = Path(sys.argv[1])
    for path in sorted(batch.glob("*/run.json")):
        report(path.parent, references.get(path.parent.name, {}))
