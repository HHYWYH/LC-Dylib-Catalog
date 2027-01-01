#!/usr/bin/env python3
"""Merge plugins/*.json into catalog.json (standard library only).

Machine-generated data lives only in catalog.json; it is never written
back into plugins/*.json, so automated commits cannot conflict with
human approval PRs.

TODO(phase 2): populate "latestSeen" per plugin by checking the upstream
repo's latest release (version / asset URL / sha256 / published date).
latestSeen is informational only: clients must offer downloads solely
from the human-approved "approved" record. Phase 1 does not fetch
upstream at all and emits latestSeen as null.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGINS_DIR = ROOT / "plugins"
OUTPUT = ROOT / "catalog.json"


def main():
    plugins = []
    for path in sorted(PLUGINS_DIR.glob("*.json")):
        entry = json.loads(path.read_text(encoding="utf-8"))
        entry = dict(entry)
        entry["latestSeen"] = None  # TODO: upstream tracking, phase 2
        plugins.append(entry)
    catalog = {
        "schemaVersion": 1,
        "generatedAt": datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"),
        "plugins": plugins,
    }
    OUTPUT.write_text(
        json.dumps(catalog, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    print(f"Wrote {OUTPUT.name} with {len(plugins)} plugin(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
