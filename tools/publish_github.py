#!/usr/bin/env python3
"""One-click publish of ByeByeDima to GitHub.

What it does (in order):
  1. asks for GitHub repository (owner/name) if git remote origin is not configured;
  2. obtains a GitHub token (GITHUB_TOKEN/GH_TOKEN env, `gh auth token`, or hidden prompt);
  3. creates the repository (public) if it does not exist yet;
  4. rebuilds PC (3 exe + zip + installer) and Android release APK with the real
     repository baked in, so in-app updates work immediately after publishing;
  5. commits local changes, creates tag v<version> and pushes main + tag;
  6. generates signed RELEASE.json manifests for pc-v<version> / mobile-v<version>
     and creates/updates both GitHub Releases (PC zip + installer + manifest, APK + manifest).

Run via publish_to_github.bat (double click) or:
    python tools/publish_github.py [--repo owner/name] [--no-rebuild]
The token is never written to disk or to git config.
"""

from __future__ import annotations

import argparse
import base64
import getpass
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))
from github_net import install_github_dns_fallback  # noqa: E402

PC_DIR = ROOT / "ByeByeDima_PC"
MOBILE_DIR = ROOT / "ByeByeDima_Mobile"
DIST = ROOT / "dist"
VENV_PY = PC_DIR / ".venv" / "Scripts" / "python.exe"
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def say(text: str = "") -> None:
    print(text, flush=True)


def read_version() -> str:
    text = (PC_DIR / "src" / "system32_cmd" / "version.py").read_text(encoding="utf-8")
    m = re.search(r'APP_VERSION\s*=\s*"([^"]+)"', text)
    if not m:
        raise SystemExit("APP_VERSION not found in version.py")
    return m.group(1)


def normalize_repo(value: str) -> str | None:
    value = (value or "").strip().strip("/")
    value = value.removeprefix("https://github.com/").removeprefix("http://github.com/")
    if value.endswith(".git"):
        value = value[:-4]
    return value if REPO_RE.match(value) else None


def git(*args: str, check: bool = True, capture: bool = False, env: dict | None = None) -> subprocess.CompletedProcess:
    res = subprocess.run(
        ["git", *args], cwd=str(ROOT), env=env, text=True,
        capture_output=True if capture else False,
    )
    if check and res.returncode != 0:
        if capture and res.stderr:
            say(res.stderr.strip())
        raise SystemExit(f"git {' '.join(args)} failed ({res.returncode})")
    return res


def remote_repo() -> str | None:
    res = git("remote", "get-url", "origin", check=False, capture=True)
    if res.returncode != 0:
        return None
    url = (res.stdout or "").strip()
    m = re.search(r"github\.com[:/]([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?$", url)
    return normalize_repo(m.group(1)) if m else None


def api(method: str, url: str, token: str | None = None, payload: dict | None = None, timeout: float = 60.0) -> tuple[int, dict]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "ByeByeDima-Publisher")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8") or "{}"
            return resp.status, json.loads(raw)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            body = json.loads(raw)
        except Exception:
            body = {"message": raw[:500]}
        return exc.code, body
    except Exception as exc:  # network / DNS errors
        return 0, {"message": str(exc)}


def prompt_token() -> str:
    say("")
    say("Нужен GitHub Personal Access Token:")
    say("  • Classic token: scope 'repo' и 'workflow' (https://github.com/settings/tokens)")
    say("  • Fine-grained token: Contents: Read and write + Workflows: Read and write")
    say("  (если репозитория ещё нет — также право создавать репозитории / Administration).")
    say("Токен не сохраняется на диск и не попадает в git config (можно также положить его в github-token.txt).")
    if not sys.stdin.isatty():
        raise SystemExit("Токен не задан. Установите GITHUB_TOKEN, положите токен в github-token.txt или запустите publish_to_github.bat.")
    token = getpass.getpass("Вставьте токен (ввод скрыт): ").strip()
    if not token:
        raise SystemExit("Токен не введён.")
    return token


