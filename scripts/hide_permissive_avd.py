#!/usr/bin/env python3
"""Apply [A6] SELinux hardening & stealth patches for ported Android 15+ ROMs.

1. Hide AVD_FLAGS_PERMISSIVE for unprivileged app /sys/fs/selinux/access queries
   (KernelSU variant only):
   When KernelSU's selinux_hide is enabled, ordinary apps (uid >= 10000) querying
   /sys/fs/selinux/access are routed through:
     - susfs_security_compute_av_user() in common/security/selinux/ss/services.c (SUSFS)
     - security_compute_av_user_with_policy() in KernelSU/kernel/feature/selinux_hide.c (non-SUSFS)
   This clears AVD_FLAGS_PERMISSIVE inside those app-facing query helpers ONLY.
   Real kernel enforcement (security_compute_av) and privileged queries (uid < 10000)
   remain completely untouched.

2. Force Android netlink route/getneigh SELinux enforcement (all variants):
   In security_load_policycaps() inside common/security/selinux/ss/services.c,
   force selinux_state.android_netlink_route = true and
   selinux_state.android_netlink_getneigh = true before selinux_nlmsg_init().
   This restores RTM_GETLINK (nlmsg_readpriv) and RTM_GETNEIGH (nlmsg_getneigh)
   sandbox boundaries when a repacked/ported precompiled_sepolicy drops header
   bits 31/30 (POLICYDB_CONFIG_ANDROID_NETLINK_{ROUTE,GETNEIGH}).

Usage:
  hide_permissive_avd.py <kernel_workspace> [--variant KernelSU|NoRoot] [--susfs true|false]
"""

import argparse
import re
import sys
from pathlib import Path

PERMISSIVE_MARKER = "AVD_FLAGS_PERMISSIVE hidden for app /sys/fs/selinux/access queries"
NETLINK_MARKER = "Force Android netlink route/getneigh boundaries even if precompiled_sepolicy dropped header bits"

PERMISSIVE_RE = re.compile(
    r"(?P<indent>[ \t]*)(?:/\*\s*permissive domain\?\s*\*/\r?\n[ \t]*)?"
    r"if\s*\(\s*ebitmap_get_bit\s*\(\s*&policydb->permissive_map\s*,\s*scontext->type\s*\)\s*\)\s*\r?\n"
    r"[ \t]*avd->flags\s*\|=\s*AVD_FLAGS_PERMISSIVE\s*;"
)

NETLINK_CAPS_RE = re.compile(
    r"(?P<indent>[ \t]*)selinux_state\.android_netlink_route\s*=\s*p->android_netlink_route\s*;\r?\n"
    r"[ \t]*selinux_state\.android_netlink_getneigh\s*=\s*p->android_netlink_getneigh\s*;"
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


def patch_permissive_function(path: Path, func_name: str, required: bool) -> str:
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

    if PERMISSIVE_MARKER in body:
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
        f"{indent}/* {PERMISSIVE_MARKER} */\n"
        f"{indent}avd->flags &= ~AVD_FLAGS_PERMISSIVE;"
    )
    new_body = body[: m.start()] + replacement + body[m.end() :]
    new_text = text[:start] + new_body + text[end:]

    path.write_text(new_text, encoding="utf-8")
    print(f"[+] Patched {func_name}() in {path}")
    return "patched"


def patch_netlink_policycaps(path: Path) -> str:
    if not path.is_file():
        raise FileNotFoundError(f"Required source file not found: {path}")

    text = path.read_text(encoding="utf-8")
    span = find_function_span(text, "security_load_policycaps")
    if span is None:
        raise RuntimeError(f"Function security_load_policycaps() not found in {path}")

    start, end = span
    body = text[start:end]

    if NETLINK_MARKER in body:
        print(f"[*] {path}: security_load_policycaps() already patched")
        return "already-patched"

    matches = list(NETLINK_CAPS_RE.finditer(body))
    if len(matches) != 1:
        raise RuntimeError(
            f"Expected exactly 1 android_netlink_{{route,getneigh}} assignment block "
            f"in security_load_policycaps() inside {path}, found {len(matches)}"
        )

    m = matches[0]
    indent = m.group("indent")
    replacement = (
        f"{indent}/* {NETLINK_MARKER} */\n"
        f"{indent}selinux_state.android_netlink_route = true;\n"
        f"{indent}selinux_state.android_netlink_getneigh = true;"
    )
    new_body = body[: m.start()] + replacement + body[m.end() :]
    new_text = text[:start] + new_body + text[end:]

    path.write_text(new_text, encoding="utf-8")
    print(f"[+] Patched security_load_policycaps() in {path}")
    return "patched"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path, help="Path to kernel_workspace")
    parser.add_argument(
        "--variant",
        choices=("KernelSU", "NoRoot"),
        default="KernelSU",
        help="Build variant (KernelSU or NoRoot)",
    )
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
    if args.variant == "KernelSU":
        if susfs_enabled:
            r1 = patch_permissive_function(
                services_c, "susfs_security_compute_av_user", required=True
            )
            results.append(f"susfs-permissive:{r1}")
            r2 = patch_permissive_function(
                selinux_hide_c, "security_compute_av_user_with_policy", required=False
            )
            if r2 in ("patched", "already-patched"):
                results.append(f"ksu-permissive:{r2}")
        else:
            r2 = patch_permissive_function(
                selinux_hide_c, "security_compute_av_user_with_policy", required=True
            )
            results.append(f"ksu-permissive:{r2}")

    r3 = patch_netlink_policycaps(services_c)
    results.append(f"netlink-caps:{r3}")

    print("[+] [A6] SELinux patches complete:", ", ".join(results))
    return 0


if __name__ == "__main__":
    sys.exit(main())
