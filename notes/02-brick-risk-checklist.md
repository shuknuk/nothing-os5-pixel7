# Phase 3: Anti-Brick Safety Gate & Recovery Playbook

**Device:** Google Pixel 7 (`panther`, Tensor G2 `gs201`)  
**Required Firmware Base:** `DP11.260918.006` (`cloudripper-17.0-16334835` / `g5300q-260818-260901-B-16228442`)  
**Rule #1:** Never execute destructive `fastboot` mutations without verifying Slot B fallback, battery margin, and exact image checksums first.

---

## 1. Hard Brick vs. Soft Brick Map (Tensor G2 `panther`)

| Failure / Action | Brick Class | Why | Recoverable? |
| :--- | :--- | :--- | :--- |
| Flashing a bad/corrupt `system_a`, `system_ext_a`, or `product_a` image | **Soft Brick** | Kernel (`boot_a`/`vendor_boot_a`) and bootloader are untouched; bootloader fastboot and Slot B remain intact. | **Yes** — switch to Slot B (`fastboot --set-active=b`) or reflash Slot A / stock factory image. |
| Flashing `vbmeta_a` with `--disable-verity --disable-verification` (while bootloader stays **unlocked**) | **Expected / Non-Brick** | Standard custom ROM state on unlocked Pixel. | **Yes** — normal operation; re-flash stock `vbmeta` when returning to stock. |
| USB drop mid-flash in `fastbootd` (leaving partial dynamic partitions in Slot A) | **Soft Brick** | `flash.py` aborts before `vbmeta_a`, `-w`, `set_active a`, and `reboot`. Slot B and bootloader still boot. | **Yes** — reboot to bootloader (Vol Down + Power or `fastbootd` menu) and retry or switch to Slot B. |
| Running `flash.py --update` on stock Android 17 (skipping `-w` data wipe) | **Soft Brick (Bootloop)** | Encrypted/incompatible `/data` fails to mount or crashes `system_server`. | **Yes** — `fastboot -w` or flash stock factory image. |
| Flashing **wrong-device** `bootloader` / `bl1` / `bl2` / `abl` / `gsa` / `ldfw` partitions | **HARD BRICK** | Corrupts early Tensor G2 boot chain before USB fastboot initializes (black screen, requires leaked `tensor-usbdl` or board replacement). | **No (practically permanent)** — this repo MUST NEVER touch bootloader/radio/firmware partitions. |
| **Downgrading bootloader** past a hardware Anti-Rollback (ARB) fuse increment | **HARD BRICK** | Tensor hardware fuse check halts boot chain permanently if older signed bootloader is flashed to active slot (or if active slot fails over to an older un-updated inactive slot!). | **No** — never downgrade a newer bootloader (`FLASHING.md` L26). |
| **Relocking the bootloader** (`fastboot flashing lock`) while port or disabled `vbmeta` is installed | **HARD / SEVERE BRICK** | Bootloader enforces AVB key verification; custom images & disabled `vbmeta` fail boot with `Your device is corrupt` and cannot boot or unlock if `OEM unlocking` was disabled. | **Often unrecoverable** without valid bootable stock OS — **NEVER lock bootloader** until pure unmodified stock has booted cleanly. |

---

## 2. Slot B Lifeline Protocol (Pre-Flash Safety Gate)

Before flashing Slot A with `nothing-os5-pixel7` (or any patched image), **Slot B must hold a known-good, booted stock `DP11.260918.006` installation** so a bad Slot A flash can be recovered in 10 seconds without wiping or downloading a factory image.

### Step 1: Verify Stock Base & Slot State (Read-Only)
Boot to bootloader (`adb reboot bootloader`, or hold **Power + Volume Down** from power-off):
```sh
fastboot devices
fastboot getvar product                    # MUST be: panther
fastboot getvar unlocked                   # MUST be: yes
fastboot getvar current-slot               # Expect: a
fastboot getvar version-bootloader         # Expect: cloudripper-17.0-16334835
fastboot getvar version-baseband           # Expect: g5300q-260818-260901-B-16228442
fastboot getvar snapshot-update-status     # MUST be: none
fastboot getvar slot-successful:a          # Expect: yes
fastboot getvar slot-successful:b          # Check whether Slot B is marked bootable!
fastboot getvar slot-unbootable:b          # MUST be: no
fastboot getvar battery-level              # Check battery % (require >= 50%)
```

