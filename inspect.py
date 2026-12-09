#!/usr/bin/env python3
"""Inspect Snapchat My Data exports (memories_history.json or .zip archives).

Zero external dependencies (Python 3 standard library only). Runs 100% locally.
"""

from __future__ import annotations

import argparse
import bisect
import datetime as dt
import json
import re
import struct
import sys
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Any

DATE_RE = re.compile(
    r"^\s*(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2}):(\d{2})(?:\s*UTC)?\s*$"
)
LOCATION_RE = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)")

PHOTO_RE = re.compile(r"\.(?:jpe?g|png|webp|heic)$", re.IGNORECASE)
VIDEO_RE = re.compile(r"\.(?:mp4|mov|m4v)$", re.IGNORECASE)
OVERLAY_RE = re.compile(r"-overlay\.[^./]+$", re.IGNORECASE)
MAIN_RE = re.compile(r"-main(?:-001)?\.[^./]+$", re.IGNORECASE)
MEMORIES_JSON_RE = re.compile(r"(?:^|/)memories_history\.json$", re.IGNORECASE)
IN_MEMORIES_RE = re.compile(r"(?:^|/)memories/", re.IGNORECASE)
SKIPPED_RE = (
    re.compile(r"/$"),
    re.compile(r"(?:^|/)__MACOSX/"),
    re.compile(r"(?:^|/)\._[^/]*$"),
)

# Whole-hour offsets tried when aligning ZIP DOS timestamps to UTC JSON entries.
OFFSET_HOURS = [0, *range(1, 15), *range(-1, -15, -1)]
MATCH_WINDOW_SECONDS = 2
NEIGHBOUR_VIDEO_SECONDS = 12
FIVE_GB_BYTES = 5_000_000_000


def parse_date_utc(value: Any) -> dt.datetime | None:
    """Parse 'YYYY-MM-DD HH:MM:SS UTC' (current) or 'YYYY-MM-DD HH:MM:SS' (legacy)."""
    if not isinstance(value, str):
        return None
    match = DATE_RE.match(value)
    if not match:
        return None
    year, month, day, hour, minute, second = (int(part) for part in match.groups())
    try:
        return dt.datetime(year, month, day, hour, minute, second, tzinfo=dt.timezone.utc)
    except ValueError:
        return None


def parse_location(value: Any) -> tuple[float, float] | None:
    """Parse 'Latitude, Longitude: 48.8584, 2.2945'. Treats 0,0 as absent."""
    if not isinstance(value, str):
        return None
    tail = value[value.find(":") + 1 :] if ":" in value else value
    match = LOCATION_RE.match(tail)
    if not match:
        return None
    lat = float(match.group(1))
    lon = float(match.group(2))
    if lat == 0.0 and lon == 0.0:
        return None
    if abs(lat) > 90.0 or abs(lon) > 180.0:
        return None
    return (lat, lon)


def parse_media_kind(value: Any) -> str:
    """Return 'video' when Media Type is Video (case-insensitive), else 'photo'."""
    if isinstance(value, str) and value.strip().lower() == "video":
        return "video"
    return "photo"


def parse_memories_json_text(text: str) -> list[dict[str, Any]]:
    """Parse memories_history.json text into normalized Memory records."""
    cleaned = text.lstrip("\ufeff")
    try:
        root = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in memories_history.json: {exc}") from exc

    if isinstance(root, list):
        raw_lines = root
    elif isinstance(root, dict) and isinstance(root.get("Saved Media"), list):
        raw_lines = root["Saved Media"]
    else:
        raise ValueError(
            "Expected an object with a 'Saved Media' array (or a top-level array)."
        )

    records: list[dict[str, Any]] = []
    for index, entry in enumerate(raw_lines):
        fields = entry if isinstance(entry, dict) else {}
        records.append(
            {
                "index": index,
                "date": parse_date_utc(fields.get("Date")),
                "kind": parse_media_kind(fields.get("Media Type")),
                "location": parse_location(fields.get("Location")),
                "has_download_link": bool(
                    isinstance(fields.get("Download Link"), str)
                    and fields["Download Link"].strip()
                ),
                "has_media_download_url": bool(
                    isinstance(fields.get("Media Download Url"), str)
                    and fields["Media Download Url"].strip()
                ),
            }
        )
    return records


