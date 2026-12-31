# Nothing OS 5.0 for Pixel 7 (`panther`)

Experimental **Nothing OS 5.0 (Android 17)** port for **Google Pixel 7 (`panther`)**, forked from [`riffifi/nothing-os5-pixel7`](https://github.com/riffifi/nothing-os5-pixel7) (`v27`).

> [!WARNING]
> **Pixel 7 (`panther`) only.** Requires Google's Android 17 **`DP11.260918.006`** base firmware and an **unlocked bootloader** (which must remain unlocked). First installation **erases all user data**. Play Integrity, Google Wallet, and banking apps are not guaranteed.

## Quick Start

Download [flash.py](https://github.com/shuknuk/nothing-os5-pixel7/releases/download/v28/flash.py) into an empty folder and run it with Python 3.11+ (supports **Linux**, **macOS Intel & Apple Silicon**, and **Windows**):

```sh
# Linux / macOS
python3 flash.py
```

```powershell
# Windows
py -3 flash.py
```

The installer downloads the verified images, Google Platform Tools `34.0.5`, and a local Zstandard decoder, checks device/slot/battery/bootloader compatibility, and flashes `system_a`, `system_ext_a`, `product_a`, and `vbmeta_a` after explicit confirmation. See [FLASHING.md](FLASHING.md) for full instructions, `--update` mode (for upgrading from `v27`), and recovery steps.

---

## What's New in Release 28

- **Silenced Qualcomm & missing-hardware retry storms (offline ext4 patches via [`tools/patch_rom.py`](tools/patch_rom.py)):**
  - Short-circuited Qualcomm `IPerf` AIDL/HIDL probes in `system_ext/lib64/libqti-perfd-client_system.so`.
  - Guarded `ActivityRecord` `servicetracker` and `NtDevicePolicyEngine` `IStability` lookups in `system/framework/services.jar`.
  - Guarded `NtCharge` `IStability` retry loops in `system/framework/nt-services.jar`.
  - Trimmed unused Qualcomm & Glyph `<allow-in-power-save>` Doze bypasses in `sysconfig`.
- **Verified Before vs. After on `panther` (`SELinux Enforcing`):**
  - `ActivityTaskManager: Unable to get servicetracker HAL instance`: `2,846` → **`0`**
  - `IPerf` SELinux `avc: denied`: `1,717` → **`0`**
  - `Perf HAL Service 2.2 is not available`: `707` → **`0`**
  - `NtCharge: initStabilityAIDL failed`: `60` → **`0`**
  - Total `avc: denied` entries in `logcat`: `2,385` → **`521`**
- **Installer & Diagnostics Hardening:**
  - Added macOS (`arm64` / `x86_64`) Platform Tools `34.0.5` support with pinned SHA-256 checksums.
  - Added pre-flash battery, Slot B lifeline, `super` capacity, and `--update` OS guards in [`flash.py`](flash.py).
  - Added read-only ADB health/battery/thermal collector [`tools/diag_device.py`](tools/diag_device.py) with `logcat` & `thermalservice` fallbacks on non-rooted `user` builds.

---

## Features & Status

- Nothing Launcher, Nothing apps, Settings, and boot animation.
- Modified Nothing Camera (photo, QR scan, 4K/30 video, 1080p/120 slow-mo); optional `PixelCamera-9.8.102-panther.apk` recommended for full Pixel HDR+ / Night Sight.
- Bundled GMS & Play Store, Wi-Fi, Bluetooth audio, NFC, fingerprint, sensors, vibration, eSIM, and Battery Share.
- Quick Tap gestures, Adaptive color (Alive mode), HDR playback boost, and face unlock.

Read [KNOWN_ISSUES.md](KNOWN_ISSUES.md) before installing.

## Release Assets (`v28`)

- `flash.py` & `flash.py.sha256` — standalone automatic downloader and installer.
- `system.img.zst`, `system_ext.img.zst`, `product.img.zst` — compressed Slot A partition images (`< 2 GiB` each).
- `nothing-os5-panther-v28-installer.zip` — `vbmeta.img`, checksums, and docs.
- `SHA256SUMS.downloads` — SHA-256 checksums for the release downloads.

## Development, Testing & Reproducible Patching

This repository contains installer, patching, diagnostic, and packaging tools (not full AOSP source). Binary images and device logs stay local under `.local/`.

```sh
# Run unit tests (31 mocked tests, zero USB/device access)
python3 -m unittest discover -s tests -v

# Apply reproducible v28 patches to verified v27 system.img / system_ext.img
python3 tools/patch_rom.py --input . --output .local/patched --compress

# Package verified GitHub release assets (< 2 GiB per file)
python3 tools/package_release.py --candidate .local/candidate-v28.json \
  --vbmeta vbmeta.img --github-only
```

## Credits

- Upstream port & original bring-up: [`riffifi/nothing-os5-pixel7`](https://github.com/riffifi/nothing-os5-pixel7) (`v27`).
