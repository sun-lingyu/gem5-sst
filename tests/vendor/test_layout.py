"""Fail-closed checks for the static gem5 layout recognizers."""

from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/vendor"))
import layout


TARGET = {"Class": "ELF64", "Data": "2's complement, little endian",
          "Machine": "Advanced Micro Devices X86-64"}
WHEN = layout.SYMBOLS["when"]
GETTER = "100: endbr64\n104: mov rax,QWORD PTR [rdi+0x18]\n108: ret\n"


class LayoutTests(unittest.TestCase):
    def inspect(self, body, extra=()):
        run = Mock(side_effect=["no-follow-links", body, ValueError("bad function")])
        result = layout.inspect_layout(run, "test.so", TARGET, [f"{WHEN} W 100 10", *extra])
        self.assertIn("-WN", run.call_args_list[1].args)
        return result

    def test_getter(self):
        result = self.inspect(GETTER)
        self.assertEqual(result["status"], "UNKNOWN")
        field = result["fields"]["Event._when"]
        self.assertEqual(field["status"], "MATCH")
        self.assertEqual(field["evidence"], [dict(symbol=WHEN, address="0x104", value=24)])

    def test_shifted_offset_survives_other_failure(self):
        result = self.inspect(GETTER.replace("0x18", "0x20"), [layout.SYMBOLS["service"] + " T 200 300"])
        self.assertEqual(result["status"], "MISMATCH")
        self.assertEqual(result["fields"]["Event._when"]["observed"], 32)
        self.assertEqual(result["fields"]["EventQueue.head"]["status"], "UNKNOWN")
        self.assertIn("Unable to disassemble at 0x200.", result["diagnostics"])

    def test_changed_base_and_truncation(self):
        for body in (GETTER.replace("endbr64", "add rdi,0x8"), GETTER.split("108:")[0],
                     GETTER.replace("108:", "110:"), GETTER.replace("104:", "100:")):
            self.assertEqual(self.inspect(body)["counts"]["MATCH"], 0)

    def test_conflicting_fields(self):
        rows = [{"value": 40}, {"value": 44}]
        result = layout.summarize({"Packet.flags": rows}, [])
        flags = result["fields"]["Packet.flags"]
        self.assertIsNone(flags["observed"])
        self.assertEqual(flags["reason"], "conflicting observations")
        self.assertEqual(flags["status"], "UNKNOWN")
        self.assertEqual(flags["evidence"], rows)

    def test_ambiguous_window(self):
        code = [(0, "test al,0x1"), (2, "jne"), (4, "test al,0x2"), (6, "jne")]
        self.assertIsNone(layout.window(code, "test al,{mask}", "jne"))

    def test_ambiguous_and_nondefault_symbols(self):
        self.assertEqual(layout.symbols_from_nm([WHEN + " W 100 8", WHEN + " T 101 8"]), {})
        self.assertEqual(layout.symbols_from_nm([WHEN + "@V W 100 8"]), {})
        self.assertEqual(layout.symbols_from_nm([WHEN + "@@V W 100 8"]), {WHEN: ("W", 256, 8)})

    def test_table_uses_measured_stride(self):
        # This fixture uses 40-byte entries and a table of 60 entries.
        # Neither the count nor the mask should be guessed from the reference.
        asm = """100: movsxd rax,DWORD PTR [rdi+0x2c]
            104: mov rdx,QWORD PTR [rip+0x20]
            10b: lea rax,[rax+rax*4]
            10f: shl rax,0x3
            113: mov rcx,QWORD PTR [rax+rdx*1]
            117: test ch,0x4
            11a: je 130
            11c: and ecx,0x40"""
        names = [layout.SYMBOLS["response"] + " T 100 20", layout.SYMBOLS["table"] + " B 200 960"]
        report = layout.inspect_layout(Mock(side_effect=["", asm]), "test.so", TARGET, names)
        fields = report["fields"]
        self.assertEqual(fields["sizeof(MemCmd::CommandInfo)"]["observed"], 40)
        self.assertEqual(fields["MemCmd.NUM_MEM_CMDS"]["observed"], 60)
        self.assertEqual(fields["MemCmd.NeedsResponse"]["observed"], 1024)
        self.assertEqual(report["counts"]["MISMATCH"], 2)
        names[-1] = layout.SYMBOLS["table"] + " B 200 961"
        report = layout.inspect_layout(Mock(side_effect=["", asm]), "test.so", TARGET, names)
        self.assertEqual(report["fields"]["MemCmd.NUM_MEM_CMDS"]["status"], "UNKNOWN")

    def test_conflicting_load_and_store(self):
        asm = """100: mov eax,DWORD PTR [rdi+0x28]
            103: test al,0x8
            105: jne 120
            107: or eax,0x8
            10a: mov DWORD PTR [rdi+0x2c],eax"""
        names = [layout.SYMBOLS["dirty"] + " T 100 20"]
        result = layout.inspect_layout(Mock(side_effect=["", asm]), "test.so", TARGET, names)
        field = result["fields"]["Packet.flags"]
        self.assertEqual(field["status"], "UNKNOWN")
        self.assertEqual([(i["address"], i["value"]) for i in field["evidence"]],
                         [("0x100", 40), ("0x10a", 44)])

    def test_unsupported_machine(self):
        run = Mock()
        result = layout.inspect_layout(run, "other.so", dict(TARGET, Machine="AArch64"), [])
        run.assert_not_called()
        self.assertEqual(result["counts"]["UNKNOWN"], len(layout.EXPECTED))

    def test_missing_tool(self):
        for exc in (FileNotFoundError(), subprocess.TimeoutExpired("objdump", 120)):
            result = layout.inspect_layout(Mock(side_effect=exc), "test.so", TARGET, [])
            self.assertEqual(result["status"], "UNKNOWN")
            self.assertTrue(result["diagnostics"])


if __name__ == "__main__":
    unittest.main()
