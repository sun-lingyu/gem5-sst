"""Check the inspector reference against the project's own configured X86 tree."""

import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/vendor"))
from layout import EXPECTED


def main():
    tree = Path(os.environ.get("GEM5_ROOT", ROOT / "build/gem5"))
    source = (ROOT / "experiments/binary-gem5/provider.cc").read_text()
    expressions = {
        "MemCmd.NUM_MEM_CMDS": "MemCmd::NUM_MEM_CMDS",
        "MemCmd.Read": "1ULL << MemCmd::IsRead",
        "MemCmd.Write": "1ULL << MemCmd::IsWrite",
        "MemCmd.NeedsResponse": "1ULL << MemCmd::NeedsResponse",
        "MemCmd.Eviction": "1ULL << MemCmd::IsEviction",
        "Packet.HasSharers": "Packet::HAS_SHARERS",
        "Packet.Responding": "Packet::CACHE_RESPONDING",
        "Packet.CachedAbove": "Packet::BLOCK_CACHED",
        "Request.Uncacheable": "Request::UNCACHEABLE",
    }
    checks = ['#include <cstddef>', '#include "mem/packet.hh"', '#include "sim/eventq.hh"',
              'using namespace gem5;']
    for name, expected in EXPECTED.items():
        if name.startswith("Port."):
            method = name.split(".")[1]
            adjustments = re.findall(r'asm\("_ZThn(\d+)_N4gem521OutgoingRequestBridge'
                                     r'19OutgoingRequestPort\d+' + method, source)
            if adjustments != [str(expected)]:
                raise ValueError(f"Adapter adjustment mismatch for {name}")
            continue
        if name.startswith("sizeof("):
            expression = name
        elif name in expressions:
            expression = expressions[name]
        else:
            expression = "offsetof(" + name.replace(".", ", ") + ")"
        checks.append(f'static_assert(({expression}) == {expected}, "{name}");')
    includes = subprocess.check_output(["python3-config", "--includes"], text=True).split()
    subprocess.run(["g++", "-std=c++17", "-fsyntax-only", "-fno-access-control",
                    "-Wno-invalid-offsetof", "-DTRACING_ON=1", "-Isrc", "-Ibuild/X86",
                    "-Iinclude", "-Iext", "-Ibuild/softfloat", "-Iext/pybind11/include",
                    *includes, "-x", "c++", "-"], cwd=tree, check=True, text=True,
                   input="\n".join(checks) + "\n")
    print(f"PASS {len(EXPECTED)} reference values against local headers and adapter declarations")


if __name__ == "__main__":
    main()