### Step 2: Ensure Slot B Has Stock `DP11.260918.006`
If `slot-successful:b` is `no` or you flashed `DP11.260918.006` only to Slot A:
1. Flash Google factory image `panther_beta-dp11.260918.006-factory-a2f235d7.zip` (verify SHA-256 `a2f235d773da922fe5f8ee6dea1fbea7f5fb9badc5b3856aa5ca5f20ed7fa278`).
2. Boot stock once to confirm Slot A works, OR flash factory to Slot B (`fastboot --set-active=b` then `flash-all`, boot stock once, then `fastboot --set-active=a` and flash factory to Slot A).
3. Confirm both `slot-successful:a: yes` and `slot-successful:b: yes` before touching Nothing OS.

### Step 3: Instant Soft-Brick Recovery (Slot B Fallback)
If Slot A fails to boot (bootloop, crash, hang) after flashing Nothing OS or a binary patch:
1. Force power off: hold **Power + Volume Down** (or hold **Power** ~15s, then **Power + Volume Down**) to enter bootloader fastboot.
2. Verify connection and switch active slot back to `b`:
   ```sh
   fastboot devices
   fastboot --set-active=b
   fastboot reboot
   ```
   *(Note: If Nothing OS already ran `fastboot -w` or modified `/data` encryption/metadata, Slot B may prompt for a factory reset / `fastboot -w` to boot cleanly, because `userdata` is shared across slots A and B—Slot B guarantees a bootable OS + fastbootd without re-downloading firmware, NOT preserved user data across major OS switches!)*

### Step 4: Full Stock Factory Restore
If both slots or `super` dynamic partition layout need resetting:
1. Extract `panther_beta-dp11.260918.006-factory-a2f235d7.zip` (after checking SHA-256).
2. Boot to bootloader fastboot and run Google's `flash-all.sh` / `flash-all.bat` (wipes data, restores stock `super`, `boot`, `vendor_boot`, `vbmeta`, `bootloader`, `radio`).
3. **Never** run `fastboot flashing lock` until unmodified stock has booted cleanly and you explicitly want to return to locked stock.

---

## 3. Dry-Run Validation Pipeline (Go / No-Go Gate)

Run these steps **in order** before any `flash.py` install/update invocation:

| Gate | Command | Pass Criteria |
| :---: | :--- | :--- |
| **1. Unit Tests** | `python3 -m unittest discover -s tests` | Exit code `0`, all tests `OK`. |
| **2. Download & Extract** | `python3 flash.py --download-only --directory <work_dir>` | All 4 images (`system.img`, `system_ext.img`, `product.img`, `vbmeta.img`) extracted and SHA-256 verified. |
| **3. Offline Re-Verify** | `python3 flash.py --verify-only --directory <work_dir>` | Prints `Verified <file>` for all 4 images; zero USB access. |
| **4. Device Pre-Check** | *(Boot phone manually to bootloader fastboot first)* `python3 flash.py --check --directory <work_dir>` | Prints `Device checks passed. No writes performed.` |
| **5. `super` & Battery Gate** | `fastboot getvar battery-level` & `fastboot reboot fastboot` → `fastboot getvar super-partition-name` / `fastboot getvar partition-size:system_a` (`system_ext_a`, `product_a`, `system_b`, `product_b`) → `fastboot reboot bootloader` | Battery >= 50%, no `-cow` snapshots, sufficient `super` capacity, Slot B untouched. |
| **6. Go / No-Go** | Proceed to `python3 flash.py --install --directory <work_dir>` (clean) or `--update` (ONLY if Slot A already runs this port) | Interactive prompt matches `ERASE panther DP11.260918.006` or `UPDATE panther DP11.260918.006`. |

