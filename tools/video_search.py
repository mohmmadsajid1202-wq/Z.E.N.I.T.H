from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import re
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse
import webbrowser

from ddgs import DDGS
import requests

from config import DOWNLOADED_IMAGES_DIR
from tools.image_search import display_image, download_thumbnail

VIDEO_BATCH_SIZE = 5
MAX_VIDEO_WORKERS = 5

last_video_results: List[Dict] = []


_VIDEO_CMD_RE = re.compile(
    r"(?:^|\s)(?:please\s+)?(?:show|give|find|search|play|watch|display)\s+(?:me\s+)?(?:an?\s+)?(?:videos?)(?:\s+(?:of|for))?(?=\s|$)",
    re.IGNORECASE,
)


def clean_video_query(query: str) -> str:
    cleaned = _VIDEO_CMD_RE.sub(" ", (query or "").strip())
    if re.search(r"\b(?:dikhao|chalao|batao|bhejo)\b", cleaned, re.IGNORECASE):
        cleaned = re.sub(r"\b(?:ka|ki|ke|videos?|clips?|dikhao|chalao|batao|bhejo)\b", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"^(?:please|of|for)\s+", "", cleaned.strip(), flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+(?:please)$", "", cleaned.strip(), flags=re.IGNORECASE)
    return " ".join(cleaned.split())


def parse_video_filters(raw_query: str) -> Tuple[str, Dict[str, Optional[str]]]:
    text = (raw_query or "").strip()
    lowered = f" {text.lower()} "
    filters: Dict[str, Optional[str]] = {
        "resolution": None,
        "duration": None,
    }

    if any(k in lowered for k in (" hd ", " 4k ", " high res ", " high quality ")):
        filters["resolution"] = "high"

    if any(k in lowered for k in (" short ", " quick ", " clip ")):
        filters["duration"] = "short"
    elif " medium " in lowered:
        filters["duration"] = "medium"
    elif any(k in lowered for k in (" long ", " full ")):
        filters["duration"] = "long"

    return text, filters


def _extract_yt_data(html_text: str) -> Optional[Dict]:
    for pat in (
        r"var ytInitialData\s*=\s*(\{.*?\});\s*</script>",
        r"ytInitialData\s*=\s*(\{.*?\});",
    ):
        match = re.search(pat, html_text, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(1))
            except Exception:
                continue
    return None


def _search_youtube_fallback(query: str, max_results: int = 12) -> List[Dict]:
    """Fallback video search parsing YouTube's public search page when DuckDuckGo returns no results."""
    data = None
    for attempt_timeout in (6, 9):
        try:
            resp = requests.get(
                "https://www.youtube.com/results",
                params={"search_query": query},
                headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                    "Accept-Language": "en-US,en;q=0.9",
                },
                timeout=attempt_timeout,
            )
            resp.raise_for_status()
            data = _extract_yt_data(resp.text)
            if data:
                break
        except Exception as error:
            print(f"Z.E.N.I.T.H: YouTube fallback error: {error}")

    results: List[Dict] = []
    seen_ids = set()

    def _add_video(vid: str, title: str, dur: str = "", uploader: str = "YouTube"):
        if not vid or vid in seen_ids or len(results) >= max_results:
            return
        seen_ids.add(vid)
        results.append({
            "title": title or "YouTube Video",
            "content": f"https://www.youtube.com/watch?v={vid}",
            "embed_url": f"https://www.youtube.com/embed/{vid}",
            "duration": dur or "",
            "publisher": "YouTube",
            "uploader": uploader or "YouTube",
            "images": {
                "large": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                "medium": f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg",
            },
        })

    def _walk(node):
        if len(results) >= max_results:
            return
        if isinstance(node, dict):
            for key in ("videoRenderer", "compactVideoRenderer", "gridVideoRenderer"):
                vr = node.get(key)
                if isinstance(vr, dict) and vr.get("videoId"):
                    runs = (vr.get("title") or {}).get("runs") or [{}]
                    title = runs[0].get("text") or (vr.get("title") or {}).get("simpleText") or "YouTube Video"
                    dur = (vr.get("lengthText") or {}).get("simpleText") or ""
                    owner_runs = (vr.get("ownerText") or {}).get("runs") or [{}]
                    uploader = owner_runs[0].get("text") or "YouTube"
                    _add_video(vr["videoId"], title, dur, uploader)
                    return

            lvm = node.get("lockupViewModel")
            if isinstance(lvm, dict) and lvm.get("contentId") and lvm.get("contentType") == "LOCKUP_CONTENT_TYPE_VIDEO":
                vid = lvm["contentId"]
                meta_title = ((lvm.get("metadata") or {}).get("lockupMetadataViewModel") or {}).get("title") or {}
                title = meta_title.get("content") or "YouTube Video"
                _add_video(vid, title)
                return

            for val in node.values():
                _walk(val)
        elif isinstance(node, list):
            for item in node:
                _walk(item)

    if data:
        _walk(data)
    if results:
        return results

    # Final fallback: web text search restricted to YouTube watch links
    try:
        with DDGS(timeout=5) as ddgs:
            for item in ddgs.text(f"site:youtube.com/watch {query}", max_results=max_results * 2):
                href = item.get("href") or ""
                m = re.search(r"[?&]v=([A-Za-z0-9_-]{11})", href)
                if m:
                    _add_video(m.group(1), item.get("title") or "YouTube Video")
    except Exception:
        pass
    return results


def _search_ddg_videos(query: str, kwargs: Dict) -> List[Dict]:
    with DDGS(timeout=5) as ddgs:
        return list(ddgs.videos(query, **kwargs))


