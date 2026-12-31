#!/usr/bin/env python3
"""Reproducible offline ext4 patcher for Nothing OS 5.0 (panther) battery & SELinux fixes."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]

# ARM64 little-endian: bti c; mov w0, #0; ret
ARM64_RET0_BTI = bytes.fromhex("5f2403d500008052c0035fd6")
# ARM64 little-endian: b +0xd0 (0x1686c -> 0x1693c)
ARM64_B_WAIT_PROP_FALLBACK = bytes.fromhex("34000014")

LIBQTI_PERFD_PATCHES = (
    # _Z13isHalTypeAidlv
    (0x0D4E4, bytes.fromhex("3f2303d5ff0302d1fd7b06a9"), ARM64_RET0_BTI),
    # AIDL vendor.qti.hardware.perf2.IPerf/default connect helper
    (0x0D69C, bytes.fromhex("3f2303d5ffc302d1fd7b08a9"), ARM64_RET0_BTI),
    # HIDL vendor.qti.hardware.perf@2.2::IPerf connect helper
    (0x0E818, bytes.fromhex("3f2303d5ff4302d1fd7b05a9"), ARM64_RET0_BTI),
    # HIDL vendor.qti.hardware.perf@2.3::IPerf connect helper
    (0x13908, bytes.fromhex("3f2303d5ff0303d1fd7b08a9"), ARM64_RET0_BTI),
    # perf_wait_get_prop: skip V2_2::IPerf::getService and return caller default
    (0x1686C, bytes.fromhex("0020681e4d070054"), ARM64_B_WAIT_PROP_FALLBACK + bytes.fromhex("4d070054")),
)

UNUSED_QTI_SYSTEM_PKGS = {
    "com.qualcomm.atfwd",
    "com.qualcomm.qti.telephonyservice",
    "com.qualcomm.qcrilmsgtunnel",
    "com.qualcomm.qti.ims",
    "com.qualcomm.qti.server.wigigapp",
    "com.qualcomm.qti.gsma.services.nfc",
    "com.quicinc.voice.activation",
    "com.qti.xdivert",
    "com.qualcomm.location",
    "vendor.qti.frameworks.utils",
}

UNUSED_QTI_SYSTEM_EXT_PKGS = {
    "com.qualcomm.location",
    "com.qualcomm.qti.workloadclassifier",
}

UNUSED_GLYPH_PKGS = {
    "com.nothing.glyphnotification",
}

PANTHER_GUARD_VOID = """    const-string/jumbo v0, "panther"

    sget-object v1, Landroid/os/Build;->DEVICE:Ljava/lang/String;

    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result v0

    if-eqz v0, :cond_panther_guard

    return-void

    :cond_panther_guard
