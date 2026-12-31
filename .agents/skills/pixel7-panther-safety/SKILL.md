---
name: pixel7-panther-safety
description: Use when checking Pixel 7 (panther, Tensor G2 gs201) partition compatibility, A/B slots, super dynamic partition sizing, bootloader/radio anti-rollback safety, or validating fastboot/flash.py workflows before touching a device.
---

# Pixel 7 (`panther`) Anti-Brick & Flashing Safety

Mandatory safety reference for `shuknuk/nothing-os5-pixel7` on Google Pixel 7 (`panther`, Tensor G2 `gs201`).

## Non-Negotiable Guardrails

1. **Device scope:** `panther` ONLY. Never flash Pixel 7 Pro (`cheetah`), Pixel 7a (`lynx`), or Pixel 6/8 images onto `panther`.
2. **Never touch critical firmware partitions in this repo:** Do NOT flash `bootloader`, `bl1`, `bl2`, `abl`, `gsa`, `ldfw`, `radio`, `boot`, `init_boot`, `vendor_boot`, `dtbo`, or `vendor` from ROM scripts. Only `system_a`, `system_ext_a`, `product_a`, and `vbmeta_a` belong to the port installer.
3. **Never downgrade a newer bootloader:** If `version-bootloader` on the phone is newer than `cloudripper-17.0-16334835`, STOP. Do not force-flash an older bootloader (Anti-Rollback risk).
4. **Never relock the bootloader:** Keep the bootloader unlocked while this port or disabled `vbmeta` is installed. Only relock after pure unmodified stock has booted cleanly.
5. **Preserve Slot B as a lifeline:** Never erase or overwrite Slot B dynamic partitions when testing Slot A.

## Required Stock Base (`v27`)

| Variable | Required Value |
| :--- | :--- |
| `product` | `panther` |
| `version-bootloader` | `cloudripper-17.0-16334835` |
| `version-baseband` | `g5300q-260818-260901-B-16228442` |
| `current-slot` | `a` |
| `unlocked` | `yes` |
| `snapshot-update-status` | `none` |
| Base build | `DP11.260918.006` (factory ZIP SHA-256 `a2f235d773da922fe5f8ee6dea1fbea7f5fb9badc5b3856aa5ca5f20ed7fa278`) |

## Pixel 7 (`panther`) Partition Architecture

- **Boot / Kernel / Recovery (Stock `DP11.260918.006`, untouched by port):**
  - `boot_a`/`boot_b` (GKI kernel), `init_boot_a`/`init_boot_b` (first-stage init ramdisk), `vendor_boot_a`/`vendor_boot_b` (**recovery** + vendor ramdisk), `vendor_dlkm_a`/`vendor_dlkm_b`, `dtbo_a`/`dtbo_b`.
- **Verified Boot (`vbmeta_a`):** Flashed with `fastboot --disable-verity --disable-verification flash vbmeta_a vbmeta.img` (12,288 bytes).
- **Dynamic Partitions inside `super` (managed in `fastbootd`):**
  - Port-owned: `system_a` (`1,879,175,168` B), `system_ext_a` (`1,436,680,192` B), `product_a` (`3,985,092,608` B) — `7,300,947,968` B (`~6.80 GiB`) total in `v27`.
  - Stock-owned: `vendor_a`, `vendor_dlkm_a`, `system_dlkm_a`, and all `*_b` partitions.
  - **Resize rule:** Always read every `partition-size:<part>` first, shrink partitions before growing, and verify no `-cow` snapshot remnants exist (`snapshot-update-status == none`).
- **Platform Tools pin:** Use Google Platform Tools `34.0.5` (`flash.py` avoids `37.x` USB transfer failures on `panther` in `fastbootd`).

## Pre-Flash Go / No-Go Sequence

1. Run local tests and image verification first:
   ```sh
   python3 -m unittest discover -s tests
   python3 flash.py --download-only --directory <work_dir>
   python3 flash.py --verify-only --directory <work_dir>
   ```
2. Boot phone manually to bootloader fastboot (**Power + Volume Down**) and verify read-only state:
   ```sh
   fastboot devices
   fastboot getvar product
   fastboot getvar unlocked
   fastboot getvar current-slot
   fastboot getvar slot-successful:b
   fastboot getvar slot-unbootable:b
   fastboot getvar battery-level        # Require >= 50
   fastboot getvar snapshot-update-status
   ```
3. Only proceed with `flash.py --install` (clean) or `flash.py --update` (ONLY if Slot A already runs Nothing OS 5) after confirming Slot B is bootable and battery >= 50%.

## Soft-Brick Recovery (Slot B Rollback)

If Slot A fails to boot after flashing:
1. Force reboot to bootloader (**Power + Volume Down**).
2. Switch back to stock Slot B:
   ```sh
   fastboot --set-active=b
   fastboot reboot
   ```
3. If `userdata` was formatted or encrypted incompatibly by Slot A, run `fastboot -w` or flash the full `DP11.260918.006` Google factory package (`flash-all.sh`) — never relock the bootloader.
