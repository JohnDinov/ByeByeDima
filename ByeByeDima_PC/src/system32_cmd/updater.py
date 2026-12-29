"""GitHub Releases updater (check, download, verify, stage).

Release layout (one repository, independent channels):
  tag:      pc-v<version> / mobile-v<version>
  assets:   RELEASE.json (manifest), ByeByeDima_PC-<version>-win64.zip, *.apk
Manifest asset entry: {name, url, size, sha256, sig}
  sig = base64(ECDSA-P256-SHA256(sha256(file))) signed by the offline release key.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from .logging_setup import get_logger
from .security import is_newer, parse_version, sha256_file_hex, utc_now_iso, verify_file_signature
from .version import APP_VERSION, LEGACY_PACKAGE_FILES, PACKAGE_FILES, PRODUCT_NAME, SERVICE_EXE

log = get_logger("updater")

RELEASE_MANIFEST_NAME = "RELEASE.json"
CHANNEL_PC = "pc"
CHANNEL_PREFIX = {CHANNEL_PC: "pc-v", "mobile": "mobile-v"}
GITHUB_PROD_HOSTS = {
    "github.com",
    "api.github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
    "github-releases.githubusercontent.com",
}
LOCAL_TEST_HOSTS = {"127.0.0.1", "localhost", "::1", "10.0.2.2"}
PC_PACKAGE_FILES = PACKAGE_FILES
# Update packages keep the legacy entry names so the 2.2.0 updater (which only
# understands System32_cmd*.exe) can install 2.3.0; current updaters map them
# straight to the new WinSysHost* filenames at staging time.
PC_PACKAGE_ALIASES = dict(zip(PACKAGE_FILES, LEGACY_PACKAGE_FILES))
USER_AGENT = f"{PRODUCT_NAME}-PC-Updater/{APP_VERSION}"
MAX_MANIFEST_BYTES = 512 * 1024
MAX_PACKAGE_BYTES = 256 * 1024 * 1024
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


class UpdateError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class UpdateSettings:
    repo: str
    api_base: str = "https://api.github.com"
    channel: str = CHANNEL_PC


@dataclass
class ReleaseInfo:
    channel: str
    version: str
    tag: str
    notes: str
    published_at: str
    asset_name: str
    asset_url: str
    asset_size: int
    asset_sha256: str
    asset_sig: str
    manifest_url: str = ""

    def public_dict(self, current_version: str, available: bool) -> dict[str, Any]:
        return {
            "configured": True,
            "available": available,
            "current_version": current_version,
            "latest_version": self.version,
            "release_tag": self.tag,
            "published_at": self.published_at,
            "notes": self.notes,
            "size": self.asset_size,
        }


def repo_is_configured(repo: str) -> bool:
    if not repo or not REPO_RE.match(repo.strip()):
        return False
    owner, name = repo.strip().split("/", 1)
    if owner.upper() in {"OWNER", "YOUR_GITHUB_USERNAME", "USERNAME"} or name.upper() in {"REPO", "YOUR_REPO"}:
        return False
    return True


def _is_local_base(api_base: str) -> bool:
    try:
        host = (urllib.parse.urlparse(api_base).hostname or "").lower()
    except Exception:
        return False
    return host in LOCAL_TEST_HOSTS


def url_allowed(url: str, api_base: str) -> bool:
    """Only https URLs on GitHub-controlled hosts; http localhost only in dev/test."""
    try:
        parsed = urllib.parse.urlparse(url)
    except Exception:
        return False
    if parsed.username or parsed.password:
        return False
    host = (parsed.hostname or "").lower()
    local = _is_local_base(api_base)
    allowed_hosts = set(GITHUB_PROD_HOSTS)
    if local:
        allowed_hosts |= LOCAL_TEST_HOSTS
    if host not in allowed_hosts:
        return False
    if parsed.scheme == "https":
        return True
    if parsed.scheme == "http" and local and host in LOCAL_TEST_HOSTS:
        return True
    return False


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def __init__(self, api_base: str):
        super().__init__()
        self._api_base = api_base

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        if not url_allowed(newurl, self._api_base):
            raise UpdateError("update_verification_failed", "Перенаправление на недоверенный адрес заблокировано")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url: str, api_base: str, timeout: float = 25.0, headers: Optional[dict] = None):
    if not url_allowed(url, api_base):
        raise UpdateError("update_check_failed", "Недоверенный адрес GitHub API")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"})
    if headers:
        for k, v in headers.items():
            req.add_header(k, v)
    context = ssl.create_default_context()
    opener = urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=context),
        _SafeRedirectHandler(api_base),
    )
    return opener.open(req, timeout=timeout)


def _http_error_message(exc: urllib.error.HTTPError) -> str:
    if exc.code == 404:
        return "Репозиторий или релиз не найден на GitHub (404)"
    if exc.code in (403, 429):
        return "GitHub временно ограничил запросы (лимит API). Попробуйте позже"
    return f"GitHub вернул ошибку HTTP {exc.code}"


def _get_json(url: str, api_base: str, timeout: float = 25.0, max_bytes: int = 2 * 1024 * 1024, accept: str = "application/vnd.github+json"):
    try:
        with _open(url, api_base, timeout=timeout, headers={"Accept": accept}) as resp:
            data = resp.read(max_bytes + 1)
            if len(data) > max_bytes:
                raise UpdateError("update_check_failed", "Ответ GitHub слишком большой")
            return json.loads(data.decode("utf-8"))
    except UpdateError:
        raise
    except urllib.error.HTTPError as exc:
        raise UpdateError("update_check_failed", _http_error_message(exc))
    except urllib.error.URLError as exc:
        raise UpdateError("update_check_failed", f"Нет связи с GitHub: {exc.reason}")
    except (TimeoutError, OSError) as exc:
        raise UpdateError("update_check_failed", f"Не удалось связаться с GitHub: {exc}")
    except (ValueError, UnicodeDecodeError):
        raise UpdateError("update_check_failed", "GitHub вернул некорректный ответ")


def _download_file(url: str, api_base: str, dest: Path, max_bytes: int, timeout: float = 60.0, progress: Optional[Callable[[int, int], None]] = None, expected_size: int = 0) -> int:
    if not url_allowed(url, api_base):
        raise UpdateError("update_verification_failed", "Недоверенный адрес загрузки")
    dest.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    try:
        with _open(url, api_base, timeout=timeout, headers={"Accept": "application/octet-stream"}) as resp:
            length_header = resp.headers.get("Content-Length")
            total_hint = int(length_header) if length_header and length_header.isdigit() else expected_size
            with open(dest, "wb") as f:
                while True:
                    chunk = resp.read(64 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_bytes:
                        raise UpdateError("update_verification_failed", "Файл обновления превышает допустимый размер")
                    f.write(chunk)
                    if progress:
                        progress(total, max(total_hint, total))
        return total
    except UpdateError:
        dest.unlink(missing_ok=True)
        raise
    except urllib.error.HTTPError as exc:
        dest.unlink(missing_ok=True)
        raise UpdateError("update_download_failed", f"Ошибка загрузки: {_http_error_message(exc)}")
    except urllib.error.URLError as exc:
        dest.unlink(missing_ok=True)
        raise UpdateError("update_download_failed", f"Нет связи при загрузке: {exc.reason}")
    except (TimeoutError, OSError) as exc:
        dest.unlink(missing_ok=True)
        raise UpdateError("update_download_failed", f"Ошибка загрузки обновления: {exc}")


# ---------------------------------------------------------------------------
# Release selection
# ---------------------------------------------------------------------------


def asset_manifest(manifest: dict, channel: str, version: str, allow_http_local: bool = False) -> dict:
    """Validate a parsed RELEASE.json for a channel. Raises UpdateError."""
    if not isinstance(manifest, dict):
        raise UpdateError("update_verification_failed", "Манифест обновления повреждён")
    if manifest.get("schema") != 1:
        raise UpdateError("update_verification_failed", "Неподдерживаемая версия схемы манифеста")
    if manifest.get("channel") != channel:
        raise UpdateError("update_verification_failed", "Манифест относится к другому приложению")
    if str(manifest.get("version")) != version:
        raise UpdateError("update_verification_failed", "Версия в манифесте не совпадает с релизом")
    assets = manifest.get("assets")
    if not isinstance(assets, dict) or not isinstance(assets.get(channel), dict):
        raise UpdateError("update_verification_failed", "В манифесте нет файла для этого приложения")
    asset = assets[channel]
    url = str(asset.get("url") or "")
    sha = str(asset.get("sha256") or "").lower()
    sig = str(asset.get("sig") or "")
    size = asset.get("size")
    if not re.match(r"^[0-9a-f]{64}$", sha):
        raise UpdateError("update_verification_failed", "Некорректная контрольная сумма в манифесте")
    if not isinstance(size, int) or size <= 0 or size > MAX_PACKAGE_BYTES:
        raise UpdateError("update_verification_failed", "Некорректный размер файла в манифесте")
    try:
        raw_sig = base64.b64decode(sig, validate=True)
        if len(raw_sig) < 64 or len(raw_sig) > 80:
            raise ValueError
    except Exception:
        raise UpdateError("update_verification_failed", "Некорректная подпись в манифесте")
    if not url:
        raise UpdateError("update_verification_failed", "В манифесте не указан адрес файла")
    return {"name": str(asset.get("name") or ""), "url": url, "sha256": sha, "size": size, "sig": sig}


def parse_release(raw: dict, channel: str, api_base: str) -> Optional[ReleaseInfo]:
    """Parse one GitHub release object; returns None if it is not for the channel."""
    if not isinstance(raw, dict) or raw.get("draft") or raw.get("prerelease"):
        return None
    tag = str(raw.get("tag_name") or "")
    prefix = CHANNEL_PREFIX.get(channel, f"{channel}-v")
    if not tag.startswith(prefix):
        return None
    version = tag[len(prefix):]
    parsed = parse_version(version)
    if parsed[:3] == (0, 0, 0):
        return None
    manifest_asset = None
    for asset in raw.get("assets") or []:
        if isinstance(asset, dict) and asset.get("name") == RELEASE_MANIFEST_NAME:
            manifest_asset = asset
            break
    if manifest_asset is None:
        return None
    manifest_url = str(manifest_asset.get("browser_download_url") or "")
    if not url_allowed(manifest_url, api_base):
        log.warning("Release %s has an untrusted manifest URL; ignored", tag)
        return None
    try:
        manifest = _get_json(manifest_url, api_base, max_bytes=MAX_MANIFEST_BYTES, accept="application/octet-stream")
        asset = asset_manifest(manifest, channel, version)
    except UpdateError as exc:
        log.warning("Release %s skipped: %s", tag, exc.message)
        return None
    if not url_allowed(asset["url"], api_base):
        log.warning("Release %s has an untrusted asset URL; ignored", tag)
        return None
    return ReleaseInfo(
        channel=channel,
        version=version,
        tag=tag,
        notes=str(raw.get("body") or "").strip()[:4000],
        published_at=str(raw.get("published_at") or ""),
        asset_name=asset["name"],
        asset_url=asset["url"],
        asset_size=asset["size"],
        asset_sha256=asset["sha256"],
        asset_sig=asset["sig"],
        manifest_url=manifest_url,
    )


def fetch_latest_release(settings: UpdateSettings, public_key_pem: str = "") -> Optional[ReleaseInfo]:
    """Fetch releases and return the highest version for the channel, or None."""
    if not repo_is_configured(settings.repo):
        return None
    api_base = settings.api_base.rstrip("/")
    releases_url = f"{api_base}/repos/{settings.repo.strip()}/releases?per_page=30"
    raw_list = _get_json(releases_url, api_base)
    if not isinstance(raw_list, list):
        raise UpdateError("update_check_failed", "Неожиданный формат ответа GitHub")
    candidates: list[ReleaseInfo] = []
    for raw in raw_list:
        if not isinstance(raw, dict):
            continue
        tag = str(raw.get("tag_name") or "")
        if not tag.startswith(CHANNEL_PREFIX.get(settings.channel, f"{settings.channel}-v")):
            continue
        info = parse_release(raw, settings.channel, api_base)
        if info is not None:
            candidates.append(info)
    if not candidates:
        return None
    candidates.sort(key=lambda r: parse_version(r.version), reverse=True)
    return candidates[0]


def check_for_update(settings: UpdateSettings, current_version: str) -> dict[str, Any]:
    """Return public check result. Raises UpdateError on network/API failures."""
    if not repo_is_configured(settings.repo):
        return {
            "configured": False,
            "available": False,
            "current_version": current_version,
            "latest_version": None,
            "reason": "not_configured",
        }
    latest = fetch_latest_release(settings)
    if latest is None:
        return {
            "configured": True,
            "available": False,
            "current_version": current_version,
            "latest_version": None,
            "reason": "no_releases",
        }
    available = is_newer(latest.version, current_version)
    return latest.public_dict(current_version, available)


# ---------------------------------------------------------------------------
# Download / verify / stage (PC)
# ---------------------------------------------------------------------------


def download_pc_update(settings: UpdateSettings, release: ReleaseInfo, dest_dir: Path, public_key_pem: str, progress: Optional[Callable[[int, int], None]] = None) -> Path:
    api_base = settings.api_base.rstrip("/")
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = dest_dir / f"ByeByeDima_PC-{release.version}-win64.zip"
    part = target.with_suffix(".zip.part")
    _download_file(release.asset_url, api_base, part, MAX_PACKAGE_BYTES, timeout=120.0, progress=progress, expected_size=release.asset_size)
    actual_size = part.stat().st_size
    if release.asset_size and actual_size != release.asset_size:
        part.unlink(missing_ok=True)
        raise UpdateError("update_verification_failed", "Размер загруженного файла не совпадает с манифестом")
    actual_sha = sha256_file_hex(part)
    if actual_sha != release.asset_sha256:
        part.unlink(missing_ok=True)
        raise UpdateError("update_verification_failed", "Контрольная сумма SHA-256 не совпадает")
    if not verify_file_signature(public_key_pem, part, release.asset_sig):
        part.unlink(missing_ok=True)
        raise UpdateError("update_verification_failed", "Электронная подпись обновления недействительна")
    os.replace(part, target)
    return target


def stage_pc_update(zip_path: Path, staging_dir: Path) -> dict[str, Path]:
    """Safely extract expected executables from the verified package."""
    if staging_dir.exists():
        shutil.rmtree(staging_dir, ignore_errors=True)
    staging_dir.mkdir(parents=True, exist_ok=True)
    staged: dict[str, Path] = {}
    try:
        with zipfile.ZipFile(zip_path) as zf:
            names = set(zf.namelist())
            for required in PC_PACKAGE_FILES:
                entry = required
                if entry not in names:
                    entry = PC_PACKAGE_ALIASES.get(required, required)
                if entry not in names:
                    raise UpdateError("update_verification_failed", f"В пакете обновления отсутствует {required}")
                info = zf.getinfo(entry)
                if info.file_size <= 0 or info.file_size > 128 * 1024 * 1024:
                    raise UpdateError("update_verification_failed", "Некорректный размер файла в пакете обновления")
                out = staging_dir / required
                with zf.open(info) as src, open(out, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                staged[required] = out
        return staged
    except UpdateError:
        shutil.rmtree(staging_dir, ignore_errors=True)
        raise
    except (zipfile.BadZipFile, OSError, KeyError) as exc:
        shutil.rmtree(staging_dir, ignore_errors=True)
        raise UpdateError("update_verification_failed", f"Пакет обновления повреждён: {exc}")


def wait_for_process_exit(pid: int, timeout_sec: float) -> bool:
    """Wait until PID exits. Returns True if it exited (or never existed)."""
    if pid <= 0:
        return True
    try:
        import ctypes
        from ctypes import wintypes

        SYNCHRONIZE = 0x00100000
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        h = kernel32.OpenProcess(SYNCHRONIZE, False, pid)
        if not h:
            return True
        try:
            res = kernel32.WaitForSingleObject(h, int(timeout_sec * 1000))
            return res == 0  # WAIT_OBJECT_0
        finally:
            kernel32.CloseHandle(h)
    except Exception:
        # Fallback polling.
        deadline = time.monotonic() + timeout_sec
        while time.monotonic() < deadline:
            time.sleep(0.25)
            # No reliable check without ctypes on Windows; assume exited at deadline.
        return True


def now_iso() -> str:
    return utc_now_iso()
