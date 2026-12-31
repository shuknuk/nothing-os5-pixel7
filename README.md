# Nothing OS 5.0 for Pixel 7 (`panther`)

Experimental **Nothing OS 5.0 (Android 17)** port for **Google Pixel 7 (`panther`)**, forked from [`riffifi/nothing-os5-pixel7`](https://github.com/riffifi/nothing-os5-pixel7) (`v27`) and maintained by [`shuknuk`](https://github.com/shuknuk).

> [!WARNING]
> **Pixel 7 (`panther`) only.** Requires Google's Android 17 **`DP11.260918.006`** base firmware and an **unlocked bootloader** (which must remain unlocked). First installation **erases all user data**. Play Integrity, Google Wallet, and banking apps are not guaranteed.
>
> **Flash at your own risk.** This is an experimental port provided as-is without warranty. The maintainer is not responsible for bricked devices, bootloops, dead SD/storage, data loss, or voided warranties. Always back up your data first.

## Screenshots (`v29`)

| Home Screen | Quick Settings | App Drawer | About Phone |
| :---: | :---: | :---: | :---: |
| <img src="docs/screenshots/home.png" width="210" alt="Nothing OS 5.0 Home Screen on Pixel 7" /> | <img src="docs/screenshots/quick_settings.png" width="210" alt="Quick Settings on Pixel 7" /> | <img src="docs/screenshots/app_drawer.png" width="210" alt="App Drawer on Pixel 7" /> | <img src="docs/screenshots/about_phone.png" width="210" alt="About Phone showing Pixel 7" /> |

## Quick Start

Download [flash.py](https://github.com/shuknuk/nothing-os5-pixel7/releases/download/v29/flash.py) into an empty folder and run it with Python 3.11+ (supports **Linux**, **macOS Intel & Apple Silicon**, and **Windows**):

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

## What's New in Release 29

- **Calibrated Auto-Brightness Curve for Pixel 7 (`services.jar` `BrightnessMappingStrategy`):**
  - Replaced Nothing's donor curve (which mapped indoor lux 25–150 to 308–357 nits on Pixel 7's 1000-nit linear panel) with a calibrated linear-nit curve (`~12 nits` dark, `~70 nits` dim room, `~90 nits` at 150 lux, `~900 nits` outdoors at 4500 lux).
- **Device & Maintainer Metadata:**
  - Updated `ro.product.brand_device_name=Pixel 7` and `ro.build.user=shuknuk` across `system` and `product` props.
- **Includes all Release 28 fixes:**
  - Silenced Qualcomm `IPerf`, `servicetracker`, and Nothing `IStability` retry/SELinux denial storms (`avc: denied` reduced from `2,385` to `~488`, `service_exits_recent=0`), trimmed unused Qualcomm/Glyph Doze allowlists, hardened `flash.py` (macOS `arm64`/`x86_64`, battery/Slot B/super/--update checks), and added [`tools/diag_device.py`](tools/diag_device.py).

---

## Features & Status

- Nothing Launcher, Nothing apps, Settings, and boot animation.
- Modified Nothing Camera (photo, QR scan, 4K/30 video, 1080p/120 slow-mo); optional `PixelCamera-9.8.102-panther.apk` recommended for full Pixel HDR+ / Night Sight.
- Bundled GMS & Play Store, Wi-Fi, Bluetooth audio, NFC, fingerprint, sensors, vibration, eSIM, and Battery Share.
- Quick Tap gestures, Adaptive color (Alive mode), HDR playback boost, and face unlock.

Read [KNOWN_ISSUES.md](KNOWN_ISSUES.md) before installing.

## Release Assets (`v29`)

- `flash.py` & `flash.py.sha256` — standalone automatic downloader and installer.
- `system.img.zst`, `system_ext.img.zst`, `product.img.zst` — compressed Slot A partition images (`< 2 GiB` each).
- `nothing-os5-panther-v29-installer.zip` — `vbmeta.img`, checksums, and docs.
- `SHA256SUMS.downloads` — SHA-256 checksums for the release downloads.

## Development, Testing & Reproducible Patching

This repository contains installer, patching, diagnostic, and packaging tools (not full AOSP source). Binary images and device logs stay local under `.local/`.

```sh
# Run unit tests (32 mocked tests, zero USB/device access)
python3 -m unittest discover -s tests -v

# Apply reproducible v29 patches to verified v27/v28 images
python3 tools/patch_rom.py --input . --output .local/patched

# Package verified GitHub release assets (< 2 GiB per file)
python3 tools/package_release.py --candidate .local/candidate-v29.json \
  --vbmeta vbmeta.img --github-only
```

## Credits

- Upstream port & original bring-up: [`riffifi/nothing-os5-pixel7`](https://github.com/riffifi/nothing-os5-pixel7) (`v27`).