def search_videos(
    query: str,
    resolution: Optional[str] = None,
    duration: Optional[str] = None,
    max_results: int = 12,
) -> List[Dict]:
    kwargs = {
        "region": "in-en",
        "safesearch": "moderate",
        "max_results": max_results,
    }
    if resolution:
        kwargs["resolution"] = resolution
    if duration:
        kwargs["duration"] = duration

    pool = ThreadPoolExecutor(max_workers=1)
    try:
        future = pool.submit(_search_ddg_videos, query, kwargs)
        results = future.result(timeout=6.0)
        if results:
            return results
    except Exception as error:
        print(f"Z.E.N.I.T.H: Video search error: {error}")
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    yt_query = f"{query} short" if duration == "short" else query
    return _search_youtube_fallback(yt_query, max_results=max_results)


def _pick_thumbnail_url(item: Dict) -> Optional[str]:
    images = item.get("images") or {}
    if isinstance(images, dict):
        return images.get("large") or images.get("medium") or images.get("small")
    return None


def _safe_slug(text: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")
    return slug[:40] or "video"


def fetch_videos(
    query: str,
    max_results: int = VIDEO_BATCH_SIZE,
    save_to_disk: bool = True,
    resolution: Optional[str] = None,
    duration: Optional[str] = None,
) -> List[Dict]:
    global last_video_results

    stripped = clean_video_query(query)
    parsed_query, auto_filters = parse_video_filters(stripped)
    if not parsed_query:
        return []

    raw_results = search_videos(
        parsed_query,
        resolution=resolution or auto_filters.get("resolution"),
        duration=duration or auto_filters.get("duration"),
        max_results=max(10, max_results * 2),
    )
    if not raw_results:
        return []

    selected = raw_results[:max_results]
    if save_to_disk:
        DOWNLOADED_IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    slug = _safe_slug(parsed_query)

    thumbs: Dict[int, Optional[bytes]] = {}
    pool = ThreadPoolExecutor(max_workers=MAX_VIDEO_WORKERS)
    try:
        future_map = {
            pool.submit(download_thumbnail, _pick_thumbnail_url(r)): idx
            for idx, r in enumerate(selected)
            if _pick_thumbnail_url(r)
        }
        for future in as_completed(future_map, timeout=5.0):
            idx = future_map[future]
            try:
                thumbs[idx] = future.result()
            except Exception:
                thumbs[idx] = None
    except TimeoutError:
        pass
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    items: List[Dict] = []
    for idx, r in enumerate(selected, start=1):
        thumb_bytes = thumbs.get(idx - 1)
        thumb_path = None
        if save_to_disk and thumb_bytes:
            target = DOWNLOADED_IMAGES_DIR / f"vid_{slug}_{idx}.jpg"
            target.write_bytes(thumb_bytes)
            thumb_path = str(target)

        url = r.get("content") or r.get("embed_url") or ""
        items.append({
            "index": idx,
            "title": r.get("title") or "Untitled Video",
            "url": url,
            "embed_url": r.get("embed_url") or "",
            "duration": r.get("duration") or "",
            "publisher": r.get("publisher") or r.get("uploader") or "",
            "bytes": thumb_bytes,
            "path": thumb_path,
        })

    last_video_results = items
    return items


def show_videos(query: str, max_results: int = VIDEO_BATCH_SIZE) -> List[Dict]:
    stripped = clean_video_query(query)
    if not stripped:
        print("Z.E.N.I.T.H: Please specify what video to search for.")
        return []

    print(f"\nZ.E.N.I.T.H: Searching videos for {stripped}...")
    items = fetch_videos(stripped, max_results=max_results, save_to_disk=False)
    if not items:
        print("Z.E.N.I.T.H: No videos found.")
        return []

    for item in items:
        dur = f" [{item['duration']}]" if item["duration"] else ""
        pub = f" • {item['publisher']}" if item["publisher"] else ""
        print(f"\nVideo {item['index']}: {item['title']}{dur}{pub}")
        if item.get("bytes"):
            display_image(item["bytes"])
        print(f"Link: {item['url']}\n")

    print("Z.E.N.I.T.H: Type 'play 1' (or 'play 2'...) to open a video in your browser.")
    return items


def parse_video_selection(text: str) -> Optional[int]:
    lowered = (text or "").lower().strip()
    m = re.search(r"\b(\d+)\b", lowered)
    if m:
        return int(m.group(1))
    ordinals = {
        "first": 1, "one": 1, "pehla": 1, "pehle": 1,
        "second": 2, "two": 2, "doosra": 2, "dusra": 2,
        "third": 3, "three": 3, "teesra": 3, "tisra": 3,
        "fourth": 4, "chautha": 4,
        "fifth": 5, "panchwa": 5,
    }
    for word, idx in ordinals.items():
        if word in lowered:
            return idx
    if lowered in {"play", "watch", "open video", "play video"}:
        return 1
    return None


def get_video_selection(index: int = 1) -> Tuple[Optional[Dict], str]:
    if not last_video_results:
        return None, "No recent video results available. Search for a video first."
    if index < 1 or index > len(last_video_results):
        return None, f"Video #{index} is out of range (1–{len(last_video_results)})."

    item = last_video_results[index - 1]
    url = item.get("url", "")
    try:
        parsed = urlparse(url)
    except ValueError:
        return None, f"Invalid video URL for #{index}."
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None, f"Invalid video URL for #{index}."
    return item, ""


def open_video(index: int = 1) -> str:
    item, err = get_video_selection(index)
    if not item:
        return err
    url = item["url"]
    webbrowser.open(url)
    return f"Playing Video #{index} in browser: {item['title']} ({url})"
