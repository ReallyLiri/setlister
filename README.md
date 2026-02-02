# setlister

Fetch recent setlists from [setlist.fm](setlist.fm), map songs to YouTube IDs, and download mp3.

```shell
 ssss  eeee  tttt  l     i  ssss  tttt  eeee  rrrr
s     e        t   l     i s        t   e     r   r
 sss  eee      t   l     i  sss     t   eee   rrrr
    s e        t   l     i     s    t   e     r  r
ssss  eeee     t   llll  i ssss     t   eeee  r   r 
```
## Requirements

- `uv` (https://github.com/astral-sh/uv)

## .env

Create a `.env` file with your setlist.fm API key:

```bash
SETLIST_FM_API_KEY=your_api_key_here
```

## Run

1) Fill `artists.txt` with one artist per line.

```text
Bring Me The Horizon
Radiohead
```

You can override the setlist.fm MBID by adding it in brackets:

```text
Radiohead [a74b1b7f-71a5-4011-9441-d0b5e4122711]
```

2) Fetch setlists into `setlist_result/`:

```bash
uv run --env-file .env python src/setlists_fetch.py artists.txt
```

3) Search YouTube IDs into `yt_search/`:

```bash
uv run --env-file .env python src/youtube_search.py
```

4) Download audio into `downloaded_songs/`:

```bash
uv run --env-file .env python src/youtube_download.py
```