def classify_zip_path(path: str) -> str:
    """Classify a ZIP entry path as photo, video, overlay, json, other, or skipped."""
    normalized = path.replace("\\", "/")
    if any(pattern.search(normalized) for pattern in SKIPPED_RE):
        return "skipped"
    if MEMORIES_JSON_RE.search(normalized):
        return "json"
    is_photo = bool(PHOTO_RE.search(normalized))
    is_video = bool(VIDEO_RE.search(normalized))
    if (not is_photo and not is_video) or not IN_MEMORIES_RE.search(normalized):
        return "other"
    if OVERLAY_RE.search(normalized):
        return "overlay"
    return "video" if is_video else "photo"


def overlay_key(path: str) -> str | None:
    """Return the shared prefix for a media file and its -overlay sibling, or None."""
    normalized = path.replace("\\", "/")
    role = classify_zip_path(normalized)
    if role == "overlay":
        match = OVERLAY_RE.search(normalized)
    elif role in ("photo", "video"):
        match = MAIN_RE.search(normalized)
    else:
        return None
    return normalized[: match.start()] if match else None


def zip_info_timestamp(info: zipfile.ZipInfo) -> int | None:
    """Read a ZipInfo DOS clock tuple as epoch seconds (treating clock as UTC)."""
    year, month, day, hour, minute, second = info.date_time
    try:
        ts = dt.datetime(year, month, day, hour, minute, second, tzinfo=dt.timezone.utc)
    except ValueError:
        return None
    return int(ts.timestamp())


def read_mp4_duration_from_zip(zf: zipfile.ZipFile, info: zipfile.ZipInfo) -> float | None:
    """Best-effort read of MP4 mvhd duration (seconds) without unpacking large payloads."""
    if info.file_size > 25 * 1024 * 1024:
        return None
    try:
        data = zf.read(info)
    except Exception:
        return None
    return parse_mp4_mvhd_duration(data)


def parse_mp4_mvhd_duration(data: bytes) -> float | None:
    """Extract movie duration in seconds from top-level moov -> mvhd box."""
    end = len(data)
    pos = 0
    while pos + 8 <= end:
        size, box_type = struct.unpack_from(">I4s", data, pos)
        header = 8
        if size == 1:
            if pos + 16 > end:
                return None
            size = struct.unpack_from(">Q", data, pos + 8)[0]
            header = 16
        elif size == 0:
            size = end - pos
        if size < header or pos + size > end:
            return None
        if box_type == b"moov":
            return _find_mvhd_duration(data, pos + header, pos + size)
        pos += size
    return None


def _find_mvhd_duration(data: bytes, start: int, end: int) -> float | None:
    pos = start
    while pos + 8 <= end:
        size, box_type = struct.unpack_from(">I4s", data, pos)
        header = 8
        if size == 1:
            if pos + 16 > end:
                return None
            size = struct.unpack_from(">Q", data, pos + 8)[0]
            header = 16
        elif size == 0:
            size = end - pos
        if size < header or pos + size > end:
            return None
        if box_type == b"mvhd":
            body = pos + header
            if body + 20 > pos + size:
                return None
            version = data[body]
            if version == 1:
                if body + 32 > pos + size:
                    return None
                timescale = struct.unpack_from(">I", data, body + 20)[0]
                duration = struct.unpack_from(">Q", data, body + 24)[0]
            else:
                timescale = struct.unpack_from(">I", data, body + 12)[0]
                duration = struct.unpack_from(">I", data, body + 16)[0]
            if timescale == 0:
                return None
            return duration / timescale
        pos += size
    return None


