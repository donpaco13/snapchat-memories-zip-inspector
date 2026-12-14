# snapchat-memories-zip-inspector

`snapchat-memories-zip-inspector` is a local, zero-dependency Python 3 CLI and single-file HTML inspector for Snapchat My Data exports. It reads `json/memories_history.json` or full `.zip` archives on your device to report photo and video totals, GPS coverage, year-by-year counts, split 10-second video clips, missing dates, and January 2027 archiving candidates.

## What it inspects

From `memories_history.json`:
- Total Memories listed in `Saved Media`, split into photos (`Image`) and videos (`Video`)
- Oldest and newest UTC capture timestamps (supports both `YYYY-MM-DD HH:MM:SS UTC` and legacy `YYYY-MM-DD HH:MM:SS`)
- Entries with valid GPS coordinates (`Latitude, Longitude: lat, lon`, excluding `0.0, 0.0` and out-of-range values)
- Entries with unreadable dates
- Year-by-year breakdown in UTC
- Count of dated Memories captured before `2026-01-01 00:00:00 UTC` (more than one year old on January 1, 2027)

When you pass one or more `.zip` files to `inspect.py`:
- Total uncompressed size of the `memories/` folder compared against the 5 GB complimentary limit
- Separate `-overlay.*` caption and sticker files paired with `-main.*` media files
- ZIP-to-JSON date alignment using DOS entry timestamps and whole-hour timezone offsets (+/- 2 seconds window) to count matched, ambiguous, and undated media files
- Candidate split videos (`.mp4` files inside `memories/` within 12 seconds of a neighbor, plus MP4 `mvhd` duration checks for 9 to 11 second clips)

## Browser usage (zero setup)

Open [index.html](index.html) directly in any modern browser and drop your `memories_history.json` file (located in `json/` inside the first ZIP of your Snapchat My Data export).

The page makes zero external network requests, loads no third-party scripts or fonts, and keeps your file in browser memory.

## CLI usage (Python 3 standard library only)

Requires Python 3.10 or newer. No `pip install` needed.

Inspect a single `memories_history.json`:

```bash
python3 inspect.py path/to/memories_history.json
```

Inspect a Snapchat My Data ZIP (or all split ZIPs at once):

```bash
python3 inspect.py mydata.zip
python3 inspect.py mydata.zip mydata-2.zip mydata-3.zip
```

Output machine-readable JSON or change the archiving reference date:

```bash
python3 inspect.py path/to/memories_history.json --json
python3 inspect.py path/to/memories_history.json --cutoff 2027-01-01
```

## Notes on the Snapchat export format

Snapchat puts `memories_history.json` in the `json/` folder of the first ZIP archive only. Since 2026, filenames inside `memories/` no longer carry a direct ID linking them to a row in `memories_history.json`; the ZIP entry timestamp (2-second DOS resolution) is the only link between a media file and its JSON entry.

The January 2027 archiving figure reported from JSON alone counts every Memory older than one year on January 1, 2027. Under the Snapchat storage policy, your oldest 5 GB stay unarchived, and that depends on file sizes that `memories_history.json` doesn't store.

For a full field-by-field reference on the file format, see the [memories_history.json guide](https://getmemoriesout.com/en/guides/memories-history-json).

## Privacy and license

Everything runs locally on your machine. Nothing is uploaded, logged, or sent over the network.

Licensed under the [MIT License](LICENSE). Copyright (c) 2026 François.

---

Need to restore EXIF dates and GPS coordinates, merge separate caption and sticker overlays, or rejoin split 10-second videos? [GetMemoriesOut](https://getmemoriesout.com) does it in the browser on a computer, Android or iPhone, with no Snapchat login. Your photos and videos never leave your device. Free trial on 500 Memories.

This inspector and GetMemoriesOut are not affiliated with Snap Inc.
