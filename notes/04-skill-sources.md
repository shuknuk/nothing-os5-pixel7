# Phase 4: External Agent Skill Search, Security & Portability Audit

## Search Scope
Searched GitHub and local built-in skills for Android, ADB, fastboot, custom ROM, dynamic partition, and SELinux `SKILL.md` repositories.

---

## Audited External & Built-In Skills

### 1. [`hyperb1iss/hyperdroid-skill`](https://github.com/hyperb1iss/hyperdroid-skill) (MIT License)
- **Contents Inspected:** `.claude-plugin/plugin.json`, `AGENTS.md`, `Makefile`, `skills/android/SKILL.md`, `skills/android/references/deep-dive.md`, `skills/android-fastboot/SKILL.md`, `skills/android-fastboot/references/partitions.md`, `agents/crash-analyzer.md`.
- **Security Audit:**
  - **Executable scripts:** None (`Makefile` only runs local `jq`/`yamllint`/`markdownlint` checks).
  - **Network calls / file writes:** None in any skill instructions.
- **Portability & Technical Audit:**
  - `skills/android/SKILL.md` and `skills/android-fastboot/SKILL.md` use clean `name` + `description` YAML frontmatter.
  - `agents/crash-analyzer.md` uses Claude Code-specific frontmatter (`model: sonnet`, `tools: [...]`) and `.claude-plugin/` is Claude Code specific — **not portable** to Antigravity without stripping/rewriting.
  - **Hardware accuracy gaps for Pixel 7 (`panther`):** Generic `hyperdroid-skill` references `TWRP` (`fastboot boot twrp.img`), assumes recovery lives inside `boot.img` (on Pixel 7 Android 13–17 it lives in `vendor_boot`), and cites Qualcomm EDL unbrick mode (Pixel 7 uses Tensor G2 `gs201`).
- **Decision:** **Adapted selectively.** Borrowed the danger-level classification, logcat/tombstone/ANR collection patterns, and pre-flash verification structure into custom Pixel 7–specific skills under `.agents/skills/`, discarding Claude Code metadata, `TWRP`/Qualcomm-specific guidance, and non-`name`/`description` fields.

### 2. [`skydoves/android-testing-skills`](https://github.com/skydoves/android-testing-skills) (Apache-2.0 License)
- **Contents Inspected:** `adb/observability/extracting-logs-with-logcat/SKILL.md` and repository tree (`adb/`).
- **Security Audit:** Pure Markdown documentation; no scripts, network calls, or suspicious file writes.
- **Portability & Technical Audit:**
  - Frontmatter includes non-portable `license:` and `metadata:` (`author`, `keywords`) keys.
  - Focused on Android **app** CI testing (`-v json`, R8 `-assumenosideeffects` rules) rather than ROM bring-up, `fastbootd`, SELinux `avc: denied`, or power/thermal triage.
- **Decision:** **Partially adapted (concepts only).** Incorporated `adb logcat -b all/crash/radio/kernel`, `-v threadtime`, `-T` timestamp filtering, and `--pid` patterns; stripped `license`/`metadata` frontmatter fields.

### 3. [`plannew/android-optimization-skills`](https://github.com/plannew/android-optimization-skills)
- **Contents Inspected:** `skills/adb-android-control/SKILL.md` and repository tree (`scripts/*.ps1`, `references/debloat-sop.md`).
- **Security Audit:**
  - Contains PowerShell scripts (`adb_debloat_audit.ps1`, `adb_ui.ps1`, `disable_bloatware.ps1`) that execute `pm disable-user`, `cmd appops`, and `settings` mutations on attached devices and write local `.bat` rollback files.
- **Portability & Technical Audit:**
  - Hardcoded to Windows + WSL2 (`/mnt/c/.../powershell.exe`), hardcoded `$env:USERPROFILE\.gemini\config\skills\...` paths, hardcoded WinGet platform-tools 37.0.3 paths, and written partly in Vietnamese.
- **Decision:** **Rejected for direct adoption** due to OS/path lock-in and mutating scripts. Kept the architectural principle of running a **read-only baseline audit** (`batterystats`, `deviceidle`, `top`) before proposing any package/service change.

### 4. [`hah23255/adb-android-control`](https://github.com/hah23255/adb-android-control)
- **Contents Inspected:** `SKILL.md`.
- **Security & Portability Audit:** Clean `name`/`description` frontmatter, no scripts, focused on generic app/UI control and input simulation (`tap`, `swipe`, `monkey`).
- **Decision:** **Rejected** — redundant with standard `adb` usage and lacks Pixel 7 / ROM / battery diagnostics depth.

### 5. Built-in `android-cli` Skill
- **Contents Inspected:** Installed `/opt/antigravity/builtin/skills/...` (`android-cli`).
- **Decision:** **Keep available** for general Android SDK/docs lookups (`android docs search`), while building custom `.agents/skills/` for Pixel 7 (`panther`) fastboot safety, ext4 ROM binary patching, and Android 17 ROM/battery debugging.

---

## Custom Project Skills Created in `.agents/skills/`

All custom skills strictly use portable YAML frontmatter (`name` and `description` only), stay well below 500 lines, and encode Pixel 7 (`panther` / `gs201`) + `nothing-os5-pixel7` constraints:

1. [`.agents/skills/pixel7-panther-safety/SKILL.md`](../.agents/skills/pixel7-panther-safety/SKILL.md) — Partition map, A/B slot rules, `super` dynamic partition sizing, Anti-Rollback checks, and anti-brick guardrails.
2. [`.agents/skills/nothing-os-binary-patching/SKILL.md`](../.agents/skills/nothing-os-binary-patching/SKILL.md) — End-to-end ext4 image inspection, safe patching (props, init `.rc`, RRO overlays, SELinux xattrs), manifest/hash updates, and `tools/package_release.py` packaging.
3. [`.agents/skills/android17-rom-debugging/SKILL.md`](../.agents/skills/android17-rom-debugging/SKILL.md) — Read-only ADB diagnostics for crash loops, SELinux `avc: denied` storms, VINTF/HAL mismatches, wakelocks, Doze residency, and Tensor G2 thermals.
