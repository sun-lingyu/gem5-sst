"""Run a statically eligible X86 gem5 library in a disposable offline KVM guest."""

import argparse
import base64
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

from inspect_elf import UNKNOWN_IMAGE, file_hash
from layout import EXPECTED

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from compare_runs import digests, measurements
from run import CASES, settings

PROBES = {"exclusive_stress", "exclusive_nine_control", "exclusive_depth1"}
MODES = ("default", "mixed")
MAX_SERIAL = 4 << 20
HASH = re.compile("[0-9a-f]{64}")
GROUPS = {"run.json", "shared_mapping.json", "bridge.json", "slc.json", "dram.json",
          "sst_stats.csv", "ramulator2.yaml", "stats.txt", "guest"}


class Incompatible(Exception):
    pass


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def gate(report, digest):
    """Only an unrecognized image hash may be outstanding."""
    layout = report["layout"]
    profile = report["profile"]
    unknown = profile == "unreviewed"
    require(report["schema"] == 2 and report["sha256"] == digest and
            HASH.fullmatch(report["image_sha256"] or "") and
            profile in ("unreviewed", "original", "stripped"), "Invalid image or report")
    require(report["dynsym"] and report["dependencies"] and
            all(row["status"] == "found" for row in report["dependencies"]),
            "Direct dependencies missing in guest image")
    checks = report["symbols"]["checks"]
    require(all(checks[k]["required"] and not checks[k]["missing"]
                for k in ("imports", "port methods")), "Missing adapter symbols")
    if layout["status"] == "MISMATCH":
        raise Incompatible("L3 layout mismatch")
    require(layout["status"] == "MATCH" and set(layout["fields"]) == set(EXPECTED) and
            all(f["status"] == "MATCH" and f["observed"] == EXPECTED[name] and f["evidence"]
                for name, f in layout["fields"].items()), "L3 incomplete or mismatched")
    require(report["findings"] == ([UNKNOWN_IMAGE] if unknown else []),
            "Additional static findings")


def check_case(item, mode, name, baseline):
    """Never use a guest-supplied pathname to open or create host files."""
    b, s = item["bridge"], item["slc"]
    guest = item["guest"]
    cfg = settings(name)
    cfg["SLC_MSHRS"] = "16"
    if mode == "mixed" and cfg["SLC_POLICY"] == "exclusive":
        cfg["SLC_MIXED"] = "1"
    require(item["run"]["config"] == cfg and item["run"]["exit_status"] == 0,
            "Unexpected test configuration")
    require(isinstance(guest, list) and 0 < len(guest) <= 8 and
            all(isinstance(line, str) and len(line) <= 256 and line.endswith(" PASS")
                and line.startswith(("CORE_RESULT ", "MULTICORE_RESULT ", "CHECKSUM ", "CONFLICT "))
                for line in guest), "Missing or invalid workload results")
    for counters in (b, s, item["dram"]):
        require(isinstance(counters, dict) and all(
            isinstance(k, str) and re.fullmatch("[a-z0-9_]+", k) and
            (type(v) is int or isinstance(v, str) and len(v) <= 80)
            for k, v in counters.items()), "Malformed counters")
    require(set(item["hashes"]) == GROUPS and all(HASH.fullmatch(v) for v in item["hashes"].values()),
            "Incomplete comparison evidence")
    if not (b["exit_code"] == b["max_request_time_skew_ps"] == s["pending"] == 0 and
            0 < b["max_outstanding"] <= int(cfg["BRIDGE_DEPTH"]) and b["exit_tick"] > 0 and
            b["read_requests"] == s["reads"] >= 0 and b["write_requests"] == s["writes"] >= 0 and
            0 <= b["requests"] - b["read_requests"] - b["write_requests"] <= s["control_notices"] and
            s["standardmem_sent"] == s["standardmem_completed"] > 0 and
            s["standardmem_sent"] + s["control_notices"] == b["requests"] and
            s["policy"] == cfg["SLC_POLICY"]):
        raise Incompatible("Request accounting or timing failure")
    if mode == "smoke" and not (b["read_requests"] and b["write_requests"]):
        raise Incompatible("Incomplete smoke traffic")
    if name == "exclusive_small" and guest != ["CHECKSUM actual=3421753344 expected=3421753344 PASS"]:
        raise Incompatible("Unexpected single-core checksum")
    if baseline:
        reference = measurements(baseline / name)
        if sorted(reference["guest"]) != sorted(guest):
            raise Incompatible("Guest result differs from the reference")
        hashes = digests(reference)
        item["different_groups"] = sorted(k for k in hashes if hashes[k] != item["hashes"][k])
        item["reference_tick"] = reference["bridge.json"]["exit_tick"]
    return {k: item[k] for k in ("bridge", "slc", "dram", "run", "guest", "hashes",
                                 "different_groups", "reference_tick") if k in item}


