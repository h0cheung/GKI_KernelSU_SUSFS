#!/usr/bin/env python3
"""Idempotently merge a Kconfig fragment into a kernel defconfig file."""

import re
import sys

SET_RE = re.compile(r"^(CONFIG_[A-Za-z0-9_]+)=(.*)$")
UNSET_RE = re.compile(r"^#\s*(CONFIG_[A-Za-z0-9_]+)\s+is not set\s*$")


def parse_fragment(path: str) -> list[tuple[str, str]]:
    entries: list[tuple[str, str]] = []
    with open(path, encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if not line:
                continue
            m = UNSET_RE.match(line)
            if m:
                entries.append((m.group(1), f"# {m.group(1)} is not set"))
                continue
            if line.startswith("#"):
                continue
            m = SET_RE.match(line)
            if m:
                entries.append((m.group(1), f"{m.group(1)}={m.group(2)}"))
                continue
            raise SystemExit(f"[FAIL] Unrecognized fragment line in {path}: {raw.rstrip()}")
    return entries


def apply_entries(defconfig_path: str, entries: list[tuple[str, str]]) -> None:
    with open(defconfig_path, encoding="utf-8") as f:
        lines = f.read().splitlines()

    for sym, replacement in entries:
        pat_set = re.compile(rf"^{re.escape(sym)}=")
        pat_unset = re.compile(rf"^#\s*{re.escape(sym)}\s+is not set\s*$")
        replaced = False
        new_lines: list[str] = []
        for line in lines:
            if pat_set.match(line) or pat_unset.match(line):
                if not replaced:
                    new_lines.append(replacement)
                    replaced = True
                # Drop any duplicate occurrences of the same symbol
            else:
                new_lines.append(line)
        if not replaced:
            new_lines.append(replacement)
        lines = new_lines

    with open(defconfig_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main() -> None:
    if len(sys.argv) < 3:
        raise SystemExit(f"Usage: {sys.argv[0]} <defconfig> <fragment> [fragment2 ...]")
    defconfig = sys.argv[1]
    for frag in sys.argv[2:]:
        entries = parse_fragment(frag)
        apply_entries(defconfig, entries)
        print(f"[+] Merged {len(entries)} config entries from {frag} -> {defconfig}")


if __name__ == "__main__":
    main()