def analyze_records(
    records: list[dict[str, Any]], archive_start: dt.datetime
) -> dict[str, Any]:
    """Compute core counts, date range, GPS coverage, year table, and archive estimate."""
    cutoff = dt.datetime(
        archive_start.year - 1,
        archive_start.month,
        archive_start.day,
        tzinfo=dt.timezone.utc,
    )

    photos = 0
    videos = 0
    with_gps = 0
    with_download_link = 0
    with_media_download_url = 0
    older_than_1y = 0
    recent = 0
    undated = 0
    oldest: dt.datetime | None = None
    newest: dt.datetime | None = None
    years_map: dict[int, dict[str, int]] = defaultdict(lambda: {"photos": 0, "videos": 0})

    for record in records:
        kind = record["kind"]
        if kind == "video":
            videos += 1
        else:
            photos += 1

        if record["location"] is not None:
            with_gps += 1
        if record["has_download_link"]:
            with_download_link += 1
        if record["has_media_download_url"]:
            with_media_download_url += 1

        stamp: dt.datetime | None = record["date"]
        if stamp is None:
            undated += 1
            continue

        if oldest is None or stamp < oldest:
            oldest = stamp
        if newest is None or stamp > newest:
            newest = stamp

        if stamp < cutoff:
            older_than_1y += 1
        else:
            recent += 1

        bucket = years_map[stamp.year]
        if kind == "video":
            bucket["videos"] += 1
        else:
            bucket["photos"] += 1

    years = []
    for year in sorted(years_map):
        y_photos = years_map[year]["photos"]
        y_videos = years_map[year]["videos"]
        full_year_older = dt.datetime(year + 1, 1, 1, tzinfo=dt.timezone.utc) <= cutoff
        years.append(
            {
                "year": year,
                "photos": y_photos,
                "videos": y_videos,
                "total": y_photos + y_videos,
                "fully_older_than_1y": full_year_older,
            }
        )

    return {
        "total": len(records),
        "photos": photos,
        "videos": videos,
        "with_gps": with_gps,
        "without_gps": len(records) - with_gps,
        "undated": undated,
        "oldest_utc": oldest.strftime("%Y-%m-%d %H:%M:%S UTC") if oldest else None,
        "newest_utc": newest.strftime("%Y-%m-%d %H:%M:%S UTC") if newest else None,
        "archive_start_utc": archive_start.strftime("%Y-%m-%d"),
        "archive_cutoff_utc": cutoff.strftime("%Y-%m-%d"),
        "older_than_1y_candidates": older_than_1y,
        "within_last_year": recent,
        "with_download_link": with_download_link,
        "with_media_download_url": with_media_download_url,
        "years": years,
    }


def align_zip_files_to_records(
    media_entries: list[dict[str, Any]], records: list[dict[str, Any]]
) -> dict[str, Any]:
    """Match ZIP media files to JSON records using DOS time + whole-hour offset (+/- 2 s)."""
    dated = sorted(
        (int(r["date"].timestamp()), r["index"])
        for r in records
        if r["date"] is not None
    )
    dated_ts = [item[0] for item in dated]

    def lines_near(target_ts: int) -> list[tuple[int, int]]:
        lo = bisect.bisect_left(dated_ts, target_ts - MATCH_WINDOW_SECONDS)
        out: list[tuple[int, int]] = []
        i = lo
        while i < len(dated) and dated[i][0] <= target_ts + MATCH_WINDOW_SECONDS:
            out.append(dated[i])
            i += 1
        return out

    best_offset: int | None = None
    best_aligned = 0
    if media_entries and dated:
        for hours in OFFSET_HOURS:
            shift = hours * 3600
            aligned = 0
            for entry in media_entries:
                zts = entry["zip_time"]
                if zts is not None and lines_near(zts + shift):
                    aligned += 1
            if aligned > best_aligned:
                best_aligned = aligned
                best_offset = hours
        if best_offset is None or best_aligned * 2 < len(media_entries):
            best_offset = None

    found_records = [False] * len(records)
    sure_count = 0
    ambiguous_count = 0
    unmatched_count = 0

    if best_offset is None:
        unmatched_count = len(media_entries)
    else:
        shift = best_offset * 3600
        for entry in media_entries:
            zts = entry["zip_time"]
            if zts is None:
                unmatched_count += 1
                continue
            candidates = lines_near(zts + shift)
            if not candidates:
                unmatched_count += 1
                continue
            for _, rec_idx in candidates:
                found_records[rec_idx] = True
            unique_timestamps = {ts for ts, _ in candidates}
            if len(unique_timestamps) == 1:
                sure_count += 1
            else:
                ambiguous_count += 1

    return {
        "detected_offset_hours": best_offset,
        "media_files_total": len(media_entries),
        "matched_sure_date": sure_count,
        "ambiguous_date": ambiguous_count,
        "missing_date": unmatched_count,
        "json_entries_without_file": sum(1 for matched in found_records if not matched),
    }


