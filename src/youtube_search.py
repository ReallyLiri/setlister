#!/usr/bin/env python3
import json
import os
import re
import sys
import time
from typing import Optional

from yt_dlp import YoutubeDL

SETLIST_DIR = "setlist_result"
SEARCH_DIR = "yt_search"
SEARCH_CANDIDATES = 3
SLEEP_BETWEEN_SEARCHES = 0.5


def _safe_slug(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", value.strip())
    return cleaned.strip("_") or "untitled"


def _load_json(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _resolve_video_ids(query: str) -> Optional[str]:
    ydl_opts = {
        "skip_download": True,
        "noplaylist": True,
        "extract_flat": "in_playlist",
        "cookiesfrombrowser": ("chrome",),
    }
    try:
        with YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(
                f"ytsearch{SEARCH_CANDIDATES}:{query}", download=False
            )
    except Exception:
        return None

    entries = info.get("entries") if isinstance(info, dict) else None
    if not entries:
        return None
    ids = []
    for entry in entries:
        if isinstance(entry, dict) and entry.get("id"):
            ids.append(entry["id"])
    return ids[0] if ids else None


def _iter_setlist_files() -> list[str]:
    if not os.path.isdir(SETLIST_DIR):
        raise FileNotFoundError(f"Setlist directory not found: {SETLIST_DIR}")
    return [
        os.path.join(SETLIST_DIR, name)
        for name in os.listdir(SETLIST_DIR)
        if name.lower().endswith(".json")
    ]


def _target_search_path(artist: str) -> str:
    os.makedirs(SEARCH_DIR, exist_ok=True)
    filename = f"{_safe_slug(artist)}.json"
    return os.path.join(SEARCH_DIR, filename)


def _build_search_payload(payload: dict) -> dict | None:
    artist = payload.get("artist")
    songs = payload.get("songs") or []
    if not artist or not songs:
        return None

    results = []
    seen_video_ids: set[str] = set()
    for index, song in enumerate(songs, start=1):
        title = song.get("name")
        if not title:
            continue
        query = f"{artist} {title} audio"
        video_id = _resolve_video_ids(query)
        if video_id and video_id in seen_video_ids:
            time.sleep(SLEEP_BETWEEN_SEARCHES)
            continue
        if video_id:
            seen_video_ids.add(video_id)
        results.append(
            {
                "index": index,
                "title": title,
                "video_id": video_id,
            }
        )
        time.sleep(SLEEP_BETWEEN_SEARCHES)

    return {"artist": artist, "songs": results}


def main() -> int:
    try:
        json_files = _iter_setlist_files()
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    for json_path in json_files:
        payload = _load_json(json_path)
        built = _build_search_payload(payload)
        if not built:
            print(f"Skipping {json_path}: missing artist or songs.", file=sys.stderr)
            continue
        out_path = _target_search_path(built["artist"])
        with open(out_path, "w", encoding="utf-8") as handle:
            json.dump(built, handle, ensure_ascii=True, indent=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
