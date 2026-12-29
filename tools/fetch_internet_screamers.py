#!/usr/bin/env python3
"""Download, process and install 12 public-domain / CC0 internet screamers.

Each variant consists of a real downloaded horror image (Wikimedia Commons,
public domain or CC0) and a real downloaded scary sound (OpenGameArt, CC0).
Images are square-cropped, dark-graded and saved as 1024x1024 JPEG (PC) plus
384x384 JPEG thumbnails (Android). Sounds are decoded with ffmpeg, trimmed to
the loudest N-second window, faded and normalized to 44.1 kHz mono 16-bit WAV.

Sources, authors and licenses are recorded in docs/SCREAMER_SOURCES.md.
Raw downloads are cached in %TEMP%/bbd_net_assets (never committed).
"""

from __future__ import annotations

import array
import json
import math
import shutil
import subprocess
import tempfile
import urllib.request
import wave
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

ROOT = Path(__file__).resolve().parents[1]
PC_OUT = ROOT / "ByeByeDima_PC" / "assets" / "screamers"
ANDROID_OUT = ROOT / "ByeByeDima_Mobile" / "app" / "src" / "main" / "res" / "drawable-nodpi"
SCREENSHOTS = ROOT / "dist" / "screenshots"
DOCS = ROOT / "docs"
CACHE = Path(tempfile.gettempdir()) / "bbd_net_assets"
FFMPEG = shutil.which("ffmpeg") or r"C:\ffmpeg\bin\ffmpeg.exe"
UA = {"User-Agent": "ByeByeDimaAssetFetcher/1.0 (https://github.com/JohnDinov/ByeByeDima)"}

