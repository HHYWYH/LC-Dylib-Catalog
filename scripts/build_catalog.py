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
import os
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGINS_DIR = ROOT / "plugins"
OUTPUT = ROOT / "catalog.json"


def fetch_stars(repo):
    """stargazers_count for owner/repo, or None on any failure.

    Uses GITHUB_TOKEN when present (Actions provides one via the
    workflow env; 1000 req/hour) so clients never spend their own
    unauthenticated quota on plugin stars.
    """
    if not repo or "/" not in repo:
        return None
    request = urllib.request.Request(
        f"https://api.github.com/repos/{repo}",
        headers={"Accept": "application/vnd.github+json",
                 "User-Agent": "LC-Dylib-Catalog"})
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        count = data.get("stargazers_count")
        return count if isinstance(count, int) and count >= 0 else None
    except Exception as exc:  # stars are cosmetic; never fail build
        print(f"warning: stars for {repo}: {exc}", file=sys.stderr)
        return None


def fetch_size(asset_url):
    """Approved asset size in bytes via HEAD, or None.

    Written into catalog.json only (like stars) so clients can
    sort plugins by size; never written back to plugins/*.json.
    """
    if not asset_url:
        return None
    request = urllib.request.Request(
        asset_url, method="HEAD",
        headers={"User-Agent": "LC-Dylib-Catalog"})
    try:
        with urllib.request.urlopen(request, timeout=15) as resp:
            length = resp.headers.get("Content-Length")
        size = int(length) if length else None
        return size if size and size > 0 else None
    except Exception as exc:  # size is cosmetic; never fail build
        print(f"warning: size for {asset_url}: {exc}", file=sys.stderr)
        return None


def main():
    plugins = []
    for path in sorted(PLUGINS_DIR.glob("*.json")):
        entry = json.loads(path.read_text(encoding="utf-8"))
        entry = dict(entry)
        entry["latestSeen"] = None  # TODO: upstream tracking, phase 2
        stars = fetch_stars(entry.get("repo"))
        if stars is not None:
            entry["stars"] = stars
        size = fetch_size((entry.get("approved") or {}).get("assetURL"))
        if size is not None:
            entry["size"] = size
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
