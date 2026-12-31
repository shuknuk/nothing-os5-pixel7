# AGENTS.md — `shuknuk/nothing-os5-pixel7`

Workspace constitution for maintaining, hardening, and debugging the experimental **Nothing OS 5.0 (Android 17)** port for **Google Pixel 7 (`panther`, Tensor G2 `gs201`)**, forked from [`riffifi/nothing-os5-pixel7`](https://github.com/riffifi/nothing-os5-pixel7) (`v27`).

## 1. Repository Boundaries (Git vs. Release Assets)

- **Tracked in Git:** Installer/packager scripts and docs only — [`flash.py`](flash.py), [`tools/package_release.py`](tools/package_release.py), [`tests/test_flash.py`](tests/test_flash.py), [`release.json`](release.json), [`README.md`](README.md), [`FLASHING.md`](FLASHING.md), [`KNOWN_ISSUES.md`](KNOWN_ISSUES.md), and [`.gitignore`](.gitignore).
  - Note: `.gitignore` uses a strict allowlist (`/*` then `!` exceptions). Update `.gitignore` intentionally before committing new directories (`notes/`, `.agents/`, `AGENTS.md`).
- **Release Assets (GitHub Release `v27`, NOT in Git):** `system.img.zst`, `system_ext.img.zst`, `product.img.zst`, `nothing-os5-panther-v27-installer.zip` (`vbmeta.img`), `SHA256SUMS.downloads`, and optional `PixelCamera-9.8.102-panther.apk`.
- **Full AOSP build source is NOT in this repo.** ROM fixes are binary ext4 image patches (`system_a`, `system_ext_a`, `product_a`) or post-boot APK installs. Stock `DP11.260918.006` owns `boot`, `init_boot`, `vendor_boot`, `vendor`, `vendor_dlkm`, `dtbo`, `bootloader`, and `radio`.

## 2. Calibrated Stability Bar (Experimental / Enthusiast Device)

- **Intentionally Out of Scope (do NOT waste effort here):** Play Integrity (`DEVICE`/`STRONG`), Google Wallet/tap-to-pay, banking apps, bootloader relocking, or Android Verified Boot (AVB). Unlocked bootloader + `--disable-verity --disable-verification` on `vbmeta_a` is expected.
- **SELinux:** Keep `Enforcing` (policy `202604`) so real permission/HAL bugs are never masked.
- **GMS / Google Apps:** Proprietary GMS / Play Store is already bundled in the OEM port images. Do **not** flash third-party GApps zips; verify built-in GMS and install `PixelCamera-9.8.102-panther.apk` / user apps normally.
- **Core Goals (Must Be Solid):**
  1. **Zero brick risk** — preserve Slot B stock fallback and strict fastboot pre-flight gates.
  2. **Usable core hardware** — smooth boot, Wi-Fi, Bluetooth, audio, haptics, display, cameras, charging, calls/SMS/data/eSIM, Nothing UX.
  3. **Sane battery & thermals** — eliminate crash-looping daemons (e.g., Glyph/missing-hardware services), `avc: denied` retry storms, Deep Sleep / Doze blockers, and broken `gs201` Power/Thermal HAL interactions.

## 3. Hard Anti-Brick & Command Guardrails

1. **NEVER run live device mutations autonomously** (`fastboot flash`, `fastboot erase`, `fastboot format`, `fastboot flashing`, `fastboot --set-active`, `fastboot -w`, or `adb reboot`) without explicit user approval for that step.
2. **NEVER touch critical Pixel 7 partitions:** `bootloader`, `bl1`, `bl2`, `abl`, `gsa`, `ldfw`, `radio`, `boot`, `init_boot`, `vendor_boot`, `vendor`, `dtbo`, or any Slot B (`*_b`) partition in ROM scripts.
3. **NEVER downgrade a newer bootloader** (`Anti-Rollback` hard-brick risk).
4. **NEVER relock the bootloader** while Nothing OS or disabled `vbmeta` is installed.
5. **Mandatory Rollback & Verification Rule:** Every future code, installer, or ROM patch MUST specify (a) a concrete rollback path (e.g., Slot B switch `fastboot --set-active=b` or reverting the commit/image) and (b) an automated test (`unittest`) or read-only verification command.

## 4. Verified Commands

```sh
# Run installer unit test suite
python3 -m unittest discover -s tests

# Dry-run download + SHA-256 verification (no USB access)
python3 flash.py --download-only --directory <work_dir>
python3 flash.py --verify-only --directory <work_dir>

# Read-only device compatibility check (boot phone to bootloader fastboot first!)
python3 flash.py --check --directory <work_dir>

# Package verified release assets (< 2 GiB per GitHub asset)
python3 tools/package_release.py --candidate <candidate.json> --vbmeta <vbmeta.img> --github-only
```

## 5. Workspace Knowledge & Skills Map

- **Audit & Engineering Notes:**
  - [`notes/00-repo-audit.md`](notes/00-repo-audit.md) — Repo architecture, `flash.py` / `package_release.py` trace, host OS audit, online community reports.
  - [`notes/01-feature-matrix.md`](notes/01-feature-matrix.md) — Subsystem readiness, GMS, battery/thermal feasibility, prioritized targets.
  - [`notes/02-brick-risk-checklist.md`](notes/02-brick-risk-checklist.md) — Hard vs. soft brick map, Slot B lifeline, dry-run gates, post-boot ADB smoke tests.
  - [`notes/03-fix-roadmap.md`](notes/03-fix-roadmap.md) — Tier 1–3 improvement plan with verification and rollback per step.
  - [`notes/04-skill-sources.md`](notes/04-skill-sources.md) — External skill search and security/portability audit.
- **Project Skills (`.agents/skills/`):**
  - `pixel7-panther-safety` — Partition layout, A/B slot rules, `super` sizing, anti-brick checks.
  - `nothing-os-binary-patching` — Ext4 image inspection, `debugfs`/`e2fsck` patching, SELinux xattrs, packaging.
  - `android17-rom-debugging` — Read-only ADB crash-loop, SELinux, VINTF, wakelock, Doze, and thermal triage.
- **Scoped Rules (`.agents/rules/`):**
  - [`python-installer.md`](.agents/rules/python-installer.md) — Safety & test rules for `flash.py`, `tools/`, and `tests/`.
  - [`rom-patching.md`](.agents/rules/rom-patching.md) — Safety & verification rules for ext4 ROM image patching.