# Image sources (Wikimedia Commons, PD/CC0). center/zoom select the square crop.
# Sound sources (OpenGameArt, CC0). target = final screamer duration in seconds.
NET_SCREAMERS = [
    {
        "id": "net_orlok",
        "name": "Носферату",
        "duration": 3.9,
        "image": {
            "title": "Max Schreck as Count Orlok in Nosferatu – Eine Symphonie des Grauens (1922)",
            "author": "F. W. Murnau / Prana Film",
            "license": "Public domain",
            "page": "https://commons.wikimedia.org/wiki/File:Max_Schreck_as_Count_Orlok_in_Nosferatu_%E2%80%93_Eine_Symphonie_des_Grauens_(1922).jpg",
            "url": "https://upload.wikimedia.org/wikipedia/commons/9/95/Max_Schreck_as_Count_Orlok_in_Nosferatu_%E2%80%93_Eine_Symphonie_des_Grauens_%281922%29.jpg",
            "center": (0.50, 0.40), "zoom": 1.05,
        },
        "sound": {
            "title": "Scary High-pitched Ghost",
            "author": "Fupi",
            "license": "CC0",
            "page": "https://opengameart.org/content/scary-high-pitched-ghost",
            "url": "https://opengameart.org/sites/default/files/scaryhighpitchedghost.wav",
        },
    },
    {
        "id": "net_phantom",
        "name": "Призрак оперы",
        "duration": 3.8,
        "image": {
            "title": "Lon Chaney as The Phantom",
            "author": "Universal Pictures",
            "license": "Public domain",
            "page": "https://commons.wikimedia.org/wiki/File:Lon_Chaney_as_The_Phantom.jpg",
            "url": "https://upload.wikimedia.org/wikipedia/commons/1/1f/Lon_Chaney_as_The_Phantom.jpg",
            "center": (0.42, 0.37), "zoom": 1.08,
        },
        "sound": {
            "title": "Horror scream1",
            "author": "asepafandi89",
            "license": "CC0",
            "page": "https://opengameart.org/content/horror-scream1",
            "url": "https://opengameart.org/sites/default/files/scream_horror1_0.mp3",
        },
    },
    {
        "id": "net_caligari",
        "name": "Чезаре",
        "duration": 3.8,
        "image": {
            "title": "Das Cabinet des Dr. Caligari – Conrad Veidt (Cesare), photo Franz Xaver Setzer",
            "author": "Franz Xaver Setzer",
            "license": "Public domain",
            "page": "https://commons.wikimedia.org/wiki/File:Das_Cabinet_des_Dr._Caligari_-_Conrad_Veidt_(Cesare)_-_photo_Franz_Xaver_Setzer.jpg",
            "url": "https://upload.wikimedia.org/wikipedia/commons/c/c2/Das_Cabinet_des_Dr._Caligari_-_Conrad_Veidt_%28Cesare%29_-_photo_Franz_Xaver_Setzer.jpg",
            "center": (0.50, 0.36), "zoom": 1.0,
        },
        "sound": {
            "title": "Evil Screech 1",
            "author": "2DPIXX",
            "license": "CC0",
            "page": "https://opengameart.org/content/evil-screech-1",
            "url": "https://opengameart.org/sites/default/files/evil_screech_1.ogg",
        },
    },
    {
        "id": "net_haxan",
        "name": "Ведьма",
        "duration": 3.9,
        "image": {
            "title": "Häxan (1922 film) – Maren Pedersen as the weaver",
            "author": "Svensk Filmindustri",
            "license": "CC0",
            "page": "https://commons.wikimedia.org/wiki/File:H%C3%A4xan_(1922_film)_-_Maren_Pedersen_as_the_weaver.jpg",
            "url": "https://upload.wikimedia.org/wikipedia/commons/2/2b/H%C3%A4xan_%281922_film%29_-_Maren_Pedersen_as_the_weaver.jpg",
            "center": (0.50, 0.32), "zoom": 1.12,
        },
        "sound": {
            "title": "Evil Cackle Laugh 1",
            "author": "Nocturnal_Vanguard",
            "license": "CC0",
            "page": "https://opengameart.org/content/evil-cackle-laugh-1",
            "url": "https://opengameart.org/sites/default/files/evil_cackle_laugh_1.ogg",
        },
    },
    {
        "id": "net_scream",
        "name": "Крик",
        "duration": 4.0,
        "image": {
            "title": "Edvard Munch – The Scream (1893)",
            "author": "Edvard Munch",
            "license": "Public domain",
            "page": "https://commons.wikimedia.org/wiki/File:Edvard_Munch_-_The_Scream_-_Google_Art_Project.jpg",
            "url": "https://upload.wikimedia.org/wikipedia/commons/thumb/8/86/Edvard_Munch_-_The_Scream_-_Google_Art_Project.jpg/1920px-Edvard_Munch_-_The_Scream_-_Google_Art_Project.jpg",
            "center": (0.47, 0.50), "zoom": 1.42,
        },
        "sound": {
            "title": "Female high-pitched scream SFX",
            "author": "bitetti",
            "license": "CC0",
            "page": "https://opengameart.org/content/female-high-pitched-scream-sfx",
            "url": "https://opengameart.org/sites/default/files/screams_0.ogg",
        },
    },
    {
        "id": "net_ghost_photo",
        "name": "Призрак на фото",
        "duration": 3.4,
        "image": {
            "title": "Mumler (Lincoln) – spirit photograph",
            "author": "William H. Mumler",
            "license": "Public domain",
            "page": "https://commons.wikimedia.org/wiki/File:Mumler_(Lincoln).jpg",
            "url": "https://upload.wikimedia.org/wikipedia/commons/a/a0/Mumler_%28Lincoln%29.jpg",
            "center": (0.50, 0.56), "zoom": 1.0,
        },
        "sound": {
            "title": "Ghost breath",
            "author": "Pixel Processor",
            "license": "CC0",
            "page": "https://opengameart.org/content/ghost-breath",
            "url": "https://opengameart.org/sites/default/files/ghostbreath.flac",
        },
    },
    {
        "id": "net_goya",
        "name": "Сон разума",
        "duration": 3.8,
        "image": {
            "title": "Francisco Goya – The Sleep of Reason Produces Monsters (Los Caprichos, plate 43)",
            "author": "Francisco Goya",
            "license": "CC0",
            "page": "https://commons.wikimedia.org/wiki/File:Francisco_de_Goya_-_Caprichos-_The_Sleep_of_Reason_Produces_Monsters_-_1922.638_-_Cleveland_Museum_of_Art.jpg",
            "url": "https://upload.wikimedia.org/wikipedia/commons/thumb/6/60/Francisco_de_Goya_-_Caprichos-_The_Sleep_of_Reason_Produces_Monsters_-_1922.638_-_Cleveland_Museum_of_Art.jpg/1920px-Francisco_de_Goya_-_Caprichos-_The_Sleep_of_Reason_Produces_Monsters_-_1922.638_-_Cleveland_Museum_of_Art.jpg",
            "center": (0.50, 0.555), "zoom": 1.50,
        },
        "sound": {
            "title": "Monster snarls (attack)",
            "author": "Snabisch",
            "license": "CC0",
            "page": "https://opengameart.org/content/monster-snarls",
            "url": "https://opengameart.org/sites/default/files/monster-snarl-attack.ogg",
        },
    },
    {
        "id": "net_nightmare",
        "name": "Кошмар",
        "duration": 4.2,
        "image": {
            "title": "Henry Fuseli – The Nightmare (1781)",
            "author": "Henry Fuseli",
            "license": "Public domain",
            "page": "https://commons.wikimedia.org/wiki/File:Johann_Heinrich_F%C3%BCssli_-_The_Nightmare_-_WGA08332.jpg",
            "url": "https://upload.wikimedia.org/wikipedia/commons/4/41/Johann_Heinrich_F%C3%BCssli_-_The_Nightmare_-_WGA08332.jpg",
            "center": (0.46, 0.42), "zoom": 1.06,
        },
        "sound": {
            "title": "demon voice – moohaaa laugh",
            "author": "Will Papeteiro",
            "license": "CC0",
            "page": "https://opengameart.org/content/demon-voice",
            "url": "https://opengameart.org/sites/default/files/dl_demon_moohaaa_laugh.wav",
        },
    },
    {
        "id": "net_demon",
        "name": "Демон",
        "duration": 4.0,
        "image": {
            "title": "Mikhail Vrubel – The Demon (Tamaraydemon)",
            "author": "Mikhail Vrubel",
            "license": "Public domain",
            "page": "https://commons.wikimedia.org/wiki/File:Tamaraydemon.jpg",
            "url": "https://upload.wikimedia.org/wikipedia/commons/2/23/Tamaraydemon.jpg",
            "center": (0.50, 0.36), "zoom": 1.06,
        },
        "sound": {
            "title": "Big scary troll sounds – troll-roars",
            "author": "System G6",
            "license": "CC0",
            "page": "https://opengameart.org/content/big-scary-troll-sounds",
            "url": "https://opengameart.org/sites/default/files/troll-roars_0.ogg",
        },
    },
    {
        "id": "net_skull",
        "name": "Проклятый череп",
        "duration": 3.9,
        "image": {
            "title": "Vincent van Gogh – Head of a Skeleton with a Burning Cigarette",
            "author": "Vincent van Gogh",
            "license": "Public domain",
            "page": "https://commons.wikimedia.org/wiki/File:Vincent_van_Gogh_-_Head_of_a_skeleton_with_a_burning_cigarette_-_Google_Art_Project.jpg",
            "url": "https://upload.wikimedia.org/wikipedia/commons/thumb/8/87/Vincent_van_Gogh_-_Head_of_a_skeleton_with_a_burning_cigarette_-_Google_Art_Project.jpg/1920px-Vincent_van_Gogh_-_Head_of_a_skeleton_with_a_burning_cigarette_-_Google_Art_Project.jpg",
            "center": (0.50, 0.39), "zoom": 1.26,
        },
        "sound": {
            "title": "Hungry ghoul",
            "author": "Darsycho",
            "license": "CC0",
            "page": "https://opengameart.org/content/hungry-ghoul",
            "url": "https://opengameart.org/sites/default/files/hungry-ghoul_0.ogg",
        },
    },
    {
        "id": "net_clown",
        "name": "Клоун с сигарой",
        "duration": 4.1,
        "image": {
            "title": "Auguste clown with cigar",
            "author": "Splatstheclown",
            "license": "CC0",
            "page": "https://commons.wikimedia.org/wiki/File:Auguste_clown_with_cigar.jpg",
            "url": "https://upload.wikimedia.org/wikipedia/commons/e/e3/Auguste_clown_with_cigar.jpg",
            "center": (0.50, 0.35), "zoom": 1.22, "grade": "clown",
        },
        "sound": {
            "title": "Ghostly Cackle Laugh 1",
            "author": "Nocturnal_Vanguard",
            "license": "CC0",
            "page": "https://opengameart.org/content/ghostly-cackle-laugh-1",
            "url": "https://opengameart.org/sites/default/files/ghostly_cackle_laugh_1.ogg",
        },
    },
    {
        "id": "net_zombies",
        "name": "Мертвецы",
        "duration": 4.0,
        "image": {
            "title": "Night of the Living Dead (1968) – Zombies",
            "author": "The Walter Reade Organization",
            "license": "Public domain",
            "page": "https://commons.wikimedia.org/wiki/File:Night_of_the_Living_Dead_(1968)_-_Zombies.JPG",
            "url": "https://upload.wikimedia.org/wikipedia/commons/9/92/Night_of_the_Living_Dead_%281968%29_-_Zombies.JPG",
            "center": (0.50, 0.50), "zoom": 1.02,
        },
        "sound": {
            "title": "Zombie moans",
            "author": "Darsycho",
            "license": "CC0",
            "page": "https://opengameart.org/content/zombie-moans",
            "url": "https://opengameart.org/sites/default/files/darsycho__zombie-moans_0.ogg",
        },
    },
]


