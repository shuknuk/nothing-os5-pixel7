#!/usr/bin/env python3
"""Download and install Nothing OS 5.0 for Pixel 7 on Linux, macOS, or Windows."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import time
import urllib.request
import urllib.error
import zipfile
import importlib
import http.client
import re
import shutil
import subprocess
import sys

if sys.version_info < (3, 11):
    raise SystemExit("Python 3.11 or newer is required: https://www.python.org/downloads/")

ROOT = Path(__file__).resolve().parent
PARTITIONS = {"system_a", "system_ext_a", "product_a", "vbmeta_a"}
MIN_BATTERY_PERCENT = 50
MIN_BATTERY_MV = 3800

PLATFORM_TOOLS = {
    "Linux": {
        "file": "platform-tools_r34.0.5-linux.zip",
        "size": 6333075,
        "sha256": "362f8f6218af0f4c61e5aaafb8e255a426c7a0ee00127dfab7371775081d3124",
        "arches": ("amd64", "x86_64"),
    },
    "Windows": {
        "file": "platform-tools_r34.0.5-windows.zip",
        "size": 5909544,
        "sha256": "3f8320152704377de150418a3c4c9d07d16d80a6c0d0d8f7289c22c499e33571",
        "arches": ("amd64", "x86_64"),
    },
    "Darwin": {
        "file": "platform-tools_r34.0.5-darwin.zip",
        "size": 11194858,
        "sha256": "b2c9757744a9d01fcc616b893ac6236233caf1bdf2ef384d73371ab68bfc4a43",
        "arches": ("arm64", "x86_64"),
    },
}

REPOSITORY = "shuknuk/nothing-os5-pixel7"
RELEASE_DATA = {'name': 'Nothing OS 5.0 for Pixel 7',
 'version': '28',
 'status': 'experimental',
 'device': 'panther',
 'base_build': 'DP11.260918.006',
 'bootloader': 'cloudripper-17.0-16334835',
 'baseband': 'g5300q-260818-260901-B-16228442',
 'slot': 'a',
 'images': [{'file': 'system.img',
             'partition': 'system_a',
             'size': 1879175168,
             'sha256': '4eaa19073ca1978a1987ba9e1ac3a9a1c726ac6961b59ad7c0bbc7cd6735255f'},
            {'file': 'system_ext.img',
             'partition': 'system_ext_a',
             'size': 1436680192,
             'sha256': '79053029d01ca45f356445b7f68b80eeae7a0df2ac4df7eb8d39d49bced24b0c'},
            {'file': 'product.img',
             'partition': 'product_a',
             'size': 3985092608,
             'sha256': '9a0b49a278b51ca4f559c5b90024003cb0766ac6575252f84f2b372141d414d2'},
            {'file': 'vbmeta.img',
             'partition': 'vbmeta_a',
             'size': 12288,
             'sha256': 'e2816555dd931ba574c86ce33f7208a64117cdf754cc043762b7bf3fc9840a71'}],
 'validation': {'boot': 'verified on one Pixel 7',
                'selinux': 'Enforcing',
                'clean_install': 'v27 verified clean install; v28 verified dirty update over v27',
                'ota': False}}
COMPRESSED = {'system.img.zst': {'sha256': '96709affd9be674797d55157aa9c34817024f2e00b1a5d763ba1aa44e85d5e28',
                    'size': 1002900868},
 'system_ext.img.zst': {'sha256': '16138e67dc3f173ae7f4882033a903298c90efb810baebb5c9d407d301cbf450',
                        'size': 525932027},
 'product.img.zst': {'sha256': 'd7754a77b33e253db4bd29f736e306797918a40393fe2d5ac116c2332738d61a',
                     'size': 1965301839}}
DOWNLOADS = "https://github.com/" + REPOSITORY + "/releases/download/v28/"



def load_release(root=ROOT):
    release = json.loads((root / "release.json").read_text()) if (root / "release.json").exists() else json.loads(json.dumps(RELEASE_DATA))
    if release["device"] != "panther" or release["slot"] != "a":
        raise ValueError("Unsupported release target")
    images = release["images"]
    if len(images) != 4 or {i["partition"] for i in images} != PARTITIONS:
        raise ValueError("Expected system, system_ext, product and vbmeta")
    for image in images:
        if image["file"] != image["partition"].removesuffix("_a") + ".img":
            raise ValueError("Invalid image filename")
        if image["size"] <= 0 or not re.fullmatch(r"[0-9a-f]{64}", image["sha256"]):
            raise ValueError("Invalid image size or checksum")
    return release


def verify_images(release, root=ROOT):
    for image in release["images"]:
        path = root / image["file"]
        if path.stat().st_size != image["size"]:
            raise ValueError(f"Wrong size: {path.name}")
        with path.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if actual != image["sha256"]:
            raise ValueError(f"Checksum mismatch: {path.name}")
        print(f"Verified {path.name}", flush=True)


class Fastboot:
    def __init__(self, serial, executable=None):
        executable = executable or os.environ.get("FASTBOOT", "fastboot")
        if not shutil.which(executable):
            raise ValueError("fastboot is required; set FASTBOOT to its executable path")
        self.command = [executable, "-s", serial]

    def run(self, *args, timeout=60):
        print("fastboot " + " ".join(args), flush=True)
        result = subprocess.run(self.command + list(args), text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=timeout)
        print(result.stdout, end="", flush=True)
        if result.returncode:
            raise RuntimeError(f"fastboot {' '.join(args)} failed")
        return result.stdout

    def getvar(self, name):
        output = self.run("getvar", name)
        for line in output.splitlines():
            line = line.removeprefix("(bootloader) ").strip()
            if line.startswith(name + ": "):
                return line[len(name) + 2:].strip()
        raise ValueError(f"fastboot did not report {name}")

    def try_getvar(self, name):
        try:
            return self.getvar(name)
        except (KeyError, ValueError, RuntimeError):
            return None

    def expect(self, name, expected):
        actual = self.getvar(name)
        if actual != expected:
            raise ValueError(f"{name}: expected {expected}, got {actual}")


def safe_getvar(fb, name):
    if hasattr(fb, "try_getvar"):
        return fb.try_getvar(name)
    try:
        return fb.getvar(name)
    except (KeyError, ValueError, RuntimeError):
        return None


def check_battery(fb, allow_low_battery=False):
    if allow_low_battery:
        return
    soc_ok = safe_getvar(fb, "battery-soc-ok")
    if soc_ok is not None and soc_ok.lower() == "no":
        raise ValueError("Battery state of charge is too low for flashing; charge above 50% first")
    level_raw = safe_getvar(fb, "battery-level")
    if level_raw is not None:
        match = re.fullmatch(r"(\d+)%?", level_raw.strip())
        if match and int(match.group(1)) < MIN_BATTERY_PERCENT:
            raise ValueError(f"Battery level {match.group(1)}% is below {MIN_BATTERY_PERCENT}% safety minimum")
    voltage_raw = safe_getvar(fb, "battery-voltage")
    if voltage_raw is not None:
        match = re.fullmatch(r"(\d+)\s*(?:mV)?", voltage_raw.strip(), re.IGNORECASE)
        if match and int(match.group(1)) < MIN_BATTERY_MV:
            raise ValueError(f"Battery voltage {match.group(1)} mV is below {MIN_BATTERY_MV} mV safety minimum")


def check_slot_b_lifeline(fb):
    unbootable_b = safe_getvar(fb, "slot-unbootable:b")
    successful_b = safe_getvar(fb, "slot-successful:b")
    warnings = []
    if unbootable_b is not None and unbootable_b.lower() == "yes":
        warnings.append("Slot B is marked unbootable (slot-unbootable:b=yes)")
    if successful_b is not None and successful_b.lower() != "yes":
        warnings.append(f"Slot B is not marked successful (slot-successful:b={successful_b})")
    if warnings:
        print("WARNING: " + "; ".join(warnings) + ". Flash stock DP11.260918.006 to Slot B first if you want instant Slot B fallback.", flush=True)
    return warnings


def check_device(fb, release, allow_low_battery=False):
    for name, expected in (
        ("product", release["device"]),
        ("version-bootloader", release["bootloader"]),
        ("version-baseband", release["baseband"]),
        ("current-slot", "a"), ("unlocked", "yes"),
        ("snapshot-update-status", "none"),
    ):
        fb.expect(name, expected)
    check_battery(fb, allow_low_battery=allow_low_battery)
    check_slot_b_lifeline(fb)


def resize_plan(fb, images):
    shrink, grow = [], []
    net_delta = 0
    for image in images:
        if image["partition"] == "vbmeta_a":
            continue
        raw = fb.getvar("partition-size:" + image["partition"])
        if not re.fullmatch(r"0x[0-9a-fA-F]+", raw):
            raise ValueError(f"Invalid partition size: {raw}")
        current = int(raw, 16)
        net_delta += image["size"] - current
        if current > image["size"]:
            shrink.append(image)
        elif current < image["size"]:
            grow.append(image)
    super_raw = safe_getvar(fb, "partition-size:super")
    if super_raw is not None and re.fullmatch(r"0x[0-9a-fA-F]+", super_raw):
        super_bytes = int(super_raw, 16)
        total_port = sum(i["size"] for i in images if i["partition"] != "vbmeta_a")
        if total_port >= super_bytes:
            raise ValueError(f"Port partitions ({total_port} bytes) exceed super size ({super_bytes} bytes)")
    return shrink + grow


def install(fb, release, root, clean, allow_low_battery=False):
    check_device(fb, release, allow_low_battery=allow_low_battery)
    userspace = fb.getvar("is-userspace")
    if userspace not in ("no", "yes"):
        raise ValueError(f"Unexpected fastboot is-userspace state: {userspace}")
    if not sys.stdin.isatty():
        raise ValueError("Run interactively to confirm the base build and data handling")
    action = "ERASE" if clean else "UPDATE"
    expected = f"{action} panther {release['base_build']}"
    if clean:
        print("First installation erases all phone data.")
    else:
        print("Update mode is only for an existing installation of this port.")
        print("WARNING: Running --update over stock Android will cause bootloops due to incompatible /data.")
    print("The exact Google base must already be installed on slot A.")
    if input(f"Type {expected}: ").strip() != expected:
        raise ValueError("Confirmation did not match")
    if userspace == "yes":
        print("Device is currently in fastbootd; rebooting to bootloader first...", flush=True)
        fb.run("reboot", "bootloader")
        fb.expect("is-userspace", "no")
        check_device(fb, release, allow_low_battery=allow_low_battery)
    fb.run("reboot", "fastboot")
    fb.expect("is-userspace", "yes")
    check_device(fb, release, allow_low_battery=allow_low_battery)
    # Read every size first; shrink before growing. Never delete other partitions.
    for image in resize_plan(fb, release["images"]):
        fb.run("resize-logical-partition", image["partition"], str(image["size"]))
    for image in release["images"]:
        if image["partition"] != "vbmeta_a":
            fb.run("-S", "16M", "flash", image["partition"],
                   str(root / image["file"]), timeout=600)
    fb.run("reboot", "bootloader")
    check_device(fb, release, allow_low_battery=allow_low_battery)
    fb.run("--disable-verity", "--disable-verification", "flash", "vbmeta_a",
           str(root / "vbmeta.img"))
    if clean:
        fb.run("-w", timeout=180)
    fb.run("set_active", "a")
    fb.run("reboot")
    print("Flashing complete. Keep the bootloader unlocked.")


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def download(url, path, sha256=None, size=None):
    """Cache completed downloads and resume interrupted HTTP transfers."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and (size is None or path.stat().st_size == size):
        if sha256 is None or file_hash(path) == sha256:
            return path
    partial = path.with_name(path.name + ".part")
    for attempt in range(3):
        offset = partial.stat().st_size if partial.exists() else 0
        headers = {"User-Agent": "Pixel7-ROM-Installer/28"}
        if offset:
            headers["Range"] = f"bytes={offset}-"
        try:
            request = urllib.request.Request(url, headers=headers)
            print(f"Downloading {path.name}" + (f" (resuming at {offset:,} bytes)" if offset else ""), flush=True)
            with urllib.request.urlopen(request, timeout=60) as response:
                resume = offset and response.status == 206
                if resume and not response.headers.get("Content-Range", "").startswith(f"bytes {offset}-"):
                    raise ValueError("Server returned an invalid download range")
                received = offset if resume else 0
                last = time.monotonic()
                with partial.open("ab" if resume else "wb") as output:
                    while chunk := response.read(1024 * 1024):
                        output.write(chunk)
                        received += len(chunk)
                        if size is not None and received > size:
                            raise ValueError(f"Download exceeds expected size: {path.name}")
                        if time.monotonic() - last >= 5:
                            print(f"  {received / 1024**2:,.0f} MiB" +
                                  (f" / {size / 1024**2:,.0f} MiB" if size else ""), flush=True)
                            last = time.monotonic()
            if size is not None and partial.stat().st_size != size:
                raise OSError(f"Incomplete download: {path.name}")
            if sha256 is not None and file_hash(partial) != sha256:
                partial.unlink()
                raise ValueError(f"Download checksum mismatch: {path.name}")
            partial.replace(path)
            return path
        except urllib.error.HTTPError as error:
            if error.code == 416:
                partial.unlink(missing_ok=True)
            elif error.code not in (429, 500, 502, 503, 504):
                raise
            if attempt == 2:
                raise
        except (OSError, urllib.error.URLError, http.client.IncompleteRead):
            if attempt == 2:
                raise
        time.sleep(2)
    raise RuntimeError(f"Could not download {path.name}")


