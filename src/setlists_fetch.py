#!/usr/bin/env python3
import argparse
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import urllib.error

from tqdm import tqdm

API_BASE = "https://api.setlist.fm/rest/1.0"
DEFAULT_LIMIT = 20
RESULT_DIR = "setlist_result"


def _get_api_key() -> str:
    value = os.getenv("SETLIST_FM_API_KEY")
    if value:
        return value
    raise SystemExit("Missing API key. Set SETLIST_FM_API_KEY in the environment.")


def _ensure_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _request_json(url: str, api_key: str, retry: int = 3) -> dict:
    headers = {
        "x-api-key": api_key,
        "Accept": "application/json",
        "User-Agent": "setlister/0.1",
    }
    for attempt in range(1, retry + 1):
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = resp.read().decode("utf-8")
                return json.loads(data)
        except Exception as exc:
            if attempt >= retry:
                raise
            time.sleep(1.5 * attempt)
            last_exc = exc
    raise last_exc  # pragma: no cover


def _search_artist(artist_name: str, api_key: str) -> dict:
    query = urllib.parse.urlencode({"artistName": artist_name})
    url = f"{API_BASE}/search/artists?{query}"
    try:
        payload = _request_json(url, api_key)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            print(f"Warning: artist not found for {artist_name}.")
            return {}
        raise
    artists = _ensure_list(payload.get("artist"))
    if not artists:
        raise ValueError(f"No artist found for '{artist_name}'.")

    def matches_exact(candidate):
        return candidate.get("name", "").casefold() == artist_name.casefold()

    exact = next((a for a in artists if matches_exact(a)), None)
    return exact or artists[0]


def _extract_songs(setlist: dict) -> list[str]:
    songs: list[str] = []
    sets = _ensure_list(setlist.get("sets", {}).get("set"))
    for set_block in sets:
        for song in _ensure_list(set_block.get("song")):
            name = song.get("name")
            tape = song.get("tape")
            cover = song.get("cover")
            if tape and cover:
                continue
            if name:
                songs.append(name)
    return songs


def _fetch_setlists(
        artist_mbid: str,
        api_key: str,
        lookback_count: int = DEFAULT_LIMIT,
        artist_name: str | None = None,
) -> list[dict]:
    page = 1
    results: list[dict] = []
    while len(results) < lookback_count:
        url = f"{API_BASE}/artist/{artist_mbid}/setlists?p={page}"
        try:
            payload = _request_json(url, api_key)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                display = artist_name or "unknown"
                print(
                    f"Warning: setlists not found for {display} (artist id {artist_mbid})."
                )
                return []
            raise
        setlists = _ensure_list(payload.get("setlist"))
        if not setlists:
            break
        for setlist in setlists:
            if len(results) >= lookback_count:
                break
            if _extract_songs(setlist):
                results.append(setlist)
        total = int(payload.get("total", 0))
        items_per_page = int(payload.get("itemsPerPage", len(setlists) or 1))
        if page * items_per_page >= total:
            break
        page += 1
    return results


def _compute_average_positions(setlists: list[dict]) -> list[dict]:
    totals: dict[str, float] = {}
    counts: dict[str, int] = {}
    for setlist in setlists:
        songs = _extract_songs(setlist)
        seen = set()
        for idx, name in enumerate(songs, start=1):
            if name in seen:
                continue
            seen.add(name)
            totals[name] = totals.get(name, 0.0) + idx
            counts[name] = counts.get(name, 0) + 1

    songs_summary = []
    for name, total in totals.items():
        avg = total / counts[name]
        songs_summary.append(
            {"name": name, "average_position": round(avg, 3), "appearances": counts[name]}
        )

    songs_summary.sort(
        key=lambda item: (item["average_position"], item["name"].casefold())
    )
    return songs_summary


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", name.strip())
    return cleaned.strip("_") or "artist"


def _parse_artist_line(line: str) -> tuple[str, str | None]:
    cleaned = line.strip()
    match = re.match(r"^(.*?)\s+\[([^\]]+)\]\s*$", cleaned)
    if match:
        name, mbid = match.groups()
        return name.strip(), mbid.strip()
    return cleaned, None


def _write_results(artist_name: str, artist_mbid: str, songs_summary: list[dict], setlists_count: int) -> str:
    os.makedirs(RESULT_DIR, exist_ok=True)
    filename = f"{_safe_filename(artist_name)}.json"
    path = os.path.join(RESULT_DIR, filename)
    payload = {
        "artist": artist_name,
        "artist_mbid": artist_mbid,
        "setlists_considered": setlists_count,
        "songs": songs_summary,
    }
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=True, indent=2)
    return path


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Fetch latest setlists and compute average song positions."
    )
    parser.add_argument(
        "artists_file",
        help="Path to a file containing one artist name per line",
    )
    parser.add_argument(
        "--lookback-count",
        type=int,
        default=DEFAULT_LIMIT,
        help="Number of latest non-empty setlists to include per artist",
    )
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    api_key = _get_api_key()

    if not os.path.exists(args.artists_file):
        print(f"Artists file not found: {args.artists_file}", file=sys.stderr)
        return 1

    with open(args.artists_file, "r", encoding="utf-8") as handle:
        artists = []
        for line in handle:
            cleaned = line.strip()
            if not cleaned or cleaned.startswith("#"):
                continue
            artists.append(_parse_artist_line(cleaned))

    for artist_name, artist_mbid_override in tqdm(artists, desc="Artists", unit="artist"):
        existing_path = os.path.join(RESULT_DIR, f"{_safe_filename(artist_name)}.json")
        if os.path.exists(existing_path):
            continue
        if artist_mbid_override:
            artist_info = {"name": artist_name, "mbid": artist_mbid_override}
            artist_mbid = artist_mbid_override
        else:
            artist_info = _search_artist(artist_name, api_key)
            if not artist_info:
                continue
            artist_mbid = artist_info.get("mbid") or artist_info.get("id")
        if not artist_mbid:
            print(f"!!! Skipping {artist_name}: missing artist ID in API response.", file=sys.stderr)
            continue
        setlists = _fetch_setlists(
            artist_mbid,
            api_key,
            lookback_count=args.lookback_count,
            artist_name=f"{artist_info.get("name", artist_name)} ({artist_name})" if artist_info.get("name") != artist_name else artist_name,
        )
        songs_summary = _compute_average_positions(setlists)
        _write_results(artist_info.get("name", artist_name), artist_mbid, songs_summary, len(setlists))

    return 0

if __name__ == "__main__":
    raise SystemExit(main())
