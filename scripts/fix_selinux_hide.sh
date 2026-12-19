#!/usr/bin/env bash
# Fix Clang 6.6+ -Werror pointer-bool-conversion and static symbol visibility
# issues in KernelSU's selinux_hide.c when built with SUSFS.
#
# Usage: fix_selinux_hide.sh <search_root>
set -euo pipefail

ROOT="${1:?missing search_root}"

mapfile -d '' FILES < <(find "$ROOT" -name selinux_hide.c -not -path '*/.git/*' -print0 2>/dev/null || true)
if [ "${#FILES[@]}" -eq 0 ]; then
  echo "[*] No selinux_hide.c found under $ROOT; skipping"
  exit 0
fi

for f in "${FILES[@]}"; do
  echo "[*] Checking $f"
  if grep -q "extern void security_dump_masked_av_fn" "$f"; then
    sed -i 's/if (security_dump_masked_av_fn)/if (\&security_dump_masked_av_fn)/g' "$f"
    sed -i 's/if (security_dump_masked_av_fn != NULL)/if (\&security_dump_masked_av_fn != NULL)/g' "$f"
    sed -i 's/if (context_struct_compute_av_fn)/if (\&context_struct_compute_av_fn)/g' "$f"
    sed -i 's/if (context_struct_compute_av_fn != NULL)/if (\&context_struct_compute_av_fn != NULL)/g' "$f"
    echo "[+] Applied extern-function boolean guard to $f"
  elif grep -q "if (security_dump_masked_av_fn" "$f"; then
    sed -i 's/if (security_dump_masked_av_fn)/if (security_dump_masked_av_fn != NULL)/g' "$f"
    sed -i 's/if (context_struct_compute_av_fn)/if (context_struct_compute_av_fn != NULL)/g' "$f"
    echo "[+] Applied function-pointer NULL check guard to $f"
  fi

  if grep -q "^static int security_context_to_sid_with_policy" "$f"; then
    sed -i 's/^static int security_context_to_sid_with_policy/int security_context_to_sid_with_policy/g' "$f"
    sed -i 's/^static int security_sid_to_context_with_policy/int security_sid_to_context_with_policy/g' "$f"
    sed -i 's/^static void security_compute_av_user_with_policy/void security_compute_av_user_with_policy/g' "$f"
    sed -i 's/^static void __nocfi security_compute_av_user_with_policy/void __nocfi security_compute_av_user_with_policy/g' "$f"
    echo "[+] Exported static SELinux helpers in $f"
  fi
done
