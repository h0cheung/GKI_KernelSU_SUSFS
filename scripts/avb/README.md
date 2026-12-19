# Vendored AVB Signing Tools

These tools are vendored directly in this repository so `boot.img` packaging and AVB signing require zero external repository clones or skeleton binary releases.

| File | Source | License |
| --- | --- | --- |
| `avbtool.py` | AOSP `external/avb/avbtool.py` | MIT (original copyright header preserved) |
| `testkey_rsa4096.pem` | AOSP public test key (`build/make/target/product/security/testkey_rsa4096.pem`, SHA-1 `2597c218aae470a130f61162feaae70afd97f011`) | Public AOSP test key (non-secret) |
| `build_and_sign_boot.py` | Local script | GPL-3.0 |

## Signing Key Precedence

1. If the GitHub Actions secret `BOOT_SIGN_KEY` is configured, the workflow signs with that key.
2. Otherwise, it falls back to the vendored AOSP public `testkey_rsa4096.pem`, which matches Lenovo Y700 Gen 4 (TB322FC) stock `vbmeta` chain partition key (`2597c218aae470a130f61162feaae70afd97f011`).
