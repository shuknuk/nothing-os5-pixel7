---
name: nothing-os-binary-patching
description: Use when inspecting, patching, repacking, or packaging Nothing OS 5.0 ext4 partition images (system.img, system_ext.img, product.img) for Pixel 7 (panther), updating release.json and flash.py metadata, or running tools/package_release.py.
---

# Nothing OS 5.0 Binary Image Patching (`panther`)

Because full AOSP source is not hosted in this repository, ROM fixes target the ext4 images `system.img`, `system_ext.img`, and `product.img` in Slot A.

## Pre-Conditions & Safety Rules

- Load `pixel7-panther-safety` first before flashing any repacked image.
- **Keep SELinux `Enforcing`:** Policy version must remain `202604` to match stock `DP11.260918.006` `vendor`. Every added/modified file MUST preserve `uid=0`, `gid=0`, UNIX permissions, and `security.selinux` extended attributes.
- **GitHub 2 GiB Asset Cap:** `product.img.zst` (`v27`) is `~1.83 GiB` (`1,965,301,839` B), leaving ~174 MiB headroom below GitHub's 2 GiB asset limit (`tools/package_release.py` line 131). Keep additions lean.
- **`super` Space Cap:** Total uncompressed `system` + `system_ext` + `product` (`~6.80 GiB`) must fit in `panther` `super` alongside stock `vendor` and Slot B partitions.

## Step 1: Inspect Release Images (Read-Only)

1. Download and verify unmodified `v27` images using `flash.py`:
   ```sh
   python3 flash.py --download-only --directory /tmp/nos-work
   ```
2. Confirm filesystem type and integrity before touching anything:
   ```sh
   file /tmp/nos-work/system.img /tmp/nos-work/system_ext.img /tmp/nos-work/product.img
   e2fsck -n /tmp/nos-work/system.img
   e2fsck -n /tmp/nos-work/system_ext.img
   e2fsck -n /tmp/nos-work/product.img
   ```
3. Inspect key targets inside ext4 images without mounting via `debugfs`:
   ```sh
   # Check GMS packages & overlays
   debugfs -R "ls -l priv-app" /tmp/nos-work/product.img
   debugfs -R "ls -l overlay" /tmp/nos-work/product.img
   # Check init scripts & props for Nothing/Glyph daemons
   debugfs -R "ls -l system/etc/init" /tmp/nos-work/system.img
   debugfs -R "ls -l etc/init" /tmp/nos-work/system_ext.img
   debugfs -R "cat system/build.prop" /tmp/nos-work/system.img | grep -E "nothing|glyph|pixel|cpu_info"
   # Inspect existing SELinux xattr on a target file before replacing it
   debugfs -R "ea_list system/build.prop" /tmp/nos-work/system.img
   ```

## Step 2: Patch Target Files Safely

Prefer **non-destructive in-place replacement** with `debugfs -w` when free blocks exist in the ext4 image, or loop-mount (`mount -o loop,rw`) if resizing/adding larger files:

1. **Disabling/stubbing crash-looping Nothing/Glyph daemons (highest battery ROI):**
   - Inspect `etc/init/*.rc` in `system`, `system_ext`, and `product` for services referencing missing Nothing hardware (e.g., Glyph LEDs, absent sensors).
   - Mark broken/unneeded services `disabled` (or remove `class main`/`late_start` auto-start) rather than deleting binaries referenced by other components, or supply a clean no-op/stub property where framework checks expect it.
2. **Props, `sysconfig`, Doze allowlists, & VINTF:**
   - Check `etc/sysconfig/*.xml` and `etc/permissions/*.xml` for aggressive `allow-in-power-save` entries or missing Pixel permissions.
3. **Always restore exact metadata after `debugfs -w` replacement:**
   ```sh
   # Example: preserve uid 0, gid 0, mode, and exact security.selinux xattr
   printf 'u:object_r:system_file:s0\0' > /tmp/selinux_label.bin
   debugfs -w -R "rm <path_in_img>" <img_file>
   debugfs -w -R "write <local_patched_file> <path_in_img>" <img_file>
   debugfs -w -R "set_inode_field <path_in_img> uid 0" <img_file>
   debugfs -w -R "set_inode_field <path_in_img> gid 0" <img_file>
   debugfs -w -R "set_inode_field <path_in_img> mode 0100644" <img_file>
   debugfs -w -R "ea_set -f /tmp/selinux_label.bin <path_in_img> security.selinux" <img_file>
   ```
   *(Match the original xattr from `debugfs -R "ea_list <path>"` — init `.rc`, `overlay/*.apk`, and `priv-app` binaries may use different labels such as `u:object_r:vendor_file:s0` or `u:object_r:system_file:s0`.)*

## Step 3: Verify Image Integrity & Repack

1. Run filesystem check after every edit:
   ```sh
   e2fsck -n <patched_img>
   ```
2. Compress with `zstd` (same compression pipeline expected by `tools/package_release.py` and `flash.py`):
   ```sh
   zstd -T0 -19 -f <patched_img> -o <patched_img>.zst
   ```
   Verify compressed `.img.zst` size is strictly `< 2,147,483,648` bytes (2 GiB).

## Step 4: Update Manifest & Package Release

1. Update uncompressed `size` and `sha256` in `release.json` (and update `RELEASE_DATA`, `COMPRESSED`, and `DOWNLOADS` in `flash.py` so standalone `flash.py` stays synchronized).
2. Write a candidate JSON matching `tools/package_release.py` requirements (`revision`, `runtime_boot_verified: true` ONLY after real hardware boot verification, `runtime_selinux: "Enforcing"`, and `images` entries with `partition`, `size`, `sha256`, `compressed_path`, `compressed_sha256`).
3. Run tests and package:
   ```sh
   python3 -m unittest discover -s tests
   python3 tools/package_release.py --candidate <candidate.json> --vbmeta <vbmeta.img> --github-only
   ```
4. Test Slot A flash with Slot B stock fallback ready, then run `android17-rom-debugging` post-boot smoke tests before marking `runtime_boot_verified: true`.
