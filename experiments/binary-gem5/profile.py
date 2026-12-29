"""Check the loaded ELF image of the reviewed X86 build, independent of debug data."""
import hashlib
from pathlib import Path
import struct
import sys


# This fingerprint identifies one supported memory layout and machine image.
# A matching version string or a matching symbol list alone cannot do that.
# GNU objcopy changes the PT_TLS size in the gem5 v25.1.0.1 build.
# Recognize the two measured layouts explicitly. Load only the stripped form.
ORIGINAL = "f0d81ffb571df9e68e863c1592743f3eb8bebfb17fb25dd102d4284880c5da25"
STRIPPED = "7f532a3e315625f4d9c2702395d76af610e4c7ec8b6052db8896447cf8f645e3"


def fingerprint(path):
    with Path(path).open("rb") as f:
        header = bytearray(f.read(64))
        if (len(header) != 64 or header[:7] != b"\x7fELF\x02\x01\x01"
                or struct.unpack_from("<HH", header, 16) != (3, 62)):
            raise ValueError("Expected an ELF64 little-endian x86-64 shared object")
        offset = struct.unpack_from("<Q", header, 32)[0]
        size, count = struct.unpack_from("<HH", header, 54)
        if offset != 64 or size != 56 or not 0 < count < 128:
            raise ValueError("Unexpected program header table")
        table = f.read(size * count)
        if len(table) != size * count:
            raise ValueError("Truncated program header table")
        # objcopy changes e_shoff, e_shentsize, e_shnum and e_shstrndx.
        header[40:48] = bytes(8)
        header[58:64] = bytes(6)
        digest = hashlib.sha256(header + table)
        for kind, _, start, _, _, length, _, _ in struct.iter_unpack("<II6Q", table):
            if kind != 1:  # PT_LOAD
                continue
            f.seek(start)
            while length:
                chunk = f.read(min(length, 1 << 20))
                if not chunk:
                    raise ValueError("Truncated load segment")
                if not start:
                    if len(chunk) < 64:
                        raise ValueError("Incomplete first load segment")
                    chunk = header + chunk[64:]
                digest.update(chunk)
                start += len(chunk)
                length -= len(chunk)
        return digest.hexdigest()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("library", type=Path)
    parser.add_argument("--runtime", action="store_true", help="Require stripped image")
    args = parser.parse_args()
    actual = fingerprint(args.library)
    print(f"ELF image {actual}  {args.library}")
    allowed = {STRIPPED} if args.runtime else {ORIGINAL, STRIPPED}
    if actual not in allowed:
        raise SystemExit("Unreviewed gem5 runtime image. Refusing to load.")
