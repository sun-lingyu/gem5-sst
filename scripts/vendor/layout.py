"""Static, bounded x86-64 layout observations for the gem5 v25.1.0.1 adapter.

The reference is the contract in experiments/binary-gem5/{abi.hh,provider.cc}.
Only recognize instruction sequences reviewed against the configured X86 build.
Do not load the input, infer a field from its expected value, or use its hash.
"""

from collections import defaultdict
import re
import subprocess
from typing import NamedTuple


EXPECTED = {
    "Packet.flags": 40, "Packet.cmd": 44, "Packet.req": 56, "Packet.data": 72,
    "Packet.addr": 80, "Packet.size": 92, "Packet.headerDelay": 152,
    "Packet.payloadDelay": 160, "Request._flags": 96, "EventQueue.head": 40,
    "Event._when": 24, "sizeof(EventFunctionWrapper)": 120,
    "sizeof(MemCmd::CommandInfo)": 48, "MemCmd.NUM_MEM_CMDS": 60,
    "MemCmd.Read": 1, "MemCmd.Write": 2, "MemCmd.NeedsResponse": 256,
    "MemCmd.Eviction": 512, "Packet.HasSharers": 1, "Packet.Responding": 8,
    "Packet.CachedAbove": 65536, "Request.Uncacheable": 1024,
    "Port.recvTimingReq": 72, "Port.recvRespRetry": 72, "Port.recvFunctional": 80,
}

SYMBOLS = {
    "range": "_ZNK4gem56Packet12getAddrRangeEv",
    "copy": "_ZN4gem56Packet7setDataEPKh",
    "write": "_ZNK4gem56Packet9writeDataEPh",
    "response": "_ZN4gem56Packet12makeResponseEv",
    "dirty": "_ZN4gem56Packet18setCacheRespondingEv",
    "delay": "_ZN4gem58BaseXBar16calcPacketTimingEPNS_6PacketEm",
    "flags": "_ZN4gem57Request8getFlagsEv",
    "forward": "_ZN4gem512CoherentXBar13forwardPacketEPNS_6PacketE",
    "sink": "_ZNK4gem512CoherentXBar10sinkPacketEPNS_6PacketE",
    "miss": "_ZN4gem55Cache19handleAtomicReqMissEPNS_6PacketERPNS_8CacheBlkERNSt7__cxx114listIS2_SaIS2_EEE",
    "satisfy": "_ZN4gem55Cache14satisfyRequestEPNS_6PacketEPNS_8CacheBlkEbb",
    "when": "_ZNK4gem55Event4whenEv",
    "service": "_ZN4gem510EventQueue10serviceOneEv",
    "destroy": "_ZN4gem520EventFunctionWrapperD0Ev",
    "table": "_ZN4gem56MemCmd11commandInfoE",
}


def symbols_from_nm(lines):
    """Accept one unambiguous address and size per default dynamic name."""
    entries = defaultdict(set)
    for line in lines:
        cols = line.split()
        if len(cols) != 4 or ("@" in cols[0] and "@@" not in cols[0]):
            continue
        name = cols[0].split("@")[0]
        if name not in SYMBOLS.values() and "OutgoingRequestPort" not in name:
            continue
        if not all(re.fullmatch("[0-9a-fA-F]{1,16}", c) for c in cols[2:]):
            continue
        entries[name].add((cols[1], int(cols[2], 16), int(cols[3], 16)))
    return {name: next(iter(rows)) for name, rows in entries.items() if len(rows) == 1}


def disassemble(run, library, start, size, *, options, text=True):
    if not 0 < size <= 4096 or start + size >= 1 << 64:
        return []
    args = ["objdump", *options, "-d", "-M", "intel", "--no-show-raw-insn"]
    if text:
        args += ["-j", ".text"]
    raw = run(*args, f"--start-address={start}", f"--stop-address={start + size}", library)
    lines = []
    for row in raw.splitlines():
        match = re.match(r"^\s*([0-9a-f]+):\s+(.+)$", row)
        if not match:
            continue
        address = int(match[1], 16)
        if not start <= address < start + size or (lines and address <= lines[-1][0]):
            return []
        instr = " ".join(match[2].split())
        # Preserve the link target only for verification of sized delete.
        if not text and re.fullmatch(
                r"(?:bnd )?jmp QWORD PTR \[rip[+-]0x[0-9a-f]+\] # [0-9a-f]+ <_ZdlPvm(?:@[^>]*)?>", instr):
            instr = "jmp sized_delete"
        instr = instr.split(" #")[0].split(" <")[0]
        instr = re.sub(r"^(j(?!mp)[a-z]+) [0-9a-f]+$", r"\1", instr)
        instr = re.sub(r"\[rip[+-]0x[0-9a-f]+\]", "[rip]", instr)
        lines.append((address, instr))
    if not lines or lines[0][0] != start:
        return []
    return lines[1:] if lines[0][1] == "endbr64" else lines


