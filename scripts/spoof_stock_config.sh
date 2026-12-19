#!/usr/bin/env bash
# Spoof /proc/config.gz with an official stock AOSP GKI kernel config so
# custom build options (e.g. CONFIG_KSU / CONFIG_KSU_SUSFS) are not exposed.
#
# Usage: spoof_stock_config.sh <kernel_common_dir> <kernel_major_minor> <android_major> [override_file]
set -euo pipefail

COMMON_DIR="${1:?missing kernel_common_dir}"
KVER="${2:?missing kernel_major_minor (e.g. 6.6)}"
ANDROID_MAJ="${3:?missing android_major (e.g. 15)}"
OVERRIDE_FILE="${4:-}"

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT
STOCK="$TMP_DIR/stock_defconfig"

if [ -n "$OVERRIDE_FILE" ] && [ -f "$OVERRIDE_FILE" ]; then
  echo "[*] Using repository override stock config: $OVERRIDE_FILE"
  cp "$OVERRIDE_FILE" "$STOCK"
else
  BASE="https://android.googlesource.com/kernel/prebuilts/${KVER}/arm64"
  IMG="$TMP_DIR/kernel-${KVER}-gz"
  FETCHED=false
  for REF in "refs/heads/main" "refs/heads/android${ANDROID_MAJ}-release"; do
    URL="${BASE}/+/${REF}/kernel-${KVER}-gz?format=TEXT"
    echo "[*] Fetching official stock GKI prebuilt: ${URL}"
    if curl -fsSL --retry 3 --retry-delay 5 --max-time 300 "$URL" | base64 -d > "$IMG" && [ -s "$IMG" ]; then
      FETCHED=true
      break
    fi
    rm -f "$IMG"
  done
  if [ "$FETCHED" != true ]; then
    echo "::error::Failed to download official stock GKI prebuilt kernel for ${KVER}" >&2
    exit 1
  fi
  echo "[*] Extracting ikconfig via scripts/extract-ikconfig..."
  sh "$COMMON_DIR/scripts/extract-ikconfig" "$IMG" > "$STOCK"
fi

if [ ! -s "$STOCK" ] || ! head -n 5 "$STOCK" | grep -q "Kernel Configuration"; then
  echo "::error::Extracted stock config is empty or invalid" >&2
  exit 1
fi

if grep -qE 'CONFIG_KSU|SUSFS' "$STOCK"; then
  echo "::warning::Stock config unexpectedly contains KSU/SUSFS symbols"
fi

mkdir -p "$COMMON_DIR/arch/arm64/configs"
cp "$STOCK" "$COMMON_DIR/arch/arm64/configs/stock_defconfig"

MK="$COMMON_DIR/kernel/Makefile"
OLD_RULE='$(obj)/config_data: $(KCONFIG_CONFIG) FORCE'
NEW_RULE='$(obj)/config_data: arch/arm64/configs/stock_defconfig FORCE'

if grep -qF "$NEW_RULE" "$MK"; then
  echo "[*] kernel/Makefile config_data rule already patched"
elif grep -qF "$OLD_RULE" "$MK"; then
  sed -i 's|$(obj)/config_data: $(KCONFIG_CONFIG) FORCE|$(obj)/config_data: arch/arm64/configs/stock_defconfig FORCE|' "$MK"
else
  echo "::error::Expected config_data rule not found in $MK" >&2
  exit 1
fi

LINES="$(wc -l < "$STOCK" | tr -d ' ')"
echo "[+] Installed stock_defconfig (${LINES} lines) and patched kernel/Makefile"
