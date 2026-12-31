import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("package_release", ROOT / "tools" / "package_release.py")
pkg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pkg)


class PackageReleaseTests(unittest.TestCase):
    def test_rejects_unverified_or_permissive_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cand = tmp_path / "cand.json"
            vbmeta = tmp_path / "vbmeta.img"
            vbmeta.write_bytes(b"0" * 12288)
            version = json.loads((ROOT / "release.json").read_text())["version"]
            cand.write_text(json.dumps({
                "revision": version,
                "runtime_boot_verified": False,
                "runtime_selinux": "Permissive",
                "images": [],
            }))
            with patch.object(sys, "argv", ["package_release.py", "--candidate", str(cand), "--vbmeta", str(vbmeta)]):
                with self.assertRaisesRegex(ValueError, "SELinux enforcing"):
                    pkg.main()

    def test_github_only_enforces_2gib_limit_and_falls_back_when_os_link_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            repo_root = tmp_path / "repo"
            repo_root.mkdir()
            for name in ("README.md", "FLASHING.md", "KNOWN_ISSUES.md", "flash.py"):
                (repo_root / name).write_text("doc")
            vb_bytes = b"V" * 12288
            vb_sha = hashlib.sha256(vb_bytes).hexdigest()
            vbmeta = tmp_path / "vbmeta.img"
            vbmeta.write_bytes(vb_bytes)

            imgs = {}
            release_images = []
            cand_images = []
            for part in ("system", "system_ext", "product"):
                raw = (part.encode() * 16)[:64]
                zst = b"ZST" + part.encode()
                zst_path = tmp_path / f"{part}.img.zst"
                zst_path.write_bytes(zst)
                imgs[part] = raw
                release_images.append({
                    "file": f"{part}.img",
                    "partition": f"{part}_a",
                    "size": len(raw),
                    "sha256": hashlib.sha256(raw).hexdigest(),
                })
                cand_images.append({
                    "partition": part,
                    "size": len(raw),
                    "sha256": hashlib.sha256(raw).hexdigest(),
                    "compressed_path": str(zst_path),
                    "compressed_sha256": hashlib.sha256(zst).hexdigest(),
                })
            release_images.append({
                "file": "vbmeta.img",
                "partition": "vbmeta_a",
                "size": len(vb_bytes),
                "sha256": vb_sha,
            })
            (repo_root / "release.json").write_text(json.dumps({
                "name": "Test", "version": "27", "status": "experimental",
                "device": "panther", "base_build": "DP11.260918.006",
                "bootloader": "b", "baseband": "r", "slot": "a",
                "images": release_images,
            }))
            cand = tmp_path / "candidate.json"
            cand.write_text(json.dumps({
                "revision": "27",
                "runtime_boot_verified": True,
                "runtime_selinux": "Enforcing",
                "images": cand_images,
            }))
            out_dir = tmp_path / "dist"

            def fake_unpack(entry, target, expected):
                part = expected["file"].removesuffix(".img")
                target.write_bytes(imgs[part])

            with patch.object(pkg, "ROOT", repo_root), \
                 patch.object(pkg, "unpack_image", side_effect=fake_unpack), \
                 patch.object(pkg.os, "link", side_effect=OSError("EXDEV")), \
                 patch.object(sys, "argv", [
                     "package_release.py", "--candidate", str(cand),
                     "--vbmeta", str(vbmeta), "--github-only", "--output", str(out_dir),
                 ]):
                pkg.main()

            self.assertTrue((out_dir / "nothing-os5-panther-v27-installer.zip").exists())
            self.assertTrue((out_dir / "SHA256SUMS.downloads").exists())
            self.assertTrue((out_dir / "product.img.zst").exists())


if __name__ == "__main__":
    unittest.main()