class Match(NamedTuple):
    addresses: dict
    values: dict


def window(code, *instructions):
    """Match one unique contiguous window. Braces capture numeric operands."""
    patterns = [re.compile(re.sub(r"\\\{(\w+)\\\}", r"(?P<\1>0x[0-9a-f]+|[0-9]+)",
                                  re.escape(op))) for op in instructions]
    hits = []
    for i in range(len(code) - len(patterns) + 1):
        addresses, values = {}, {}
        for j, pattern in enumerate(patterns):
            m = pattern.fullmatch(code[i + j][1])
            if not m:
                break
            for key, value in m.groupdict().items():
                addresses[key] = code[i + j][0]
                values[key] = int(value, 0)
        else:
            hits.append(Match(addresses, values))
    return hits[0] if len(hits) == 1 else None


def summarize(evidence, diagnostics):
    fields = {}
    for name, expected in EXPECTED.items():
        rows = evidence.get(name, [])
        values = {r["value"] for r in rows}
        actual = next(iter(values)) if len(values) == 1 else None
        if actual is None:
            status = "UNKNOWN"
            reason = "conflicting observations" if values else "no recognized evidence"
        else:
            status = "MATCH" if actual == expected else "MISMATCH"
            reason = None
        fields[name] = dict(expected=expected, observed=actual, status=status,
                            reason=reason, evidence=rows)
    counts = {s: sum(v["status"] == s for v in fields.values())
              for s in ("MISMATCH", "UNKNOWN", "MATCH")}
    return dict(reference="gem5 v25.1.0.1 Linux x86-64", fields=fields, counts=counts,
                status=next(s for s in counts if counts[s]), diagnostics=diagnostics)