"""

PANTHER_GUARD_FALSE = """    const-string/jumbo v0, "panther"

    sget-object v1, Landroid/os/Build;->DEVICE:Ljava/lang/String;

    invoke-virtual {v0, v1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result v0

    if-eqz v0, :cond_panther_guard

    const/4 v0, 0x0

    return v0

    :cond_panther_guard
"""


def find_tool(name, search_dirs=()):
    """Locate a required host binary such as debugfs, e2fsck, or apktool."""
    for directory in search_dirs:
        candidate = Path(directory) / name
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    found = shutil.which(name)
    if found:
        return found
    raise ValueError(f"Required tool '{name}' not found on PATH or in {search_dirs}")


def file_sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def patch_libqti_perfd_client(elf_bytes):
    """Short-circuit Qualcomm IPerf AIDL/HIDL probes in libqti-perfd-client_system.so."""
    if len(elf_bytes) < 0x17000 or elf_bytes[:4] != b"\x7fELF":
        raise ValueError("Invalid ELF binary for libqti-perfd-client_system.so")
    if elf_bytes[4] != 2 or struct.unpack_from("<H", elf_bytes, 18)[0] != 0xB7:
        raise ValueError("Expected 64-bit AArch64 ELF binary")
    buf = bytearray(elf_bytes)
    for offset, expected, replacement in LIBQTI_PERFD_PATCHES:
        actual = bytes(buf[offset:offset + len(expected)])
        if actual != expected:
            raise ValueError(
                f"Unexpected bytes at 0x{offset:x}: expected {expected.hex()}, got {actual.hex()}"
            )
        buf[offset:offset + len(replacement)] = replacement
    return bytes(buf)


def _insert_method_guard(smali_text, method_header, guard_body):
    idx = smali_text.find(method_header)
    if idx < 0:
        raise ValueError(f"Method not found: {method_header}")
    locals_match = re.search(r"(^\s*\.locals\s+(\d+)\s*\n)", smali_text[idx:], re.MULTILINE)
    if not locals_match:
        raise ValueError(f".locals directive not found after: {method_header}")
    if int(locals_match.group(2)) < 2:
        raise ValueError(f"Insufficient .locals (< 2) for guard in: {method_header}")
    insert_at = idx + locals_match.end()
    if ":cond_panther_guard" in smali_text[insert_at:insert_at + 400]:
        return smali_text
    return smali_text[:insert_at] + "\n" + guard_body + smali_text[insert_at:]


def patch_activity_record_smali(smali_text):
    """Disable ActivityRecord servicetracker reporting on panther to stop log/alloc storms."""
    return _insert_method_guard(
        smali_text,
        ".method callServiceTrackeronActivityStatechange(Lcom/android/server/wm/ActivityRecord$State;Z)V",
        PANTHER_GUARD_VOID,
    )


def patch_nt_device_policy_engine_smali(smali_text):
    """Skip missing Nothing IStability AIDL lookup in NtDevicePolicyEngine on panther."""
    return _insert_method_guard(
        smali_text,
        ".method private initStabilityAIDL()V",
        PANTHER_GUARD_VOID,
    )


def patch_nt_charge_smali(smali_text):
    """Skip missing Nothing IStability AIDL lookup and retry loop in NtCharge on panther."""
    patched = _insert_method_guard(smali_text, ".method private n0()Z", PANTHER_GUARD_FALSE)
    return _insert_method_guard(patched, ".method private o0(I)V", PANTHER_GUARD_VOID)


def clean_sysconfig_xml(xml_text, drop_packages):
    """Comment out <allow-in-power-save> entries for absent Qualcomm/Glyph packages."""
    out_lines = []
    removed = 0
    pattern = re.compile(r'^([ \t]*)<allow-in-power-save\s+package="([^"]+)"\s*/>\s*$')
    for line in xml_text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        match = pattern.match(stripped)
        if match and match.group(2) in drop_packages:
            indent, pkg = match.group(1), match.group(2)
            newline = line[len(stripped):]
            out_lines.append(f"{indent}<!-- Disabled for panther: {pkg} -->{newline}")
            removed += 1
        else:
            out_lines.append(line)
    return "".join(out_lines), removed


def repack_jar_replace_entries(orig_jar, replacements, out_jar):
    """Replace only updated entries in a JAR while keeping untouched entries byte-for-byte."""
    with zipfile.ZipFile(orig_jar, "r") as src, zipfile.ZipFile(out_jar, "w") as dst:
        seen = set()
        for info in src.infolist():
            new_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
            new_info.compress_type = info.compress_type
            new_info.external_attr = info.external_attr
            if info.filename in replacements:
                new_info.compress_type = zipfile.ZIP_STORED
                dst.writestr(new_info, replacements[info.filename])
                seen.add(info.filename)
            else:
                dst.writestr(new_info, src.read(info.filename))
        missing = set(replacements) - seen
        if missing:
            raise ValueError(f"Replacement entries missing from {orig_jar}: {sorted(missing)}")


def debugfs_read(debugfs, img_path, img_file):
    result = subprocess.run(
        [debugfs, "-R", f"cat {img_file}", str(img_path)],
        capture_output=True, check=True,
    )
    return result.stdout


def debugfs_get_selinux(debugfs, img_path, img_file):
    result = subprocess.run(
        [debugfs, "-R", f"ea_list {img_file}", str(img_path)],
        capture_output=True, text=True, check=True,
    )
    match = re.search(r'security\.selinux\s+\(\d+\)\s+=\s+"([^"]+)"', result.stdout)
    if not match:
        raise ValueError(f"Could not read security.selinux xattr for {img_file}")
    label = match.group(1)
    if label.endswith("\\000"):
        label = label[:-4]
    return label


def debugfs_replace_file(debugfs, img_path, img_file, local_file, mode="0100644"):
    """Replace an ext4 file via debugfs -w while preserving uid=0, gid=0, mode, and SELinux label."""
    label = debugfs_get_selinux(debugfs, img_path, img_file)
    with tempfile.NamedTemporaryFile(delete=False) as tmp:
        tmp.write(label.encode("ascii") + b"\x00")
        ea_path = Path(tmp.name)
    try:
        commands = "\n".join([
            f"rm {img_file}",
            f"write {local_file} {img_file}",
            f"set_inode_field {img_file} uid 0",
            f"set_inode_field {img_file} gid 0",
            f"set_inode_field {img_file} mode {mode}",
            f"ea_set -f {ea_path} {img_file} security.selinux",
        ])
        subprocess.run([debugfs, "-w", str(img_path)], input=commands, text=True, check=True,
                       capture_output=True)
    finally:
        ea_path.unlink(missing_ok=True)
    actual_label = debugfs_get_selinux(debugfs, img_path, img_file)
    if actual_label != label:
        raise ValueError(f"SELinux label mismatch after replace on {img_file}: {actual_label} != {label}")


def rebuild_patched_jar(apktool, jar_path, smali_edits, work_dir, out_jar):
    """Decompile a framework JAR, patch selected smali files, rebuild, and splice modified DEXs."""
    src_dir = work_dir / (jar_path.stem + "_src")
    rebuilt_jar = work_dir / (jar_path.stem + "_rebuilt.jar")
    subprocess.run([apktool, "d", "-f", "--no-res", "-o", str(src_dir), str(jar_path)],
                   check=True, capture_output=True, text=True)
    for rel_path, patch_fn in smali_edits.items():
        target = src_dir / rel_path
        if not target.exists():
            raise ValueError(f"Expected smali file missing: {target}")
        target.write_text(patch_fn(target.read_text()))
    subprocess.run([apktool, "b", str(src_dir), "-o", str(rebuilt_jar)],
                   check=True, capture_output=True, text=True)
    replacements = {}
    with zipfile.ZipFile(rebuilt_jar, "r") as zf:
        for rel_path in smali_edits:
            top = Path(rel_path).parts[0]
            dex_name = "classes.dex" if top == "smali" else f"{top.removeprefix('smali_')}.dex"
            replacements[dex_name] = zf.read(dex_name)
    repack_jar_replace_entries(jar_path, replacements, out_jar)


def run_patch(input_dir, output_dir, e2fsprogs_dir=None, compress=False):
    release = json.loads((ROOT / "release.json").read_text())
    expected_imgs = {i["file"]: i for i in release["images"]}

    search_dirs = [e2fsprogs_dir] if e2fsprogs_dir else ["/opt/homebrew/opt/e2fsprogs/sbin", "/usr/local/opt/e2fsprogs/sbin"]
    debugfs = find_tool("debugfs", search_dirs)
    e2fsck = find_tool("e2fsck", search_dirs)
    apktool = find_tool("apktool")
    zstd = find_tool("zstd") if compress else None

    src_sys = input_dir / "system.img"
    src_ext = input_dir / "system_ext.img"
    for img in (src_sys, src_ext):
        meta = expected_imgs[img.name]
        if not img.exists():
            raise ValueError(f"Missing input image: {img}")
        if img.stat().st_size != meta["size"] or file_sha256(img) != meta["sha256"]:
            raise ValueError(f"Input {img.name} does not match unmodified release.json v{release['version']}")

    output_dir.mkdir(parents=True, exist_ok=True)
    out_sys = output_dir / "system.img"
    out_ext = output_dir / "system_ext.img"
    print(f"Copying source images to {output_dir}...", flush=True)
    shutil.copyfile(src_sys, out_sys)
    shutil.copyfile(src_ext, out_ext)

    with tempfile.TemporaryDirectory(prefix="nos5-patch-") as tmp:
        work = Path(tmp)

        # 1. Patch system_ext.img
        so_orig = work / "libqti-perfd-client_system.so"
        so_orig.write_bytes(debugfs_read(debugfs, out_ext, "lib64/libqti-perfd-client_system.so"))
        so_patched = work / "libqti-perfd-client_system.so.patched"
        so_patched.write_bytes(patch_libqti_perfd_client(so_orig.read_bytes()))
        debugfs_replace_file(debugfs, out_ext, "lib64/libqti-perfd-client_system.so", so_patched)
        print("Patched system_ext: lib64/libqti-perfd-client_system.so", flush=True)

        for rel, drops in (
            ("etc/sysconfig/qti_whitelist_system_ext.xml", UNUSED_QTI_SYSTEM_EXT_PKGS),
            ("etc/sysconfig/com.nothing.glyphnotification.xml", UNUSED_GLYPH_PKGS),
        ):
            xml_text = debugfs_read(debugfs, out_ext, rel).decode("utf-8")
            cleaned, count = clean_sysconfig_xml(xml_text, drops)
            local_xml = work / Path(rel).name
            local_xml.write_text(cleaned)
            debugfs_replace_file(debugfs, out_ext, rel, local_xml)
            print(f"Patched system_ext: {rel} (removed {count} power-save entries)", flush=True)

        # 2. Patch system.img
        qti_xml = debugfs_read(debugfs, out_sys, "system/etc/sysconfig/qti_whitelist.xml").decode("utf-8")
        qti_cleaned, qti_count = clean_sysconfig_xml(qti_xml, UNUSED_QTI_SYSTEM_PKGS)
        local_qti_xml = work / "qti_whitelist.xml"
        local_qti_xml.write_text(qti_cleaned)
        debugfs_replace_file(debugfs, out_sys, "system/etc/sysconfig/qti_whitelist.xml", local_qti_xml)
        print(f"Patched system: system/etc/sysconfig/qti_whitelist.xml (removed {qti_count} power-save entries)", flush=True)

        services_in = work / "services.jar"
        services_in.write_bytes(debugfs_read(debugfs, out_sys, "system/framework/services.jar"))
        services_out = work / "services.jar.patched"
        rebuild_patched_jar(
            apktool,
            services_in,
            {
                "smali_classes3/com/android/server/wm/ActivityRecord.smali": patch_activity_record_smali,
                "smali_classes2/com/android/server/devicepolicy/NtDevicePolicyEngine.smali": patch_nt_device_policy_engine_smali,
            },
            work,
            services_out,
        )
        debugfs_replace_file(debugfs, out_sys, "system/framework/services.jar", services_out)
        print(f"Patched system: system/framework/services.jar ({services_out.stat().st_size:,} bytes)", flush=True)

        nt_in = work / "nt-services.jar"
        nt_in.write_bytes(debugfs_read(debugfs, out_sys, "system/framework/nt-services.jar"))
        nt_out = work / "nt-services.jar.patched"
        rebuild_patched_jar(
            apktool,
            nt_in,
            {"smali/com/android/server/charge/NtCharge.smali": patch_nt_charge_smali},
            work,
            nt_out,
        )
        debugfs_replace_file(debugfs, out_sys, "system/framework/nt-services.jar", nt_out)
        print(f"Patched system: system/framework/nt-services.jar ({nt_out.stat().st_size:,} bytes)", flush=True)

    for img in (out_sys, out_ext):
        subprocess.run([e2fsck, "-n", str(img)], check=True)
        print(f"e2fsck -n OK: {img.name} ({img.stat().st_size:,} bytes, sha256={file_sha256(img)})", flush=True)
        if compress:
            zst_path = img.with_name(img.name + ".zst")
            subprocess.run([zstd, "-T0", "-19", "-f", str(img), "-o", str(zst_path)], check=True)
            if zst_path.stat().st_size >= 2 * 1024**3:
                raise ValueError(f"Compressed archive exceeds 2 GiB GitHub asset limit: {zst_path}")
            print(f"Compressed: {zst_path.name} ({zst_path.stat().st_size:,} bytes, sha256={file_sha256(zst_path)})", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT, help="directory containing verified v27 system.img and system_ext.img")
    parser.add_argument("--output", type=Path, default=ROOT / ".local" / "patched", help="output directory for patched images")
    parser.add_argument("--e2fsprogs", type=Path, help="directory containing debugfs and e2fsck")
    parser.add_argument("--compress", action="store_true", help="also write zstd -19 archives and validate < 2 GiB cap")
    args = parser.parse_args()
    run_patch(args.input.resolve(), args.output.resolve(), e2fsprogs_dir=args.e2fsprogs, compress=args.compress)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"Stopped: {error}", file=sys.stderr)
        sys.exit(1)
