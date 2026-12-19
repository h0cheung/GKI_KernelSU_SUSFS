#!/usr/bin/env python3
"""Build an Android boot image (header v4) and sign it with an AVB hash footer.

This script builds a standard GKI boot header v4 (kernel only, no ramdisk,
empty cmdline, 4096-byte page alignment) without requiring a 96 MB skeleton
boot image, then signs it with avbtool.py and verifies the resulting AVB
footer and SHA-256 digest.
"""

import argparse
import hashlib
import os
import re
import struct
import subprocess
import sys

BOOT_MAGIC = b"ANDROID!"
BOOT_HEADER_VERSION = 4
BOOT_HEADER_SIZE_V4 = 1584
PAGE_SIZE = 4096


def build_boot_v4(kernel_path: str, out_path: str) -> int:
    with open(kernel_path, "rb") as f:
        kernel = f.read()
    if not kernel:
        raise SystemExit(f"[FAIL] Empty kernel image: {kernel_path}")

    # Android boot_img_hdr_v4 layout (little-endian):
    #   0..8:     magic ("ANDROID!")
    #   8..12:    kernel_size
    #   12..16:   ramdisk_size (0 for GKI boot.img)
    #   16..20:   os_version (0; AVB props carry os_version/security_patch)
    #   20..24:   header_size (1584)
    #   24..40:   reserved[4] (zeros)
    #   40..44:   header_version (4)
    #   44..1580: cmdline[1536] (zeros)
    #   1580..1584: signature_size (0)
    hdr = bytearray(PAGE_SIZE)
    hdr[0:8] = BOOT_MAGIC
    struct.pack_into(
        "<IIII4II",
        hdr,
        8,
        len(kernel),
        0,
        0,
        BOOT_HEADER_SIZE_V4,
        0,
        0,
        0,
        0,
        BOOT_HEADER_VERSION,
    )
    # signature_size at offset 1580 is already 0

    img = bytes(hdr) + kernel
    pad = (-len(img)) % PAGE_SIZE
    if pad:
        img += b"\x00" * pad

    with open(out_path, "wb") as f:
        f.write(img)

    print(f"[INFO] Built boot v4 image: kernel={len(kernel)} bytes, raw_boot={len(img)} bytes")
    return len(img)


def run_avbtool(avbtool: str, args: list[str]) -> str:
    cmd = [sys.executable, avbtool, *args]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise SystemExit(
            f"[FAIL] avbtool {' '.join(args[:2])} failed (rc={res.returncode}):\n"
            f"{res.stderr.strip() or res.stdout.strip()}"
        )
    return res.stdout


def grab(text: str, pattern: str) -> str | None:
    m = re.search(pattern, text)
    return m.group(1) if m else None


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--kernel", required=True, help="Path to compiled ARM64 Image")
    p.add_argument("--output", required=True, help="Output signed boot.img path")
    p.add_argument("--avbtool", required=True, help="Path to avbtool.py")
    p.add_argument("--key", required=True, help="Path to RSA signing key PEM")
    p.add_argument("--partition-size", type=int, required=True, help="Boot partition size in bytes")
    p.add_argument("--algorithm", default="SHA256_RSA4096", help="AVB signing algorithm")
    p.add_argument("--rollback-index", type=int, required=True, help="AVB rollback index")
    p.add_argument("--os-version", required=True, help="com.android.build.boot.os_version")
    p.add_argument("--fingerprint", required=True, help="com.android.build.boot.fingerprint")
    p.add_argument("--security-patch", required=True, help="com.android.build.boot.security_patch")
    p.add_argument("--salt", default="", help="Optional hex salt for deterministic hash")
    args = p.parse_args()

    for path in (args.kernel, args.avbtool, args.key):
        if not os.path.isfile(path):
            raise SystemExit(f"[FAIL] Missing required file: {path}")

    raw_size = build_boot_v4(args.kernel, args.output)
    if raw_size >= args.partition_size:
        raise SystemExit(
            f"[FAIL] Raw boot image ({raw_size} bytes) exceeds partition size ({args.partition_size} bytes)"
        )

    sign_args = [
        "add_hash_footer",
        "--image", args.output,
        "--partition_name", "boot",
        "--partition_size", str(args.partition_size),
        "--algorithm", args.algorithm,
        "--key", args.key,
        "--rollback_index", str(args.rollback_index),
        "--prop", f"com.android.build.boot.os_version:{args.os_version}",
        "--prop", f"com.android.build.boot.fingerprint:{args.fingerprint}",
        "--prop", f"com.android.build.boot.security_patch:{args.security_patch}",
    ]
    if args.salt:
        sign_args += ["--salt", args.salt]

    run_avbtool(args.avbtool, sign_args)

    info = run_avbtool(args.avbtool, ["info_image", "--image", args.output])
    print("--- avbtool info_image ---")
    print(info.strip())
    print("--------------------------")

    actual_size = os.path.getsize(args.output)
    if actual_size != args.partition_size:
        raise SystemExit(f"[FAIL] Signed size {actual_size} != expected {args.partition_size}")

    info_alg = grab(info, r"Algorithm:\s+(\S+)")
    info_rb = grab(info, r"Rollback Index:\s+(\d+)")
    info_salt = grab(info, r"Salt:\s+([0-9a-fA-F]+)")
    info_digest = grab(info, r"Digest:\s+([0-9a-fA-F]+)")
    info_orig = grab(info, r"Original image size:\s+(\d+) bytes")

    if info_alg != args.algorithm:
        raise SystemExit(f"[FAIL] Algorithm mismatch: got {info_alg}, expected {args.algorithm}")
    if info_rb != str(args.rollback_index):
        raise SystemExit(f"[FAIL] Rollback index mismatch: got {info_rb}, expected {args.rollback_index}")
    if info_orig != str(raw_size):
        raise SystemExit(f"[FAIL] Original image size mismatch: got {info_orig}, expected {raw_size}")
    if not info_salt or not info_digest:
        raise SystemExit("[FAIL] Missing salt or digest in AVB footer")

    with open(args.output, "rb") as f:
        raw_bytes = f.read(raw_size)
    calc_digest = hashlib.sha256(bytes.fromhex(info_salt) + raw_bytes).hexdigest()
    if calc_digest.lower() != info_digest.lower():
        raise SystemExit(f"[FAIL] Digest mismatch: calc={calc_digest}, footer={info_digest}")

    print(f"[OK] Signed & verified boot image: {args.output} ({actual_size} bytes, digest={calc_digest[:16]}...)")


if __name__ == "__main__":
    main()
