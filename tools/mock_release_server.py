#!/usr/bin/env python3
"""Local mock of GitHub Releases API for updater tests and manual demos.

Serves:
  GET /repos/<owner>/<repo>/releases?per_page=30
  GET /assets/<tag>/RELEASE.json
  GET /assets/<tag>/<artifact>

Can be imported by tests or run as a small HTTP server.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parents[1]
PC_SRC = ROOT / "ByeByeDima_PC" / "src"
if str(PC_SRC) not in sys.path:
    sys.path.insert(0, str(PC_SRC))

from cryptography.hazmat.primitives import hashes  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.utils import Prehashed  # noqa: E402

DEFAULT_KEY = ROOT / "keys" / "update_signing_key.pem"


def _utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class MockReleaseServer:
    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 0,
        signing_key: Path | str = DEFAULT_KEY,
        quiet: bool = True,
        public_host: Optional[str] = None,
    ):
        self.host = host
        self.public_host = public_host or host
        self._key = None
        self._signing_key = Path(signing_key)
        if self._signing_key.exists():
            from system32_cmd.security import load_update_private_key

            self._key = load_update_private_key(self._signing_key)
        self._quiet = quiet
        self.releases: dict[str, list[dict]] = {}
        self.files: dict[str, bytes] = {}
        self.requests_log: list[str] = []
        server_ref = self

        class Handler(BaseHTTPRequestHandler):
            # HTTP/1.0 (close after each response) avoids keep-alive confusion on Android emulators.
            protocol_version = "HTTP/1.0"

            def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
                if not server_ref._quiet:
                    sys.stderr.write("[mock-release] " + (fmt % args) + "\n")

            def _send(self, status: int, body: bytes, content_type: str = "application/json") -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                debug_path = os.environ.get("BYEBYEDIMA_MOCK_DEBUG", "")
                try:
                    self.wfile.write(body)
                    if debug_path:
                        with open(debug_path, "a", encoding="utf-8") as df:
                            df.write(f"{self.command} {self.path} -> {status} {len(body)} bytes OK\n")
                except OSError as exc:
                    if debug_path:
                        with open(debug_path, "a", encoding="utf-8") as df:
                            df.write(f"{self.command} {self.path} -> {status} {len(body)} bytes ERR {exc!r}\n")

            def do_GET(self) -> None:  # noqa: N802
                path = self.path.split("?", 1)[0]
                server_ref.requests_log.append(path)
                if path.startswith("/repos/") and path.endswith("/releases"):
                    items: list[dict] = []
                    for channel in server_ref.releases:
                        items.extend(server_ref.releases[channel])
                    self._send(200, json.dumps(items).encode("utf-8"))
                    return
                if path in server_ref.files:
                    data = server_ref.files[path]
                    ctype = "application/octet-stream" if not path.endswith("RELEASE.json") else "application/json"
                    self._send(200, data, ctype)
                    return
                self._send(404, json.dumps({"message": "Not Found"}).encode("utf-8"))

            def do_HEAD(self) -> None:  # noqa: N802
                path = self.path.split("?", 1)[0]
                if path in server_ref.files:
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(server_ref.files[path])))
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Connection", "close")
                    self.end_headers()
                else:
                    self.send_response(404)
                    self.end_headers()

        self._httpd = ThreadingHTTPServer((host, port), Handler)
        self._httpd.daemon_threads = True
        self.port = int(self._httpd.server_address[1])
        self.base_url = f"http://{host}:{self.port}"
        self._thread: Optional[threading.Thread] = None

    def add_release(
        self,
        channel: str,
        version: str,
        artifact_path: Path | str,
        notes: str = "",
        bad_signature: bool = False,
        bad_sha: bool = False,
        manifest_version: Optional[str] = None,
        asset_name: Optional[str] = None,
        manifest_extra: Optional[dict] = None,
        published_at: Optional[str] = None,
        public_host: Optional[str] = None,
    ) -> dict:
        tag = f"{channel}-v{version}"
        url_host = public_host or self.public_host
        if asset_name is None:
            asset_name = (
                f"ByeByeDima_PC-{version}-win64.zip" if channel == "pc" else f"ByeByeDima_Mobile-{version}.apk"
            )
        data = Path(artifact_path).read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        if bad_sha:
            sha = "0" * 64
        if self._key is None:
            raise RuntimeError(f"signing key not found: {self._signing_key}")
        if bad_signature:
            sig = base64.b64encode(os.urandom(71)).decode("ascii")
        else:
            digest = hashlib.sha256(data).digest()
            raw_sig = self._key.sign(digest, ec.ECDSA(Prehashed(hashes.SHA256())))
            sig = base64.b64encode(raw_sig).decode("ascii")
        public_base = self.base_url if url_host == self.host else f"http://{url_host}:{self.port}"
        asset_url = f"{public_base}/assets/{tag}/{asset_name}"
        manifest_url = f"{public_base}/assets/{tag}/RELEASE.json"
        manifest = {
            "schema": 1,
            "channel": channel,
            "version": manifest_version or version,
            "tag": tag,
            "published_at": published_at or _utc(),
            "notes": notes,
            "assets": {
                channel: {
                    "name": asset_name,
                    "url": asset_url,
                    "size": len(data),
                    "sha256": sha,
                    "sig": sig,
                    "signature_algorithm": "ECDSA-P256-SHA256",
                }
            },
        }
        if manifest_extra:
            manifest.update(manifest_extra)
        manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
        self.files[f"/assets/{tag}/{asset_name}"] = data
        self.files[f"/assets/{tag}/RELEASE.json"] = manifest_bytes
        release = {
            "tag_name": tag,
            "name": tag,
            "draft": False,
            "prerelease": False,
            "body": notes,
            "published_at": manifest["published_at"],
            "assets": [
                {"name": "RELEASE.json", "browser_download_url": manifest_url, "size": len(manifest_bytes)},
                {"name": asset_name, "browser_download_url": asset_url, "size": len(data)},
            ],
        }
        # Replace an existing release with the same tag, newest first.
        existing = [r for r in self.releases.get(channel, []) if r["tag_name"] != tag]
        self.releases[channel] = [release] + existing
        return release

    def clear_channel(self, channel: str) -> None:
        self.releases.pop(channel, None)

    def start(self) -> "MockReleaseServer":
        self._thread = threading.Thread(target=self._httpd.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        try:
            self._httpd.shutdown()
            self._httpd.server_close()
        except Exception:
            pass

    def __enter__(self) -> "MockReleaseServer":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.stop()


def main() -> int:
    parser = argparse.ArgumentParser(description="Mock GitHub Releases server")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--channel", default="pc", choices=["pc", "mobile"])
    parser.add_argument("--version", required=True)
    parser.add_argument("--artifact", required=True)
    parser.add_argument("--notes", default="")
    parser.add_argument("--asset-name", default=None)
    parser.add_argument("--bad-signature", action="store_true")
    parser.add_argument("--bad-sha", action="store_true")
    parser.add_argument("--ready-file", default=None)
    parser.add_argument("--key", default=str(DEFAULT_KEY))
    args = parser.parse_args()
    srv = MockReleaseServer(args.host, args.port, args.key)
    srv.add_release(
        args.channel,
        args.version,
        args.artifact,
        notes=args.notes,
        bad_signature=args.bad_signature,
        bad_sha=args.bad_sha,
        asset_name=args.asset_name,
    )
    srv.start()
    ready = {"base_url": srv.base_url, "port": srv.port, "channel": args.channel, "version": args.version, "pid": os.getpid()}
    if args.ready_file:
        Path(args.ready_file).write_text(json.dumps(ready), encoding="utf-8")
    print(json.dumps(ready), flush=True)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        srv.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