def analyze(run, library, entries, options):
    evidence = defaultdict(list)
    diagnostics = []
    code = {}

    def record(field, value, source, address):
        evidence[field].append(dict(value=value, symbol=source, address=hex(address)))

    def decode(start, size, *, text=True):
        try:
            return disassemble(run, library, start, size, options=options, text=text)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            diagnostics.append(f"Unable to disassemble at {hex(start)}.")
            return []

    def read(name):
        symbol = entries.get(name)
        if not symbol or symbol[0] not in ("W", "T"):
            return []
        return decode(symbol[1], symbol[2])

    for key, name in SYMBOLS.items():
        if key != "table":
            code[key] = read(name)
            if not code[key]:
                diagnostics.append(f"Missing or unreadable function: {name}")

    def observe(key, *ops, at_entry=False, **fields):
        found = window(code[key][:len(ops)] if at_entry else code[key], *ops)
        if found:
            for operand, field in fields.items():
                record(field, found.values[operand], SYMBOLS[key], found.addresses[operand])
        return found

    # getAddrRange returns a structure through RDI, so RSI holds this.
    observe("range", "sub rsp,0x8", "mov edx,DWORD PTR [rsi+{flags}]", "test dh,0x2", "je",
            "mov ecx,DWORD PTR [rsi+{size}]", "and dh,0x1", "je",
            "mov rdx,QWORD PTR [rsi+{addr}]", "mov rax,rdi",
            "mov QWORD PTR [rdi+0x20],0x0", "mov BYTE PTR [rdi+0x28],0x0",
            "add rcx,rdx", at_entry=True, flags="Packet.flags", size="Packet.size", addr="Packet.addr")
    observe("copy", "push r13", "push r12", "push rbp", "push rbx", "sub rsp,0x8",
            "mov ebx,DWORD PTR [rdi+{flags}]", "test bh,0x30", "je",
            "cmp DWORD PTR [rdi+{cmd}],0x4", "mov r8,rdi", "mov r11,rsi", "je",
            "mov rdi,QWORD PTR [r8+{data}]", "cmp r11,rdi", "je",
            "and bh,0x2", "je", "mov edx,DWORD PTR [r8+{size}]",
            at_entry=True, flags="Packet.flags", cmd="Packet.cmd", data="Packet.data", size="Packet.size")
    observe("write", "push r13", "mov rax,rdi", "mov r10,rsi", "push r12", "push rbp",
            "push rbx", "sub rsp,0x8", "cmp DWORD PTR [rdi+{cmd}],0x4", "je",
            "mov edx,DWORD PTR [rax+{flags}]", "test dh,0x2", "je",
            "mov r8d,DWORD PTR [rax+{size}]", "and dh,0x30", "je",
            "mov rsi,QWORD PTR [rax+{data}]", at_entry=True, cmd="Packet.cmd", flags="Packet.flags",
            size="Packet.size", data="Packet.data")

    # Both updates must use the same displacement for their load and store.
    if window(code["delay"][:4], "push r13", "mov r13,rsi", "push r12", "mov r12,rdi"):
        observe("delay", "add ebx,DWORD PTR [r13+{load}]", "sub rax,rdx",
                "mov rdx,QWORD PTR [rip]", "add eax,ebx", "mov DWORD PTR [r13+{store}],eax",
                load="Packet.headerDelay", store="Packet.headerDelay")
        observe("delay", "mov edx,DWORD PTR [r13+{load}]", "cmp rax,rdx", "cmovb rax,rdx",
                "mov DWORD PTR [r13+{store}],eax", load="Packet.payloadDelay", store="Packet.payloadDelay")

    observe("flags", "test BYTE PTR [rdi+{valid}],0x6", "je", "mov rax,QWORD PTR [rdi+{offset}]",
            "ret", at_entry=True, offset="Request._flags")
    forward = observe("forward", "movsxd rax,DWORD PTR [rsi+{cmd}]", "mov rdx,QWORD PTR [rip]",
                      "lea rax,[rax+rax*{scale}]", "shl rax,{shift}", "mov rdx,QWORD PTR [rax+rdx*1]",
                      "test dl,0x10", "je", "mov rax,QWORD PTR [rsi+{req}]",
                      "mov rdx,QWORD PTR [rax+{offset}]", "bt rdx,0x25", at_entry=True,
                      cmd="Packet.cmd", req="Packet.req", offset="Request._flags")
    if forward:
        observe("forward", "mov eax,edx", "and eax,{read}", "jne", "and edx,{write}",
                "mov eax,0x1", "jne", read="MemCmd.Read", write="MemCmd.Write")
    observe("sink", "movzx eax,BYTE PTR [rdi+{config}]", "mov ecx,DWORD PTR [rsi+{flags}]",
            "test al,al", "jne", "movsxd rdx,DWORD PTR [rsi+{cmd}]", "mov eax,edx", "and eax,0xfffffffd",
            "cmp eax,0x8", "jne", "test ecx,{mask}", "je",
            at_entry=True, flags="Packet.flags", cmd="Packet.cmd", mask="Packet.CachedAbove")
    if window(code["satisfy"][:12], "push rbp", "mov rbp,rsi", "push rbx", "mov rbx,rdx"):
        observe("satisfy", "test BYTE PTR [rbx+{status}],0x8", "je", "test r14b,r14b", "je",
                "or DWORD PTR [rbp+{flags}],{mask}", flags="Packet.flags", mask="Packet.HasSharers")

    # Indexed CommandInfo loads use (id + id * scale) << shift.
    def table_index(key, *ops):
        match = window(code[key], *ops)
        if not match:
            return
        at, v = match
        name = SYMBOLS[key]
        if v["scale"] in (1, 2, 4, 8) and v["shift"] < 16:
            record("sizeof(MemCmd::CommandInfo)", (1 + v["scale"]) << v["shift"], name, at["scale"])
        record("Packet.cmd", v["cmd"], name, at["cmd"])
        if "needs" in v:  # test ch uses the high byte of the attributes word.
            record("MemCmd.NeedsResponse", v["needs"] << 8, name, at["needs"])
        if "evict" in v:
            record("MemCmd.Eviction", v["evict"], name, at["evict"])

    table_index("response", "movsxd rax,DWORD PTR [rdi+{cmd}]", "mov rdx,QWORD PTR [rip]",
                "lea rax,[rax+rax*{scale}]", "shl rax,{shift}",
                "mov rcx,QWORD PTR [rax+rdx*1]", "test ch,{needs}", "je", "and ecx,0x40")
    table_index("miss", "movsxd rax,DWORD PTR [rsi+{cmd}]", "mov rdx,rax",
                "lea rax,[rax+rax*{scale}]", "shl rax,{shift}",
                "mov r13,QWORD PTR [rax+rcx*1]", "test r13d,{evict}", "jne", "cmp edx,0x9")
    observe("dirty", "mov eax,DWORD PTR [rdi+{flags}]", "test al,{test}", "jne",
            "or eax,{mask}", "mov DWORD PTR [rdi+{store}],eax",
            flags="Packet.flags", store="Packet.flags", test="Packet.Responding", mask="Packet.Responding")

    stride = {r["value"] for r in evidence["sizeof(MemCmd::CommandInfo)"]}
    table = entries.get(SYMBOLS["table"])
    if table and table[0] in ("B", "D", "R") and len(stride) == 1:
        count, rem = divmod(table[2], next(iter(stride)))
        if count and not rem:
            record("MemCmd.NUM_MEM_CMDS", count, SYMBOLS["table"], table[1])

    miss = window(code["miss"], "mov rdi,QWORD PTR [rsi+{req}]", "test BYTE PTR [rdi+{byte}],{mask}",
                  "je", "test r13b,{write}", "jne")
    if miss:
        at, v = miss
        record("Packet.req", v["req"], SYMBOLS["miss"], at["req"])
        record("MemCmd.Write", v["write"], SYMBOLS["miss"], at["write"])
        offsets = {r["value"] for r in evidence["Request._flags"]}
        if len(offsets) == 1:
            byte = v["byte"] - next(iter(offsets))
            if 0 <= byte < 8:
                record("Request.Uncacheable", v["mask"] << (byte * 8), SYMBOLS["miss"], at["mask"])

    if len(code["when"]) == 2:
        observe("when", "mov rax,QWORD PTR [rdi+{offset}]", "ret", offset="Event._when")
    if window(code["service"], "push rbx", "mov rbx,rdi", "sub rsp,0x20"):
        observe("service", "mov r12,QWORD PTR [rbx+{head}]", "mov rax,QWORD PTR [r12+0x10]",
                "and WORD PTR [r12+0x22],0xfffd", "test rax,rax", "je",
                "mov rdx,QWORD PTR [rbx+{again}]", "mov rdx,QWORD PTR [rdx+0x8]",
                "mov QWORD PTR [rax+0x8],rdx", "mov QWORD PTR [rbx+{store}],rax",
                "movzx eax,WORD PTR [r12+0x22]", "test al,0x1", "jne",
                "mov rax,QWORD PTR [r12+{when}]", "mov QWORD PTR [rbx+{tick}],rax",
                head="EventQueue.head", again="EventQueue.head", store="EventQueue.head",
                when="Event._when")

    # Trust a size argument only on the deleting destructor's tail call
    # to operator delete(void *, size_t), verified via its PLT entry.
    body = code["destroy"]
    if body and re.fullmatch("jmp [0-9a-f]+", body[-1][1]):
        dest = int(body[-1][1].split()[1], 16)
        stub = decode(dest, 16, text=False)
        if stub and stub[0][1] == "jmp sized_delete":
            observe_tail = window(body[-4:], "mov rdi,rbp", "mov esi,{size}", "pop rbp", body[-1][1])
            if observe_tail:
                record("sizeof(EventFunctionWrapper)", observe_tail.values["size"],
                       SYMBOLS["destroy"], observe_tail.addresses["size"])

    # A thunk and its primary entry must access the same member after
    # accounting for the secondary interface's this adjustment.
    for method, suffix in (("recvTimingReq", "13recvTimingReqEPNS_6PacketE"),
                           ("recvRespRetry", "13recvRespRetryEv"),
                           ("recvFunctional", "14recvFunctionalEPNS_6PacketE")):
        tail = "N4gem521OutgoingRequestBridge19OutgoingRequestPort" + suffix
        thunks = [name for name in entries if re.fullmatch(r"_ZThn[0-9]{1,8}_" + tail, name)]
        if len(thunks) != 1:
            continue
        name = thunks[0]
        primary, thunk = read("_Z" + tail), read(name)
        index = 1 if method == "recvTimingReq" else 0
        if len(primary) <= index or len(primary) != len(thunk):
            continue
        op = "mov " + ("rdi" if method == "recvFunctional" else "rax") + ",QWORD PTR [rdi+{member}]"
        a, b = window(primary[index:index + 1], op), window(thunk[index:index + 1], op)
        if a and b and all(x[1] == y[1] for i, (x, y) in enumerate(zip(primary, thunk)) if i != index):
            offset = int(name.split("_")[1][4:])
            record("Port." + method, offset, name, b.addresses["member"])
            record("Port." + method, a.values["member"] - b.values["member"],
                   "_Z" + tail, a.addresses["member"])
    return summarize(evidence, diagnostics)


def inspect_layout(run, library, target, nm_lines):
    if (target["Class"], target["Data"], target["Machine"]) != (
        "ELF64", "2's complement, little endian", "Advanced Micro Devices X86-64"
    ):
        return summarize({}, ["Unsupported ELF architecture. Expected little-endian x86-64."])
    try:
        # Recent GNU binutils follow separate debug links by default.
        options = ["-WN"] if "no-follow-links" in run("objdump", "--help") else []
        return analyze(run, library, symbols_from_nm(nm_lines), options)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return summarize({}, ["Unable to decode the selected functions with GNU objdump."])
