#!/usr/bin/env python3
"""Hide AVD_FLAGS_PERMISSIVE for unprivileged app /sys/fs/selinux/access queries.

When KernelSU's selinux_hide is enabled, ordinary apps (uid >= 10000) querying
/sys/fs/selinux/access are routed through:
  - susfs_security_compute_av_user() in common/security/selinux/ss/services.c (SUSFS)
  - security_compute_av_user_with_policy() in KernelSU/kernel/feature/selinux_hide.c (non-SUSFS)

This script suppresses setting AVD_FLAGS_PERMISSIVE inside those app-facing query
helpers ONLY. Real kernel enforcement (security_compute_av) and privileged queries
(uid < 10000) remain completely untouched.

Usage:
  hide_permissive_avd.py <kernel_workspace> [--susfs true|false]
"""

import argparse
import re
import sys
from pathlib import Path

MARKER = "AVD_FLAGS_PERMISSIVE hidden for app /sys/fs/selinux/access queries"

PERMISSIVE_RE = re.compile(
    r"(?P<indent>[ \t]*)(?:/\*\s*permissive domain\?\s*\*/\r?\n[ \t]*)?"
    r"if\s*\(\s*ebitmap_get_bit\s*\(\s*&policydb->permissive_map\s*,\s*scontext->type\s*\)\s*\)\s*\r?\n"
    r"[ \t]*avd->flags\s*\|=\s*AVD_FLAGS_PERMISSIVE\s*;"
)


def find_function_span(text: str, func_name: str):
    """Return (body_start, body_end) offsets for the definition of func_name."""
    sig_re = re.compile(
        rf"\b{re.escape(func_name)}\s*\([^;{{}}]*\)\s*\{{",
        re.MULTILINE | re.DOTALL,
    )
    m = sig_re.search(text)
    if not m:
        return None

    brace_open = m.end() - 1
    depth = 0
    i = brace_open
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return brace_open, i + 1
        i += 1
    raise RuntimeError(f"Unbalanced braces while parsing {func_name}()")


def patch_function(path: Path, func_name: str, required: bool) -> str:
    if not path.is_file():
        if required:
            raise FileNotFoundError(f"Required source file not found: {path}")
        return "missing"

    text = path.read_text(encoding="utf-8")
    span = find_function_span(text, func_name)
    if span is None:
        if required:
            raise RuntimeError(f"Function {func_name}() not found in {path}")
        return "not-found"

    start, end = span
    body = text[start:end]

    if MARKER in body:
        print(f"[*] {path}: {func_name}() already patched")
        return "already-patched"

    matches = list(PERMISSIVE_RE.finditer(body))
    if len(matches) != 1:
        raise RuntimeError(
            f"Expected exactly 1 AVD_FLAGS_PERMISSIVE block in {func_name}() "
            f"inside {path}, found {len(matches)}"
        )

    m = matches[0]
    indent = m.group("indent")
    replacement = (
        f"{indent}/* {MARKER} */\n"
        f"{indent}avd->flags &= ~AVD_FLAGS_PERMISSIVE;"
    )
    new_body = body[: m.start()] + replacement + body[m.end() :]
    new_text = text[:start] + new_body + text[end:]

    # Sanity check: ensure original security_compute_av* outside this function was untouched
    if len(text[:start]) != len(new_text[:start]):
        raise RuntimeError("Unexpected edit outside target function span")

    path.write_text(new_text, encoding="utf-8")
    print(f"[+] Patched {func_name}() in {path}")
    return "patched"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path, help="Path to kernel_workspace")
    parser.add_argument(
        "--susfs",
        choices=("true", "false"),
        default="true",
        help="Whether SUSFS is enabled for this build",
    )
    args = parser.parse_args()

    susfs_enabled = args.susfs == "true"
    ws = args.workspace

    services_c = ws / "common/security/selinux/ss/services.c"
    selinux_hide_c = ws / "KernelSU/kernel/feature/selinux_hide.c"

    results = []
    if susfs_enabled:
        r1 = patch_function(services_c, "susfs_security_compute_av_user", required=True)
        results.append(f"susfs:{r1}")
        r2 = patch_function(
            selinux_hide_c, "security_compute_av_user_with_policy", required=False
        )
        if r2 in ("patched", "already-patched"):
            results.append(f"ksu:{r2}")
    else:
        r2 = patch_function(
            selinux_hide_c, "security_compute_av_user_with_policy", required=True
        )
        results.append(f"ksu:{r2}")

    print("[+] SELinux permissive flag hide complete:", ", ".join(results))
    return 0


if __name__ == "__main__":
    sys.exit(main())