def collect(serial, report, baselines):
    """Require the complete stage sequence and exactly one result for each case."""
    cases = report["cases"]
    pending = set(PROBES)
    phase = "init"
    ready = passed = False
    for line in serial.splitlines():
        if line == b"L4 READY":
            require(not ready, "Repeated guest initialization")
            ready = True
            report["runtime_tested"] = True
            continue
        if line == b"L4 STOP":
            raise ValueError("Guest supervisor failed")
        if line == b"L4 PASS":
            require(phase == "done" and not passed, "Premature or duplicate completion")
            passed = True
            continue
        if not line.startswith(b"L4DATA "):
            continue
        require(ready, "Missing guest readiness marker")
        require(len(line) < 90000, "Oversize serial frame")
        item = json.loads(base64.b64decode(line[7:], validate=True))
        kind = item["stage"]
        if kind == "failure":
            require(isinstance(item["error"], str) and re.fullmatch("[A-Za-z]{1,48}", item["error"])
                    and (item["code"] is None or type(item["code"]) is int), "Invalid failure record")
            require(item.get("case") is None or item["case"] in CASES, "Unexpected failed case")
            report["failure"] = {"type": item["error"], "exit_status": item["code"], "case": item.get("case")}
            if item["code"] in (124, 137) or item["error"] == "TimeoutExpired":
                raise ValueError("Simulation timed out")
            if item["error"] == "AssertionError" or item["code"] in (-11, -6, 134, 139):
                raise Incompatible("Simulation or protocol check failed during " + phase)
            raise ValueError("Incomplete guest measurements during " + phase)
        require(phase != "done", "Trailing validation event")
        if phase == "init":
            require(kind == phase and item["sha256"] == report["sha256"] and
                    item["version"] == "25.1.0.1" and type(item["accesses"]) is int and
                    item["accesses"] > 0, "Missing initialization proof or wrong image")
            report["init_accesses"] = item["accesses"]
            phase = "smoke"
        elif phase == "smoke":
            require(kind == phase and item["name"] == "exclusive_small", "Missing smoke test")
            report["smoke"] = check_case(item, "default", "exclusive_small", None)
            phase = "protocol"
        elif kind == "validated":
            require(phase in MODES and item["mode"] == phase and set(cases[phase]) == set(CASES),
                    "Incomplete regression matrix")
            phase = "mixed" if phase == "default" else "complete"
        elif phase == "complete":
            require(kind == phase, "Missing final result")
            phase = "done"
        else:
            require(kind == phase, "Unexpected stage")
            mode = "default" if phase == "protocol" else phase
            name = item["name"]
            require(name in CASES and name not in cases[mode], "Unexpected or duplicate case")
            if phase == "protocol":
                require(name in pending, "Missing protocol coverage")
                pending.remove(name)
                if not pending:
                    phase = "default"
            cases[mode][name] = check_case(item, mode, name, baselines[mode])
        report["phase"] = phase
    require(passed, "Incomplete VM run during " + phase)


def execute(work, args, image):
    # The serial stream is untrusted. Bound it and never extract guest paths.
    with (work / "serial").open("wb") as out:
        cmd = ["bash", HERE / "vm.sh", work, str(args.jobs), image]
        proc = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
        deadline = time.monotonic() + args.timeout
        try:
            while proc.poll() is None:
                require(time.monotonic() < deadline, "VM deadline exceeded")
                require(out.tell() <= MAX_SERIAL, "VM output limit exceeded")
                time.sleep(1)
            require(out.tell() <= MAX_SERIAL, "VM output limit exceeded")
            require(proc.returncode == 0, "VM setup or execution failed")
        finally:
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()
            cid = work / "cid"
            if cid.exists() and HASH.fullmatch(cid.read_text().strip()):
                subprocess.run(["docker", "rm", "-f", cid.read_text().strip()],
                               capture_output=True, timeout=30)
    return (work / "serial").read_bytes()


def verify(args, report):
    with tempfile.TemporaryDirectory(prefix="gem5-l4-") as tmp:
        work = Path(tmp)
        target = work / "input.so"
        shutil.copyfile(args.library, target)
        target.chmod(0o400)
        report["sha256"] = file_hash(target)
        tag = os.environ.get("GEM5_SST_IMAGE", "gem5-sst:22.04")
        image = subprocess.check_output(["docker", "image", "inspect", "--format={{.Id}}", tag],
                                        timeout=30, text=True).strip()
        require(re.fullmatch(r"sha256:[0-9a-f]{64}", image), "Missing runtime image")
        report["image"] = image
        output = subprocess.check_output([HERE / "inspect.sh", "--docker", target],
                                         env=dict(os.environ, GEM5_SST_IMAGE=image),
                                         timeout=300, text=True)
        folder = Path(output.splitlines()[0].split("Host report directory ", 1)[1])
        static = json.loads((folder / "report.json").read_text())
        report.update(static_report=str(folder), profile=static["profile"],
                      build_id=static["build_id"], image_sha256=static["image_sha256"],
                      layout=static["layout"])
        gate(static, report["sha256"])
        print("Static checks passed", static["profile"], folder, flush=True)
        report["phase"] = "boot"
        (work / "boot").mkdir()
        kernel = work / "boot/kernel"
        shutil.copyfile(args.kernel, kernel)
        report["kernel_sha256"] = file_hash(kernel)
        require(file_hash(target) == report["sha256"], "Input changed")
        serial = execute(work, args, image)
        report["phase"] = "init"
        collect(serial, report, {"default": args.baseline_default, "mixed": args.baseline_mixed})
        report["verdict"] = "RUNTIME VERIFIED"