> **Warning on `flash.py --check`:** In current v27 [`flash.py`](../flash.py#L385,L418), `--check` downloads/extracts images first and will run `adb reboot bootloader` if the phone is booted in Android. Put the phone in bootloader fastboot manually before running `--check`.

---

## 4. Post-Boot Health & Battery Smoke-Test Spec (Read-Only ADB)

Once the phone boots and completes initial setup (enable **USB Debugging** in Developer Options), run this read-only diagnostic checklist before trusting the phone or measuring changes:

### A. Core Boot & SELinux
```sh
adb shell getprop sys.boot_completed          # Expect: 1
adb shell getenforce                          # Expect: Enforcing
adb shell getprop ro.build.display.id         # Verify Nothing OS build ID
adb shell getprop ro.build.fingerprint        # Verify build fingerprint
adb shell getprop ro.boot.slot_suffix         # Expect: _a
```

### B. Crash Loops, Service Respawns & SELinux Denial Storms
```sh
# 1. Recent Java/native crashes
adb logcat -b crash -d -t 100

# 2. Check for tombstones or ANRs
adb shell ls -la /data/tombstones/ /data/anr/ 2>/dev/null

# 3. Kernel log: repeating SELinux avc: denied or init service exit/restart loops
adb shell dmesg | grep -E "avc: denied|init: Service .* exited|restarting" | tail -n 80

# 4. Snapshot top CPU consumers and restarting processes (check PID churn over 10s)
adb shell top -b -n 2 -d 5 -m 15
adb shell ps -A -o PID,PPID,USER,S,NAME | grep -E "nothing|glyph|nt_|camera|ims"
```
**Red Flags:**
- Any daemon changing PID every few seconds (`init: Service ... exited with status ...` in `dmesg`)
- `avc: denied` repeating >5 times/second for the same `scontext`/`tcontext`
- Sustained >10% CPU when screen is off or idle at home screen.

### C. Battery, Wakelocks, Deep Sleep & Thermals
```sh
# 1. Active wakelocks, suspend blockers, and screen/wake state
adb shell dumpsys power | grep -E "mWakefulness=|Wake Locks:|PARTIAL_WAKE_LOCK|DOZE" -A 15

# 2. Doze / Deep Idle state & whitelist
adb shell dumpsys deviceidle | head -n 60
adb shell dumpsys deviceidle get deep
adb shell dumpsys deviceidle get light

# 3. Battery stats summary (since unplug) & top wakelock/drain culprits
adb shell dumpsys batterystats --checkin | head -n 60
adb shell dumpsys batterystats | grep -E "Statistics since last charge|Estimated power use|Wake lock|Top app|Screen off discharge" -A 15

# 4. Kernel wakeup sources (read-only if readable by shell)
adb shell cat /sys/kernel/debug/wakeup_sources 2>/dev/null | head -n 40
adb shell dumpsys battery

# 5. Tensor G2 thermals & thermal HAL state
adb shell dumpsys thermalservice
adb shell 'for z in /sys/class/thermal/thermal_zone*; do echo "$(cat $z/type 2>/dev/null): $(cat $z/temp 2>/dev/null)"; done'
```
*(Note: Use `adb shell dumpsys deviceidle get deep` — read-only — rather than `step` when observing natural Doze entry.)*

### D. GMS, Hardware & Connectivity
```sh
# 1. Bundled Google packages (verify GMS & Play Store presence)
adb shell pm list packages com.google
adb shell pm list packages com.android.vending

# 2. Connectivity & Radios
adb shell dumpsys wifi | grep -E "Wi-Fi is|mNetworkInfo|SSID" | head -n 15
adb shell dumpsys bluetooth_manager | grep -E "enabled:|state:|A2dp|Headset" | head -n 20
adb shell dumpsys telephony.registry | grep -E "mServiceState|mDataConnectionState|mCallState" | head -n 20
adb shell dumpsys nfc | head -n 20

# 3. Sensors, Biometrics & Camera HAL
adb shell dumpsys sensorservice | head -n 30
adb shell dumpsys fingerprint | head -n 25
adb shell dumpsys media.camera | grep -E "Number of camera devices|Camera ID" -A 2
```
