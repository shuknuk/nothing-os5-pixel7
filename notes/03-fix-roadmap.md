# Phase 6: Prioritized Improvement Roadmap & Verification

Ordered strictly from **lowest risk (Zero Brick Risk)** to **highest risk (Slot A Image Patching with Slot B Rollback)**.

---

## Tier 1: Zero Brick Risk — Git Repo Hardening (`flash.py`, `tools/`, `tests/`, `.gitignore`)

All changes are pure Python/Git changes with zero device partition edits and 100% local unit-test verification.

### 1.1 Update `.gitignore` Allowlist for Workspace Hygiene
- **What:** Allowlist `AGENTS.md`, `.agents/`, and `notes/` in [`.gitignore`](../.gitignore) so project notes, rules, and skills are version-controlled.
- **Verify:** `git status` shows only intended files; binary images/logs/dist remain ignored.
- **Rollback:** `git checkout -- .gitignore`.

### 1.2 Harden [`flash.py`](../flash.py) Pre-Flight Safety & Ergonomics
1. **Battery & Slot B Lifeline Pre-Checks:**
   - Query `fastboot getvar battery-level` (fail if `< 50` unless `--allow-low-battery` override).
   - Query `fastboot getvar slot-unbootable:b` / `slot-successful:b`; warn clearly (or require confirmation) if Slot B is unbootable so the user knows their fallback state before flashing Slot A.
2. **Prevent `--update` Footgun on Stock Android 17:**
   - Before `flash.py --update`, check if Slot A is actually running Nothing OS (e.g., via ADB `ro.build.display.id` / `ro.build.nothing.*` if booted, or require an explicit confirmation warning that `--update` on stock Android 17 will soft-brick `/data`).