def extract_zip(archive, destination):
    with zipfile.ZipFile(archive) as source:
        for item in source.infolist():
            target = (destination / item.filename).resolve()
            if not target.is_relative_to(destination.resolve()) or "\\" in item.filename:
                raise ValueError("Unsafe path in downloaded ZIP")
            if (item.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError("Symlink in downloaded ZIP")
        source.extractall(destination)


def platform_tools(root):
    override = os.environ.get("FASTBOOT")
    if override:
        executable = shutil.which(override)
        if not executable:
            raise ValueError("FASTBOOT does not point to an executable")
        return executable
    system = platform.system()
    if system not in PLATFORM_TOOLS:
        raise ValueError("Automatic setup supports Linux, macOS, and Windows")
    info = PLATFORM_TOOLS[system]
    machine = platform.machine().lower()
    if machine not in info["arches"]:
        raise ValueError(f"Unsupported architecture {machine} for {system}; set FASTBOOT to a local fastboot executable")
    tools = root / ".tools"
    # Use the version used for this port, avoiding the observed fastboot 37 USB failures.
    archive = tools / info["file"]
    binary = tools / "platform-tools" / ("fastboot.exe" if system == "Windows" else "fastboot")
    if not binary.exists():
        download(f"https://dl.google.com/android/repository/{archive.name}",
                 archive, sha256=info["sha256"], size=info["size"])
        extract_zip(archive, tools)
        if system in ("Linux", "Darwin"):
            for name in ("fastboot", "adb", "mke2fs", "make_f2fs", "make_f2fs_casefold"):
                path = tools / "platform-tools" / name
                if path.exists():
                    path.chmod(path.stat().st_mode | 0o111)
        if system == "Darwin" and shutil.which("xattr"):
            subprocess.run(["xattr", "-dr", "com.apple.quarantine", str(tools / "platform-tools")],
                           capture_output=True, text=True)
    if not binary.exists():
        raise ValueError("Downloaded Platform Tools does not contain fastboot")
    return str(binary)


def zstandard_module(root):
    """Install binary Python dependencies locally, without changing system Python."""
    target = root / ".tools" / "python"
    sys.path.insert(0, str(target))
    try:
        return importlib.import_module("zstandard")
    except ImportError:
        pass
    # Bootstrap pip from its wheel so Linux/macOS do not need pip/venv system packages.
    pip_version = "25.3"
    request = urllib.request.Request(f"https://pypi.org/pypi/pip/{pip_version}/json",
                                     headers={"User-Agent": "Pixel7-ROM-Installer/28"})
    with urllib.request.urlopen(request, timeout=60) as response:
        info = json.load(response)
    wheel = next(item for item in info["urls"] if item["filename"].endswith("py3-none-any.whl"))
    archive = download(wheel["url"], root / ".tools" / wheel["filename"],
                       wheel["digests"]["sha256"], wheel["size"])
    pip_root = root / ".tools" / "pip"
    extract_zip(archive, pip_root)
    print("Installing the local Zstandard decoder...", flush=True)
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(pip_root)
    subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check",
                    "--no-warn-script-location", "--only-binary=:all:", "--no-deps",
                    "--index-url", "https://pypi.org/simple", "--target", str(target),
                    "zstandard==0.25.0"], check=True, env=environment)
    importlib.invalidate_caches()
    return importlib.import_module("zstandard")


