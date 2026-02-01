#!/usr/bin/env python3
import os
import re
import sys
import json
import subprocess
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed


OUTPUT_DIR = "downloaded_songs"
SEARCH_DIR = "yt_search"
WORKERS = 1
RETRY_ATTEMPTS = 5
RETRY_SLEEP_SECONDS = 60


def _safe_slug(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", value.strip())
    return cleaned.strip("_") or "untitled"


def _download_audio(video_id: str, output_dir: str) -> str | None:
    os.makedirs(output_dir, exist_ok=True)
    template = os.path.join(output_dir, "%(id)s.%(ext)s")
    cmd = [
        "yt-dlp",
        "--js-runtimes",
        "node",
        "--remote-components",
        "ejs:github",
        "--no-playlist",
        "--format",
        "bestaudio/best",
        "--output",
        template,
        "--cookies-from-browser",
        "chrome",
        "--extract-audio",
        "--audio-format",
        "mp3",
        "--audio-quality",
        "0",
        f"https://www.youtube.com/watch?v={video_id}",
    ]
    for attempt in range(1, RETRY_ATTEMPTS + 1):
        try:
            output_lines: list[str] = []
            with subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            ) as proc:
                assert proc.stdout is not None
                for line in proc.stdout:
                    print(line, end="")
                    output_lines.append(line)
                return_code = proc.wait()
            combined = "".join(output_lines)
            if return_code == 0:
                break
            raise subprocess.CalledProcessError(return_code, cmd, output=combined)
        except subprocess.CalledProcessError as exc:
            combined = (exc.output or "").strip()
            if "Requested format is not available" in combined:
                return None
            if attempt == RETRY_ATTEMPTS:
                raise RuntimeError(combined or "yt-dlp failed")
            sleep_for = RETRY_SLEEP_SECONDS * attempt
            message = combined or "yt-dlp failed"
            print(f"Warning: download error ({attempt}/{RETRY_ATTEMPTS}) for {video_id}: {message}")
            print(f"Retrying after {sleep_for}s...")
            time.sleep(sleep_for)
        except Exception as exc:
            if attempt == RETRY_ATTEMPTS:
                raise
            sleep_for = RETRY_SLEEP_SECONDS * attempt
            print(f"Warning: unexpected error ({attempt}/{RETRY_ATTEMPTS}) for {video_id}: {exc}")
            print(f"Retrying after {sleep_for}s...")
            time.sleep(sleep_for)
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


def _download_song(
        artist: str,
        title: str,
        index: int,
        index_width: int,
        artist_dir: str,
        video_id: str | None,
) -> None:
    target = _target_path(artist, title, index, artist_dir, index_width)
    if os.path.exists(target):
        return
    if not video_id:
        print(f"Warning: missing video_id for {artist} - {title}.")
        return
    try:
        downloaded = _download_audio(video_id, artist_dir)
        if not downloaded:
            print(f"Warning: no compatible format for {artist} - {title}.")
            return
        _rename_file(downloaded, artist, title, index, artist_dir, index_width)
        return
    except RuntimeError as exc:
        print(f"Warning: download failed for {artist} - {title}: {exc}")
        return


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
