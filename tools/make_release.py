#!/usr/bin/env python3
"""Create a signed RELEASE.json manifest and optionally publish a GitHub Release.

Examples:
  python tools/make_release.py pc --version 1.0.0 \
      --artifact ByeByeDima_PC/build_out/dist/ByeByeDima_PC-1.0.0-win64.zip \
      --notes "Первый релиз" --repo octocat/ByeByeDima

  python tools/make_release.py mobile --version 1.0.0 \
      --artifact dist/ByeByeDima_Mobile_1.0.0.apk \
      --notes-file notes.md --repo octocat/ByeByeDima --publish

Environment:
  GITHUB_TOKEN  token with repo scope (required for --publish)
  BYEBYEDIMA_REPO  alternative to --repo
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PC_SRC = ROOT / "ByeByeDima_PC" / "src"
TOOLS = ROOT / "tools"
for _p in (str(PC_SRC), str(TOOLS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from github_net import install_github_dns_fallback  # noqa: E402
from system32_cmd.security import load_update_private_key, sign_file  # noqa: E402

install_github_dns_fallback()

CHANNEL_TITLE = {"pc": "PC", "mobile": "Mobile"}
CHANNEL_CONTENT_TYPE = {"pc": "application/zip", "mobile": "application/vnd.android.package-archive"}
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def detect_repo(explicit: str | None) -> str:
    candidates = [explicit, os.environ.get("BYEBYEDIMA_REPO")]
    for cand in candidates:
        if cand and REPO_RE.match(cand.strip()):
            return cand.strip()
    try:
        url = subprocess.check_output(["git", "remote", "get-url", "origin"], cwd=str(ROOT), text=True, stderr=subprocess.DEVNULL).strip()
        m = re.search(r"github\.com[:/]([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?$", url)
        if m:
            return m.group(1)
    except Exception:
        pass
    return ""


def github_request(method: str, url: str, token: str, data: bytes | None = None, content_type: str = "application/json", timeout: float = 120.0) -> tuple[int, dict]:
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    req.add_header("User-Agent", "ByeByeDima-Release-Tool")
    if data is not None:
        req.add_header("Content-Type", content_type)
        req.add_header("Content-Length", str(len(data)))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8") or "{}"
            return resp.status, json.loads(raw)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(body)
        except Exception:
            parsed = {"message": body[:500]}
        return exc.code, parsed


def publish(
    repo: str,
    token: str,
    channel: str,
    version: str,
    tag: str,
    notes: str,
    manifest_path: Path,
    artifact: Path,
    extra_assets: list[Path] | None = None,
) -> None:
    asset_name = artifact.name
    title = f"ByeByeDima {CHANNEL_TITLE[channel]} v{version}"
    # Re-running the release for the same tag reuses the existing release and replaces
    # its assets, so a failed upload or a rebuild can be published again safely.
    status, release = github_request("GET", f"https://api.github.com/repos/{repo}/releases/tags/{tag}", token)
    if status == 200:
        release_url = release.get("html_url", "")
        print(f"Using existing release: {release_url}")
    elif status == 404:
        payload = {
            "tag_name": tag,
            "name": title,
            "body": notes or title,
            "draft": False,
            "prerelease": False,
            "make_latest": "false",
        }
        status, release = github_request("POST", f"https://api.github.com/repos/{repo}/releases", token, json.dumps(payload).encode("utf-8"))
        if status not in (200, 201):
            raise SystemExit(f"GitHub release creation failed ({status}): {release.get('message')}\nCheck that the token has 'Contents: read and write' permission for {repo}.")
        release_url = release.get("html_url", "")
        print(f"Created release: {release_url}")
    else:
        raise SystemExit(f"Could not look up release {tag} ({status}): {release.get('message')}")
    upload_url = release["upload_url"].split("{", 1)[0]

    uploads: list[tuple[Path, str, str]] = [
        (manifest_path, "RELEASE.json", "application/json"),
        (artifact, asset_name, CHANNEL_CONTENT_TYPE[channel]),
    ]
    for extra in extra_assets or []:
        p = Path(extra)
        if not p.exists():
            raise SystemExit(f"Extra asset not found: {p}")
        uploads.append((p, p.name, "application/octet-stream"))

    for path, name, ctype in uploads:
        # Remove an older asset with the same name (from a previous run) before uploading.
        for existing in release.get("assets", []) or []:
            if existing.get("name") == name and existing.get("id"):
                dstatus, _ = github_request("DELETE", f"https://api.github.com/repos/{repo}/releases/assets/{existing['id']}", token)
                if dstatus in (200, 204, 404):
                    print(f"Removed previous asset: {name}")
        qs = urllib.parse.urlencode({"name": name})
        data = path.read_bytes()
        status, res = github_request("POST", f"{upload_url}?{qs}", token, data, ctype, timeout=300.0)
        if status not in (200, 201):
            raise SystemExit(f"Upload of {name} failed ({status}): {res.get('message')}\nRelease exists at {release_url}; run the publish command again to retry.")
        print(f"Uploaded {name} ({len(data) / 1024 / 1024:.2f} MB)")
    print(f"Published {tag}: {release_url}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Create signed RELEASE.json for ByeByeDima")
    parser.add_argument("channel", choices=["pc", "mobile"])
    parser.add_argument("--version", required=True, help="semver, e.g. 1.1.0")
    parser.add_argument("--artifact", required=True, help="path to built zip (pc) or apk (mobile)")
    parser.add_argument("--notes", default="")
    parser.add_argument("--notes-file", default=None)
    parser.add_argument("--repo", default=None, help="GitHub owner/repo")
    parser.add_argument("--key", default=str(ROOT / "keys" / "update_signing_key.pem"))
    parser.add_argument("--out-dir", default=str(ROOT / "dist" / "releases"))
    parser.add_argument("--publish", action="store_true", help="create/update GitHub Release and upload assets")
    parser.add_argument("--extra-asset", action="append", default=[], help="additional file to upload to the release (e.g. Windows installer)")
    parser.add_argument("--token", default=os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"))
    args = parser.parse_args()

    if not re.match(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.\-]+)?$", args.version):
        raise SystemExit("Version must be semver like 1.2.3")
    artifact = Path(args.artifact).resolve()
    if not artifact.exists():
        raise SystemExit(f"Artifact not found: {artifact}")
    channel = args.channel
    if channel == "pc" and not artifact.name.lower().endswith(".zip"):
        raise SystemExit("PC artifact must be the update ZIP (ByeByeDima_PC-<version>-win64.zip)")
    if channel == "mobile" and not artifact.name.lower().endswith(".apk"):
        raise SystemExit("Mobile artifact must be an APK")
    repo = detect_repo(args.repo)
    if not repo:
        raise SystemExit("GitHub repository is not configured. Pass --repo owner/name or set BYEBYEDIMA_REPO.")
    notes = args.notes
    if args.notes_file:
        notes = Path(args.notes_file).read_text(encoding="utf-8").strip()
    key_path = Path(args.key)
    if not key_path.exists():
        raise SystemExit(f"Signing key not found: {key_path}. Run python tools/gen_update_keys.py")
    key = load_update_private_key(key_path)
    sig = sign_file(key, artifact)
    sha = hashlib.sha256(artifact.read_bytes()).hexdigest()
    tag = f"{channel}-v{args.version}"
    encoded_name = urllib.parse.quote(artifact.name)
    asset_url = f"https://github.com/{repo}/releases/download/{tag}/{encoded_name}"
    manifest = {
        "schema": 1,
        "channel": channel,
        "version": args.version,
        "tag": tag,
        "published_at": utc_now(),
        "notes": notes,
        "assets": {
            channel: {
                "name": artifact.name,
                "url": asset_url,
                "size": artifact.stat().st_size,
                "sha256": sha,
                "sig": sig,
                "signature_algorithm": "ECDSA-P256-SHA256",
            }
        },
    }
    out_dir = Path(args.out_dir) / tag
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = out_dir / "RELEASE.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Manifest: {manifest_path}")
    print(f"Tag:      {tag}")
    print(f"Asset:    {artifact.name} ({artifact.stat().st_size / 1024 / 1024:.2f} MB)")
    print(f"SHA-256:  {sha}")
    print(f"URL:      {asset_url}")
    if args.publish:
        if not args.token:
            raise SystemExit("GITHUB_TOKEN (or --token) is required for --publish")
        publish(repo, args.token, channel, args.version, tag, notes, manifest_path, artifact, [Path(p) for p in args.extra_asset])
    return 0


if __name__ == "__main__":
    sys.exit(main())
