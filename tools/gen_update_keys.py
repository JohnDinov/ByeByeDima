#!/usr/bin/env python3
"""Generate release keys and the shared device-link secret.

* update_signing_key.pem / update_signing_public.pem - ECDSA P-256 key pair used
  to sign RELEASE.json assets (public key embedded into both apps at build time).
* link_secret.txt - 256-bit shared device-link secret (base64) used for automatic,
  zero-confirmation pairing (PC and Android must be built with the same value).

All files in keys/ are git-ignored and must never be committed or uploaded.
"""

from __future__ import annotations

import argparse
import base64
import secrets
import sys
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

ROOT = Path(__file__).resolve().parents[1]


def ensure_link_secret(out: Path, force: bool = False) -> tuple[Path, str, bool]:
    path = out / "link_secret.txt"
    if path.exists() and not force:
        value = path.read_text(encoding="utf-8").strip()
        if value and len(base64.b64decode(value)) >= 32:
            return path, value, False
    value = base64.b64encode(secrets.token_bytes(32)).decode("ascii")
    path.write_text(value + "\n", encoding="utf-8")
    return path, value, True


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default=str(ROOT / "keys"))
    parser.add_argument("--force", action="store_true", help="overwrite existing keys and link secret")
    parser.add_argument("--ensure-link", action="store_true", help="only ensure the device-link secret exists")
    args = parser.parse_args()
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)

    link_path, link_b64, link_new = ensure_link_secret(out, force=args.force)
    print(("Generated new" if link_new else "Using existing") + f" device-link secret: {link_path}")
    print("LINK_SECRET_B64=" + link_b64)
    if args.ensure_link:
        return 0

    priv_path = out / "update_signing_key.pem"
    pub_path = out / "update_signing_public.pem"
    if priv_path.exists() and not args.force:
        print(f"Key already exists: {priv_path}")
    else:
        key = ec.generate_private_key(ec.SECP256R1())
        priv_pem = key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        pub_pem = key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        priv_path.write_bytes(priv_pem)
        pub_path.write_bytes(pub_pem)
        print(f"Generated new update signing key: {priv_path}")
    pub = serialization.load_pem_public_key(pub_path.read_bytes())
    der = pub.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    b64 = base64.b64encode(der).decode("ascii")
    print("PUBLIC_KEY_SPKI_B64=" + b64)
    print("PUBLIC_KEY_PEM=" + pub_path.read_text(encoding="ascii").replace("\n", "\\n"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
