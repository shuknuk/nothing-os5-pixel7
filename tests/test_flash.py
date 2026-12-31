import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("flash", ROOT / "flash.py")
flash = importlib.util.module_from_spec(spec)
spec.loader.exec_module(flash)


class Device:
    def __init__(self, release, overrides=None, fail=None):
        self.values = {
            "product": "panther", "version-bootloader": release["bootloader"],
            "version-baseband": release["baseband"], "current-slot": "a",
            "unlocked": "yes", "snapshot-update-status": "none", "is-userspace": "no",
            "battery-level": "85", "battery-soc-ok": "yes",
            "slot-successful:b": "yes", "slot-unbootable:b": "no",
        }
        for image in release["images"]:
            self.values["partition-size:" + image["partition"]] = hex(image["size"])
        self.values.update(overrides or {})
        self.calls = []
        self.fail = fail

    def getvar(self, name):
        return self.values[name]

    def expect(self, name, expected):
        if self.getvar(name) != expected:
            raise ValueError(name)

    def run(self, *args, timeout=60):
        self.calls.append(args)
        if self.fail and self.fail in args:
            raise RuntimeError("simulated USB failure")
        if args == ("reboot", "fastboot"):
            self.values["is-userspace"] = "yes"
        if args == ("reboot", "bootloader"):
            self.values["is-userspace"] = "no"


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.release = flash.load_release(ROOT)

    def install(self, device, clean=True, allow_low_battery=False):
        word = "ERASE" if clean else "UPDATE"
        with patch.object(flash.sys.stdin, "isatty", return_value=True), \
             patch("builtins.input", return_value=f"{word} panther {self.release['base_build']}"):
            flash.install(device, self.release, ROOT, clean, allow_low_battery=allow_low_battery)

    def test_incompatible_devices_rejected_before_any_mutation(self):
        for field, value in (("product", "cheetah"), ("unlocked", "no"),
                             ("current-slot", "b"), ("snapshot-update-status", "merging"),
                             ("version-bootloader", "newer"), ("version-baseband", "wrong"),
                             ("battery-level", "25"), ("battery-soc-ok", "no"),
                             ("battery-voltage", "3500")):
            with self.subTest(field=field):
                device = Device(self.release, {field: value})
                with self.assertRaises(ValueError):
                    self.install(device)
                self.assertEqual(device.calls, [])

    def test_low_battery_can_be_explicitly_overridden(self):
        device = Device(self.release, {"battery-level": "25"})
        self.install(device, allow_low_battery=True)
        self.assertEqual(device.calls[-1], ("reboot",))

    def test_confirmation_rejected_before_reboot_or_writes(self):
        device = Device(self.release)
        with patch.object(flash.sys.stdin, "isatty", return_value=True), \
             patch("builtins.input", return_value="no"):
            with self.assertRaises(ValueError):
                flash.install(device, self.release, ROOT, True)
        self.assertEqual(device.calls, [])

    def test_non_tty_rejected_before_writes(self):
        device = Device(self.release)
        with patch.object(flash.sys.stdin, "isatty", return_value=False):
            with self.assertRaisesRegex(ValueError, "interactively"):
                flash.install(device, self.release, ROOT, True)
        self.assertEqual(device.calls, [])

    def test_fastbootd_retry_reboots_to_bootloader_after_confirmation(self):
        device = Device(self.release, {"is-userspace": "yes"})
        self.install(device)
        self.assertEqual(device.calls[0], ("reboot", "bootloader"))
        self.assertEqual(device.calls[1], ("reboot", "fastboot"))

    def test_clean_install_writes_only_allowed_partitions_and_then_wipes(self):
        device = Device(self.release)
        self.install(device)
        writes = [c for c in device.calls if "flash" in c]
        partitions = [c[c.index("flash") + 1] for c in writes]
        self.assertEqual(set(partitions), flash.PARTITIONS)
        self.assertEqual(len(partitions), 4)
        for call in writes[:3]:
            self.assertEqual(call[:2], ("-S", "16M"))
        self.assertIn("--disable-verification", writes[-1])
        self.assertGreater(device.calls.index(("-w",)), device.calls.index(writes[-1]))
        self.assertEqual(device.calls[-1], ("reboot",))

    def test_update_does_not_wipe_or_delete_partitions(self):
        device = Device(self.release)
        self.install(device, clean=False)
        self.assertFalse(any("-w" in c or "erase" in c or "delete-logical-partition" in c
                             for c in device.calls))

    def test_transfer_failure_stops_before_wipe_and_final_reboot(self):
        device = Device(self.release, fail="system_ext_a")
        with self.assertRaises(RuntimeError):
            self.install(device)
        self.assertNotIn(("-w",), device.calls)
        self.assertNotIn(("reboot",), device.calls)
        self.assertFalse(any("vbmeta_a" in c for c in device.calls))

    def test_all_sizes_validated_before_any_resize(self):
        device = Device(self.release, {"partition-size:product_a": "invalid"})
        with self.assertRaises(ValueError):
            self.install(device)
        self.assertFalse(any("resize-logical-partition" in c for c in device.calls))

    def test_super_size_overflow_rejected_before_resize(self):
        device = Device(self.release, {"partition-size:super": hex(1024**3)})
        with self.assertRaisesRegex(ValueError, "exceed super size"):
            self.install(device)
        self.assertFalse(any("resize-logical-partition" in c for c in device.calls))

    def test_resize_frees_space_before_growing(self):
        images = self.release["images"]
        device = Device(self.release, {
            "partition-size:system_a": hex(images[0]["size"] - 4096),
            "partition-size:product_a": hex(images[2]["size"] + 4096),
        })
        self.install(device)
        resizes = [c[1] for c in device.calls if c[0] == "resize-logical-partition"]
        self.assertEqual(resizes, ["product_a", "system_a"])

    def test_corrupt_same_size_image_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / "system.img").write_bytes(b"bad")
            release = {"images": [{"file": "system.img", "size": 3,
                                   "sha256": hashlib.sha256(b"yes").hexdigest()}]}
            with self.assertRaisesRegex(ValueError, "Checksum mismatch"):
                flash.verify_images(release, path)

    def test_verify_only_never_constructs_a_usb_client(self):
        with patch.object(flash.sys, "argv", ["flash.py", "--verify-only"]), \
             patch.object(flash, "verify_images"), patch.object(flash, "Fastboot") as usb:
            flash.main()
        usb.assert_not_called()

    def test_check_mode_skips_prepare_images_and_disallows_adb_reboot(self):
        mock_fb = Device(self.release)
        with patch.object(flash.sys, "argv", ["flash.py", "--check"]), \
             patch.object(flash, "prepare_images") as prep, \
             patch.object(flash, "platform_tools", return_value="fastboot"), \
             patch.object(flash, "choose_serial", return_value="SER123") as chooser, \
             patch.object(flash, "Fastboot", return_value=mock_fb):
            flash.main()
        prep.assert_not_called()
        chooser.assert_called_once_with("fastboot", None, allow_adb_reboot=False)

    def test_path_traversal_manifest_rejected(self):
        release = copy.deepcopy(self.release)
        release["images"][0]["file"] = "../system.img"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "release.json").write_text(json.dumps(release))
            with self.assertRaises(ValueError):
                flash.load_release(root)

    def test_extract_zip_rejects_traversal_and_symlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bad_zip = root / "bad.zip"
            with zipfile.ZipFile(bad_zip, "w") as zf:
                zf.writestr("../evil.txt", "nope")
            with self.assertRaisesRegex(ValueError, "Unsafe path"):
                flash.extract_zip(bad_zip, root / "out")

            sym_zip = root / "sym.zip"
            with zipfile.ZipFile(sym_zip, "w") as zf:
                info = zipfile.ZipInfo("link")
                info.external_attr = 0o120777 << 16
                zf.writestr(info, "/etc/passwd")
            with self.assertRaisesRegex(ValueError, "Symlink"):
                flash.extract_zip(sym_zip, root / "out2")

    def test_platform_tools_supports_darwin_arm64_and_pins_checksum(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def fake_download(url, archive, sha256=None, size=None):
                self.assertEqual(sha256, flash.PLATFORM_TOOLS["Darwin"]["sha256"])
                self.assertEqual(size, flash.PLATFORM_TOOLS["Darwin"]["size"])
                archive.parent.mkdir(parents=True, exist_ok=True)
                with zipfile.ZipFile(archive, "w") as zf:
                    zf.writestr("platform-tools/fastboot", "#!/bin/sh\n")
                    zf.writestr("platform-tools/adb", "#!/bin/sh\n")
                return archive

            with patch.dict(flash.os.environ, {}, clear=False), \
                 patch.object(flash.platform, "system", return_value="Darwin"), \
                 patch.object(flash.platform, "machine", return_value="arm64"), \
                 patch.object(flash, "download", side_effect=fake_download), \
                 patch.object(flash.shutil, "which", return_value=None):
                flash.os.environ.pop("FASTBOOT", None)
                binary = flash.platform_tools(root)
            self.assertTrue(binary.endswith("platform-tools/fastboot"))

    def test_choose_serial_blocks_update_on_non_nothing_os_via_adb(self):
        def fake_run(cmd, **kwargs):
            if cmd[:2] == ["fastboot", "devices"]:
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
            if cmd[1:] == ["devices"]:
                return subprocess.CompletedProcess(cmd, 0, stdout="SER1\tdevice\n", stderr="")
            if "ro.product.vendor.device" in cmd:
                return subprocess.CompletedProcess(cmd, 0, stdout="panther\n", stderr="")
            if "ro.build.nothing.version" in cmd:
                return subprocess.CompletedProcess(cmd, 0, stdout="\n", stderr="")
            if "ro.product.system.brand" in cmd:
                return subprocess.CompletedProcess(cmd, 0, stdout="google\n", stderr="")
            if "ro.build.display.id" in cmd:
                return subprocess.CompletedProcess(cmd, 0, stdout="DP11.260918.006\n", stderr="")
            raise AssertionError(f"Unexpected cmd: {cmd}")

        with patch.object(flash.Path, "exists", return_value=True), \
             patch.object(flash.subprocess, "run", side_effect=fake_run):
            with self.assertRaisesRegex(ValueError, "does not appear to run Nothing OS"):
                flash.choose_serial("fastboot", allow_adb_reboot=True, require_nothing_os=True)

    def test_fastboot_getvar_parses_bootloader_prefix(self):
        with patch.object(flash.shutil, "which", return_value="/usr/bin/fastboot"), \
             patch.object(flash.subprocess, "run", return_value=subprocess.CompletedProcess(
                 [], 0, stdout="(bootloader) product: panther\nFinished.\n", stderr=""
             )):
            fb = flash.Fastboot("SER1")
            self.assertEqual(fb.getvar("product"), "panther")

    def test_download_rejects_checksum_mismatch_and_cleans_partial(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "file.bin"
            payload = b"hello world"

            class FakeResp(io.BytesIO):
                status = 200
                headers = {}
                def __enter__(self): return self
                def __exit__(self, *a): pass

            with patch.object(flash.urllib.request, "urlopen", return_value=FakeResp(payload)):
                with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                    flash.download("https://example.com/file.bin", target, sha256="0" * 64, size=len(payload))
            self.assertFalse(target.exists())
            self.assertFalse(target.with_name("file.bin.part").exists())


if __name__ == "__main__":
    unittest.main()
