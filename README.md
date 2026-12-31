<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo-dark.svg">
    <img src="assets/logo-light.svg" alt="YT-XTractor" width="600">
  </picture>
</h1>

**Download videos from YouTube — regular videos and Shorts — without installing anything.**

Give YT-XTractor a YouTube URL and it saves the video for you: normal `watch` links, `youtu.be` links, Shorts, embeds, and `/live/` links all work. No account, no login, no API keys, no extra Python packages.

Created by **Zeekz**.

## Screenshots

![Interactive menu](screenshots/menu.png)

![Session settings](screenshots/settings.png)

![Downloading a Short](screenshots/download.png)

![Listing available formats](screenshots/formats.png)

## Features

- **Regular videos and Shorts** — `watch?v=...`, `youtu.be/...`, `/shorts/...`, `/embed/...`, and `/live/...` URLs all work the same way
- **Zero dependencies** — pure Python standard library; no `pip install`, no virtualenv
- **Interactive menu** — single URL, bulk links, channel uploads, format listing, input files, and a full settings menu
- **Quality control** — grabs the best available by default, or cap it with `--quality 720`
- **Up to 4K** — downloads the best video + audio streams and muxes them with `ffmpeg`
- **Audio-only mode** — `--audio-only` (or `--format mp3`) extracts an mp3 with `ffmpeg`
- **Parallel downloads** — multi-link and channel runs download up to 4 files at once with `--jobs`
- **Filename templates** — customize output paths with `--template` (supports subfolders and video metadata)
- **Media conversion** — `--format mkv` / `mp4` / `webm` / `mov` / `avi`, or `mp3` for audio (uses `ffmpeg`)
- **Channels** — `--channel @MrBeast` scans recent uploads and Shorts from a channel
- **Filters and guards** — `--min-size 10MB`, duplicate detection, and `--skip-existing`
- **Dry run** — `--dry-run` shows what would be downloaded without writing files
- **Resume downloads** — interrupted downloads keep a `.part` file and resume with HTTP Range
- **Flexible input** — CLI args, `--input file.txt`, stdin pipe, or paste raw text with URLs buried in it
- **Run history** — `--manifest history.jsonl` appends machine-readable records of each result
- **Format inspector** — `--list-formats` shows available qualities before downloading
- **Proxy and cookies** — `--proxy`, `--cookie`, `--cookie-file`, or `--cookies-from-browser`
- **Scriptable** — `--json` outputs machine-readable results; `--version` reports the version
- **Smart retries** — rate-limited requests retry automatically (`--retries`)
- **Installable** — `pipx install .` or `pip install .` via `pyproject.toml`

## Download & install

You only need **Python 3.9+** — nothing else to install. `ffmpeg` is recommended (and required for `--audio-only`, `--format` conversion, and combining high-quality video + audio streams). Without `ffmpeg`, YT-XTractor falls back to a pre-muxed stream when one is available (usually 360p).

### Option 1 — one command (macOS / Linux)

```bash
curl -fsSLO https://raw.githubusercontent.com/Zeeekz/yt-xtractor/main/ytxtractor.py
chmod +x ytxtractor.py
./ytxtractor.py
```

### Option 2 — clone the repo

```bash
git clone https://github.com/Zeeekz/yt-xtractor.git
cd yt-xtractor
./ytxtractor.py
```

### Option 3 — install the command

```bash
pipx install .
# or: pip install .
ytxtractor --version
```

### Option 4 — manual download

Click the green **Code** button on GitHub → **Download ZIP**, unzip it, then run:

```bash
python3 ytxtractor.py
```

On Windows, use `python ytxtractor.py` instead.

## Usage

### Interactive mode (easiest)

```bash
python3 ytxtractor.py
```

You get a menu:

```
[1]  Download a single URL
[2]  Download multiple links
[3]  Download a channel's recent uploads
[4]  List available formats
[5]  Download links from a file
[6]  Settings
[7]  Quit
```

- Press `1`, `2`, or `5` and paste a URL (regular video or Shorts), links (one per line), or a file path
- Press `3` for a channel's recent videos and Shorts (e.g. `@MrBeast`)
- Press `4` to inspect available formats before downloading
- Press `6` to change output folder, quality, `--format` conversion, audio-only, minimum size, template, skip-existing, dry-run, parallel jobs, proxy, cookies, manifest, JSON, retries, and channel limit
- Press `7` to quit

The active format, quality, and dry-run state are shown under the menu so you always know what mode you're in. Settings persist for the session; `Settings → Reset settings` restores them. After each download it drops back to the menu so you can keep going.

