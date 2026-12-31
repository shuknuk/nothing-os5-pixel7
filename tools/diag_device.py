#!/usr/bin/env python3
"""Read-only ADB health, battery, thermal, SELinux, and hardware collector for Pixel 7 (panther)."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys

if sys.version_info < (3, 11):
    raise SystemExit("Python 3.11 or newer is required")

ROOT = Path(__file__).resolve().parents[1]

CHECKS = (
    ("boot_completed", ["shell", "getprop", "sys.boot_completed"]),
    ("selinux_enforce", ["shell", "getenforce"]),
    ("slot_suffix", ["shell", "getprop", "ro.boot.slot_suffix"]),
    ("display_id", ["shell", "getprop", "ro.build.display.id"]),
    ("fingerprint", ["shell", "getprop", "ro.build.fingerprint"]),
    ("vendor_device", ["shell", "getprop", "ro.product.vendor.device"]),
    ("logcat_crash", ["logcat", "-b", "crash", "-d", "-t", "150"]),
    ("tombstones_anr", ["shell", "ls -la /data/tombstones/ /data/anr/ 2>/dev/null || true"]),
    ("dmesg_avc_init", ["shell", "dmesg 2>/dev/null | grep -E 'avc:[[:space:]]+denied|init: Service .* exited|restarting' | tail -n 120 || true"]),
    ("logcat_avc_hal", ["shell", "logcat -b all -d 2>/dev/null | grep -E 'avc:[[:space:]]+denied|Unable to get servicetracker HAL|Perf HAL Service|initStabilityAIDL failed|powerhal-libperfmgr|init: Service .* exited' | tail -n 500 || true"]),
    ("top_cpu", ["shell", "top -b -n 2 -d 3 -m 15"]),
    ("ps_daemons", ["shell", "ps -A -o PID,PPID,USER,S,ARGS | grep -E 'nothing|glyph|nt_|camera|ims|vendor' || true"]),
    ("doze_deep", ["shell", "dumpsys deviceidle get deep"]),
    ("doze_light", ["shell", "dumpsys deviceidle get light"]),
    ("deviceidle", ["shell", "dumpsys deviceidle"]),
    ("power_wakelocks", ["shell", "dumpsys power"]),
    ("batterystats", ["shell", "dumpsys batterystats"]),
    ("battery", ["shell", "dumpsys battery"]),
    ("thermalservice", ["shell", "dumpsys thermalservice"]),
    ("thermal_zones", ["shell", "for z in /sys/class/thermal/thermal_zone*; do echo \"$(cat $z/type 2>/dev/null): $(cat $z/temp 2>/dev/null)\"; done"]),
    ("gms_packages", ["shell", "pm list packages com.google"]),
    ("play_store", ["shell", "pm list packages com.android.vending"]),
    ("wifi", ["shell", "dumpsys wifi"]),
    ("bluetooth", ["shell", "dumpsys bluetooth_manager"]),
    ("telephony", ["shell", "dumpsys telephony.registry"]),
    ("nfc", ["shell", "dumpsys nfc"]),
    ("sensorservice", ["shell", "dumpsys sensorservice"]),
    ("fingerprint_hal", ["shell", "dumpsys fingerprint"]),
    ("camera_hal", ["shell", "dumpsys media.camera"]),
)


def find_adb(root=ROOT):
    override = os.environ.get("ADB")
    if override:
        found = shutil.which(override)
        if not found:
            raise ValueError("ADB does not point to an executable")
        return found
    name = "adb.exe" if platform.system() == "Windows" else "adb"
    local = root / ".tools" / "platform-tools" / name
    if local.exists():
        return str(local)
    found = shutil.which("adb")
    if found:
        return found
    raise ValueError("adb not found; run flash.py --check or install Platform Tools / set ADB")


def choose_adb_serial(adb_exec, requested=None):
    result = subprocess.run([adb_exec, "devices"], capture_output=True, text=True, timeout=20, check=True)
    authorized = [
        line.split()[0] for line in result.stdout.splitlines()
        if len(line.split()) == 2 and line.split()[1] == "device"
    ]
    if requested:
        if requested not in authorized:
            raise ValueError(f"ADB device {requested} is not connected/authorized")
        return requested
    if len(authorized) != 1:
        raise ValueError("Connect exactly one authorized ADB device or pass --serial")
    return authorized[0]


def redact_sensitive(text, serial):
    if serial:
        text = text.replace(serial, "<SERIAL>")
    text = re.sub(r"([0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}", "<MAC>", text)
    text = re.sub(r"(SSID:\s*\")[^\"]+(\")", r"\1<SSID>\2", text)
    return text


def summarize_results(results):
    boot = results.get("boot_completed", "").strip()
    enforce = results.get("selinux_enforce", "").strip()
    slot = results.get("slot_suffix", "").strip()
    device = results.get("vendor_device", "").strip()
    doze_deep = results.get("doze_deep", "").strip()
    doze_light = results.get("doze_light", "").strip()

    avc_lines = [
        l for l in results.get("dmesg_avc_init", "").splitlines()
        if re.search(r"avc:\s+denied", l)
    ]
    if not avc_lines:
        avc_lines = [
            l for l in results.get("logcat_avc_hal", "").splitlines()
            if re.search(r"avc:\s+denied", l)
        ]
    avc_counts = Counter()
    respawns = Counter()
    hal_retries = Counter()
    for line in avc_lines:
        match = re.search(r"scontext=(\S+)\s+tcontext=(\S+)\s+tclass=(\S+)", line)
        key = f"{match.group(1)} -> {match.group(2)} ({match.group(3)})" if match else "avc: denied"
        avc_counts[key] += 1
    for line in (results.get("dmesg_avc_init", "") + "\n" + results.get("logcat_avc_hal", "")).splitlines():
        if "adbd service requested" in line:
            continue
        if "init: Service" in line and "exited" in line:
            match = re.search(r"Service '([^']+)'", line)
            respawns[match.group(1) if match else line] += 1
        elif "Unable to get servicetracker HAL" in line:
            hal_retries["servicetracker_hal"] += 1
        elif "Perf HAL Service" in line:
            hal_retries["qti_perf_hal"] += 1
        elif "initStabilityAIDL failed" in line:
            hal_retries["nothing_stability_aidl"] += 1
        elif "powerhal-libperfmgr" in line:
            hal_retries["powerhal_libperfmgr"] += 1

    temps_c = []
    for line in results.get("thermal_zones", "").splitlines():
        if ":" in line:
            _, val = line.split(":", 1)
            val = val.strip()
            if val.lstrip("-").isdigit():
                num = int(val)
                temps_c.append(num / 1000.0 if abs(num) > 200 else float(num))
    if not temps_c:
        in_current_hal = False
        hal_temps = []
        all_service_temps = []
        for line in results.get("thermalservice", "").splitlines():
            if "Current temperatures from HAL:" in line:
                in_current_hal = True
                continue
            if in_current_hal and not line.startswith("\t") and not line.startswith(" "):
                in_current_hal = False
            match = re.search(r"Temperature\{mValue=([0-9.-]+),", line)
            if match:
                val = float(match.group(1))
                all_service_temps.append(val)
                if in_current_hal:
                    hal_temps.append(val)
        temps_c = hal_temps or all_service_temps

    gms_pkgs = [l for l in results.get("gms_packages", "").splitlines() if l.startswith("package:")]
    play_pkgs = [l for l in results.get("play_store", "").splitlines() if l.startswith("package:")]

    summary = [
        f"device={device or '?'} slot={slot or '?'} boot_completed={boot or '?'} selinux={enforce or '?'}",
        f"doze_deep={doze_deep or '?'} doze_light={doze_light or '?'}",
        f"avc_denials_recent={sum(avc_counts.values())} service_exits_recent={sum(respawns.values())} hal_retries_recent={sum(hal_retries.values())}",
        f"gms_packages={len(gms_pkgs)} play_store_present={bool(play_pkgs)}",
        f"max_thermal_c={max(temps_c):.1f}" if temps_c else "max_thermal_c=unknown",
    ]
    if avc_counts:
        top_avc = ", ".join(f"{k} x{v}" for k, v in avc_counts.most_common(3))
        summary.append(f"top_avc: {top_avc}")
    if hal_retries:
        top_hal = ", ".join(f"{k} x{v}" for k, v in hal_retries.most_common(5))
        summary.append(f"hal_retries: {top_hal}")
    if respawns:
        top_resp = ", ".join(f"{k} x{v}" for k, v in respawns.most_common(5))
        summary.append(f"respawning_services: {top_resp}")
    return "\n".join(summary)


def collect(adb_exec, serial, allow_any_device=False):
    results = {}
    for key, cmd in CHECKS:
        proc = subprocess.run([adb_exec, "-s", serial, *cmd],
                              capture_output=True, text=True, timeout=30)
        output = proc.stdout if proc.returncode == 0 else (proc.stdout + "\n" + proc.stderr).strip()
        results[key] = redact_sensitive(output.strip(), serial)
        if key == "vendor_device" and not allow_any_device and results[key] != "panther":
            raise ValueError(f"Expected panther Pixel 7, got '{results[key]}'")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial", help="target ADB serial")
    parser.add_argument("--directory", type=Path, default=ROOT, help="repo/tools root")
    parser.add_argument("--output", type=Path, help="report output path")
    parser.add_argument("--allow-any-device", action="store_true", help="skip panther device check")
    args = parser.parse_args()
    root = args.directory.resolve()
    adb_exec = find_adb(root)
    serial = choose_adb_serial(adb_exec, args.serial)
    results = collect(adb_exec, serial, allow_any_device=args.allow_any_device)
    summary = summarize_results(results)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%SZ")
    out_path = args.output or (root / ".local" / f"diag-{stamp}.txt")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sections = [f"=== SUMMARY ===\n{summary}\n"]
    for key, _ in CHECKS:
        sections.append(f"=== {key} ===\n{results.get(key, '')}\n")
    out_path.write_text("\n".join(sections))
    print(summary)
    print(f"Full read-only diagnostic report saved to: {out_path}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"Stopped: {error}", file=sys.stderr)
        sys.exit(1)
