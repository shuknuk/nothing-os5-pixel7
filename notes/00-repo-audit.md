# Phase 1: Deep Repository Audit & Engineering Q&A

**Repository:** `shuknuk/nothing-os5-pixel7` (fork of [`riffifi/nothing-os5-pixel7`](https://github.com/riffifi/nothing-os5-pixel7))  
**Target Device:** Google Pixel 7 (`panther`, Tensor G2 `gs201`)  
**Release Audited:** `v27` (commit `898254e`, Nothing OS 5.0 / Android 17, base `DP11.260918.006`)  
**Baseline Test Run (`2026-12-31 UTC`):**
```text
$ python3 -m unittest discover -s tests -v
Ran 10 tests in 0.011s
OK
```

---

## Inventory of Repository Files

| File | Tracked in Git | Purpose |
| :--- | :---: | :--- |
| [`.gitignore`](../.gitignore) | Yes | Strict allowlist (`/*` then `!` exceptions). Excludes images, keys, logs, `dist/`, and any new top-level dirs (`notes/`, `AGENTS.md`, `.agents/`) until explicitly allowlisted. |
| [`README.md`](../README.md) | Yes | Overview, supported device (`panther` only), feature claims, release asset list, packaging command. |
| [`FLASHING.md`](../FLASHING.md) | Yes | Required Google factory base, USB driver notes, `flash.py` CLI options, validation & stock recovery steps. |
| [`KNOWN_ISSUES.md`](../KNOWN_ISSUES.md) | Yes | Release 27 status table (Face unlock, Nothing Camera, Glyph, Notifications, Essential Space, NFC, Battery Share, Battery, OTA, Play Store). |
| [`release.json`](../release.json) | Yes | Authoritative manifest for `v27`: device, base build, bootloader, baseband, target slot (`a`), 4 images with exact byte sizes and SHA-256 digests. |
| [`flash.py`](../flash.py) | Yes | Standalone Python 3.11+ downloader, verifier, Platform Tools/zstd bootstrapper, and `fastboot`/`fastbootd` installer (442 lines). |
| [`tools/package_release.py`](../tools/package_release.py) | Yes | Release packager that validates candidate builds against `release.json` and emits `.img.zst` / installer ZIP / `.tar.zst` assets under `dist/` (196 lines). |
| [`tests/test_flash.py`](../tests/test_flash.py) | Yes | 10 unit tests covering `flash.py` safety checks using a simulated `Device` (144 lines). |

**Git History (3 commits):**
1. `f2c6351` — `Release 27: Nothing OS 5.0 for Pixel 7` (initial repo, `flash.py` 164 lines, packager, 10 tests).
2. `34b1283` — `Revise known issues for release 27` (updated `KNOWN_ISSUES.md`).
3. `898254e` — `Download and install release automatically on Linux and Windows` (expanded `flash.py` to 442 lines with embedded manifest/hashes, HTTP resume, Platform Tools 34.0.5 bootstrap, local `zstandard==0.25.0` wheel install, ADB auto-reboot, `--update` / `--download-only` / `--check` modes).

---

## A. Architecture, GMS & Repo Boundaries

### Q1. What exact files live in Git vs. GitHub Release assets, and how does `release.json` bind them together?

- **In Git:** Only the 8 text/script files listed above ([`.gitignore`](../.gitignore#L1-L17)). No binary ROM images, APKs, logs, or keys are stored in Git.
- **In GitHub Release `v27`** (verified via `gh release view v27 -R riffifi/nothing-os5-pixel7`):
  - `system.img.zst` (`1,102,520,146` B, SHA-256 `4fbe4da2c3e3fe384e915365e50179e3bd5d7eacd92c6d7b6f4287f4ab5d8ee3`)
  - `system_ext.img.zst` (`601,071,673` B, SHA-256 `572e90ee48219d18632f56f61548de8420252b1e19a913f36d4537302b767558`)
  - `product.img.zst` (`1,965,301,839` B, SHA-256 `d7754a77b33e253db4bd29f736e306797918a40393fe2d5ac116c2332738d61a`)
  - `nothing-os5-panther-v27-installer.zip` (`17,093` B — bundles the 5 repo docs/scripts, `vbmeta.img`, and `SHA256SUMS`)
  - `SHA256SUMS.downloads` (`352` B — covers the 3 `.img.zst` files + installer ZIP)
  - `flash.py` (`21,058` B) and `flash.py.sha256` (`75` B)
  - `PixelCamera-9.8.102-panther.apk` (`389,888,823` B) and `PixelCamera-9.8.102-panther.apk.sha256` (`98` B)
- **Binding via [`release.json`](../release.json#L1-L42):**
  - `release.json` specifies `device` (`panther`), `base_build` (`DP11.260918.006`), `bootloader`, `baseband`, `slot` (`a`), and the 4 **uncompressed** images (`system.img`, `system_ext.img`, `product.img`, `vbmeta.img`) with exact byte sizes (`1,879,175,168`, `1,436,680,192`, `3,985,092,608`, `12,288`) and SHA-256 checksums.
  - **Architectural coupling risk:** [`flash.py`](../flash.py#L26-L61) duplicates `release.json` into `RELEASE_DATA` and adds `COMPRESSED` (the `.img.zst` sizes/hashes) and `DOWNLOADS` (hardcoded `riffifi/nothing-os5-pixel7` v27 URL). `load_release()` ([`flash.py`](../flash.py#L65-L77)) prefers `(root / "release.json")` on disk if present, but `prepare_images()` ([`flash.py`](../flash.py#L312-L359)) still reads `COMPRESSED` and `DOWNLOADS` from the hardcoded constants. Updating `release.json` alone without updating `flash.py` (or migrating `.zst` metadata into `release.json`) will break downloads or checksum validation.

### Q2. Since full Android build source is not here, what is the exact modification surface for fixing ROM bugs?

- **What this repo does NOT control:** Kernel (`boot.img`), vendor ramdisk (`vendor_boot.img`), `vendor.img`, `vendor_dlkm.img`, `dtbo.img`, `bootloader`, and `radio` (`FLASHING.md` lines 30–31). Those remain pure Google stock `DP11.260918.006`.
- **Actual modification surface:** Only the 3 dynamic system partitions (`system_a`, `system_ext_a`, `product_a`) and `vbmeta_a` (`vbmeta.img` flashed with `--disable-verity --disable-verification`, [`flash.py`](../flash.py#L175-L176)).
- **Filesystem format & patching workflow:**
  - Based on [`darolands/NothingOS5-raven`](https://github.com/darolands/NothingOS5-raven/blob/main/raven/patch-raven.sh) (which consumes `riffifi/nothing-os5-pixel7` v27 images directly and runs `debugfs` and `e2fsck -n` on them), the v27 `system.img`, `system_ext.img`, and `product.img` are **ext4** filesystem images (unlike some other Pixel ports such as [`NothingOS-komodo`](https://github.com/plusminusios/NothingOS-komodo) which use EROFS and require patching `vendor_boot` fstab).
  - *Offline verification (`2026-12-31 UTC` via `flash.py --download-only`, `file`, `e2fsck -n`, `debugfs`):*
    - `system.img`: ext4 (`443,297 / 450,591` blocks used, `~28.5 MiB` free), clean. `system/build.prop` shows `ro.build.nothing.version=Nothing OS (5)`, `ro.build.display.id=C5.0-260924-2115`, `ro.product.system.brand=qti` (donor QSSI base). Includes `system/etc/init/pixel-port-adb.rc` and `pixel-hardware-info.rc`.
    - `system_ext.img`: ext4 (`319,942 / 342,560` blocks used, `~88.3 MiB` free), clean. `etc/init/` already stubs out donor Nothing/QTI daemons (`nt_core.rc`, `nt_logkit.rc`, `nt_performance_config.rc`, `nt_performance_init.rc`, `dpmd.rc`, `imsvtdaemon.rc`, `qspa_system.rc`), while keeping `gs_watchdogd` and `edgetpu_app_service`. Still ships several QTI/Nothing privileged APKs (`NothingGlyph`, `GlyphNotification`, `QtiTelephony`, `QtiWifiService`, `qcrilmsgtunnel`, `com.qualcomm.location`, `xrcbservice`/`xrvdservice`/`xrwifiservice`) alongside Pixel APKs (`ShannonIms`, `ShannonRcs`, `EuiccSupportPixel`, `Iwlan`, `PixelQuickTap`).
    - `product.img`: ext4 (`951,418 / 956,539` blocks used, only `~20.0 MiB` free), clean. Houses `PortedNothingCamera`, `etc/vintf/pixel-port-compatibility_matrix.xml.xml`, `etc/sysconfig/pixel-port-support.xml`, and `Metroid` donor RRO overlays (`SystemUI_Metroid.apk`, `FrameworksResCommon_Sys_Metroid.apk`, etc.).
  - **Patchable inside ext4 images:** `build.prop` / `default.prop` properties, `etc/init/*.rc` service scripts (disabling/throttling broken Nothing hardware daemons), `overlay/*.apk` / RROs (status bar/cutout/notification banner dimensions, display/sensor configs), `etc/vintf/*.xml`, `etc/sysconfig/*` & `etc/permissions/*` (Doze allowlists, priv-app permissions), SELinux policy/contexts (keeping policy version `202604` aligned with stock `vendor`), and system/product APKs.
  - **Critical constraint under SELinux Enforcing:** Any file edited or replaced via `debugfs` or loop-mount **must** preserve `uid=0`, `gid=0`, UNIX mode, and the `security.selinux` extended attribute (e.g., `u:object_r:system_file:s0`). Otherwise SELinux `Enforcing` will deny access at boot.
  - **Repack requirement:** Small in-place edits can use `debugfs -w` + `e2fsck -n` if free blocks exist (`product.img` only has `~20 MiB` free); larger edits/APK replacements require `resize2fs` or full ext4 rebuild (`mke2fs`/`e2fsdroid`) while staying within Pixel 7 `super` free space.

### Q3. GMS / Google Apps check: What is bundled, why shouldn't we flash third-party GApps, and what needs manual post-boot installation?

- **Already bundled (verified offline in `v27` images via `debugfs` on `2026-12-31 UTC`):**
  - `product/priv-app`: `GmsCore` (Play Services), `Phonesky` (Play Store), `GoogleDialer`, `Messages`, `Velvet` (Google App), `AndroidSystemIntelligence`, `AICorePrebuilt`, `EuiccGoogle`, `PersonalSafety`, `Wellbeing`, `Turbo` (Device Health Services), `ConfigUpdater`, `GoogleRestore`, `GooglePartnerSetup`, `SearchSelector`, `SettingsIntelligence`.
  - `product/app`: `Chrome64`, `Gmail2`, `Maps`, `Photos`, `YouTube`, `YTMusic`, `Drive`, `Keep`, `CalendarGoogle`, `GoogleContacts`, `DeskClockGoogle`, `CalculatorGoogle`, `LatinImeGoogle` (Gboard), `WebViewGoogle64`, `TrichromeLibrary64`, `Gemini`, `Meet`.
  - `system_ext/priv-app` & `system/priv-app`: `GoogleServicesFramework`, `GoogleFeedback`, `EmergencyInfoGms`, `GooglePackageInstaller`, `NetworkStackGoogle`, `DocumentsUIGoogle`, `EuiccSupportPixel`, `Iwlan`.
  - Runtime sign-in, Play Store updates, and FCM notifications remain `UNVERIFIED — requires testing on device` (`adb shell pm list packages com.google` + Play Store check).
- **Why NOT to flash third-party GApps zips:**
  1. Nothing OS is an OEM GMS-certified ROM base, not bare AOSP; flashing NikGApps/MindTheGapps over existing Google system apps creates duplicate package/signature conflicts, breaks `privapp-permissions` allowlists (fatal crash in `PackageManagerService` under `Enforcing`), and risks overflowing the `super` dynamic partition (`product.img` only has `~20 MiB` free).
  2. There is no custom recovery (`TWRP`/`OrangeFox`) required or included in the install flow; recovery on Pixel 7 lives in `vendor_boot`.
- **Manual post-boot APK installation:**
  - `PixelCamera-9.8.102-panther.apk` is intentionally separate in the v27 release assets (`adb install -r PixelCamera-9.8.102-panther.apk`, [`FLASHING.md`](../FLASHING.md#L103-L105)), while `PortedNothingCamera` is already built into `product/app`. Normal user apps install via Play Store or `adb install`.

### Q4. How does `tools/package_release.py` validate hashes, compress with `zstd`, and respect GitHub's 2 GiB file limit?

- **Validation ([`tools/package_release.py`](../tools/package_release.py#L87-L116)):**
  1. Loads `release.json` via `flash.load_release(ROOT)`.
  2. Validates `--candidate` JSON: `str(candidate["revision"]) == release["version"]`, `candidate.get("runtime_boot_verified")` is truthy, and `candidate.get("runtime_selinux") == "Enforcing"`.
  3. Verifies `vbmeta.img` size + SHA-256 against `release.json`.
  4. Verifies each candidate image entry's uncompressed `size`/`sha256` against `release.json`, verifies the compressed source `.zst` SHA-256 (`unpack_image()`, lines 26–42), decompresses via `zstd -q -d -c`, and verifies the decoded `.img` size + SHA-256.
  5. Copies the 5 repo files (`DOCUMENTS`, line 18), asserts no unexpected files exist in the bundle dir (lines 111–113), and writes `SHA256SUMS`.
- **GitHub 2 GiB limit & asset modes:**
  - **Default mode (lines 160–191):** Streams deterministic GNU `tar` (`--sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner`) into `zstd -q -T2 -3`, then re-reads and hashes every member via `verify_archive()` (lines 45–76). Note: this produces a single `.tar.zst` (>3.6 GiB) which exceeds GitHub's 2 GiB limit and is intended for external hosts.
  - **`--github-only` mode (lines 118–158):** Hard-links each partition's `.img.zst` into `dist/`, enforces `target.stat().st_size < 2 * 1024**3` (line 131–132), builds `nothing-os5-panther-v27-installer.zip` (docs + `vbmeta.img` + `SHA256SUMS`) and verifies ZIP CRC + per-file SHA-256 (lines 138–143), emits `SHA256SUMS.downloads` and `flash.py.sha256`.
  - **Packaging headroom & bug found:** `product.img.zst` is `1,965,301,839` bytes (`~1.83 GiB`), leaving only `~173.7 MiB` below GitHub's `2 GiB` (`2,147,483,648` B) asset cap. Any large addition to `product.img` risks tripping line 131. Also, `--github-only` calls `os.link()` (lines 130, 153) without `OSError` fallback to `shutil.copyfile()` (unlike lines 186–189), so packaging fails if `--candidate`/`--pixel-camera` and `dist/` are on different filesystems.

---

## B. Prerequisites, Firmware Base & Host OS

### Q5. Required Google factory image, bootloader, radio, SHA-256, public availability, and Anti-Rollback (ARB) risk

- **Exact required values ([`FLASHING.md`](../FLASHING.md#L12-L24), [`release.json`](../release.json#L5-L8)):**
  - Build ID: `DP11.260918.006` (Android 17 Beta / QPR3)
  - Factory ZIP URL: `https://dl.google.com/developers/android/cinnamonbun/images/factory/panther_beta-dp11.260918.006-factory-a2f235d7.zip`
  - Factory ZIP SHA-256: `a2f235d773da922fe5f8ee6dea1fbea7f5fb9badc5b3856aa5ca5f20ed7fa278`
  - Bootloader: `cloudripper-17.0-16334835`
  - Baseband/Radio: `g5300q-260818-260901-B-16228442`
- **Public availability:** Verified live on `2026-12-31 UTC` via `curl -sI` returning `HTTP/2 200`, `content-length: 3940203178` (`~3.67 GiB`), `last-modified: Fri, 02 Oct 2026 16:55:00 GMT`. Because Google occasionally rotates beta factory links, keep a local verified copy once downloaded.
- **If Pixel 7 is already on a newer bootloader (Anti-Rollback risk):**
  - [`FLASHING.md`](../FLASHING.md#L26-L27) warns: *"Do not downgrade a newer bootloader to force a match. If this base cannot be installed, this release is not compatible."*
  - Online XDA evidence ([`xdaforums.com/t/4735408`](https://xdaforums.com/t/fyi-the-may-2025-google-pixel-update-includes-an-anti-rollback-bootloader-update.4735408/), [`xdaforums.com/t/4735780`](https://xdaforums.com/t/may-2025-and-newer-beware-of-permanent-bricks-if-you-dont-handle-the-anti-rollback-bootloader-correctly-on-all-pixel-6-6-pro-6a-8-8-pro-8a.4735780/)) shows Pixel 6/8 received bootloader ARB fuses in May 2025 while Pixel 7 was initially excluded—however, newer Android 17 builds on Pixel devices have incremented ARB counters ([`Reddit r/GooglePixel 1yqo0gc`](https://www.reddit.com/r/GooglePixel/comments/1yqo0gc/pixel_9_pro_downgrade_latest_android_17_back_to/)). Whether a post-Oct-2026 `panther` bootloader increments hardware ARB fuses is `UNVERIFIED — requires checking device bootloader fastboot getvar anti-rollback / release notes before any bootloader downgrade`.
  - Additionally, updating or mismatching bootloaders across A/B slots without matching the inactive slot can brick on slot switch. **Policy: Never force-downgrade a newer bootloader.** Check `fastboot getvar version-bootloader` first; if newer than `cloudripper-17.0-16334835`, stop and evaluate rebasing `release.json`/compatibility instead of downgrading bootloader.

### Q6. Why does `flash.py` pin Google Platform Tools 34.0.5 instead of the latest version?

- [`flash.py`](../flash.py#L265-L267) and [`FLASHING.md`](../FLASHING.md#L62-L63) specifically pin **`platform-tools_r34.0.5`** (October 2023) rather than `35.x`/`36.x`/`37.x`, noting: *"That fastboot version was used on the development phone; newer fastboot caused USB failures"* (`# Use the version used for this port, avoiding the observed fastboot 37 USB failures`). Large sparse `-S 16M` transfers over USB in `fastbootd` (such as the 3.71 GiB `product.img`) have suffered USB timeout/libusb regressions in later Platform Tools builds.

### Q7. Host OS compatibility audit (macOS, Linux, Windows)

| Host OS / Arch | Current `flash.py` Support | Exact Code Evidence & Gaps |
| :--- | :--- | :--- |
| **Linux x86_64** | **Supported (Primary)** | [`platform_tools()`](../flash.py#L259-L279) downloads `platform-tools_r34.0.5-linux.zip`, `chmod +x`es `fastboot`, `adb`, `mke2fs`, `make_f2fs`, `make_f2fs_casefold`. Requires distro `udev` rules for Google VID `18d1` (bootloader & `fastbootd` interfaces). `zstandard_module()` ([L282-309](../flash.py#L282-L309)) fetches `pip==25.3` wheel + `zstandard==0.25.0` binary wheel from PyPI (fails if offline or on a Python ABI lacking a `zstandard==0.25.0` wheel). |
| **Linux ARM64** | **Blocked** | [`flash.py` L262-263](../flash.py#L262-L263) rejects `platform.machine()` not in `("amd64", "x86_64")`. |
| **macOS (Intel & Apple Silicon)** | **Blocked** | [`flash.py` L260-263](../flash.py#L260-L263) explicitly rejects `Darwin` (`"Automatic setup supports Windows and Linux"`) and `arm64`. Note: `https://dl.google.com/android/repository/platform-tools_r34.0.5-darwin.zip` was verified live (`HTTP/2 200`), so adding macOS support is straightforward if `FASTBOOT` or `darwin` zip + `xattr -dr com.apple.quarantine` handling is added. |
| **Windows x86_64** | **Implemented, Untested** | [`README.md`](../README.md#L14-L17) and [`FLASHING.md`](../FLASHING.md#L40-L43,L110-L111) note Windows has never been tested on real hardware. **Specific Windows risks:** (1) [`FLASHING.md` L40-42](../FLASHING.md#L40-L42): Google USB Driver must be bound in Device Manager for **both** bootloader `fastboot` and userspace `fastbootd` (which re-enumerates as a different USB device after `fastboot reboot fastboot`, often failing `fb.expect("is-userspace", "yes")` at L164 if the driver isn't installed for the `fastbootd` interface); (2) `pip install` into `.tools/python` can hit Windows path/permission issues if run from a protected or long path; (3) `platform_tools` uses `fastboot.exe` / `adb.exe`, which works, and `extract_zip` rejects backslashes (`L245`), which is safe. |

---

## C. Flashing Mechanics & Failure Modes

### Q8. Line-by-line trace of `flash.py` pre-flight checks & missing safety checks

**Trace of [`flash.py`](../flash.py):**
1. **CLI & Manifest ([L403-417](../flash.py#L403-L417)):** Parses mutually exclusive modes (`--verify-only`, `--check`, `--install`, `--update`, `--download-only`). Calls `load_release(root)` ([L65-77](../flash.py#L65-L77)) validating `device == "panther"`, `slot == "a"`, exact 4 `PARTITIONS`, filename-to-partition alignment, `size > 0`, and 64-hex SHA-256.
2. **Download & Extract ([L312-359](../flash.py#L312-L359)):** `prepare_images()` skips already-verified images, fails fast if a file exists with wrong hash/size (L320–321), checks free disk space (`needed + 256 MiB`, L325), downloads `.img.zst` and `installer.zip` with HTTP `Range` resume + SHA-256 checks, streams decompression with size guard (`written > image["size"]`, L350), and checks output SHA-256.
3. **Device Discovery ([L361-400](../flash.py#L361-L400)):** `choose_serial()` checks `fastboot devices`. If none in fastboot, checks `adb devices` for 1 authorized device (or matching serial), verifies `getprop ro.product.vendor.device == panther`, **runs `adb reboot bootloader`**, and polls `fastboot devices` for 90s.
4. **`check_device()` ([L123-131](../flash.py#L123-L131)):** Asserts 6 `fastboot getvar` values: `product == panther`, `version-bootloader == cloudripper-17.0-16334835`, `version-baseband == g5300q-260818-260901-B-16228442`, `current-slot == a`, `unlocked == yes`, `snapshot-update-status == none`.
5. **`install()` ([L150-181](../flash.py#L150-L181)):**
   - Re-runs `check_device()`, requires `is-userspace == no` (bootloader fastboot, not `fastbootd`), requires `sys.stdin.isatty()`, requires exact typed confirmation (`ERASE panther DP11.260918.006` or `UPDATE panther DP11.260918.006`).
   - Reboots to `fastbootd` (`reboot fastboot`), asserts `is-userspace == yes`, re-runs `check_device()`.
   - Plans `resize_plan()` (shrink before grow), runs `resize-logical-partition` on `system_a`, `system_ext_a`, `product_a`, then flashes each with `-S 16M` (600s timeout).
   - Reboots to `bootloader`, re-runs `check_device()`, flashes `vbmeta_a` with `--disable-verity --disable-verification`.
   - If `clean=True`: runs `fastboot -w` (180s timeout). Then `fastboot set_active a` and `fastboot reboot`.

**Missing Safety Checks & Silent/Subtle Failure Modes:**
1. **No battery level check (`battery-level` / `battery-soc-ok`):** Flashing ~6.8 GiB of dynamic partitions over USB with a low battery risks power loss mid-`super` resize/flash.
2. **No `super` capacity pre-check:** `resize_plan()` never reads `super` total capacity or `_b` partition sizes before starting to shrink/grow `_a` partitions.
3. **No Slot B lifeline verification:** Never checks `slot-successful:b` or `slot-unbootable:b` to warn if Slot B isn't a valid fallback.
4. **`--update` can be run on stock Android 17:** Stock `DP11.260918.006` passes all 6 `check_device()` checks! Running `--update` on stock skips `-w` (`userdata` wipe), producing a corrupted/unbootable `/data` state.
5. **`--check` side effects & inefficiency:** `flash.py --check` runs `prepare_images()` (downloading ~3.7 GiB!) before touching USB, and `choose_serial()` will reboot a booted phone into the bootloader just for `--check`.
6. **Recovery deadlock on retry in `fastbootd`:** If USB drops during `fastbootd` flashing, the phone sits in `fastbootd` (`is-userspace == yes`). Re-running `flash.py` immediately fails at L152 (`"Start in bootloader fastboot, not fastbootd"`) unless the user manually selects "Reboot to bootloader".
7. **Unverified `platform-tools` ZIP & PyPI downloads:** `download()` for `platform-tools_r34.0.5-*.zip` (L270) passes `sha256=None, size=None` (no integrity pin!). `zstandard_module()` fetches PyPI JSON dynamically without pinning `pip` or `zstandard` hashes.
8. **`release.json` vs hardcoded `COMPRESSED`/`DOWNLOADS` split-brain:** Overriding `release.json` locally while keeping `flash.py`'s hardcoded `COMPRESSED` dictionary causes silent version mismatch.

### Q9. How does `flash.py` handle `super` dynamic partition resizing, insufficient space, and mid-flash USB drops?

- **Resizing mechanics ([L134-147, 167-168](../flash.py#L134-L147)):** `resize_plan()` queries `partition-size:<part>` for `system_a`, `system_ext_a`, and `product_a`, validates hex format `0x...`, and emits `(shrink list) + (grow list)` before issuing any `resize-logical-partition`. Note: `system_a` (`1,879,175,168` B) + `system_ext_a` (`1,436,680,192` B) + `product_a` (`3,985,092,608` B) = **`7,300,947,968` bytes (`~6.80 GiB`)**. (Exact total `super` size and `vendor_a`/`vendor_dlkm_a`/Slot B sizes on `panther` `DP11.260918.006` are `UNVERIFIED — requires running fastboot getvar all in fastbootd on panther`.)
- **Causes of insufficient-space failure:**
  1. Leftover OTA `-cow` snapshots (`FLASHING.md` L9–10; partially mitigated by `snapshot-update-status == none`).
  2. Oversized Slot B dynamic partitions consuming `super` extents if the user previously ran an oversized ROM on Slot B instead of a full factory wipe.
  3. Notice [`flash.py` L166](../flash.py#L166) intentionally *never* runs `delete-logical-partition` on Slot B or other partitions, so if space is exhausted, the user must re-flash the stock factory image (`FLASHING.md` L80–81).
- **Mid-flash USB drop:** If USB drops during `resize-logical-partition` or `flash` of `system_a`/`system_ext_a`/`product_a`, `subprocess.run()` raises `RuntimeError` or `TimeoutExpired`. Execution aborts *before* `vbmeta_a`, `-w`, `set_active a`, and `reboot` (verified by `test_transfer_failure_stops_before_wipe_and_final_reboot`). Slot B remains untouched, and the user can either recover by rebooting to bootloader and retrying or switching to Slot B (`fastboot --set-active=b`).

### Q10. What does `tests/test_flash.py` cover, and what critical paths are untested?

- **Covered (10 tests in [`tests/test_flash.py`](../tests/test_flash.py#L45-L140)):**
  - `check_device` rejecting wrong `product`, locked bootloader, `current-slot=b`, `snapshot-update-status=merging`, wrong `bootloader`, wrong `baseband` before any device mutation.
  - Interactive confirmation mismatch aborting before reboot/writes.
  - Clean install partition set (`PARTITIONS`), `-S 16M` sparse flag, `--disable-verification`, `-w` ordering after `vbmeta_a`, final `reboot`.
  - `--update` omitting `-w`, `erase`, and `delete-logical-partition`.
  - Mid-transfer failure halting before `-w`, `vbmeta_a`, and `reboot`.
  - All `partition-size:*` validated before any `resize-logical-partition`, and `shrink` ordered before `grow`.
  - Corrupt same-size image rejection in `verify_images()`.
  - `--verify-only` never instantiating `Fastboot`.
  - Path traversal (`../system.img`) rejection in `load_release()`.
- **Completely Untested Paths:**
  - `download()` (HTTP 206 resume, 416 reset, oversized stream abort, SHA-256 mismatch, retry loop).
  - `extract_zip()` (zip-slip, backslash paths, symlink rejection).
  - `platform_tools()` (OS/arch rejections, `FASTBOOT` override, Linux `chmod`).
  - `zstandard_module()` & `prepare_images()` (free-space guard, `.zst` streaming decompression & size cap).
  - `choose_serial()` (multiple fastboot devices, ADB→bootloader reboot, non-`panther` ADB rejection).
  - `Fastboot` wrapper (`getvar` `(bootloader) ` parsing, non-zero exit handling, timeout handling).
  - `install()` edge cases: non-TTY (`isatty() == False`), starting in `fastbootd` (`is-userspace == yes`), failure during `vbmeta_a` or `-w`, CLI argument routing for `--check` / `--download-only` / `--update`.
  - [`tools/package_release.py`](../tools/package_release.py): **0% test coverage** (zero tests exist).

---

## D. External Research Summary (GitHub, Reddit, XDA)

1. **Upstream GitHub (`riffifi/nothing-os5-pixel7`):**
   - Only 1 release (`v27`, published `2026-10-22`, pre-release), 9 stars, 1 fork (`shuknuk/nothing-os5-pixel7`), 1 open issue (`#1`: `[Request] Adapt for the 7 Pro`, no bug reports filed on GitHub).
   - `v27` release notes confirm: booted on **one** Pixel 7 with SELinux `Enforcing`; clean install on a second phone and Windows downloader/flasher are **untested**.
2. **Reddit (`r/pixel_phones`, `2026-10-22`, [`comments/1xc40qh`](https://www.reddit.com/r/pixel_phones/comments/1xc40qh/nothing_os_5_port_for_pixel_7_now_available_for/)):**
   - Author (`u/Aboba404`) confirmed: *"you need to install Android 17 release DP11.260918.006 before flashing it, I didn't test a clean flash"*, and noted *"minor [bugs] in some of the nothing apps"*.
   - **Critical real-world tester report (`u/FinancialAd2904`):** *"Hi good worked i already installed it It's very stable **But battery is not that good at all** So is there an update for that or are you planning on maintaining it?"* — Confirms second-device boot/stability works, while **battery life is a top user-reported pain point**.
3. **Derivative Pixel Ports on XDA & GitHub:**
   - **[`darolands/NothingOS5-raven`](https://github.com/darolands/NothingOS5-raven) ([XDA thread 4814224](https://xdaforums.com/t/port-testers-needed-raven-nothing-os-5-0-android-17-for-pixel-6-pro-v1-alpha.4814224/), Dec 2026):** Adapts `riffifi/nothing-os5-pixel7` v27 to Pixel 6 / 6 Pro (`oriole` / `raven`). Reveals key internals of v27:
     - Build base is Nothing OS 5.0 `C5.0-260924-2115`, SELinux policy version `202604`, `ext4` partitions.
     - Contains `product/etc/vintf/pixel-port-compatibility_matrix.xml.xml` (configured for `gs201`), `system/build.prop` (`ro.product.cpu_info=Google Tensor G2`, `ro.build.nothing.feature.diff.device.panther=0x10000000000000000000000000L`), `pixel-port-adb.rc`, `ShannonIms`, and `NTCamera`.
   - **[`plusminusios/NothingOS-komodo`](https://github.com/plusminusios/NothingOS-komodo) ([XDA thread 4807503](https://xdaforums.com/t/rom-port-komodo-nothingos-5-0-android-17-for-pixel-9-pro-xl.4807503/)):** Ports the same Nothing OS 5.0 `C5.0-260924-2115` base to Pixel 9 Pro XL (`komodo`). Highlights common Nothing OS 5 → Pixel porting issues relevant to `panther`:
     - Bluetooth headphone A2DP offload command mismatch between Nothing's BT stack and Pixel controller (note: `panther` v27 claims BT media audio works, though BT HFP/SCO voice calls are untested/unclaimed).
     - Status bar height / cutout layout mismatch causing clipped top UI / notifications (matches `KNOWN_ISSUES.md` *"A clipped banner can appear sometimes"*).
     - Nothing Camera incompatibility (which `riffifi` partially resolved for `panther` via a modified Nothing Camera).
4. **Nothing OS 5 Battery Context (`r/NothingTech`):**
   - Users on official Nothing OS 5 devices also report elevated idle/background drain (`r/NothingTech/comments/1yweshm`), underscoring the need to audit both Nothing background services/Glyph daemons and Pixel Tensor G2 Power/Thermal HAL behavior on `panther`.
