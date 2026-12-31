---
trigger: model_decision
description: Apply when writing or running scripts, configs, or patches that inspect, modify, repack, or package ROM partition images (system.img, system_ext.img, product.img, vbmeta.img).
---

# ROM Image Patching Rules

1. **Slot & Partition Scope:**
   - Only patch Slot A port partitions: `system_a`, `system_ext_a`, `product_a` (ext4) and `vbmeta_a` (via `--disable-verity --disable-verification`).
   - NEVER modify or repack stock `DP11.260918.006` `bootloader`, `radio`, `boot`, `init_boot`, `vendor_boot`, `vendor`, or Slot B images.

2. **SELinux & Filesystem Integrity:**
   - Preserve SELinux `Enforcing` (policy version `202604`) — never disable SELinux globally.
   - Every file modified or added inside `system.img`, `system_ext.img`, or `product.img` MUST retain exact `uid=0`, `gid=0`, file mode, and `security.selinux` extended attributes (`ea_list` / `ea_set`).
   - Run `e2fsck -n` on every modified ext4 image before compression or packaging.
   - Verify compressed `.img.zst` files remain strictly `< 2 GiB` (`2,147,483,648` bytes) for GitHub Releases and total uncompressed sizes fit `panther` `super` alongside stock `vendor` and Slot B.

3. **Checksum, Crash-Loop & Battery Regression Gates:**
   - Recompute byte sizes and SHA-256 checksums for `release.json`, `flash.py`, and `tools/package_release.py` (`--github-only`); never set `runtime_boot_verified: true` until real hardware boots cleanly.
   - Before flashing a patched image, verify Slot B holds a bootable stock `DP11.260918.006` rollback (`fastboot --set-active=b`).
   - After booting a patched build, verify zero new daemon crash loops (`dmesg` / `logcat -b crash`), zero `avc: denied` storms, and intact Deep Sleep / Doze entry (`dumpsys deviceidle`, `dumpsys power`).