3. **`--check` Side-Effect & Order Fix:**
   - Check device connectivity and compatibility (`check_device`) **before** running `prepare_images()` (so `--check` doesn't download 3.7 GiB before discovering the wrong bootloader/device!).
   - In `--check` mode, do NOT automatically run `adb reboot bootloader` without user confirmation/flag (or clearly check `adb shell getprop` read-only first).
4. **`fastbootd` Retry Ergonomics:**
   - If `install()` starts and `is-userspace == yes` (e.g., retrying after a USB drop mid-`fastbootd` flash), offer/run `fb.run("reboot", "bootloader")` cleanly rather than failing outright at [`flash.py` L152](../flash.py#L152).
5. **Pre-Resize `super` Capacity Sanity Check:**
   - Read `partition-size:*` for all dynamic partitions (or catch total `_a` delta vs available space) before mutating any partition.
6. **Manifest / Download Integrity & Host OS Polish:**
   - Pin SHA-256 checksums for `platform-tools_r34.0.5-{linux,windows,darwin}.zip` in `flash.py`.
   - Unify `COMPRESSED` / `DOWNLOADS` so `release.json` overrides can't silently drift from `flash.py`.
   - Optionally enable macOS (`Darwin`, Intel + Apple Silicon via `platform-tools_r34.0.5-darwin.zip`) if desired, and add clearer Windows `fastbootd` driver error messaging when `fb.expect("is-userspace", "yes")` times out at L164.
- **Verify:** `python3 -m unittest discover -s tests` + `python3 flash.py --verify-only` + `python3 flash.py --check`.
- **Rollback:** `git revert <commit>` restores exact v27 `flash.py`.

### 1.3 Fix [`tools/package_release.py`](../tools/package_release.py) Cross-Device Link Bug & Expand `tests/`
- **What:**
  - Add `OSError` → `shutil.copyfile()` fallback to `os.link()` in the `--github-only` branch ([L130](../tools/package_release.py#L130), [L153](../tools/package_release.py#L153)), matching L186–189.
  - Expand [`tests/test_flash.py`](../tests/test_flash.py) (and add `tests/test_package_release.py`) to test `download()`, `extract_zip()` (zip-slip/symlinks), `platform_tools()`, `choose_serial()`, `Fastboot.getvar()`, `install()` failure/edge paths, and `package_release.py` 2 GiB cap & checksum validation.
- **Verify:** `python3 -m unittest discover -s tests -v`.
- **Rollback:** `git revert <commit>`.

---

## Tier 2: Low Risk (Reversible) — Live Diagnostics, GMS Verification & Camera APK

Zero image modification; runs purely via read-only ADB or standard APK install on a booted Slot A Pixel 7.

### 2.1 Add a Read-Only ADB Health, Battery & Hardware Audit Script (`tools/diag_device.sh` or `.py`)
- **What:** Automate Section 4 of [`notes/02-brick-risk-checklist.md`](02-brick-risk-checklist.md) into a single read-only collector that saves a timestamped report (`sys.boot_completed`, `getenforce`, `logcat -b crash`, `dmesg` `avc: denied` & `init: Service ... exited`, `top`, `dumpsys batterystats` / `power` / `deviceidle` / `thermalservice`, `pm list packages com.google`, `wifi`, `bluetooth_manager`, `telephony.registry`, `fingerprint`, `media.camera`).
- **Verify:** Run against booted Pixel 7 (`adb get-state == device`) to establish empirical ground truth for every `Untested` / `UNVERIFIED` item in [`notes/01-feature-matrix.md`](01-feature-matrix.md).
- **Rollback:** N/A (read-only).

### 2.2 Offline Inspection of Downloaded `v27` `.img.zst` Assets
- **What:** Run `python3 flash.py --download-only --directory /tmp/nos-v27` and inspect `system.img`, `system_ext.img`, `product.img` using `debugfs` (read-only) to inventory:
  - Bundled `com.google.*` GMS / Play Store packages and `sysconfig` Doze allowlists.
  - Nothing / Glyph init `.rc` services (`etc/init/*.rc`), `build.prop`, and `overlay/*.apk`.
- **Verify:** Checksums remain untouched (`python3 flash.py --verify-only --directory /tmp/nos-v27`).
- **Rollback:** Delete `/tmp/nos-v27`.

### 2.3 Post-Boot GMS Check & Optional Pixel Camera APK
- **What:** Verify built-in GMS sign-in, Play Store updates, and FCM notifications; install `PixelCamera-9.8.102-panther.apk` (SHA-256 verified) via `adb install -r` for full HDR+, panorama, 240 fps, and Night Sight coverage.
- **Verify:** `adb shell pm list packages com.google`, camera launch & photo/video capture.
- **Rollback:** `adb uninstall com.google.android.GoogleCamera`.

---

## Tier 3: Moderate Risk (Slot A Testable with Slot B Stock Fallback) — Targeted Binary ROM Patches

Execute **only after** Tier 2 diagnostics capture concrete log/wakelock/overlay evidence and Slot B is verified bootable with stock `DP11.260918.006`. Build reproducible patch scripts in `tools/` using `debugfs` + `e2fsck -n` (preserving `uid`/`gid`/`mode`/`security.selinux` xattrs), update `release.json` + `flash.py`, and package with `tools/package_release.py --github-only`.

### 3.1 Eliminate Background Battery Drain, Wakelocks & Crash-Looping Daemons
- **Target:** Fix `u/FinancialAd2904`'s poor battery report and any crash-looping services or `avc: denied` storms found in Tier 2.
- **Concrete Actions (pending Tier 2 evidence):**
  - Disable/stub missing-hardware Glyph services in `etc/init/*.rc` so they do not respawn or hold wakelocks.
  - Fix any repeating `avc: denied` xattrs or targeted `.cil` rules (keeping SELinux `Enforcing`).
  - Trim unnecessary `allow-in-power-save` entries in `etc/sysconfig/*.xml` and tune `gs201` Power/Thermal HAL hint properties if CPU stays boosted at idle.
- **Verify:** Re-run Tier 2 ADB diagnostic script after 30-min screen-off idle: confirm Deep Doze (`IDLE`) entry, zero service PID churn, zero `avc: denied` spam, normal idle battery drain & temperatures.
- **Rollback:** `fastboot --set-active=b && fastboot reboot` (or flash unmodified `v27` images back to Slot A).

### 3.2 Fix High-Value Hardware / UX Rough Edges (Pending Tier 2 Findings)
- **Target:** Clipped notification banner ([`KNOWN_ISSUES.md` L8](../KNOWN_ISSUES.md#L8)) and any critical gaps uncovered in Tier 2 (e.g., UDFPS fingerprint, VoLTE/`ShannonIms` `CarrierConfig`, or BT HFP voice call audio).
- **Concrete Actions:** Patch `product/overlay/` RRO status-bar/cutout dimensions, `CarrierConfig` / `ShannonIms` permissions, or BT properties (`persist.bluetooth.*`) inside `product.img` / `system_ext.img`.
- **Verify:** `e2fsck -n`, Slot A boot with `Enforcing`, manual functional test of notifications, UDFPS, VoLTE call, BT call.
- **Rollback:** `fastboot --set-active=b && fastboot reboot`, or revert patch script and reflash previous Slot A images.

### 3.3 Low-Priority Deferrals (Skip Unless Trivial)
- Broken Nothing Camera modes (panorama, 240 fps, filters) — already superseded by `PixelCamera-9.8.102-panther.apk`.
- Face unlock enrollment live preview — enrollment and unlock already work.
- Play Integrity / Google Wallet / banking apps — **intentionally out of scope**.
