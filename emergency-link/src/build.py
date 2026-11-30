#!/usr/bin/env python3
"""Build the configurable Among Us jokeware page into a static dist folder."""

from __future__ import annotations

import argparse
import fnmatch
import html
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml


ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"


class ConfigError(ValueError):
    pass


def load_config(path: Path) -> dict[str, Any]:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(f"Nie znaleziono pliku konfiguracji: {path}") from exc
    except yaml.YAMLError as exc:
        raise ConfigError(f"Błąd YAML w {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError("Główny element config.yaml musi być mapą.")
    return data


def require(config: dict[str, Any], dotted: str, expected: type) -> Any:
    value: Any = config
    for part in dotted.split("."):
        if not isinstance(value, dict) or part not in value:
            raise ConfigError(f"Brak wymaganego pola: {dotted}")
        value = value[part]
    if not isinstance(value, expected):
        raise ConfigError(f"Pole {dotted} musi mieć typ {expected.__name__}.")
    return value


def project_path(raw: str, label: str) -> Path:
    path = (ROOT / raw).resolve()
    try:
        path.relative_to(ROOT)
    except ValueError as exc:
        raise ConfigError(f"{label} musi wskazywać ścieżkę wewnątrz projektu: {raw}") from exc
    return path


def discover_files(directory: Path, extensions: list[str]) -> list[Path]:
    if not directory.exists():
        directory.mkdir(parents=True)
    normalized = {ext.lower() if ext.startswith(".") else f".{ext.lower()}" for ext in extensions}
    return sorted(
        (path for path in directory.rglob("*") if path.is_file() and path.suffix.lower() in normalized),
        key=lambda path: path.as_posix().lower(),
    )


def asset_url(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def render_html(template: str, config: dict[str, Any]) -> str:
    site = config["site"]
    landing = config["landing"]
    replacements = {
        "LANGUAGE": site["language"],
        "TITLE": site["title"],
        "DESCRIPTION": site["description"],
        "KEYWORDS": ", ".join(site["keywords"]),
        "CANONICAL_URL": site["canonical_url"],
        "THEME_COLOR": site["theme_color"],
        "FAVICON": site["favicon"],
        "SOCIAL_IMAGE": site["social_image"],
        "EYEBROW": landing["eyebrow"],
        "HEADING": landing["heading"],
        "SUBHEADING": landing["subheading"],
        "HINT": landing["hint"],
        "INTRO_IMAGE": landing["intro_image"],
        "INTRO_ALT": landing["intro_alt"],
        "BUTTON_LABEL": landing["button_label"],
        "FOOTER": landing["footer"],
        "NOSCRIPT": landing["noscript"],
    }
    for key, value in replacements.items():
        template = template.replace(f"@@{key}@@", html.escape(str(value), quote=True))
    return template


def validate(
    config: dict[str, Any],
) -> tuple[Path, Path, Path, Path, list[Path], list[Path], list[Path], list[Path]]:
    for field in (
        "site.language", "site.title", "site.description", "site.canonical_url",
        "site.theme_color", "site.favicon", "site.social_image", "landing.heading",
        "landing.subheading", "landing.hint", "landing.intro_image", "landing.intro_alt",
        "landing.button_label", "landing.noscript", "assets.images_dir", "assets.videos_dir",
        "assets.music_dir", "assets.random_sounds_dir",
    ):
        require(config, field, str)
    for field in (
        "site.keywords", "ascii_art", "phrases", "searches", "assets.image_extensions",
        "assets.video_extensions", "assets.audio_extensions", "protocols",
    ):
        require(config, field, list)
    require(config, "features", dict)
    require(config, "limits", dict)
    require(config, "logout_sites", dict)

    images_dir = project_path(config["assets"]["images_dir"], "assets.images_dir")
    videos_dir = project_path(config["assets"]["videos_dir"], "assets.videos_dir")
    music_dir = project_path(config["assets"]["music_dir"], "assets.music_dir")
    random_sounds_dir = project_path(config["assets"]["random_sounds_dir"], "assets.random_sounds_dir")
    images = discover_files(images_dir, config["assets"]["image_extensions"])
    videos = discover_files(videos_dir, config["assets"]["video_extensions"])
    music = discover_files(music_dir, config["assets"]["audio_extensions"])
    random_sounds = discover_files(random_sounds_dir, config["assets"]["audio_extensions"])

    for key in ("favicon", "social_image"):
        path = project_path(config["site"][key], f"site.{key}")
        if not path.is_file():
            raise ConfigError(f"Plik site.{key} nie istnieje: {path}")
    intro = project_path(config["landing"]["intro_image"], "landing.intro_image")
    if not intro.is_file():
        raise ConfigError(f"Plik landing.intro_image nie istnieje: {intro}")
    return images_dir, videos_dir, music_dir, random_sounds_dir, images, videos, music, random_sounds


def select_downloads(config: dict[str, Any], images: list[Path], videos: list[Path]) -> list[Path]:
    downloads = config.get("downloads", {})
    if not downloads.get("enabled", True):
        return []
    source = downloads.get("source", "images")
    candidates = images if source == "images" else videos if source == "videos" else images + videos
    patterns = downloads.get("include", ["**/*"])
    selected: list[Path] = []
    for path in candidates:
        relative = path.relative_to(ROOT / config["assets"][f"{source}_dir"]) if source in {"images", "videos"} else path.relative_to(ROOT)
        rel = relative.as_posix()
        if any(fnmatch.fnmatch(rel, pattern) or pattern == "**/*" for pattern in patterns):
            selected.append(path)
    return selected


def build(config_path: Path, output: Path) -> None:
    config = load_config(config_path)
    images_dir, videos_dir, music_dir, random_sounds_dir, images, videos, music, random_sounds = validate(config)
    downloads = select_downloads(config, images, videos)

    output = output.resolve()
    try:
        output.relative_to(ROOT)
    except ValueError as exc:
        raise ConfigError("Katalog wyjściowy musi znajdować się wewnątrz projektu.") from exc
    if output == ROOT:
        raise ConfigError("Katalog wyjściowy nie może być katalogiem projektu.")

    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)

    for name in ("styles.css", "index.js"):
        shutil.copy2(SRC / name, output / name)
    shutil.copytree(images_dir, output / "images")
    shutil.copytree(videos_dir, output / "videos")
    shutil.copytree(music_dir, output / "music")
    shutil.copytree(random_sounds_dir, output / "random_sounds")

    runtime_config = dict(config)
    runtime_config["media"] = {
        "images": [asset_url(path) for path in images],
        "videos": [asset_url(path) for path in videos],
        "music": [asset_url(path) for path in music],
        "random_sounds": [asset_url(path) for path in random_sounds],
        "downloads": [asset_url(path) for path in downloads],
    }
    config_json = json.dumps(runtime_config, ensure_ascii=False, separators=(",", ":"))
    (output / "config.js").write_text(f"window.SITE_CONFIG={config_json};\n", encoding="utf-8")

    html_template = (SRC / "index.html").read_text(encoding="utf-8")
    rendered = render_html(html_template, config)
    # Cache-buster: force browsers to refetch CSS/JS after every rebuild, so a
    # stale index.js can never mask a fix (e.g. the download-filename change).
    version = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    for asset in ("styles.css", "config.js", "index.js"):
        rendered = rendered.replace(f'"{asset}"', f'"{asset}?v={version}"')
    (output / "index.html").write_text(rendered, encoding="utf-8")
    build_info = {
        "built_at": datetime.now(timezone.utc).isoformat(),
        "config": config_path.relative_to(ROOT).as_posix() if config_path.is_relative_to(ROOT) else str(config_path),
        "images": len(images),
        "videos": len(videos),
        "music": len(music),
        "random_sounds": len(random_sounds),
        "downloads": len(downloads),
    }
    (output / "build-info.json").write_text(json.dumps(build_info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Gotowe: {output}")
    print(
        f"Zasoby: {len(images)} obraz(y), {len(videos)} film(y), "
        f"{len(music)} utwor(y), {len(random_sounds)} losowe dźwięki, "
        f"{len(downloads)} plik(i) do pobrania"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "config.yaml")
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    parser.add_argument("--check", action="store_true", help="Tylko sprawdź konfigurację i zasoby.")
    args = parser.parse_args()
    try:
        config = load_config(args.config.resolve())
        _, _, _, _, images, videos, music, random_sounds = validate(config)
        if args.check:
            downloads = select_downloads(config, images, videos)
            print(
                f"Konfiguracja OK: {len(images)} obraz(y), {len(videos)} film(y), "
                f"{len(music)} utwor(y), {len(random_sounds)} losowe dźwięki, "
                f"{len(downloads)} plik(i) do pobrania"
            )
        else:
            build(args.config.resolve(), args.output)
    except ConfigError as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
