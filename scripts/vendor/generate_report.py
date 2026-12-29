"""Render the static findings without exposing raw ELF text as Markdown."""


GUIDE_URL = "https://github.com/sun-lingyu/gem5-sst/blob/main/docs/reading-vendor-reports.md"


def cell(value):
    if value is None:
        return "Unavailable"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    safe = " ".join(str(value).split()).replace("|", r"\|").replace("`", "'")
    return f"`{safe}`"


def markdown(r):
    symbols = r["symbols"]
    rows = ["# gem5 binary compatibility", "", f"**{r['verdict']}** for {cell(r['file'])}.",
            "", f"[How to read this report]({GUIDE_URL})",
            "", "This static check targets the experimental binary-only X86 provider. "
            "Runtime behavior and guest ISA remain unverified.", ""]
    if r["findings"]:
        rows.extend("- " + note for note in r["findings"])
    else:
        rows.append("Next, run the isolated smoke test with a trusted copy of this library.")
    rows.extend(["", "## Build and packaging", "", "| Field | Observation |", "|---|---|"])
    fields = [
        ("Inspection OS", r["environment"]["os"]),
        ("Inspection machine", r["environment"]["machine"]),
        ("Binutils", r["environment"]["binutils"]),
        ("File size in bytes", r["bytes"]), ("File SHA-256", r["sha256"]),
        ("Build ID", r["build_id"]), ("ELF image SHA-256", r["image_sha256"]),
        ("Input profile", r["profile"]), *r["elf"].items(),
        ("DWARF info section", r["debug_info"]), ("External debug link", r["debug_link"]),
        ("Ordinary symbol table", r["symtab"]), ("Dynamic symbol table", r["dynsym"]),
        ("Defined dynamic names", symbols["count"]),
        ("Embedded library search paths", ", ".join(r["search_paths"]) or "None"),
    ]
    rows.extend(f"| {name} | {cell(value)} |" for name, value in fields)
    rows.extend(["", "## Direct dependencies", "",
                 "Candidates come from explicit directories and the current loader cache. "
                 "Transitive dependencies and runtime search order remain unchecked.", "",
                 "| Library | Status | Candidate | Required versions |",
                 "|---|---|---|---|"])
    for dep in r["dependencies"]:
        status = dep["status"]
        if dep.get("missing"):
            status += " " + ", ".join(dep["missing"])
        needs = ", ".join(dep["required"]) or "None recorded"
        rows.append(f"| {cell(dep['name'])} | {cell(status)} | {cell(dep['candidate'])} | {cell(needs)} |")
    rows.extend(["", "## Experimental adapter", ""])
    for label, group in symbols["checks"].items():
        n = len(group["required"])
        rows.append(f"- {n - len(group['missing'])}/{n} {label} found")
        rows.extend(f"  - Missing {cell(item)}" for item in group["missing"])
    layout = r["layout"]
    rows.extend(["", "## L3 layout evidence", "",
                 f"**{layout['status']}** against {cell(layout['reference'])}. "
                 "A match covers only the observations below and cannot approve a new image.", "",
                 "Offsets and sizes are in bytes. Port values are this-pointer adjustments. "
                 "The command count and flag masks are decimal. Locations are ELF virtual addresses. "
                 "See the JSON for the corresponding symbols.", "",
                 "| Field | Expected | Observed | Status | Evidence |", "|---|---:|---:|---|---|"])
    for name, field in layout["fields"].items():
        evidence = ", ".join(f"{item['address']} ({item['value']})" for item in field["evidence"])
        notes = " ".join(filter(None, [field["reason"], evidence]))
        rows.append(f"| {cell(name)} | {cell(field['expected'])} | {cell(field['observed'])} "
                    f"| {field['status']} | {cell(notes)} |")
    if layout["diagnostics"]:
        rows.append("")
        rows.extend("- " + cell(note) for note in layout["diagnostics"])
    rows.extend(["", "## Interface indicators", "",
                 "Demangled name matches help locate integration points. "
                 "Counts alone cannot establish ABI compatibility.", "",
                 "| Name fragment | Matching exports |", "|---|---:|"])
    rows.extend(f"| {cell(name)} | {count} |" for name, count in symbols["hints"].items())
    rows.extend(["", "## Evidence", "",
                 "[JSON](report.json) · [ELF header](header.txt) · [Sections](sections.txt) · "
                 "[Notes](notes.txt) · [Dynamic entries](dynamic.txt) · [Versions](versions.txt) · "
                 "[Exports](exports.txt) · [Demangled names](demangled.txt)", ""])
    return "\n".join(rows)
