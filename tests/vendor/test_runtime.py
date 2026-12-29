"""Test the VM admission and evidence checks without executing any library."""

import base64
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/vendor"))
import validate as v


SHA = "a" * 64


def eligible():
    fields = {k: dict(status="MATCH", observed=value, evidence=[{}]) for k, value in v.EXPECTED.items()}
    checks = {k: dict(required=["symbol"], missing=[]) for k in ("imports", "port methods")}
    return dict(schema=2, sha256=SHA, image_sha256="b" * 64, profile="unreviewed",
                dynsym=True, dependencies=[dict(status="found")], symbols=dict(checks=checks),
                layout=dict(status="MATCH", fields=fields), findings=[v.UNKNOWN_IMAGE])


def frame(stage, **values):
    return b"L4DATA " + base64.b64encode(json.dumps(dict(stage=stage, **values)).encode())


def records():
    yield b"L4 READY"
    yield frame("init", version="25.1.0.1", sha256=SHA, accesses=1)
    yield frame("smoke", name="exclusive_small")
    for name in v.PROBES:
        yield frame("protocol", name=name)
    for mode in v.MODES:
        for name in v.CASES:
            if mode == "mixed" or name not in v.PROBES:
                yield frame(mode, name=name)
        yield frame("validated", mode=mode)
    yield frame("complete")
    yield b"L4 PASS"


def collect(lines):
    result = dict(sha256=SHA, cases={"default": {}, "mixed": {}})
    with patch.object(v, "check_case", return_value={}):
        v.collect(b"\r\n".join(lines), result, dict.fromkeys(v.MODES))
    return result


def smoke():
    return dict(run=dict(config=dict(v.settings("exclusive_small"), SLC_MSHRS="16"), exit_status=0),
                guest=["CHECKSUM actual=3421753344 expected=3421753344 PASS"],
                bridge=dict(requests=5, read_requests=2, write_requests=2, max_outstanding=2,
                            exit_code=0, exit_tick=80, max_request_time_skew_ps=0),
                slc=dict(policy="exclusive", reads=2, writes=2, pending=0, standardmem_sent=4,
                         standardmem_completed=4, control_notices=1),
                dram=dict(read_bursts=12), hashes=dict.fromkeys(v.GROUPS, SHA))


class RuntimeTests(unittest.TestCase):
    def test_unknown_hash_only(self):
        v.gate(eligible(), SHA)
        for change in (dict(findings=[]), dict(profile="invalid"), dict(dynsym=False),
                       dict(sha256="0" * 64), dict(dependencies=[dict(status="not found")]),
                       dict(findings=[v.UNKNOWN_IMAGE, "secondary finding"])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                v.gate(dict(eligible(), **change), SHA)

    def test_partial_evidence_blocks_execution(self):
        report = eligible()
        report["symbols"]["checks"]["imports"]["missing"].append("symbol")
        with self.assertRaises(ValueError):
            v.gate(report, SHA)
        report = eligible()
        report["layout"]["fields"]["Packet.addr"]["status"] = "UNKNOWN"
        with self.assertRaises(ValueError):
            v.gate(report, SHA)
        report["layout"]["status"] = "MISMATCH"
        with self.assertRaises(v.Incompatible):
            v.gate(report, SHA)

    def test_complete(self):
        report = collect(records())
        self.assertEqual(report["phase"], "done")
        self.assertEqual([len(c) for c in report["cases"].values()], [15, 15])

    def test_closed_on_incomplete_or_replayed_input(self):
        rows = list(records())
        for stream in (rows[1:], rows[:-1], rows[:-3] + rows[-2:], rows + [b"L4 STOP"],
                       rows[:4] + rows[3:], rows[:3] + rows[4:], rows + rows,
                       rows[:2] + [b"L4DATA ***"], rows[:-1] + [frame("complete")]):
            with self.assertRaises(ValueError):
                collect(stream)
        rows[1] = frame("init", version="25.1.0.1", sha256="b" * 64, accesses=1)
        with self.assertRaises(ValueError):
            collect(rows)

    def test_failure_status(self):
        for code, failure in ((124, ValueError), (137, ValueError), (127, ValueError),
                              (139, v.Incompatible), (134, v.Incompatible)):
            with self.subTest(code=code), self.assertRaises(failure):
                collect([b"L4 READY", frame("failure", error="CalledProcessError", code=code)])

    def test_notices_and_drain(self):
        v.check_case(smoke(), "smoke", "exclusive_small", None)
        for key, field in (("slc", "pending"), ("slc", "standardmem_completed"),
                           ("bridge", "max_request_time_skew_ps"), ("bridge", "requests")):
            item = smoke()
            item[key][field] += 1
            with self.assertRaises(v.Incompatible):
                v.check_case(item, "smoke", "exclusive_small", None)

    def test_read_only_external_traffic_is_case_specific(self):
        item = smoke()
        item["bridge"].update(requests=3, write_requests=0)
        item["slc"].update(standardmem_sent=2, standardmem_completed=2, writes=0)
        with self.assertRaises(v.Incompatible):
            v.check_case(item, "smoke", "exclusive_small", None)
        item["run"]["config"] = dict(v.settings("asymmetric-5core"), SLC_MSHRS="16")
        item["guest"] = ["MULTICORE_RESULT cores=5 mode=all total_errors=0 PASS"]
        v.check_case(item, "default", "asymmetric-5core", None)

    def test_timing_reported_separately_from_numerical_correctness(self):
        item = smoke()
        reference = {"guest": list(item["guest"]), "bridge.json": dict(exit_tick=99)}
        with patch.object(v, "measurements", return_value=reference):
            result = v.check_case(item, "default", "exclusive_small", Path("reference"))
            self.assertIn("bridge.json", result["different_groups"])
            self.assertEqual(result["reference_tick"], 99)
            reference["guest"] = ["different"]
            with self.assertRaises(v.Incompatible):
                v.check_case(item, "default", "exclusive_small", Path("reference"))


if __name__ == "__main__":
    unittest.main()
