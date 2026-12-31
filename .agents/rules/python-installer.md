---
trigger: model_decision
description: Apply when editing, reviewing, or testing flash.py, tools/package_release.py, tests/test_flash.py, or release.json.
---

# Python Installer & Packager Rules

1. **Preserve Anti-Brick Safety Gates in `flash.py`:**
   - Maintain strict `PARTITIONS = {"system_a", "system_ext_a", "product_a", "vbmeta_a"}` enforcement. Never add `bootloader`, `radio`, `boot`, `vendor_boot`, `vendor`, or any `*_b` partition.
   - All device property assertions (`product == panther`, `unlocked == yes`, `current-slot == a`, `snapshot-update-status == none`, matching bootloader/baseband, battery level, `super` space) MUST run and succeed **before** any `resize-logical-partition`, `flash`, `erase`, or `-w` mutation.
   - Keep `shrink` ordered before `grow` in `resize_plan()`. Never run `delete-logical-partition` on Slot B or stock partitions.
   - Never bypass interactive confirmation (`ERASE panther ...` / `UPDATE panther ...`) for destructive operations, and always keep `fastboot -w` strictly guarded to clean install (`clean=True`).

2. **Cross-Platform & Tooling Discipline:**
   - Support Python 3.11+ standard library cleanly; avoid unpinned external dependencies.
   - Keep Platform Tools pinned to `34.0.5` unless newer versions are hardware-verified on `panther` in `fastbootd` without USB regressions.
   - When handling downloads or ZIP/tar archives, validate sizes, SHA-256 checksums, path traversal (`is_relative_to`), and symlinks before use.
   - Any changes to `release.json` MUST stay synchronized with `RELEASE_DATA` and `COMPRESSED` in `flash.py` (or read unified fields from `release.json`).

3. **Unit Test & Rollback Requirement:**
   - Every change to `flash.py` or `tools/package_release.py` MUST include matching unit tests in `tests/` using mocked `Device` / filesystem fixtures (zero real USB/device calls).
   - Run `python3 -m unittest discover -s tests` after every edit and document rollback behavior for partial transfers.