def detect_split_videos(media_entries: list[dict[str, Any]]) -> dict[str, Any]:
    """Identify .mp4 files in memories/ within 12 s of a neighbor (10 s split-clip candidates)."""
    mp4s = [
        entry
        for entry in media_entries
        if entry["role"] == "video"
        and entry["path"].lower().endswith(".mp4")
        and entry["zip_time"] is not None
    ]
    mp4s.sort(key=lambda item: (item["zip_time"], item["path"]))

    groups: list[list[dict[str, Any]]] = []
    for entry in mp4s:
        if (
            groups
            and entry["zip_time"] - groups[-1][-1]["zip_time"]
            <= NEIGHBOUR_VIDEO_SECONDS
        ):
            groups[-1].append(entry)
        else:
            groups.append([entry])

    candidate_groups = [group for group in groups if len(group) >= 2]
    ten_sec_clips = 0
    for group in candidate_groups:
        for item in group:
            dur = item.get("duration_s")
            if dur is not None and 9.0 <= dur <= 11.0:
                ten_sec_clips += 1

    return {
        "candidate_groups": len(candidate_groups),
        "candidate_clips": sum(len(group) for group in candidate_groups),
        "clips_with_10s_mvhd_duration": ten_sec_clips,
    }


def inspect_paths(
    paths: list[Path], archive_start: dt.datetime
) -> dict[str, Any]:
    """Inspect one JSON file or one/several Snapchat My Data ZIP archives."""
    json_texts: list[tuple[str, str]] = []
    media_entries: list[dict[str, Any]] = []
    overlay_keys_present: set[str] = set()
    overlay_count = 0
    memories_total_bytes = 0
    zip_files_read: list[str] = []

    for path in paths:
        if not path.exists():
            raise FileNotFoundError(f"File not found: {path}")

        if zipfile.is_zipfile(path):
            zip_files_read.append(str(path))
            with zipfile.ZipFile(path, "r") as zf:
                infos = zf.infolist()
                # First pass: collect entries and classify roles
                temp_entries: list[tuple[zipfile.ZipInfo, str, str]] = []
                for info in infos:
                    norm_path = info.filename.replace("\\", "/")
                    role = classify_zip_path(norm_path)
                    if role == "skipped":
                        continue
                    if role == "json":
                        raw_bytes = zf.read(info)
                        json_texts.append(
                            (f"{path.name}:{norm_path}", raw_bytes.decode("utf-8", errors="replace"))
                        )
                    elif role == "overlay":
                        overlay_count += 1
                        memories_total_bytes += info.file_size
                        key = overlay_key(norm_path)
                        if key is not None:
                            overlay_keys_present.add(key)
                    elif role in ("photo", "video"):
                        memories_total_bytes += info.file_size
                        temp_entries.append((info, norm_path, role))

                # Identify mp4 neighbors before reading mvhd boxes so large zips stay fast
                mp4_times = sorted(
                    zip_info_timestamp(info)
                    for info, norm_path, role in temp_entries
                    if role == "video"
                    and norm_path.lower().endswith(".mp4")
                    and zip_info_timestamp(info) is not None
                )
                neighbor_times: set[int] = set()
                for idx in range(1, len(mp4_times)):
                    if mp4_times[idx] - mp4_times[idx - 1] <= NEIGHBOUR_VIDEO_SECONDS:
                        neighbor_times.add(mp4_times[idx - 1])
                        neighbor_times.add(mp4_times[idx])

                for info, norm_path, role in temp_entries:
                    zts = zip_info_timestamp(info)
                    duration_s: float | None = None
                    if (
                        role == "video"
                        and norm_path.lower().endswith(".mp4")
                        and zts in neighbor_times
                    ):
                        duration_s = read_mp4_duration_from_zip(zf, info)
                    media_entries.append(
                        {
                            "archive": path.name,
                            "path": norm_path,
                            "role": role,
                            "size": info.file_size,
                            "zip_time": zts,
                            "overlay_key": overlay_key(norm_path),
                            "duration_s": duration_s,
                        }
                    )
        else:
            json_texts.append((str(path), path.read_text(encoding="utf-8", errors="replace")))

    if not json_texts:
        raise ValueError(
            "No memories_history.json found. If your export has multiple ZIPs, pass the first ZIP (the one holding json/memories_history.json) or pass all ZIPs together."
        )

    source_label, primary_json = json_texts[0]
    records = parse_memories_json_text(primary_json)
    summary = analyze_records(records, archive_start)

    result: dict[str, Any] = {
        "json_source": source_label,
        "summary": summary,
    }

    if zip_files_read:
        paired_overlays = sum(
            1
            for entry in media_entries
            if entry["overlay_key"] is not None
            and entry["overlay_key"] in overlay_keys_present
        )
        alignment = align_zip_files_to_records(media_entries, records)
        split_videos = detect_split_videos(media_entries)
        result["zip_inspection"] = {
            "archives_read": len(zip_files_read),
            "memories_media_files": len(media_entries),
            "memories_photos_in_zip": sum(1 for e in media_entries if e["role"] == "photo"),
            "memories_videos_in_zip": sum(1 for e in media_entries if e["role"] == "video"),
            "overlay_files": overlay_count,
            "media_with_overlay": paired_overlays,
            "memories_uncompressed_bytes": memories_total_bytes,
            "memories_uncompressed_gb": round(memories_total_bytes / 1_000_000_000, 3),
            "exceeds_5gb_free_limit": memories_total_bytes > FIVE_GB_BYTES,
            "date_alignment": alignment,
            "split_videos": split_videos,
        }

    return result