def get_token(explicit: str | None) -> tuple[str, str]:
    """Returns (token, source) without printing or storing the token."""
    if explicit and explicit.strip():
        return explicit.strip(), "аргумент --token"
    for name in ("GITHUB_TOKEN", "GH_TOKEN"):
        value = os.environ.get(name, "").strip()
        if value:
            return value, f"переменная {name}"
    gh = shutil.which("gh")
    if gh:
        res = subprocess.run([gh, "auth", "token"], capture_output=True, text=True, timeout=20)
        token = (res.stdout or "").strip()
        if res.returncode == 0 and token:
            say("Использую токен из GitHub CLI (gh auth token).")
            return token, "gh auth token"
    for fname in ("github-token.txt", "github-read-token.txt"):
        p = ROOT / fname
        if p.exists():
            value = p.read_text(encoding="utf-8-sig").strip()
            if value:
                say(f"Использую токен из файла {fname}.")
                return value, fname
    return prompt_token(), "ввод с клавиатуры"


def run_step(title: str, cmd: list, cwd: Path = ROOT, env: dict | None = None) -> None:
    say("")
    say(f"=== {title} ===")
    say("$ " + " ".join(str(c) for c in cmd))
    res = subprocess.run([str(c) for c in cmd], cwd=str(cwd), env=env)
    if res.returncode != 0:
        raise SystemExit(f"Шаг «{title}» завершился с ошибкой (код {res.returncode}). Публикация остановлена.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build and publish ByeByeDima to GitHub")
    parser.add_argument("--repo", default=os.environ.get("BYEBYEDIMA_REPO"), help="GitHub owner/name")
    parser.add_argument("--token", default=None, help="GitHub token (by default env/gh/prompt)")
    parser.add_argument("--no-rebuild", action="store_true", help="use existing build artifacts instead of rebuilding with the real repo")
    args = parser.parse_args()

    if shutil.which("git") is None:
        raise SystemExit("git не найден в PATH. Установите Git для Windows.")
    install_github_dns_fallback()
    version = read_version()
    say(f"ByeByeDima {version} → GitHub")

    # ---- 1. Token and GitHub access -----------------------------------------
    token, token_source = get_token(args.token)
    say("Проверяю токен…")
    status, user = api("GET", "https://api.github.com/user", token)
    if status == 401 and token_source.startswith("github") and sys.stdin.isatty():
        say(f"Токен из {token_source} недействителен или истёк (HTTP 401 Bad credentials).")
        say("Замените его новым токеном (можно вставить его в файл github-token.txt).")
        token = getpass.getpass("Вставьте новый токен (ввод скрыт): ").strip()
        token_source = "ввод с клавиатуры"
        if not token:
            raise SystemExit("Токен не введён.")
        status, user = api("GET", "https://api.github.com/user", token)
    if status != 200:
        hint = ""
        if status == 401:
            hint = (
                "\nТокен недействителен или истёк. Создайте новый Personal Access Token на GitHub "
                "(classic со scope 'repo' и 'workflow' или fine-grained с Contents: Read and write "
                "и Workflows: Read and write) и замените им github-token.txt либо введите при запуске publish_to_github.bat."
            )
        raise SystemExit(f"GitHub отклонил токен (HTTP {status}): {user.get('message')}{hint}")
    login = str(user.get("login") or "")
    if not login:
        raise SystemExit("Не удалось определить имя пользователя GitHub по токену.")
    say(f"Авторизация: {login}")

    # ---- 2. Repository slug --------------------------------------------------
    repo = normalize_repo(args.repo or "") or remote_repo()
    if not repo:
        default_repo = f"{login}/ByeByeDima"
        say("")
        say(f"Репозиторий ещё не привязан. По умолчанию будет создан/использован: {default_repo}")
        say("(репозиторий создаётся публичным, иначе встроенные обновления не смогут скачивать файлы).")
        if not sys.stdin.isatty():
            repo = default_repo
        else:
            while True:
                entered = input(f"GitHub repository [{default_repo}] (Enter — согласиться): ").strip()
                if not entered:
                    repo = default_repo
                    break
                repo = normalize_repo(entered)
                if repo:
                    break
                say("Неверный формат. Пример: johndoe/ByeByeDima")
    say(f"Репозиторий: https://github.com/{repo}")

    status, info = api("GET", f"https://api.github.com/repos/{repo}", token)
    if status == 404:
        owner, name = repo.split("/", 1)
        payload = {
            "name": name,
            "description": "ByeByeDima — родительский контроль и удалённое управление ПК (Windows + Android)",
            "private": False,
            "has_issues": True,
            "has_wiki": False,
        }
        if owner.lower() == login.lower():
            status, info = api("POST", "https://api.github.com/user/repos", token, payload)
        else:
            status, info = api("POST", f"https://api.github.com/orgs/{owner}/repos", token, payload)
        if status not in (200, 201):
            raise SystemExit(
                f"Не удалось создать репозиторий {repo} (HTTP {status}): {info.get('message')}\n"
                "Создайте пустой репозиторий вручную на github.com и запустите скрипт снова."
            )
        say(f"Создан публичный репозиторий: {info.get('html_url')}")
    elif status == 200:
        say(f"Репозиторий найден: {info.get('html_url')}")
        if info.get("private"):
            say("ВНИМАНИЕ: репозиторий приватный — встроенные обновления без авторизации не смогут скачивать релизы.")
    else:
        raise SystemExit(f"Не удалось проверить репозиторий {repo} (HTTP {status}): {info.get('message')}")

    # ---- 3. Git remote -------------------------------------------------------
    origin_url = f"https://github.com/{repo}.git"
    if remote_repo():
        git("remote", "set-url", "origin", origin_url)
    else:
        existing = git("remote", "get-url", "origin", check=False, capture=True)
        if existing.returncode == 0:
            git("remote", "set-url", "origin", origin_url)
        else:
            git("remote", "add", "origin", origin_url)

    # ---- 4. Rebuild artifacts with the real repository baked in --------------
    zip_path = PC_DIR / "build_out" / "dist" / f"ByeByeDima_PC-{version}-win64.zip"
    installer_path = DIST / f"ByeByeDima_PC_Setup_{version}.exe"
    apk_path = DIST / f"ByeByeDima_Mobile_{version}.apk"
    python_for_android = str(VENV_PY) if VENV_PY.exists() else sys.executable
    if args.no_rebuild:
        say("")
        say("=== Сборка пропущена (--no-rebuild): используются существующие артефакты ===")
        say("Внимание: если APK/ПК собраны с плейсхолдером OWNER/ByeByeDima, встроенные обновления могут не работать до пересборки.")
    else:
        run_step(
            "Сборка Windows: 3 exe + zip + установщик (репозиторий вшит в сборку)",
            [str(VENV_PY), str(PC_DIR / "tools" / "build.py"), "--version", version, "--repo", repo],
        )
        run_step(
            "Сборка Android release APK (репозиторий вшит в сборку)",
            [python_for_android, str(MOBILE_DIR / "tools" / "build.py"), "--version", version, "--repo", repo],
        )
        # Stop Gradle daemon(s) so the build does not keep consuming RAM.
        gradlew = MOBILE_DIR / ("gradlew.bat" if os.name == "nt" else "gradlew")
        if gradlew.exists():
            subprocess.run([str(gradlew), "--stop"], cwd=str(MOBILE_DIR), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for p in (zip_path, installer_path, apk_path):
        if not p.exists():
            raise SystemExit(f"Не найден обязательный артефакт: {p}\nЗапустите скрипт без --no-rebuild.")
    say(f"Артефакты готовы: {zip_path.name}, {installer_path.name}, {apk_path.name}")

    # ---- 5. Commit and push code --------------------------------------------
    say("")
    say("=== Коммит и отправка исходников ===")
    git("add", "-A")
    diff = git("diff", "--cached", "--quiet", check=False, capture=True)
    if diff.returncode != 0:
        git("commit", "-m", f"Release v{version}")
        say("Создан коммит с локальными изменениями.")
    else:
        say("Незакоммиченных изменений нет.")
    git("branch", "-M", "main")
    git("tag", "-f", "-a", f"v{version}", "-m", f"ByeByeDima {version}")

    # Auth for HTTPS push without writing the token into .git/config, the remote URL or argv.
    auth = base64.b64encode(f"{login}:{token}".encode("utf-8")).decode("ascii")
    push_env = os.environ.copy()
    push_env["GIT_CONFIG_COUNT"] = "1"
    push_env["GIT_CONFIG_KEY_0"] = "http.extraheader"
    push_env["GIT_CONFIG_VALUE_0"] = f"Authorization: Basic {auth}"
    say("Отправляю main и тег на GitHub…")
    push_main = git("push", "-u", "origin", "HEAD:refs/heads/main", check=False, env=push_env)
    if push_main.returncode != 0:
        raise SystemExit(
            "git push не удался. Если репозиторий не пустой и содержит другие коммиты, выполните\n"
            "  git pull --rebase origin main\n"
            "и запустите publish_to_github.bat снова. Если проблема в правах — проверьте, что у токена есть\n"
            "права Contents: Read and write и Workflows: Read and write (classic: scopes 'repo' и 'workflow')."
        )
    push_tag = git("push", "--force", "origin", f"refs/tags/v{version}", check=False, env=push_env)
    if push_tag.returncode != 0:
        say("Предупреждение: не удалось отправить тег v%s (сам код уже отправлен)." % version)
    say("Исходники и тег отправлены.")

    # ---- 6. Signed manifests + GitHub Releases ------------------------------
    say("")
    say("=== Публикация релизов pc-v%s и mobile-v%s ===" % (version, version))
    notes_file = ROOT / "docs" / f"RELEASE_NOTES_{version}.md"
    notes_args = ["--notes-file", str(notes_file)] if notes_file.exists() else ["--notes", f"ByeByeDima {version}"]
    env = os.environ.copy()
    env["GITHUB_TOKEN"] = token
    env["BYEBYEDIMA_REPO"] = repo
    make_release = ROOT / "tools" / "make_release.py"
    run_step(
        "Подпись и публикация PC-релиза (zip + установщик + RELEASE.json)",
        [
            str(VENV_PY), str(make_release), "pc", "--version", version,
            "--artifact", str(zip_path), "--extra-asset", str(installer_path),
            *notes_args, "--repo", repo, "--publish",
        ],
        env=env,
    )
    run_step(
        "Подпись и публикация Android-релиза (APK + RELEASE.json)",
        [
            str(VENV_PY), str(make_release), "mobile", "--version", version,
            "--artifact", str(apk_path),
            *notes_args, "--repo", repo, "--publish",
        ],
        env=env,
    )

    say("")
    say("============================================================")
    say(f"ГОТОВО! ByeByeDima {version} опубликован:")
    say(f"  Код:     https://github.com/{repo}")
    say(f"  PC:      https://github.com/{repo}/releases/tag/pc-v{version}")
    say(f"  Android: https://github.com/{repo}/releases/tag/mobile-v{version}")
    say("============================================================")
    say("Установите свежие APK и установщик ПК со страницы релизов — они уже привязаны к вашему репозиторию,")
    say("поэтому кнопка «Обновить» в приложениях будет работать сразу.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        say("\nОтменено пользователем.")
        sys.exit(130)
    except SystemExit:
        raise
    except Exception as exc:
        say(f"\nОШИБКА: {exc}")
        sys.exit(1)