def prepare_images(release, root):
    root.mkdir(parents=True, exist_ok=True)
    pending = []
    for image in release["images"]:
        path = root / image["file"]
        if path.exists() and path.stat().st_size == image["size"] and file_hash(path) == image["sha256"]:
            print(f"Verified {path.name}", flush=True)
            continue
        if path.exists():
            raise ValueError(f"Existing image differs: {path}. Remove it to download a fresh copy.")
        pending.append(image)
    if not pending:
        return
    compressed_meta = release.get("compressed")
    downloads_url = release.get("downloads_url")
    if compressed_meta is None:
        if str(release.get("version")) != str(RELEASE_DATA["version"]):
            raise ValueError("Custom release.json requires 'compressed' metadata or pre-extracted verified images")
        compressed_meta = COMPRESSED
        downloads_url = downloads_url or DOWNLOADS
    elif not downloads_url:
        downloads_url = DOWNLOADS
    needed = sum(i["size"] for i in pending)
    needed += sum(compressed_meta[i["file"] + ".zst"]["size"] for i in pending if i["file"] != "vbmeta.img")
    if shutil.disk_usage(root).free < needed + 256 * 1024**2:
        raise ValueError(f"Allow {(needed / 1024**3) + 0.25:.1f} GiB of free space for downloads and images")
    decoder = zstandard_module(root) if any(i["file"] != "vbmeta.img" for i in pending) else None
    for image in pending:
        target = root / image["file"]
        partial = target.with_name(target.name + ".part")
        try:
            if image["file"] == "vbmeta.img":
                zip_name = f"nothing-os5-panther-v{release['version']}-installer.zip"
                archive = download(downloads_url + zip_name, root / ".downloads" / zip_name)
                with zipfile.ZipFile(archive) as source:
                    if source.getinfo("vbmeta.img").file_size != image["size"]:
                        raise ValueError("vbmeta size mismatch in installer ZIP")
                    partial.write_bytes(source.read("vbmeta.img"))
            else:
                name = image["file"] + ".zst"
                metadata = compressed_meta[name]
                archive = download(downloads_url + name, root / ".downloads" / name,
                                   metadata["sha256"], metadata["size"])
                print(f"Extracting {image['file']}...", flush=True)
                written = 0
                with archive.open("rb") as compressed, partial.open("wb") as output:
                    with decoder.ZstdDecompressor().stream_reader(compressed) as source:
                        while chunk := source.read(4 * 1024**2):
                            written += len(chunk)
                            if written > image["size"]:
                                raise ValueError("Decompressed image exceeds expected size")
                            output.write(chunk)
            if partial.stat().st_size != image["size"] or file_hash(partial) != image["sha256"]:
                raise ValueError(f"Image checksum mismatch: {image['file']}")
            partial.replace(target)
            print(f"Verified {target.name}", flush=True)
        finally:
            partial.unlink(missing_ok=True)