### Command line

```bash
# Download a regular video
python3 ytxtractor.py https://www.youtube.com/watch?v=dQw4w9WgXcQ

# Download a Short (same pipeline — vertical video is handled automatically)
python3 ytxtractor.py https://www.youtube.com/shorts/zRWgfOtmH1U

# Short links work too
python3 ytxtractor.py https://youtu.be/dQw4w9WgXcQ

# Several at once (videos and Shorts mixed)
python3 ytxtractor.py <url1> <url2> <url3>

# Pipe links in (e.g. from a file or your clipboard — pbpaste on macOS)
pbpaste | python3 ytxtractor.py

# Cap the quality (default is the best available, which can be 4K and huge)
python3 ytxtractor.py --quality 720 https://www.youtube.com/watch?v=dQw4w9WgXcQ

# Save somewhere other than ./downloads
python3 ytxtractor.py -o ~/Videos https://www.youtube.com/watch?v=dQw4w9WgXcQ

# Audio only (mp3)
python3 ytxtractor.py --audio-only https://www.youtube.com/watch?v=dQw4w9WgXcQ

# See which qualities a video has before downloading
python3 ytxtractor.py --list-formats https://www.youtube.com/watch?v=dQw4w9WgXcQ

# Organize downloads into per-channel folders with the upload date
python3 ytxtractor.py --template "{username}/{date} - {id}" https://www.youtube.com/watch?v=dQw4w9WgXcQ

# Download several links 6 at a time, skipping anything already downloaded
python3 ytxtractor.py --jobs 6 --skip-existing <url1> <url2> <url3>

# Script-friendly output
python3 ytxtractor.py --list-formats --json https://www.youtube.com/watch?v=dQw4w9WgXcQ

# Route through a proxy, or pass cookies for login-gated videos
python3 ytxtractor.py --proxy http://127.0.0.1:8080 https://www.youtube.com/watch?v=dQw4w9WgXcQ
python3 ytxtractor.py --cookie "SID=...; HSID=..." https://www.youtube.com/watch?v=dQw4w9WgXcQ
python3 ytxtractor.py --cookie-file cookies.txt https://www.youtube.com/watch?v=dQw4w9WgXcQ
python3 ytxtractor.py --cookies-from-browser chrome https://www.youtube.com/watch?v=dQw4w9WgXcQ

# Download recent uploads and Shorts from a channel
python3 ytxtractor.py --channel @MrBeast --limit 10

# Read URLs from a file and show what would be saved
python3 ytxtractor.py --input links.txt --dry-run

# Filter and convert
python3 ytxtractor.py --min-size 5MB https://www.youtube.com/watch?v=dQw4w9WgXcQ
python3 ytxtractor.py --format mkv https://www.youtube.com/watch?v=dQw4w9WgXcQ
python3 ytxtractor.py --format mp3 https://www.youtube.com/watch?v=dQw4w9WgXcQ

# Record each result in a JSON-lines manifest
python3 ytxtractor.py --manifest history.jsonl https://www.youtube.com/watch?v=dQw4w9WgXcQ
```

| Flag | Description |
| --- | --- |
| `-o`, `--output DIR` | Output directory (default: `downloads/` next to the script) |
| `--quality HEIGHT` | Cap video quality, e.g. `720` or `1080p` (default: best available) |
| `--audio-only` | Save an mp3 instead of a video (requires `ffmpeg` in PATH) |
| `--format FORMAT` | Convert output: `mp4`, `mkv`, `webm`, `mov`, `avi`, or `mp3` (requires `ffmpeg`) |
| `--list-formats` | List the video and audio variants available for each URL and exit |
| `-j`, `--jobs N` | Parallel downloads for multi-link runs (default: `4`) |
| `--template TEMPLATE` | Filename template using `{username}`, `{id}`, `{title}`, `{date}`, `{width}`, `{height}`, `{ext}`, `{type}`; `/` creates subfolders |
| `--skip-existing` | Skip files that already exist instead of overwriting them |
| `--min-size SIZE` | Skip files smaller than `SIZE` (e.g. `500KB`, `10MB`) |
| `--channel CHANNEL` | Download recent videos and Shorts from a channel (repeatable) |
| `--limit N` | Maximum videos to inspect per `--channel` (default: `20`) |
| `-i`, `--input FILE` | Read URLs from a file, one per line (can be repeated) |
| `--dry-run` | Show planned output paths without downloading or writing files |
| `--manifest FILE` | Append JSON-lines run history to `FILE` |
| `--proxy URL` | Send API and download requests through an HTTP(S) proxy |
| `--cookie STRING` | YouTube cookies (`SID=...; HSID=...`) for login-gated videos |
| `--cookie-file FILE` | Load YouTube/Google cookies from a Netscape `cookies.txt` file |
| `--cookies-from-browser BROWSER` | Load YouTube/Google cookies from a local browser (`firefox`, `chrome`, `chromium`, `brave`, `edge`) |
| `--retries N` | Retries for rate-limited API requests (default: `3`) |
| `--json` | Machine-readable JSON output (works with `--list-formats` and downloads) |
| `--version` | Print the version and exit |

