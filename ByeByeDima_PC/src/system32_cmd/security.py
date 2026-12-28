"""TLS identity, device tokens, signing and version helpers."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import socket
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import Prehashed
from cryptography.x509.oid import NameOID

from .logging_setup import get_logger

log = get_logger("security")

VERSION_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:[-+]([0-9A-Za-z.\-]+))?$")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file_hex(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def short_fingerprint(fp_hex: str) -> str:
    """Human-comparable short fingerprint, e.g. 'A1B2-C3D4'."""
    clean = re.sub(r"[^0-9a-fA-F]", "", fp_hex).upper()
    return f"{clean[:4]}-{clean[4:8]}"


def parse_version(version: str) -> tuple[int, int, int, int, str]:
    """Parse SemVer into a comparable tuple. Release > prerelease."""
    m = VERSION_RE.match((version or "").strip())
    if not m:
        return (0, 0, 0, 0, "")
    major, minor, patch = int(m.group(1)), int(m.group(2)), int(m.group(3))
    pre = m.group(4) or ""
    return (major, minor, patch, 1 if not pre else 0, pre)


def is_newer(candidate: str, current: str) -> bool:
    try:
        if parse_version(candidate)[:3] == (0, 0, 0):
            return False
        return parse_version(candidate) > parse_version(current)
    except Exception:
        return False


def version_tuple(version: str) -> tuple[int, int, int]:
    v = parse_version(version)
    return (v[0], v[1], v[2])


# ---------------------------------------------------------------------------
# TLS identity
# ---------------------------------------------------------------------------


def ensure_server_cert(cert_path: Path, key_path: Path) -> tuple[bytes, str]:
    """Load or create the PC's persistent self-signed ECDSA P-256 certificate.

    Returns (certificate_DER, sha256_fingerprint_hex). The phone pins this
    fingerprint on pairing; it is shown on both screens during confirmation.
    """
    cert_path.parent.mkdir(parents=True, exist_ok=True)
    if cert_path.exists() and key_path.exists():
        try:
            cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
            key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
            # Verify the pair still matches and is not about to expire.
            if (
                cert.public_key().public_numbers() == key.public_key().public_numbers()  # type: ignore[union-attr]
                and cert.not_valid_after_utc > datetime.now(timezone.utc) + timedelta(days=7)
            ):
                der = cert.public_bytes(serialization.Encoding.DER)
                return der, sha256_hex(der)
        except Exception as exc:
            log.warning("Existing TLS certificate is unusable (%s); regenerating", exc)

    key = ec.generate_private_key(ec.SECP256R1())
    hostname = socket.gethostname() or "localhost"
    subject = issuer = x509.Name(
        [
            x509.NameAttribute(NameOID.COMMON_NAME, "System32_cmd"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "ByeByeDima"),
        ]
    )
    now = datetime.now(timezone.utc)
    try:
        san = x509.SubjectAlternativeName(
            [
                x509.DNSName(hostname),
                x509.DNSName("localhost"),
                x509.IPAddress(__import__("ipaddress").ip_address("127.0.0.1")),
            ]
        )
        builder = x509.CertificateBuilder().add_extension(san, critical=False)
    except Exception:
        builder = x509.CertificateBuilder()
    cert = (
        builder.subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=3650))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    key_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    cert_pem = cert.public_bytes(serialization.Encoding.PEM)
    tmp_key = key_path.with_suffix(".tmp")
    tmp_key.write_bytes(key_pem)
    try:
        os.chmod(tmp_key, 0o600)
    except OSError:
        pass
    os.replace(tmp_key, key_path)
    tmp_cert = cert_path.with_suffix(".tmp")
    tmp_cert.write_bytes(cert_pem)
    os.replace(tmp_cert, cert_path)
    der = cert.public_bytes(serialization.Encoding.DER)
    log.info("Generated new TLS identity for System32_cmd")
    return der, sha256_hex(der)


# ---------------------------------------------------------------------------
# Device registry (paired phones)
# ---------------------------------------------------------------------------


@dataclass
class Device:
    device_id: str
    name: str
    token_hash: str
    created_at: str
    last_seen: str = ""
    last_ip: str = ""

    def public_dict(self) -> dict[str, Any]:
        return {
            "device_id": self.device_id,
            "name": self.name,
            "created_at": self.created_at,
            "last_seen": self.last_seen,
        }


class DeviceStore:
    """Paired devices. Only SHA-256 hashes of bearer tokens are persisted."""

    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.RLock()
        self._devices: dict[str, Device] = {}
        self._last_flush = 0.0
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            for item in raw.get("devices", []):
                dev = Device(
                    device_id=str(item["device_id"]),
                    name=str(item.get("name", "Android")),
                    token_hash=str(item["token_hash"]),
                    created_at=str(item.get("created_at", "")),
                    last_seen=str(item.get("last_seen", "")),
                    last_ip=str(item.get("last_ip", "")),
                )
                self._devices[dev.device_id] = dev
        except Exception as exc:
            log.error("Failed to load devices registry: %s", exc)
            self._devices = {}

    def _save(self) -> None:
        data = {
            "devices": [
                {
                    "device_id": d.device_id,
                    "name": d.name,
                    "token_hash": d.token_hash,
                    "created_at": d.created_at,
                    "last_seen": d.last_seen,
                    "last_ip": d.last_ip,
                }
                for d in self._devices.values()
            ]
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)
        self._last_flush = time.time()

    def register(self, device_id: str, name: str, ip: str) -> str:
        token = secrets.token_urlsafe(32)
        now = utc_now_iso()
        with self._lock:
            self._devices[device_id] = Device(
                device_id=device_id,
                name=name[:64] or "Android",
                token_hash=sha256_hex(token.encode("utf-8")),
                created_at=now,
                last_seen=now,
                last_ip=ip,
            )
            self._save()
        log.info("Paired new device %s (%s) from %s", name, device_id[:8], ip)
        return token

    def authenticate(self, token: str, ip: str = "") -> Optional[Device]:
        if not token or len(token) > 256:
            return None
        th = sha256_hex(token.encode("utf-8"))
        now = time.time()
        with self._lock:
            for dev in self._devices.values():
                if hmac.compare_digest(dev.token_hash, th):
                    if now - self._last_flush > 60:
                        dev.last_seen = utc_now_iso()
                        dev.last_ip = ip
                        try:
                            self._save()
                        except Exception as exc:
                            log.warning("Could not persist device last_seen: %s", exc)
                    return dev
        return None

    def revoke(self, device_id: str) -> bool:
        with self._lock:
            if device_id in self._devices:
                del self._devices[device_id]
                self._save()
                return True
            return False

    def list(self) -> list[Device]:
        with self._lock:
            return list(self._devices.values())

    def count(self) -> int:
        return len(self._devices)


# ---------------------------------------------------------------------------
# Update signature verification (ECDSA P-256 / SHA-256, DER encoded)
# ---------------------------------------------------------------------------


def load_update_private_key(pem_path: Path) -> ec.EllipticCurvePrivateKey:
    key = serialization.load_pem_private_key(pem_path.read_bytes(), password=None)
    if not isinstance(key, ec.EllipticCurvePrivateKey):
        raise ValueError("update signing key must be an EC key")
    return key


def sign_file(private_key: ec.EllipticCurvePrivateKey, path: Path) -> str:
    """Sign SHA-256(file) with ECDSA P-256; returns base64 DER signature."""
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    sig = private_key.sign(digest.digest(), ec.ECDSA(Prehashed(hashes.SHA256())))
    return base64.b64encode(sig).decode("ascii")


def verify_file_signature(public_key_pem: str, path: Path, signature_b64: str) -> bool:
    try:
        pub = serialization.load_pem_public_key(public_key_pem.encode("ascii"))
        if not isinstance(pub, ec.EllipticCurvePublicKey):
            return False
        sig = base64.b64decode(signature_b64, validate=True)
        digest = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                digest.update(chunk)
        pub.verify(sig, digest.digest(), ec.ECDSA(Prehashed(hashes.SHA256())))
        return True
    except (InvalidSignature, ValueError, TypeError, OSError):
        return False
    except Exception as exc:
        log.debug("signature verification error: %s", exc)
        return False


# ---------------------------------------------------------------------------
# Shared device-link secret (PSK) & HMAC proofs (automatic pairing, API v2)
# ---------------------------------------------------------------------------


def link_secret_bytes() -> bytes:
    """The build-time shared device-link secret embedded in both apps."""
    import base64 as _b64

    from .embedded_keys import LINK_SECRET_B64

    return _b64.b64decode(LINK_SECRET_B64)


def hmac_sha256_hex(key: bytes, message: str) -> str:
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).hexdigest()


def compute_ping_proof(nonce: str, tls_fp: str, pc_id: str) -> str:
    """Proof that this PC knows the device-link secret, bound to its TLS cert and pc_id."""
    msg = f"bbd-ping-v2|{nonce}|{tls_fp.lower()}|{pc_id}"
    return hmac_sha256_hex(link_secret_bytes(), msg)


def compute_pair_proof(device_id: str, pc_id: str, tls_fp: str, nonce: str) -> str:
    """Proof sent by the phone when auto-pairing (it knows the shared device-link secret)."""
    msg = f"bbd-pair-v2|{device_id}|{pc_id}|{tls_fp.lower()}|{nonce}"
    return hmac_sha256_hex(link_secret_bytes(), msg)


def verify_pair_proof(device_id: str, pc_id: str, tls_fp: str, nonce: str, proof: str) -> bool:
    expected = compute_pair_proof(device_id, pc_id, tls_fp, nonce)
    return hmac.compare_digest(expected, (proof or "").strip().lower())


def compute_msg_proof(message: str, nonce: str) -> str:
    """Proof for the phone-side HMAC check example / tests (not used by PC endpoints)."""
    return hmac_sha256_hex(link_secret_bytes(), f"bbd-msg-v2|{message}|{nonce}")


# ---------------------------------------------------------------------------
# Parent PIN / recovery code hashing (PBKDF2-HMAC-SHA256)
# ---------------------------------------------------------------------------


def hash_secret(secret: str, salt_hex: Optional[str] = None, iterations: int = 120_000) -> tuple[str, str]:
    """Return (salt_hex, hash_hex) for a PIN or recovery code."""
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", secret.encode("utf-8"), salt, iterations)
    return salt.hex(), digest.hex()


def verify_secret(secret: str, salt_hex: str, hash_hex: str, iterations: int = 120_000) -> bool:
    try:
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
        digest = hashlib.pbkdf2_hmac("sha256", secret.encode("utf-8"), salt, iterations)
        return hmac.compare_digest(digest, expected)
    except Exception:
        return False


def generate_recovery_code() -> str:
    """Human-friendly emergency owner code, e.g. 'K7M4-9QXF-2WRT'."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    groups = ["".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(3)]
    return "-".join(groups)


def normalize_recovery_code(code: str) -> str:
    return "".join(ch for ch in (code or "").upper() if ch.isalnum())


def spki_b64_to_pem(b64: str) -> str:
    der = base64.b64decode(b64)
    lines = base64.b64encode(der).decode("ascii")
    return "-----BEGIN PUBLIC KEY-----\n" + "\n".join(lines[i : i + 64] for i in range(0, len(lines), 64)) + "\n-----END PUBLIC KEY-----\n"


def pem_to_spki_b64(pem: str) -> str:
    pub = serialization.load_pem_public_key(pem.encode("ascii"))
    der = pub.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return base64.b64encode(der).decode("ascii")