def _adb_getprop(adb, serial, prop):
    result = subprocess.run([str(adb), "-s", serial, "shell", "getprop", prop],
                            capture_output=True, text=True, timeout=20, check=True)
    return result.stdout.strip()


def choose_serial(executable, requested=None, allow_adb_reboot=True, require_nothing_os=False):
    result = subprocess.run([executable, "devices"], capture_output=True, text=True, timeout=20, check=True)
    devices = [line.split()[0] for line in result.stdout.splitlines()
               if len(line.split()) >= 2 and line.split()[1] == "fastboot"]
    if not devices:
        adb = Path(executable).with_name("adb.exe" if platform.system() == "Windows" else "adb")
        if not adb.exists():
            found = shutil.which("adb")
            adb = Path(found) if found else adb
        if adb.exists():
            result = subprocess.run([str(adb), "devices"], capture_output=True, text=True,
                                    timeout=20, check=True)
            authorized = [line.split()[0] for line in result.stdout.splitlines()
                          if len(line.split()) == 2 and line.split()[1] == "device"]
            if requested:
                authorized = [serial for serial in authorized if serial == requested]
            if len(authorized) == 1:
                serial = authorized[0]
                if _adb_getprop(adb, serial, "ro.product.vendor.device") != "panther":
                    raise ValueError("The connected Android device is not a Pixel 7")
                if require_nothing_os:
                    nothing_ver = _adb_getprop(adb, serial, "ro.build.nothing.version").lower()
                    display_id = _adb_getprop(adb, serial, "ro.build.display.id").lower()
                    brand = _adb_getprop(adb, serial, "ro.product.system.brand").lower()
                    if "nothing" not in nothing_ver and "nothing" not in brand and not display_id.startswith("c5."):
                        raise ValueError("Connected Pixel 7 does not appear to run Nothing OS; use --install instead of --update (or pass --force-update)")
                if not allow_adb_reboot:
                    raise ValueError("Pixel 7 is booted in Android (ADB); reboot to bootloader fastboot first (`adb reboot bootloader`) before running --check")
                print("Rebooting the Pixel 7 to bootloader fastboot...", flush=True)
                subprocess.run([str(adb), "-s", serial, "reboot", "bootloader"], check=True, timeout=30)
                deadline = time.monotonic() + 90
                while time.monotonic() < deadline:
                    result = subprocess.run([executable, "devices"], capture_output=True,
                                            text=True, timeout=10, check=True)
                    if any(line.split()[:2] == [serial, "fastboot"] for line in result.stdout.splitlines()):
                        return serial
                    time.sleep(1)
    if requested:
        if requested not in devices:
            raise ValueError(f"Device {requested} is not in fastboot. Check its USB connection and driver.")
        return requested
    if len(devices) != 1:
        raise ValueError("Connect exactly one phone in bootloader fastboot, or specify its serial. "
                         "On Windows, install Google's USB driver if it is not detected.")
    return devices[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify-only", action="store_true", help="check images without USB access")
    mode.add_argument("--check", metavar="SERIAL", nargs="?", const="auto", help="check device without downloads or writes")
    mode.add_argument("--install", metavar="SERIAL", nargs="?", const="auto", help="first installation; erases phone data (default)")
    mode.add_argument("--update", metavar="SERIAL", nargs="?", const="auto", help="update this port; preserves phone data")
    mode.add_argument("--download-only", action="store_true", help="download and verify images without USB access")
    parser.add_argument("--directory", type=Path, default=ROOT, help="image/download directory")
    parser.add_argument("--allow-low-battery", action="store_true", help="skip the 50%% battery safety check")
    parser.add_argument("--force-update", action="store_true", help="allow --update without ADB Nothing OS check")
    args = parser.parse_args()
    root = args.directory.resolve()
    release = load_release(root)
    if args.verify_only:
        verify_images(release, root)
        return
    if args.check:
        executable = platform_tools(root)
        requested = None if args.check == "auto" else args.check
        serial = choose_serial(executable, requested, allow_adb_reboot=False)
        fb = Fastboot(serial, executable)
        check_device(fb, release, allow_low_battery=args.allow_low_battery)
        print("Device checks passed. No writes performed.")
        return
    prepare_images(release, root)
    if args.download_only:
        return
    executable = platform_tools(root)
    requested = args.install or args.update
    serial = choose_serial(
        executable,
        None if requested in (None, "auto") else requested,
        allow_adb_reboot=True,
        require_nothing_os=bool(args.update and not args.force_update),
    )
    fb = Fastboot(serial, executable)
    install(fb, release, root, clean=not bool(args.update), allow_low_battery=args.allow_low_battery)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError,
            EOFError, KeyboardInterrupt, ImportError, zipfile.BadZipFile,
            http.client.HTTPException) as error:
        print(f"Stopped: {error}", file=sys.stderr)
        print("If writing had started, leave the phone in fastboot and retry with the same bundle. "
              "Do not boot a partial installation or relock the bootloader.", file=sys.stderr)
        sys.exit(1)