## Output

Videos are saved to `downloads/` (next to the script) using the default template:

```
<channel> - <video id> [<video title>].mp4
```

Video is saved at the best available quality: YT-XTractor downloads the highest-quality video and audio streams the requested quality allows and muxes them losslessly with `ffmpeg` (video and audio are copied, not re-encoded, when the container allows). For Shorts, the vertical resolution is used for the quality cap (`--quality 1080` matches a 1080×1920 Short).

Use `--format` to convert output with `ffmpeg`. Conversion first tries a lossless remux (`-c copy`) and falls back to re-encoding when the container requires it. `mp3` extracts audio.

Use `--template` to change the layout (the file extension is added automatically). Available placeholders:

| Placeholder | Value |
| --- | --- |
| `{username}` | Channel name |
| `{id}` | Video ID |
| `{title}` | Video title, cleaned for filenames |
| `{date}` | Upload date, `YYYY-MM-DD` |
| `{width}`, `{height}` | Selected video dimensions |
| `{ext}` | Final output extension without the dot (after `--format`/`--audio-only`) |
| `{type}` | `video` or `short` |

Re-running the same URL downloads it again and overwrites the old file, unless you pass `--skip-existing`.

Partial downloads keep a `.part` file; the next run resumes with an HTTP `Range` request. Duplicate video IDs in the same run are skipped automatically. `--manifest FILE` appends one JSON object per result (timestamp, URL, kind, media ID, destination, status, size/error).

## How it works

1. Pulls the video ID out of the URL — `watch?v=`, `youtu.be/`, `/shorts/`, `/embed/`, `/live/`, or `/v/`
2. Fetches the watch page for the upload date and title metadata
3. Queries YouTube's public InnerTube player endpoint with mobile/headset clients that return direct stream URLs (no login required); tries a few clients and falls back automatically when YouTube asks one of them to "confirm you're not a bot"
4. Reads available adaptive video formats (H.264, AV1, VP9 up to 4K), audio formats (AAC, Opus), and muxed progressive formats
5. Downloads the chosen video and audio streams — with resume support and a progress bar for single files, or in parallel for batches — and muxes/converts them with `ffmpeg`

## Notes and limitations

- Public videos and Shorts work out of the box. Age-restricted, private, members-only, or bot-checked videos may need `--cookie`, `--cookie-file`, or `--cookies-from-browser`
- High-quality video and audio are served as separate streams on YouTube; combining them needs `ffmpeg` in `PATH`. Without `ffmpeg`, YT-XTractor falls back to a muxed stream when available (typically 360p), and `--audio-only` / `--format` conversion is unavailable
- Live streams are saved from the HLS manifest and require `ffmpeg`
- Subject to YouTube's rate limits and bot checks; failed requests retry up to `--retries` (default 3). If YouTube blocks a client, the next client in the fallback list is tried automatically
- Browser cookie decryption supports Firefox everywhere; Chrome-family decryption relies on the system keychain/`openssl` and may not work on every platform (fall back to `--cookie-file`)
- YT-XTractor talks to YouTube's web endpoints directly. If YouTube changes them, the client version constants at the top of `ytxtractor.py` (`INNERTUBE_CLIENTS`) may need a small update
- `--channel` reads the channel's Videos and Shorts tabs (the first page of each, up to `--limit` unique videos)
- `--audio-only` / `--format mp3` save an mp3; all other formats save a video file

## Development

Tests use only the standard library:

```bash
python3 -m unittest discover -s tests -v
```

CI runs the same tests on Python 3.9 and 3.12 via GitHub Actions.

## Disclaimer

Built for personal use — saving videos you're allowed to save. Respect creators' copyright and YouTube's Terms of Service; please don't redistribute other people's videos without permission.

## License

[MIT](LICENSE) © 2026 Zeekz

---

Made by **Zeekz** · [github.com/Zeeekz](https://github.com/Zeeekz)