def _download(url: str, dest: Path) -> Path:
    if dest.exists() and dest.stat().st_size > 1024:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=90) as r:
        dest.write_bytes(r.read())
    return dest


def _vignette(size: int, strength: int = 180) -> Image.Image:
    small = Image.new("L", (64, 64), 0)
    px = small.load()
    for y in range(64):
        for x in range(64):
            dx = (x / 63.0 - 0.5) * 2.0
            dy = (y / 63.0 - 0.5) * 2.0
            d = math.hypot(dx, dy)
            px[x, y] = int(max(0.0, min(1.0, (d - 0.42) * 1.75)) * strength)
    mask = small.resize((size, size), Image.LANCZOS)
    dark = Image.new("RGBA", (size, size), (2, 0, 0, 0))
    dark.putalpha(mask)
    return dark


def process_image(item: dict) -> Image.Image:
    sid = item["id"]
    cache_dir = CACHE / "images"
    src = _download(item["image"]["url"], cache_dir / f"{sid}_src.jpg")
    img = Image.open(src).convert("RGB")
    w, h = img.size
    side = min(w, h) / max(1.0, float(item["image"].get("zoom", 1.0)))
    cx = item["image"].get("center", (0.5, 0.5))[0] * w
    cy = item["image"].get("center", (0.5, 0.5))[1] * h
    x0 = max(0.0, min(w - side, cx - side / 2))
    y0 = max(0.0, min(h - side, cy - side / 2))
    img = img.crop((int(x0), int(y0), int(x0 + side), int(y0 + side)))

    # Nightmare grade: darker, grittier, cold shadows.
    grade = item["image"].get("grade", "")
    color = 0.84
    if grade == "clown":
        color = 0.52
    img = ImageEnhance.Color(img).enhance(color)
    img = ImageEnhance.Contrast(img).enhance(1.18)
    img = ImageEnhance.Brightness(img).enhance(0.90)
    # subtle cold/red split tone
    overlay = Image.new("RGB", img.size, (18, 10, 14))
    img = Image.blend(img, ImageOps.colorize(ImageOps.grayscale(img), black=(8, 4, 10), white=(244, 226, 218)), 0.28)
    _ = overlay
    img = img.resize((1024, 1024), Image.LANCZOS)
    rgba = img.convert("RGBA")
    rgba.alpha_composite(_vignette(1024, 195))
    img = rgba.convert("RGB")
    # film grain
    noise = Image.effect_noise((1024, 1024), 26).convert("L")
    noise_rgb = Image.merge("RGB", (noise, noise, noise))
    img = Image.blend(img, noise_rgb, 0.055)
    return img


