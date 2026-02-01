#!/usr/bin/env python3
import os
import re
import sys
import json
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed

from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError

OUTPUT_DIR = "downloaded_songs"
SEARCH_DIR = "yt_search"
WORKERS = 1


def _safe_slug(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", value.strip())
    return cleaned.strip("_") or "untitled"


def _download_audio(video_id: str, output_dir: str) -> str | None:
    os.makedirs(output_dir, exist_ok=True)
    template = os.path.join(output_dir, "%(id)s.%(ext)s")
    ydl_opts = {
        "noplaylist": True,
        "format": "bestaudio/best",
        "outtmpl": template,
        "cookiesfrombrowser": ("chrome",),
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "0",
            }
        ],
    }
    try:
        with YoutubeDL(ydl_opts) as ydl:
            ydl.download([f"https://www.youtube.com/watch?v={video_id}"])
    except DownloadError as exc:
        if "Requested format is not available" in str(exc):
            return None
        raise
    return os.path.join(output_dir, f"{video_id}.mp3")


def _rename_file(
        path: str,
        artist: str,
        title: str,
        index: int,
        output_dir: str,
        index_width: int,
) -> str:
    target = _target_path(artist, title, index, output_dir, index_width)
    if os.path.abspath(path) != os.path.abspath(target):
        os.replace(path, target)
    return target


def _load_setlist(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _target_path(
        artist: str,
        title: str,
        index: int,
        output_dir: str,
        index_width: int,
) -> str:
    index_part = str(index).zfill(index_width)
    filename = f"{_safe_slug(artist)}__{index_part}__{_safe_slug(title)}.mp3"
    return os.path.join(output_dir, filename)


def _skipped_path(
        artist: str,
        title: str,
        index: int,
        output_dir: str,
        index_width: int,
) -> str:
    base = _target_path(artist, title, index, output_dir, index_width)
    return f"{os.path.splitext(base)[0]}.skipped.txt"


def _download_song(
        artist: str,
        title: str,
        index: int,
        index_width: int,
        artist_dir: str,
        video_id: str | None,
) -> None:
    target = _target_path(artist, title, index, artist_dir, index_width)
    skipped = _skipped_path(artist, title, index, artist_dir, index_width)
    if os.path.exists(target):
        return
    if os.path.exists(skipped):
        return
    if not video_id:
        open(skipped, "w", encoding="utf-8").close()
        return
    try:
        downloaded = _download_audio(video_id, artist_dir)
        if not downloaded:
            open(skipped, "w", encoding="utf-8").close()
            return
        _rename_file(downloaded, artist, title, index, artist_dir, index_width)
        return
    except DownloadError as exc:
        print(f"Warning: download failed for {artist} - {title}: {exc}")
        open(skipped, "w", encoding="utf-8").close()
        return
    print(f"Warning: skipped {artist} - {title}.")
    open(skipped, "w", encoding="utf-8").close()


def _iter_setlist_files() -> list[str]:
    if not os.path.isdir(SEARCH_DIR):
        raise FileNotFoundError(f"Search directory not found: {SEARCH_DIR}")
    return [
        os.path.join(SEARCH_DIR, name)
        for name in os.listdir(SEARCH_DIR)
        if name.lower().endswith(".json")
    ]


def _prepare_artist_downloads(
        json_path: str,
) -> tuple[str, list[tuple[int, str]], int, str] | None:
    payload = _load_setlist(json_path)
    artist = payload.get("artist")
    songs = payload.get("songs") or []
    if not artist or not songs:
        print(f"Skipping {json_path}: missing artist or songs.", file=sys.stderr)
        return None

    artist_dir = os.path.join(OUTPUT_DIR, _safe_slug(artist))
    os.makedirs(artist_dir, exist_ok=True)
    index_width = len(str(len(songs)))
    song_items = [
        (song.get("index"), song.get("title"), song.get("video_id"))
        for song in songs
        if song.get("index") and song.get("title") is not None
    ]
    return artist, song_items, index_width, artist_dir


def _download_artist_songs(
        artist: str,
        song_items: list[tuple[int, str, str | None]],
        index_width: int,
        artist_dir: str,
) -> None:
    with ThreadPoolExecutor(max_workers=WORKERS) as executor:
        futures = [
            executor.submit(
                _download_song,
                artist,
                title,
                index,
                index_width,
                artist_dir,
                video_id,
            )
            for index, title, video_id in song_items
        ]
        for future in as_completed(futures):
            future.result()


def main() -> int:
    try:
        json_files = _iter_setlist_files()
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    for json_path in json_files:
        prepared = _prepare_artist_downloads(json_path)
        if not prepared:
            continue
        artist, song_items, index_width, artist_dir = prepared
        try:
            _download_artist_songs(artist, song_items, index_width, artist_dir)
        except Exception as exc:
            traceback.print_exc()
            print(f"Failed to download songs for artist: {artist}: {exc}")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
