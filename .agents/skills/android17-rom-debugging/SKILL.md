---
name: android17-rom-debugging
description: Use when diagnosing boot issues, crash loops, SELinux avc denials, VINTF/HAL mismatches, battery drain, wakelocks, Doze blockers, or Tensor G2 thermals on a Pixel 7 running Android 17 / Nothing OS 5.0 via read-only ADB.
---

# Android 17 ROM & Battery Debugging (`panther`)

Structured **read-only** ADB diagnostic workflow for Pixel 7 (`panther`, Tensor G2 `gs201`) running Nothing OS 5.0 (`DP11.260918.006` vendor base).

## Pre-Check: Target Device Safely

```sh
adb devices -l
# Always pass -s <SERIAL> if >1 device is attached
adb get-state
```

## Phase 1: Boot, SELinux & Crash-Loop Triage

Run immediately after boot to verify stability and catch silent CPU-burning restart loops:

```sh
# 1. Boot completion, slot, and SELinux mode (must be 1, _a, Enforcing)
adb shell getprop sys.boot_completed
adb shell getprop ro.boot.slot_suffix
adb shell getenforce

# 2. Recent Java & native crashes + tombstones + ANRs
adb logcat -b crash -d -t 150
adb shell ls -la /data/tombstones/ /data/anr/ 2>/dev/null

# 3. Repeating init service respawns & SELinux denial storms in kernel ring buffer
adb shell dmesg | grep -E "init: Service .* exited|restarting|avc: denied" | tail -n 100

# 4. Live process/CPU snapshot (watch for PID churn across two samples)
adb shell top -b -n 2 -d 5 -m 15
adb shell ps -A -o PID,PPID,USER,S,ARGS | grep -E "nothing|glyph|nt_|camera|ims|vendor"
```

### Interpreting Failures
- **Daemon crash-loop:** `init: Service '<name>' exited with status ...` repeating every 5s in `dmesg`, or PID changing between `top` samples. Candidate for disabling/stubbing in `etc/init/*.rc`.
- **SELinux retry storm:** Same `scontext` + `tcontext` + `tclass` repeating rapidly in `avc: denied` logs. Fix missing xattr (`security.selinux`) or add targeted `.cil` rule rather than disabling `Enforcing`.
- **VINTF / HAL mismatch:** `hwservicemanager` / `servicemanager` errors in `logcat -b system` or `lshal` / `dumpsys -l` missing `android.hardware.power` / `thermal` / `biometrics`.

## Phase 2: Battery Drain, Wakelocks, Doze & Thermal Triage

Run after leaving the phone screen-off / idle on battery for 15–30 minutes:

```sh
# 1. Check Doze (DeviceIdle) residency — must transition into IDLE / IDLE_MAINTENANCE
adb shell dumpsys deviceidle get deep
adb shell dumpsys deviceidle get light
adb shell dumpsys deviceidle | head -n 60

# 2. Active partial wakelocks & suspend blockers
adb shell dumpsys power | grep -E "mWakefulness=|mHolding|Wake Locks:|PARTIAL_WAKE_LOCK" -A 20

# 3. Battery drain attribution & screen-off discharge rate
adb shell dumpsys batterystats | grep -E "Statistics since last charge|Screen off discharge|Estimated power use|Wake lock|Top app" -A 20

# 4. Kernel wakeup sources (if readable by shell)
adb shell cat /sys/kernel/debug/wakeup_sources 2>/dev/null | head -n 40

# 5. Tensor G2 thermal zones & Thermal/Power HAL status
adb shell dumpsys thermalservice
adb shell 'for z in /sys/class/thermal/thermal_zone*; do echo "$(cat $z/type 2>/dev/null): $(cat $z/temp 2>/dev/null)"; done'
```

## Phase 3: GMS & Hardware Smoke Checks

```sh
# Verify bundled GMS & Play Store (do NOT flash third-party GApps over OEM port)
adb shell pm list packages com.google
adb shell pm list packages com.android.vending

# Check Wi-Fi, Bluetooth, Telephony/IMS/eSIM, NFC, Fingerprint, Camera
adb shell dumpsys wifi | grep -E "Wi-Fi is|mNetworkInfo" | head -n 10
adb shell dumpsys bluetooth_manager | grep -E "enabled:|state:|A2dp|Headset" | head -n 15
adb shell dumpsys telephony.registry | grep -E "mServiceState|mDataConnectionState|mCallState" | head -n 15
adb shell dumpsys fingerprint | head -n 20
adb shell dumpsys media.camera | grep -E "Number of camera devices|Camera ID" -A 2
```

> **Bundle all logs cleanly into a local scratch folder before proposing any binary patch.** Never apply `adb shell pm disable` or image edits without baseline measurements and a rollback path.