def save(dst, report):
    lines = ["# Isolated gem5 runtime validation", "", "**" + report["verdict"] + "**", "",
             "Scope limited to the tested image, workloads and runtime. The loader allowlist is unchanged.",
             "", f"Last phase `{report['phase']}`", "", f"SHA-256 `{report.get('sha256', 'unavailable')}`"]
    if "static_report" in report:
        link = os.path.relpath(Path(report["static_report"]) / "report.md", dst)
        lines += ["", f"[Static report]({link}) · [Runtime JSON](report.json)"]
    if "reason" in report:
        lines += ["", report["reason"]]
    if "failure" in report:
        failure = report["failure"]
        lines += ["", f"Guest failure {failure['type']} (exit status {failure['exit_status']})"]
        if failure.get("case"):
            lines.append(f"Failed case {failure['case']}")
    if "smoke" in report:
        lines += ["", "Initialization and single-core checksum passed."]
    for mode, cases in report["cases"].items():
        lines += ["", "## " + mode.title(), "",
                  "| Case | Exit tick (ps) | Reference (ps) | Requests | Changed groups |",
                  "|---|---:|---:|---:|---|"]
        for name, item in sorted(cases.items()):
            path = dst / mode / name
            path.mkdir(parents=True)
            b, s = item["bridge"], item["slc"]
            (path / "evidence.json").write_text(json.dumps(item, indent=2) + "\n")
            tick = item.get("reference_tick", "Unavailable")
            diff = ", ".join(item.get("different_groups", ["Not compared"])) or "None"
            lines.append(f"| [{name}]({mode}/{name}/comparison.md) | {b['exit_tick']} | {tick} | "
                         f"{b['requests']} | {diff} |")
            (path / "comparison.md").write_text(
                f"# {mode} / {name}\n\n[Inputs, guest results, counters and digests](evidence.json)\n\n"
                f"CPU exit at {b['exit_tick']} ps. Reference exit at {tick} (ps). "
                f"Changed measurement groups — {diff}.\n\n"
                f"Through final drain, StandardMem sent {s['standardmem_sent']}, "
                f"completed {s['standardmem_completed']} and left {s['pending']} pending. "
                "Host timing and memory consumption are excluded. Hardware counters are unavailable.\n")
    (dst / "report.md").write_text("\n".join(lines) + "\n")
    (dst / "report.json").write_text(json.dumps(report, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("library", type=Path)
    parser.add_argument("--kernel", type=Path, required=True, help="Trusted bootable Linux x86-64 kernel")
    parser.add_argument("-j", "--jobs", type=int, default=4)
    parser.add_argument("--timeout", type=int, default=3600, help="Whole VM deadline in seconds")
    for mode in MODES:
        parser.add_argument("--baseline-" + mode, type=Path, help="Trusted upstream comparison batch")
    args = parser.parse_args()
    if not 1 <= args.jobs <= 16 or args.timeout <= 0:
        parser.error("Expected 1 to 16 jobs and a positive deadline")
    if not args.library.is_file() or not args.kernel.is_file():
        parser.error("Expected regular library and kernel files")
    os.umask(0o077)
    (ROOT / "results").mkdir(exist_ok=True)
    dst = Path(tempfile.mkdtemp(prefix="vendor-runtime-", dir=ROOT / "results"))
    print("Runtime directory", dst, flush=True)
    report = dict(schema=1, verdict="INCONCLUSIVE", runtime_tested=False, phase="static",
                  cases={mode: {} for mode in MODES}, jobs=args.jobs)
    try:
        verify(args, report)
    except Incompatible as error:
        report.update(verdict="INCOMPATIBLE", reason=str(error))
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError,
            IndexError, AttributeError, RecursionError) as error:
        report["reason"] = "Validation did not complete. Check the environment and recorded phase."
        print("Validation stopped", type(error).__name__, ascii(str(error)[:240]), file=sys.stderr)
    save(dst, report)
    print(report["verdict"], report["phase"])
    return {"RUNTIME VERIFIED": 0, "INCOMPATIBLE": 4, "INCONCLUSIVE": 5}[report["verdict"]]


if __name__ == "__main__":
    sys.exit(main())
