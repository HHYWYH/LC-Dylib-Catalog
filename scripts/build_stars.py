#!/usr/bin/env python3
"""Generate stars.json sidecar from known AltStore-style sources.

Upstream declined stars/repoURL fields (bebound/AltGallery#104),
so we publish bundleId -> {stars, repoURL} here; clients merge
source JSON > sidecar > cache > live fetch. Standard library only.
Uses GITHUB_TOKEN when present (Actions) for rate limits.

Sources are tried in order; a failing source is skipped with a
warning. For a bundleId seen in several sources the first entry
wins (AltGallery first: its downloadURLs point at upstream repos).
"""
import json, os, re, sys, urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES = [
    "https://raw.githubusercontent.com/bebound/AltGallery/master/all-apps.json",
    "https://apps.altstore.io",
    "https://community-apps.sidestore.io/sidecommunity.json",
    "https://alt.getutm.app",
    "https://provenance-emu.com/apps.json",
    "https://github.com/Wow-CaiCai/Coda/releases/latest/download/apps.json",
    "https://github.com/LiveContainer/LiveContainer/releases/download/nightly/apps.json",
    "https://github.com/luqmanfadlli/NuvioMobile-Enhanced/raw/refs/heads/enhanced/store.json",
    "https://raw.githubusercontent.com/juzinailao/XMGO-Rewards/main/source.json",
]

def get(url):
    req = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "LC-Dylib-Catalog"})
    token = os.environ.get("GITHUB_TOKEN")
    if token and "api.github.com" in url:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))

def repo_of(app):
    urls = [app.get("repoURL")]
    for v in app.get("versions") or []:
        urls.append(v.get("downloadURL"))
    urls.append(app.get("downloadURL"))
    for u in urls:
        m = re.match(r"https?://(?:www\.)?github\.com/([^/]+)/([^/#?]+)", u or "")
        if m:
            return f"{m.group(1)}/{m.group(2).removesuffix('.git')}"
    return None

def main():
    apps, cache, ok = {}, {}, []
    for source in SOURCES:
        try:
            data = get(source)
        except Exception as e:
            print(f"warning: source {source}: {e}", file=sys.stderr)
            continue
        ok.append(source)
        for app in data.get("apps", []):
            bid, repo = app.get("bundleIdentifier"), repo_of(app)
            if not bid or not repo or bid in apps:
                continue
            if repo not in cache:
                try:
                    cache[repo] = get(f"https://api.github.com/repos/{repo}").get("stargazers_count")
                except Exception as e:
                    print(f"warning: {repo}: {e}", file=sys.stderr)
                    cache[repo] = None
            if isinstance(cache[repo], int):
                apps[bid] = {"stars": cache[repo],
                             "repoURL": f"https://github.com/{repo}"}
    if not ok:
        print("error: all sources failed, keeping old stars.json", file=sys.stderr)
        return 1
    out = {"generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "sources": ok, "apps": dict(sorted(apps.items()))}
    (ROOT / "stars.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    print(f"stars.json: {len(apps)} apps from {len(ok)}/{len(SOURCES)} sources")
    return 0

if __name__ == "__main__":
    sys.exit(main())