def format_report(data: dict[str, Any]) -> str:
    """Format inspection results as a clean terminal report."""
    s = data["summary"]
    total = s["total"]
    photo_pct = (s["photos"] / total * 100.0) if total else 0.0
    video_pct = (s["videos"] / total * 100.0) if total else 0.0
    gps_pct = (s["with_gps"] / total * 100.0) if total else 0.0

    lines = [
        "Snapchat Memories Inspection Report",
        "===================================",
        f"Source: {data['json_source']}",
        "",
        "Overview",
        "--------",
        f"Total Memories listed:  {total:,}",
        f"Photos (Image):         {s['photos']:,} ({photo_pct:.1f}%)",
        f"Videos (Video):         {s['videos']:,} ({video_pct:.1f}%)",
        f"With GPS coordinates:   {s['with_gps']:,} ({gps_pct:.1f}%)",
        f"Without GPS location:   {s['without_gps']:,}",
        f"Unreadable date:        {s['undated']:,}",
        f"Oldest Memory (UTC):    {s['oldest_utc'] or 'n/a'}",
        f"Newest Memory (UTC):    {s['newest_utc'] or 'n/a'}",
        "",
        f"January 2027 Archiving Estimate (reference date: {s['archive_start_utc']})",
        "-------------------------------------------------------------------",
        f"Older than 1 year (before {s['archive_cutoff_utc']}): {s['older_than_1y_candidates']:,}",
        f"Within last year (from {s['archive_cutoff_utc']}):   {s['within_last_year']:,}",
        "Note: Snapchat states that starting in January 2027, Memories older than",
        "1 year outside your oldest 5 GB will be archived. memories_history.json",
        "does not include file sizes, so this count shows all candidates over 1 year old.",
        "",
        "Year-by-Year Breakdown (UTC)",
        "----------------------------",
        f"{'Year':<6} {'Total':>8} {'Photos':>8} {'Videos':>8}  {'Archive status'}",
    ]

    for row in s["years"]:
        status = "older than 1y" if row["fully_older_than_1y"] else "within last year"
        lines.append(
            f"{row['year']:<6} {row['total']:>8,} {row['photos']:>8,} {row['videos']:>8,}  {status}"
        )

    if "zip_inspection" in data:
        z = data["zip_inspection"]
        a = z["date_alignment"]
        v = z["split_videos"]
        if a["detected_offset_hours"] is None:
            offset_str = "not detected"
        else:
            local_utc_offset = -a["detected_offset_hours"]
            offset_str = f"UTC{local_utc_offset:+d}h" if local_utc_offset != 0 else "UTC"
        size_flag = "over 5 GB free limit" if z["exceeds_5gb_free_limit"] else "within 5 GB free limit"
        paired_word = "file" if z["media_with_overlay"] == 1 else "files"
        lines.extend(
            [
                "",
                "ZIP Archive Inspection",
                "----------------------",
                f"ZIP archives read:      {z['archives_read']}",
                f"Media files in ZIP:     {z['memories_media_files']:,} ({z['memories_photos_in_zip']:,} photos, {z['memories_videos_in_zip']:,} videos)",
                f"Overlay files (text):   {z['overlay_files']:,} ({z['media_with_overlay']:,} media {paired_word} paired)",
                f"Memories folder size:   {z['memories_uncompressed_gb']:.3f} GB ({size_flag})",
                f"ZIP clock offset:       {offset_str}",
                f"Sure date matches:      {a['matched_sure_date']:,}",
                f"Ambiguous dates:        {a['ambiguous_date']:,}",
                f"Missing dates in ZIP:   {a['missing_date']:,}",
                f"JSON lines w/o file:    {a['json_entries_without_file']:,}",
                f"Split video groups:     {v['candidate_groups']:,} ({v['candidate_clips']:,} clips within 12 s; {v['clips_with_10s_mvhd_duration']:,} at 9-11 s)",
            ]
        )

    return "\n".join(lines)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Inspect a Snapchat memories_history.json file or My Data .zip archive(s) locally."
        )
    )
    parser.add_argument(
        "inputs",
        nargs="+",
        type=Path,
        help="Path to memories_history.json or one or more Snapchat My Data .zip files.",
    )
    parser.add_argument(
        "--cutoff",
        default="2027-01-01",
        help="Archiving reference date in YYYY-MM-DD (default: 2027-01-01).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Output machine-readable JSON instead of the text report.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        year, month, day = (int(part) for part in args.cutoff.split("-"))
        archive_start = dt.datetime(year, month, day, tzinfo=dt.timezone.utc)
    except ValueError:
        print(f"Error: invalid --cutoff date '{args.cutoff}'. Use YYYY-MM-DD.", file=sys.stderr)
        return 1

    try:
        result = inspect_paths(args.inputs, archive_start)
    except (FileNotFoundError, ValueError, zipfile.BadZipFile) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.as_json:
        print(json.dumps(result, indent=2))
    else:
        print(format_report(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
