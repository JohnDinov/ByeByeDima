#!/usr/bin/env python3
"""Build ByeByeDima_Mobile APK (debug or signed release).

Examples:
  python tools/build.py --version 1.0.0 --repo owner/ByeByeDima
  python tools/build.py --debug
  python tools/build.py --version 1.0.1 --repo testowner/ByeByeDima \
      --update-api-base http://10.0.2.2:18080 --out-dir build/mock_test
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

MOBILE = Path(__file__).resolve().parents[1]
ROOT = MOBILE.parent
DIST = ROOT / "dist"


def read_default_version() -> str:
    text = (MOBILE / "app" / "build.gradle.kts").read_text(encoding="utf-8")
    m = re.search(r'\?:\s*"(\d+\.\d+\.\d+)"\s*\n\s*fun semverToCode', text)
    return m.group(1) if m else "1.0.0"


def java_home() -> str:
    env = os.environ.get("JAVA_HOME")
    if env and Path(env, "bin", "java.exe").exists():
        return env
    candidates = [
        r"C:\Program Files\Android\Android Studio\jbr",
        r"C:\Program Files\Eclipse Adoptium\jdk-17.0.1.12-hotspot",
        r"C:\Program Files\Java\jdk-21",
    ]
    for c in candidates:
        if Path(c, "bin", "java.exe").exists():
            return c
    raise SystemExit("JAVA_HOME not found; install JDK 17+ or Android Studio")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", default=None)
    parser.add_argument("--repo", default=os.environ.get("BYEBYEDIMA_REPO", "OWNER/ByeByeDima"))
    parser.add_argument("--update-api-base", default=os.environ.get("BYEBYEDIMA_UPDATE_API_BASE", "https://api.github.com"))
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--out-dir", default=None, help="copy resulting APK here instead of ./dist")
    parser.add_argument("--no-copy", action="store_true")
    args = parser.parse_args()

    version = args.version or read_default_version()
    if not re.match(r"^\d+\.\d+\.\d+$", version):
        raise SystemExit("--version must be semver like 1.2.3")
    gradlew = MOBILE / ("gradlew.bat" if os.name == "nt" else "gradlew")
    env = os.environ.copy()
    env["JAVA_HOME"] = java_home()
    env["BYEBYEDIMA_REPO"] = args.repo
    env["BYEBYEDIMA_UPDATE_API_BASE"] = args.update_api_base
    env["BYEBYEDIMA_MOBILE_VERSION"] = version
    env.pop("BYEBYEDIMA_MOBILE_VERSION_CODE", None)

    task = ":app:assembleDebug" if args.debug else ":app:assembleRelease"
    cmd = [str(gradlew), task, "--console=plain", f"-PappVersionName={version}", f"-PupdateRepo={args.repo}", f"-PupdateApiBase={args.update_api_base}"]
    print("Running:", " ".join(cmd))
    subprocess.check_call(cmd, cwd=str(MOBILE), env=env)

    variant = "debug" if args.debug else "release"
    apk = MOBILE / "app" / "build" / "outputs" / "apk" / variant / f"app-{variant}.apk"
    if not apk.exists():
        raise SystemExit(f"APK not found: {apk}")
    if not args.no_copy:
        out_dir = Path(args.out_dir).resolve() if args.out_dir else DIST
        out_dir.mkdir(parents=True, exist_ok=True)
        target_name = f"ByeByeDima_Mobile_{version}{'-debug' if args.debug else ''}.apk"
        target = out_dir / target_name
        shutil.copy2(apk, target)
        print(f"APK: {target} ({target.stat().st_size / 1024 / 1024:.2f} MB)")
        apksigner = next((p for p in sorted((Path(os.environ.get("LOCALAPPDATA", "")) / "Android" / "Sdk" / "build-tools").glob("*/apksigner.bat"))), None)
        if apksigner and not args.debug:
            res = subprocess.run([str(apksigner), "verify", "--print-certs", str(target)], capture_output=True, text=True)
            if res.returncode != 0:
                print("WARNING: apksigner verification failed:")
                print(res.stdout, res.stderr)
            else:
                for line in res.stdout.splitlines():
                    if "SHA-256 digest" in line or "Signer #1 certificate DN" in line:
                        print("  " + line.strip())
    print("Done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