def _read_wav_mono(path: Path) -> tuple[list[float], int]:
    with wave.open(str(path), "rb") as w:
        sr = w.getframerate()
        ch = w.getnchannels()
        sw = w.getsampwidth()
        raw = w.readframes(w.getnframes())
    if sw != 2:
        raise ValueError(f"unsupported sample width {sw}")
    arr = array.array("h")
    arr.frombytes(raw[: len(raw) // 2 * 2])
    if ch == 1:
        return [v / 32768.0 for v in arr], sr
    out: list[float] = []
    for i in range(0, len(arr), ch):
        frame = arr[i : i + ch]
        out.append(sum(frame) / (len(frame) * 32768.0))
    return out, sr


def process_sound(item: dict) -> tuple[list[float], float]:
    sid = item["id"]
    sound = item["sound"]
    cache_dir = CACHE / "sounds"
    ext = sound["url"].rsplit(".", 1)[-1]
    raw = _download(sound["url"], cache_dir / f"{sid}_src.{ext}")
    conv = cache_dir / f"{sid}_conv.wav"
    subprocess.run(
        [FFMPEG, "-y", "-loglevel", "error", "-i", str(raw), "-ac", "1", "-ar", "44100", "-c:a", "pcm_s16le", str(conv)],
        check=True,
        timeout=120,
    )
    samples, sr = _read_wav_mono(conv)
    target = float(item["duration"])
    n_target = int(target * sr)
    if len(samples) > n_target:
        # find the loudest window (20 ms RMS hops, 100 ms step)
        hop = int(0.02 * sr)
        win = int(target * sr)
        n_frames = len(samples) // hop
        rms = []
        for k in range(n_frames):
            seg = samples[k * hop : k * hop + hop]
            rms.append(sum(v * v for v in seg) / max(1, len(seg)))
        # prefix sums for O(n) window sums
        pref = [0.0]
        for v in rms:
            pref.append(pref[-1] + v)
        frames_win = max(1, win // hop)
        best_i = 0
        best_sum = -1.0
        for i in range(0, max(1, len(rms) - frames_win + 1)):
            s = pref[min(len(pref) - 1, i + frames_win)] - pref[i]
            if s > best_sum:
                best_sum = s
                best_i = i
        start = max(0, best_i * hop - int(0.04 * sr))
        samples = samples[start : start + win]
    if len(samples) < n_target:
        samples = samples + [0.0] * (n_target - len(samples))
    # fades + normalize peak to ~0.96 with gentle soft limiter
    peak = max((abs(v) for v in samples), default=1.0) or 1.0
    scale = 0.96 / peak
    fade_in = int(0.015 * sr)
    fade_out = int(0.16 * sr)
    out: list[float] = []
    n = len(samples)
    for i, v in enumerate(samples):
        y = math.tanh(v * scale * 1.15) / math.tanh(1.15)
        if i < fade_in:
            y *= i / fade_in
        elif i > n - fade_out:
            y *= max(0.0, (n - i) / fade_out)
        out.append(max(-1.0, min(1.0, y)))
    return out, target


def _write_wav(path: Path, samples: list[float], sr: int = 44100) -> None:
    arr = array.array("h", (int(max(-1.0, min(1.0, v)) * 32767) for v in samples))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(arr.tobytes())


def _update_sources_md(meta: list[dict]) -> None:
    lines = [
        "# Источники интернет-скримеров (12 шт.)",
        "",
        "Эти 12 вариантов добавлены в 2.3.0 сверх 12 процедурно сгенерированных. Все изображения",
        "взяты с Wikimedia Commons (Public domain / CC0), все звуки — с OpenGameArt (CC0).",
        "Файлы скачаны и обработаны скриптом `tools/fetch_internet_screamers.py`: квадратный кроп,",
        "затемнение/виньетка/зерно для картинок; громкое окно, фейды и нормализация для звуков.",
        "",
        "| ID | Название | Изображение (автор, лицензия) | Звук (автор, лицензия) |",
        "|---|---|---|---|",
    ]
    for m in meta:
        img = m["image"]
        snd = m["sound"]
        lines.append(
            f"| `{m['id']}` | {m['name']} | [{img['title']}]({img['page']}) — {img['author']}, {img['license']} | "
            f"[{snd['title']}]({snd['page']}) — {snd['author']}, {snd['license']} |"
        )
    lines += [
        "",
        "Обработка не меняет лицензию исходников: Public domain / CC0 допускают изменение и",
        "коммерческое использование без указания авторства; ссылки и авторы сохранены для прозрачности.",
        "",
    ]
    DOCS.mkdir(parents=True, exist_ok=True)
    (DOCS / "SCREAMER_SOURCES.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    PC_OUT.mkdir(parents=True, exist_ok=True)
    ANDROID_OUT.mkdir(parents=True, exist_ok=True)
    SCREENSHOTS.mkdir(parents=True, exist_ok=True)
    CACHE.mkdir(parents=True, exist_ok=True)
    thumbs: list[tuple[str, Image.Image]] = []
    for item in NET_SCREAMERS:
        sid = item["id"]
        img = process_image(item)
        img.save(PC_OUT / f"{sid}.jpg", "JPEG", quality=91, optimize=True)
        thumb = img.resize((384, 384), Image.LANCZOS)
        thumb.save(ANDROID_OUT / f"screamer_{sid}.jpg", "JPEG", quality=88, optimize=True)
        thumbs.append((item["name"], thumb))
        samples, _dur = process_sound(item)
        _write_wav(PC_OUT / f"{sid}.wav", samples)
        print(
            f"{sid:16s} {item['name']:18s} dur={item['duration']:.1f}s "
            f"jpg={int((PC_OUT / f'{sid}.jpg').stat().st_size / 1024)}KB "
            f"wav={int((PC_OUT / f'{sid}.wav').stat().st_size / 1024)}KB"
        )
    # Montage preview for docs/README
    cols = 4
    rows = (len(thumbs) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * 300, rows * 300), (12, 12, 16))
    d = ImageDraw.Draw(sheet)
    for i, (_name, th) in enumerate(thumbs):
        x = (i % cols) * 300 + 8
        y = (i // cols) * 300 + 8
        sheet.paste(th.resize((284, 284), Image.LANCZOS), (x, y))
    sheet.save(SCREENSHOTS / "screamers_net_montage.jpg", quality=88)
    _update_sources_md(NET_SCREAMERS)
    (CACHE / "net_manifest.json").write_text(json.dumps(NET_SCREAMERS, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Internet screamers done:", len(NET_SCREAMERS))


if __name__ == "__main__":
    main()
