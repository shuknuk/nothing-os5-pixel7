import importlib.util
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("diag_device", ROOT / "tools" / "diag_device.py")
diag = importlib.util.module_from_spec(spec)
spec.loader.exec_module(diag)


class DiagDeviceTests(unittest.TestCase):
    def test_redact_sensitive_scrubs_serial_mac_ssid(self):
        raw = 'serial=ABC12345 mac=aa:bb:cc:dd:ee:ff SSID: "MyHomeWifi"'
        scrubbed = diag.redact_sensitive(raw, "ABC12345")
        self.assertNotIn("ABC12345", scrubbed)
        self.assertNotIn("aa:bb:cc:dd:ee:ff", scrubbed)
        self.assertNotIn("MyHomeWifi", scrubbed)
        self.assertIn("<SERIAL>", scrubbed)
        self.assertIn("<MAC>", scrubbed)
        self.assertIn('<SSID>', scrubbed)

    def test_summarize_flags_avc_and_respawns_and_temps(self):
        sample = {
            "boot_completed": "1",
            "selinux_enforce": "Enforcing",
            "slot_suffix": "_a",
            "vendor_device": "panther",
            "doze_deep": "IDLE",
            "doze_light": "IDLE",
            "dmesg_avc_init": (
                "audit: avc: denied { read } for scontext=u:r:hal_glyph:s0 tcontext=u:object_r:sysfs:s0 tclass=file\n"
                "audit: avc: denied { read } for scontext=u:r:hal_glyph:s0 tcontext=u:object_r:sysfs:s0 tclass=file\n"
                "init: Service 'glyph_daemon' exited with status 1\n"
            ),
            "thermal_zones": "big-cluster: 42500\nlittle-cluster: 35\n",
            "gms_packages": "package:com.google.android.gms\npackage:com.google.android.gsf\n",
            "play_store": "package:com.android.vending\n",
        }
        summary = diag.summarize_results(sample)
        self.assertIn("selinux=Enforcing", summary)
        self.assertIn("avc_denials_recent=2", summary)
        self.assertIn("service_exits_recent=1", summary)
        self.assertIn("gms_packages=2 play_store_present=True", summary)
        self.assertIn("max_thermal_c=42.5", summary)
        self.assertIn("glyph_daemon x1", summary)

    def test_summarize_falls_back_to_logcat_avc_and_thermalservice(self):
        sample = {
            "boot_completed": "1",
            "selinux_enforce": "Enforcing",
            "slot_suffix": "_a",
            "vendor_device": "panther",
            "doze_deep": "IDLE",
            "doze_light": "IDLE",
            "dmesg_avc_init": "",
            "logcat_avc_hal": (
                "12-30 22:40:00.099  1552  1552 I adbd    : adbd service requested 'shell:logcat | grep init: Service .* exited'\n"
                "12-30 22:40:00.100  2143  2143 W SELinux : avc:  denied  { find } for uid=1000 name=vendor.qti.hardware.perf2.IPerf/default scontext=u:r:system_server:s0 tcontext=u:object_r:default_android_service:s0 tclass=service_manager permissive=0\n"
                "12-30 22:40:00.101  2143  2143 E ActivityTaskManager: Unable to get servicetracker HAL instance\n"
                "12-30 22:40:00.102   663  8293 E powerhal-libperfmgr: Error: shouldn't report duration during pause state.\n"
            ),
            "thermal_zones": ":",
            "thermalservice": (
                "Cached temperatures:\n"
                "\tTemperature{mValue=98.0, mType=0, mName=BIG, mStatus=0}\n"
                "Current temperatures from HAL:\n"
                "\tTemperature{mValue=75.0, mType=0, mName=BIG, mStatus=0}\n"
                "\tTemperature{mValue=37.6, mType=3, mName=VIRTUAL-SKIN, mStatus=0}\n"
                "Current cooling devices from HAL:\n"
            ),
            "gms_packages": "package:com.google.android.gms\n",
            "play_store": "package:com.android.vending\n",
        }
        summary = diag.summarize_results(sample)
        self.assertIn("avc_denials_recent=1", summary)
        self.assertIn("service_exits_recent=0", summary)
        self.assertIn("hal_retries_recent=2", summary)
        self.assertIn("servicetracker_hal x1", summary)
        self.assertIn("powerhal_libperfmgr x1", summary)
        self.assertIn("max_thermal_c=75.0", summary)

    def test_collect_rejects_non_panther_and_never_uses_mutating_commands(self):
        executed = []

        def fake_run(cmd, **kwargs):
            executed.append(cmd)
            out = "cheetah\n" if "ro.product.vendor.device" in cmd else "ok\n"
            return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")

        with patch.object(diag.subprocess, "run", side_effect=fake_run):
            with self.assertRaisesRegex(ValueError, "Expected panther"):
                diag.collect("adb", "SERIAL123")
        for cmd in executed:
            joined = " ".join(cmd)
            self.assertNotIn("reboot", joined)
            self.assertNotIn("deviceidle step", joined)
            self.assertNotIn("pm disable", joined)


if __name__ == "__main__":
    unittest.main()
