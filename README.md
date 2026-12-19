# GKI KernelSU + SUSFS Builder for Lenovo Legion Y700 Gen 4 (TB322FC)

Automated GitHub Actions workflow to build clean Android 15 GKI (`6.6.139+`) kernels for the **Lenovo Legion Y700 Gen 4 (TB322FC / SM8750)** in two variants:

- **KernelSU** — Official [`tiann/KernelSU`](https://github.com/tiann/KernelSU) + [`simonpunk/susfs4ksu`](https://gitlab.com/simonpunk/susfs4ksu) (stable non-dev `gki-android15-6.6` branch)
- **NoRoot** — Clean stock-like GKI kernel with selectable enhancements and no root manager

## Key Features

- **Pinned or Latest Upstream Sources**: Commit pins live in [`config/pins.env`](config/pins.env). Switch between `pinned` and `latest` directly from the workflow dispatch UI.
- **Version-Table Driven**: Kernel metadata (AOSP ref, stock `LOCALVERSION`, stock build timestamp, AVB properties) lives in [`config/kernels.json`](config/kernels.json). Currently targets `6.6.139` (`refs/tags/android15-6.6-2026-07_r5`), with a clean extension path for newer 6.6.x releases.
- **Stock Identity Preservation**: Reproduces the stock kernel release string (`6.6.139-android15-8-g5d4cdf2ffe45-ab16023396-4k`), compiler identity (`kleaf@build-host`), and build timestamp (`#1 SMP PREEMPT Wed Aug  5 22:41:46 UTC 2026`) cleanly via Kbuild variables — without third-party `LD_PRELOAD` binaries.
- **Self-Contained AVB Signing**: Builds Android boot image header v4 directly and signs with vendored `scripts/avb/avbtool.py` + AOSP `testkey_rsa4096.pem` (overridable via `BOOT_SIGN_KEY` repository secret), followed by full AVB footer and SHA-256 digest verification.
- **Modular, Individually Toggleable Enhancements**:
  - **Security & Stealth**: Baseband Guard (BBG), Unicode zero-width bypass fix, CVE-2026-43499/53163/64560/98260 fix chain, `/proc/config.gz` stock AOSP config spoof, NoMount VFS redirection (experimental, default off), SELinux permissive hide & netlink route/getneigh bounds (`AVD_FLAGS_PERMISSIVE` cleared for unprivileged app `/sys/fs/selinux/access` queries via `selinux_hide`, plus `android_netlink_route` / `android_netlink_getneigh` enforced in `security_load_policycaps`), VPNHide Next in-tree subsystem (`CONFIG_VPNHIDE=y`)
  - **Storage & Memory**: Clang ThinLTO (selectable `thin` / `none`, default `thin`), ADIOS I/O scheduler (kernel default), LZ4HC crypto backend in `Image` for ZRAM (keeps stock `ZRAM=m` in `system_dlkm`)
  - **Networking & Filesystems**: TCP BBRv3 / BBRv1 + FQ default, IPSet / Netfilter / CAKE / WireGuard / TTL, CIFS / SMB, OverlayFS / TMPFS XATTR / POSIX ACL / KALLSYMS_ALL
  - **Gaming & Containers**: Extra gamepad IDs in `xpad` (LeadJoy Xeno Plus, GameSir G7 Pro, BEITONG KP40) + force feedback, NTSync (`/dev/ntsync`), DroidSpaces container support (SYSVIPC kABI padding + namespaces + binfmt)
- **English GitHub Releases**: Publishes signed `boot.img`, raw `Image`, optional `NoMount` metamodule zip, `SHA256SUMS.txt`, and an English build summary table.

## Adding a Newer Kernel Version

1. Add a new entry under `versions` in [`config/kernels.json`](config/kernels.json).
2. Add the version string to `inputs.kernel_version.options` in [`.github/workflows/build-gki-kernel.yml`](.github/workflows/build-gki-kernel.yml).
