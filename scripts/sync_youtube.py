#!/usr/bin/env python3
"""
Sync public YouTube playlists and their videos from @nageshdhope
into _data/playlists.json without requiring any user YouTube API key.
Uses only Python standard library.
"""

import json
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

CHANNEL_URL = "https://www.youtube.com/@nageshdhope/playlists"
CHANNEL_ID = "UCzlWZ1mg6OKT3UTubqO35aw"
OUTPUT_PATH = Path(__file__).resolve().parent.parent / "_data" / "playlists.json"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


def fetch_html(url: str) -> str:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8", errors="replace")


def fetch_continuation(api_key: str, client_version: str, token: str) -> dict:
    body = json.dumps({
        "context": {
            "client": {
                "clientName": "WEB",
                "clientVersion": client_version,
            }
        },
        "continuation": token,
    }).encode("utf-8")
    req = urllib.request.Request(
        f"https://www.youtube.com/youtubei/v1/browse?key={api_key}",
        data=body,
        headers={**HEADERS, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def extract_yt_initial_data(html: str) -> dict:
    patterns = [
        r"var ytInitialData\s*=\s*(\{.*?\});\s*</script>",
        r'window\["ytInitialData"\]\s*=\s*(\{.*?\});\s*',
    ]
    for pattern in patterns:
        match = re.search(pattern, html, re.DOTALL)
        if match:
            return json.loads(match.group(1))
    raise ValueError("Could not find ytInitialData in YouTube HTML response")


def extract_client_config(html: str) -> tuple[str | None, str | None]:
    api_key_m = re.search(r'"INNERTUBE_API_KEY":"([^"]+)"', html)
    client_ver_m = re.search(r'"INNERTUBE_CLIENT_VERSION":"([^"]+)"', html)
    return (
        api_key_m.group(1) if api_key_m else None,
        client_ver_m.group(1) if client_ver_m else None,
    )


def walk_dict(obj, target_key):
    if isinstance(obj, dict):
        if target_key in obj:
            yield obj[target_key]
        for v in obj.values():
            yield from walk_dict(v, target_key)
    elif isinstance(obj, list):
        for item in obj:
            yield from walk_dict(item, target_key)


def get_text(node) -> str:
    if not node:
        return ""
    if "simpleText" in node:
        return node["simpleText"]
    if "runs" in node:
        return "".join(r.get("text", "") for r in node["runs"])
    return ""


def parse_playlists_from_data(data: dict, seen_ids: set) -> list[dict]:
    playlists = []

    for renderer in walk_dict(data, "gridPlaylistRenderer"):
        pid = renderer.get("playlistId")
        if not pid or pid in seen_ids:
            continue
        seen_ids.add(pid)
        title = get_text(renderer.get("title"))
        count_text = get_text(renderer.get("videoCountText"))
        thumbs = renderer.get("thumbnail", {}).get("thumbnails", [])
        thumb = thumbs[-1]["url"] if thumbs else ""
        playlists.append({
            "id": pid,
            "title": title,
            "videoCountText": count_text,
            "thumbnail": thumb,
            "url": f"https://www.youtube.com/playlist?list={pid}",
        })

    for lockup in walk_dict(data, "lockupViewModel"):
        if lockup.get("contentType") != "LOCKUP_CONTENT_TYPE_PLAYLIST":
            continue
        pid = lockup.get("contentId")
        if not pid or pid in seen_ids:
            continue
        seen_ids.add(pid)

        metadata = lockup.get("metadata", {}).get("lockupMetadataViewModel", {})
        title = metadata.get("title", {}).get("content", "")

        thumb = ""
        thumb_sources = (
            lockup.get("contentImage", {})
            .get("collectionThumbnailViewModel", {})
            .get("primaryThumbnail", {})
            .get("thumbnailViewModel", {})
            .get("image", {})
            .get("sources", [])
        )
        if thumb_sources:
            thumb = thumb_sources[-1].get("url", "")

        count_text = ""
        for badge in walk_dict(lockup, "thumbnailBadgeViewModel"):
            txt = badge.get("text", "")
            if txt:
                count_text = txt
                break

        playlists.append({
            "id": pid,
            "title": title,
            "videoCountText": count_text,
            "thumbnail": thumb,
            "url": f"https://www.youtube.com/playlist?list={pid}",
        })

    return playlists


def parse_videos_from_data(data: dict, playlist_id: str, seen_vids: set) -> list[dict]:
    videos = []

    for renderer in walk_dict(data, "playlistVideoRenderer"):
        vid = renderer.get("videoId")
        if not vid or vid in seen_vids:
            continue
        seen_vids.add(vid)
        title = get_text(renderer.get("title"))
        duration = get_text(renderer.get("lengthText"))
        thumbs = renderer.get("thumbnail", {}).get("thumbnails", [])
        thumb = thumbs[-1]["url"] if thumbs else f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
        videos.append({
            "id": vid,
            "title": title,
            "duration": duration,
            "publishedText": "",
            "thumbnail": thumb,
            "url": f"https://www.youtube.com/watch?v={vid}&list={playlist_id}",
        })

    for lockup in walk_dict(data, "lockupViewModel"):
        if lockup.get("contentType") != "LOCKUP_CONTENT_TYPE_VIDEO":
            continue
        vid = lockup.get("contentId")
        if not vid or vid in seen_vids:
            continue
        seen_vids.add(vid)

        meta_vm = lockup.get("metadata", {}).get("lockupMetadataViewModel", {})
        title = meta_vm.get("title", {}).get("content", "")

        thumb = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
        sources = (
            lockup.get("contentImage", {})
            .get("thumbnailViewModel", {})
            .get("image", {})
            .get("sources", [])
        )
        if sources:
            thumb = sources[-1].get("url", thumb)

        duration = ""
        for badge in walk_dict(lockup, "thumbnailBadgeViewModel"):
            txt = badge.get("text", "")
            if txt:
                duration = txt
                break

        published_text = ""
        rows = (
            meta_vm.get("metadata", {})
            .get("contentMetadataViewModel", {})
            .get("metadataRows", [])
        )
        for row in rows:
            parts = row.get("metadataParts", [])
            for part in parts:
                txt = part.get("text", {}).get("content", "")
                if "ago" in txt:
                    published_text = txt

        videos.append({
            "id": vid,
            "title": title,
            "duration": duration,
            "publishedText": published_text,
            "thumbnail": thumb,
            "url": f"https://www.youtube.com/watch?v={vid}&list={playlist_id}",
        })

    return videos


def fetch_all_playlists() -> list[dict]:
    seen_ids = set()
    playlists = []

    urls = [
        CHANNEL_URL,
        f"https://www.youtube.com/channel/{CHANNEL_ID}/playlists",
        "https://www.youtube.com/@nageshdhope",
    ]

    for url in urls:
        html = fetch_html(url)
        data = extract_yt_initial_data(html)
        playlists.extend(parse_playlists_from_data(data, seen_ids))

        api_key, client_ver = extract_client_config(html)
        if api_key and client_ver:
            conts = list(walk_dict(data, "continuationCommand"))
            while conts:
                token = conts[0].get("token")
                if not token:
                    break
                next_data = fetch_continuation(api_key, client_ver, token)
                more = parse_playlists_from_data(next_data, seen_ids)
                if not more:
                    break
                playlists.extend(more)
                conts = list(walk_dict(next_data, "continuationCommand"))

    return playlists


def fetch_playlist_details(playlist_id: str) -> tuple[str, list[dict]]:
    html = fetch_html(f"https://www.youtube.com/playlist?list={playlist_id}")
    data = extract_yt_initial_data(html)

    description = ""
    for header in walk_dict(data, "playlistHeaderRenderer"):
        description = get_text(header.get("descriptionText"))
        if description:
            break
    if not description:
        for meta in walk_dict(data, "pageHeaderViewModel"):
            desc_node = meta.get("description", {}).get("descriptionPreviewViewModel", {})
            description = desc_node.get("description", {}).get("content", "")
            if description:
                break

    seen_vids = set()
    videos = parse_videos_from_data(data, playlist_id, seen_vids)

    api_key, client_ver = extract_client_config(html)
    if api_key and client_ver:
        conts = list(walk_dict(data, "continuationCommand"))
        while conts:
            token = conts[0].get("token")
            if not token:
                break
            next_data = fetch_continuation(api_key, client_ver, token)
            more = parse_videos_from_data(next_data, playlist_id, seen_vids)
            if not more:
                break
            videos.extend(more)
            conts = list(walk_dict(next_data, "continuationCommand"))

    for idx, video in enumerate(videos, start=1):
        video["index"] = idx

    return description, videos


def main() -> int:
    print(f"Fetching playlists from {CHANNEL_URL} ...")
    playlists = fetch_all_playlists()

    enriched = []
    for pl in playlists:
        print(f"  Fetching videos for: {pl['title']} ({pl['id']})")
        desc, videos = fetch_playlist_details(pl["id"])
        if not pl["thumbnail"] and videos:
            pl["thumbnail"] = videos[0]["thumbnail"]
        pl["description"] = desc
        pl["videoCount"] = len(videos)
        pl["videos"] = videos
        enriched.append(pl)

    payload = {
        "channelHandle": "@nageshdhope",
        "channelId": CHANNEL_ID,
        "channelUrl": "https://www.youtube.com/@nageshdhope",
        "syncedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "playlists": enriched,
    }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Saved {len(enriched)} playlists to {OUTPUT_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
