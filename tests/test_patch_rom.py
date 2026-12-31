import importlib.util
from pathlib import Path
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("patch_rom", ROOT / "tools" / "patch_rom.py")
patch_rom = importlib.util.module_from_spec(spec)
spec.loader.exec_module(patch_rom)


class PatchRomTests(unittest.TestCase):
    def test_patch_libqti_perfd_client_replaces_expected_hal_probes(self):
        buf = bytearray(0x18000)
        buf[:4] = b"\x7fELF"
        buf[4] = 2  # ELFCLASS64
        buf[18] = 0xB7  # EM_AARCH64
        for offset, expected, _ in patch_rom.LIBQTI_PERFD_PATCHES:
            buf[offset:offset + len(expected)] = expected

        patched = patch_rom.patch_libqti_perfd_client(bytes(buf))
        for offset, _, replacement in patch_rom.LIBQTI_PERFD_PATCHES:
            self.assertEqual(patched[offset:offset + len(replacement)], replacement)

    def test_patch_libqti_perfd_client_rejects_mismatched_bytes(self):
        buf = bytearray(0x18000)
        buf[:4] = b"\x7fELF"
        buf[4] = 2
        buf[18] = 0xB7
        with self.assertRaisesRegex(ValueError, "Unexpected bytes"):
            patch_rom.patch_libqti_perfd_client(bytes(buf))

    def test_smali_guards_insert_cleanly_and_are_idempotent(self):
        ar_smali = (
            ".method callServiceTrackeronActivityStatechange(Lcom/android/server/wm/ActivityRecord$State;Z)V\n"
            "    .locals 6\n\n"
            "    new-instance v0, Lfoo;\n"
            "    return-void\n"
            ".end method\n"
        )
        patched_ar = patch_rom.patch_activity_record_smali(ar_smali)
        self.assertIn('const-string/jumbo v0, "panther"', patched_ar)
        self.assertIn("return-void", patched_ar)
        self.assertEqual(patch_rom.patch_activity_record_smali(patched_ar), patched_ar)

        nt_charge_smali = (
            ".method private n0()Z\n"
            "    .locals 4\n\n"
            "    const/4 v0, 0x1\n"
            "    return v0\n"
            ".end method\n\n"
            ".method private o0(I)V\n"
            "    .locals 3\n\n"
            "    return-void\n"
            ".end method\n"
        )
        patched_nc = patch_rom.patch_nt_charge_smali(nt_charge_smali)
        self.assertEqual(patched_nc.count('const-string/jumbo v0, "panther"'), 2)
        self.assertIn("const/4 v0, 0x0", patched_nc)

    def test_clean_sysconfig_xml_comments_only_unused_packages(self):
        xml = (
            "<config>\n"
            '    <allow-in-power-save package="com.qualcomm.atfwd" />\n'
            '    <allow-in-power-save package="com.android.mms" />\n'
            "</config>\n"
        )
        cleaned, count = patch_rom.clean_sysconfig_xml(xml, patch_rom.UNUSED_QTI_SYSTEM_PKGS)
        self.assertEqual(count, 1)
        self.assertIn("<!-- Disabled for panther: com.qualcomm.atfwd -->", cleaned)
        self.assertIn('<allow-in-power-save package="com.android.mms" />', cleaned)

    def test_repack_jar_replace_entries_preserves_stored_and_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "in.jar"
            out = root / "out.jar"
            with zipfile.ZipFile(src, "w") as zf:
                zf.writestr("classes.dex", b"orig1", compress_type=zipfile.ZIP_STORED)
                zf.writestr("classes2.dex", b"orig2", compress_type=zipfile.ZIP_STORED)
                zf.writestr("res.xml", b"<x/>", compress_type=zipfile.ZIP_DEFLATED)

            patch_rom.repack_jar_replace_entries(src, {"classes2.dex": b"patched2"}, out)
            with zipfile.ZipFile(out, "r") as zf:
                self.assertEqual(zf.read("classes.dex"), b"orig1")
                self.assertEqual(zf.read("classes2.dex"), b"patched2")
                self.assertEqual(zf.read("res.xml"), b"<x/>")
                self.assertEqual(zf.getinfo("classes2.dex").compress_type, zipfile.ZIP_STORED)
                self.assertEqual(zf.getinfo("res.xml").compress_type, zipfile.ZIP_DEFLATED)

    def test_patch_brightness_mapping_and_build_prop(self):
        smali = "before\n" + patch_rom.OLD_BACKLIGHT_ARRAY + "\nafter\n"
        patched = patch_rom.patch_brightness_mapping_smali(smali)
        self.assertIn(patch_rom.PIXEL7_BACKLIGHT_ARRAY, patched)
        self.assertEqual(patch_rom.patch_brightness_mapping_smali(patched), patched)

        prop = "ro.build.user=nothing\nro.build.display.id=C5.0-260924-2115\n"
        patched_prop = patch_rom.patch_build_prop(prop)
        self.assertIn("ro.build.user=shuknuk\n", patched_prop)
        self.assertIn("ro.build.display.id=C5.0-260924-2115-v29-shuknuk\n", patched_prop)
        self.assertIn("ro.product.brand_device_name=Pixel 7\n", patched_prop)


if __name__ == "__main__":
    unittest.main()
