#!/usr/bin/env python3
"""Validate plugins/*.json against the catalog rules.

Standard library only. Exit code 0 = all entries valid, 1 = errors found.
Rules enforced (see README / design doc):
  - id matches file name plugins/<id>.json, ids unique
  - installName is a plain .dylib file name (no '/'), unique catalog-wide
  - approved.sha256 present (64 lowercase hex), approved.uuids present
  - uuids containing arm64e are flagged: arm64e slice patching is not yet
    device-verified, such entries must not be approved until re-tested
  - conflicts / overlaps reference existing catalog ids (and not self)
  - placement / status / trustTier enum values
  - dataPaths (optional): Documents-relative, no "..", never
    system folders (Tweaks/Applications/Data/...)
  - required fields and basic types (mirrors schema/plugin.schema.json)
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGINS_DIR = ROOT / "plugins"

PLACEMENTS = {"uiaddons", "global-inject", "global", "per-app"}
STATUSES = {"active", "display-only", "outdated", "removed"}
TRUST_TIERS = {"self", "manual", "delayed-auto"}
REQUIRED = [
    "schemaVersion", "id", "name", "author", "repo", "description",
    "category", "placement", "assetPattern", "installName",
    "sourceAvailable", "selfMade", "requires", "conflicts", "overlaps",
    "status", "trustTier", "approved",
]
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
UUID_RE = re.compile(r"^[0-9A-Fa-f]{32}$")
ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


def check_entry(path, entry, errors):
    tag = path.name

    def err(msg):
        errors.append(f"{tag}: {msg}")

    if not isinstance(entry, dict):
        err("top level must be a JSON object")
        return
    for field in REQUIRED:
        if field not in entry:
            err(f"missing required field '{field}'")
    if entry.get("schemaVersion") != 1:
        err("schemaVersion must be 1")

    pid = entry.get("id")
    if not isinstance(pid, str) or not ID_RE.match(pid or ""):
        err(f"id {pid!r} is not a valid slug")
    elif pid != path.stem:
        err(f"id '{pid}' does not match file name '{path.stem}.json'")

    name = entry.get("name")
    if isinstance(name, dict):
        if set(name) - {"zh", "en"} or not any(
                isinstance(name.get(k), str) and name[k]
                for k in ("zh", "en")):
            err("name object must have non-empty zh and/or en")
    elif not (isinstance(name, str) and name):
        err("name must be a non-empty string or {zh, en} object")

    if entry.get("placement") not in PLACEMENTS:
        err(f"placement {entry.get('placement')!r} not in {sorted(PLACEMENTS)}")
    if entry.get("status") not in STATUSES:
        err(f"status {entry.get('status')!r} not in {sorted(STATUSES)}")
    if entry.get("trustTier") not in TRUST_TIERS:
        err(f"trustTier {entry.get('trustTier')!r} not in {sorted(TRUST_TIERS)}")
    if entry.get("trustTier") == "delayed-auto":
        err("trustTier 'delayed-auto' is not available in phase 1 "
            "(signal sources not yet defined)")

    size = entry.get("size")
    if size is not None and (not isinstance(size, int)
                             or isinstance(size, bool) or size <= 0):
        err("size, when present, must be a positive integer (bytes)")

    install = entry.get("installName")
    if not isinstance(install, str) or "/" in install \
            or not install.endswith(".dylib") or install == ".dylib":
        err(f"installName {install!r} must be a plain file name ending "
            "in .dylib with no '/'")

    desc = entry.get("description")
    if not isinstance(desc, dict) or not desc.get("zh") or not desc.get("en"):
        err("description must contain non-empty 'zh' and 'en'")

    if entry.get("sourceAvailable") is False \
            and entry.get("trustTier") != "manual":
        err("closed-source entries (sourceAvailable=false) must stay "
            "trustTier 'manual'")

    data_paths = entry.get("dataPaths")
    if data_paths is not None:
        blocked = {"Tweaks", "Applications", "Data", "SideStore",
                   "SideStoreTranslator", "LCOrbit", "PluginBackups",
                   "PluginImport.log"}
        if not isinstance(data_paths, list) or not data_paths:
            err("dataPaths must be a non-empty array when present")
        else:
            for dp in data_paths:
                parts = str(dp).split("/") if isinstance(dp, str) else []
                if (not isinstance(dp, str) or not dp
                        or dp.startswith("/")
                        or any(part in ("", ".", "..") for part in parts)
                        or parts[0] in blocked):
                    err(f"dataPaths entry {dp!r} must be a "
                        "Documents-relative path outside system folders")
            if len(set(map(str, data_paths))) != len(data_paths):
                err("dataPaths entries must be unique")

    approved = entry.get("approved")
    if not isinstance(approved, dict):
        err("approved must be an object")
        return
    if not approved.get("version"):
        err("approved.version is missing")
    build = approved.get("build")
    if build is not None and (not isinstance(build, int)
                              or isinstance(build, bool) or build < 0):
        err("approved.build, when present, must be a non-negative integer")
    if not approved.get("assetURL"):
        err("approved.assetURL is missing")
    published = approved.get("publishedAt")
    if not published:
        err("approved.publishedAt is missing (upstream release "
            "published_at, ISO 8601 UTC)")
    elif not re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$",
                      str(published)):
        err("approved.publishedAt must be ISO 8601 UTC "
            "(YYYY-MM-DDTHH:MM:SSZ)")
    sha = approved.get("sha256")
    if not sha:
        err("approved.sha256 is missing")
    elif not SHA256_RE.match(str(sha)):
        err("approved.sha256 must be 64 lowercase hex characters")
    uuids = approved.get("uuids")
    if not uuids or not isinstance(uuids, dict):
        err("approved.uuids is missing (installed-version recognition "
            "needs Mach-O LC_UUID per architecture)")
    else:
        for arch, value in uuids.items():
            if not UUID_RE.match(str(value)):
                err(f"approved.uuids.{arch} {value!r} is not a 32-hex "
                    "LC_UUID")
        if "arm64e" in uuids:
            err("RED FLAG: approved asset contains an arm64e slice; "
                "arm64e patching is not yet device-verified, do not "
                "approve until re-tested")


def main():
    files = sorted(PLUGINS_DIR.glob("*.json"))
    if not files:
        print("ERROR: no plugin entries found in plugins/")
        return 1
    entries, errors = {}, []
    for path in files:
        try:
            entries[path] = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"{path.name}: cannot parse JSON ({exc})")
    for path, entry in entries.items():
        check_entry(path, entry, errors)

    ids = [e.get("id") for e in entries.values() if isinstance(e, dict)]
    for pid in sorted({i for i in ids if ids.count(i) > 1}):
        errors.append(f"duplicate id '{pid}'")

    seen_install = {}
    for path, entry in entries.items():
        if not isinstance(entry, dict):
            continue
        name = entry.get("installName")
        if name in seen_install:
            errors.append(
                f"{path.name}: installName '{name}' already used by "
                f"{seen_install[name]}")
        elif name:
            seen_install[name] = path.name

    known_ids = {i for i in ids if i}
    for path, entry in entries.items():
        if not isinstance(entry, dict):
            continue
        for field in ("conflicts", "overlaps"):
            for ref in entry.get(field) or []:
                if ref == entry.get("id"):
                    errors.append(
                        f"{path.name}: {field} must not reference itself")
                elif ref not in known_ids:
                    errors.append(
                        f"{path.name}: {field} references unknown id "
                        f"'{ref}'")

    if errors:
        print(f"Validation FAILED with {len(errors)} error(s):")
        for line in errors:
            print(f"  - {line}")
        return 1
    print(f"Validation OK: {len(entries)} plugin entr"
          f"{'y' if len(entries) == 1 else 'ies'} checked.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
