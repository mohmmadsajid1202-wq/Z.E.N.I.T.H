from concurrent.futures import ThreadPoolExecutor, as_completed
from io import BytesIO
import base64
import re
from typing import Dict, List, Optional, Tuple

import requests
from PIL import Image, ImageSequence
from ddgs import DDGS

from config import DOWNLOADED_IMAGES_DIR

BATCH_SIZE = 6
SEARCH_PAGE_SIZE = 20
MAX_PAGES_PER_BATCH = 2

# High-DPI internal resolution for sharp rendering inside WezTerm
IMAGE_MAX_WIDTH = 720
IMAGE_MAX_HEIGHT = 500
DISPLAY_WIDTH_PX = 360
GRID_COLUMNS = 3
DOWNLOAD_TIMEOUT = 3.5
MAX_WORKERS = 8

current_query = None
current_filters: Dict[str, Optional[str]] = {}
current_page = 1
seen_urls = set()
displayed_count = 0


def parse_image_filters(raw_query: str) -> Tuple[str, Dict[str, Optional[str]]]:
    """Extract DuckDuckGo size, layout, and type_image filters from natural text."""
    text = (raw_query or "").strip()
    lowered = f" {text.lower()} "
    filters: Dict[str, Optional[str]] = {
        "size": None,
        "layout": None,
        "type_image": None,
    }

    if any(k in lowered for k in (" wallpaper ", " 4k ", " desktop background ")):
        filters["size"] = "Wallpaper"
    elif any(k in lowered for k in (" large ", " high res ", " hd ")):
        filters["size"] = "Large"
    elif " medium " in lowered:
        filters["size"] = "Medium"
    elif " small " in lowered:
        filters["size"] = "Small"

    if any(k in lowered for k in (" portrait ", " vertical ", " tall ")):
        filters["layout"] = "Tall"
    elif any(k in lowered for k in (" landscape ", " wide ", " widescreen ")):
        filters["layout"] = "Wide"
    elif " square " in lowered:
        filters["layout"] = "Square"

    if any(k in lowered for k in (" gif ", " gifs ", " animated ")):
        filters["type_image"] = "gif"
    elif " clipart " in lowered:
        filters["type_image"] = "clipart"
    elif any(k in lowered for k in (" transparent ", " cutout ")):
        filters["type_image"] = "transparent"

    cleaned = text
    for token in ("as gif", "as a gif", "transparent"):
        cleaned = re.sub(rf"\b{re.escape(token)}\b", "", cleaned, flags=re.IGNORECASE)
    cleaned = " ".join(cleaned.split()) or text
    if filters["type_image"] == "gif" and "gif" not in cleaned.lower():
        cleaned = f"{cleaned} gif"
    return cleaned, filters


def search_images(
    query: str,
    page: int = 1,
    size: Optional[str] = None,
    layout: Optional[str] = None,
    type_image: Optional[str] = None,
):
    kwargs = {
        "region": "in-en",
        "safesearch": "moderate",
        "max_results": SEARCH_PAGE_SIZE,
        "page": page,
    }
    has_filters = any((size, layout, type_image))
    if has_filters:
        kwargs["backend"] = "duckduckgo"
    if size:
        kwargs["size"] = size
    if layout:
        kwargs["layout"] = layout
    if type_image:
        kwargs["type_image"] = type_image

    try:
        with DDGS() as ddgs:
            return list(ddgs.images(query, **kwargs))
    except Exception:
        if has_filters:
            # Fallback to auto backend with query terms if duckduckgo engine is rate-limited
            try:
                with DDGS() as ddgs:
                    return list(ddgs.images(
                        query,
                        region="in-en",
                        safesearch="moderate",
                        max_results=SEARCH_PAGE_SIZE,
                        page=page,
                    ))
            except Exception as error:
                print(f"Z.E.N.I.T.H: Search error: {error}")
                return []
        return []


def _reencode_animated_gif(image: Image.Image, max_dim: int = 420) -> Optional[bytes]:
    try:
        frames = []
        durations = []
        for frame in ImageSequence.Iterator(image):
            durations.append(frame.info.get("duration", 80))
            f = frame.convert("RGBA")
            f.thumbnail((max_dim, max_dim), Image.Resampling.BILINEAR)
            frames.append(f)
            if len(frames) >= 30:
                break
        if len(frames) <= 1:
            return None
        out = BytesIO()
        frames[0].save(
            out,
            format="GIF",
            save_all=True,
            append_images=frames[1:],
            loop=0,
            duration=durations[0] if durations else 80,
            disposal=2,
        )
        return out.getvalue()
    except Exception:
        return None


def download_thumbnail(url: str, fallback_url: Optional[str] = None, keep_gif: bool = False) -> Optional[bytes]:
    candidates = [url] if keep_gif else [u for u in (url, fallback_url) if u]
    for candidate in candidates:
        if not candidate:
            continue
        try:
            response = requests.get(
                candidate,
                timeout=DOWNLOAD_TIMEOUT,
                headers={"User-Agent": "Mozilla/5.0"},
            )
            response.raise_for_status()

            if len(response.content) > 12 * 1024 * 1024:
                continue

            image = Image.open(BytesIO(response.content))
            if keep_gif:
                is_anim = getattr(image, "is_animated", False)
                if image.format == "GIF" and is_anim:
                    if len(response.content) <= 5 * 1024 * 1024:
                        return response.content
                    reencoded = _reencode_animated_gif(image)
                    if reencoded:
                        return reencoded
                if is_anim:
                    reencoded = _reencode_animated_gif(image)
                    if reencoded:
                        return reencoded
                continue

            rgb = image.convert("RGB")
            rgb.thumbnail((IMAGE_MAX_WIDTH, IMAGE_MAX_HEIGHT), Image.Resampling.LANCZOS)

            buffer = BytesIO()
            rgb.save(buffer, format="JPEG", quality=92, optimize=True)
            return buffer.getvalue()
        except Exception:
            continue
    return None


def display_image(image_data: bytes):
    encoded = base64.b64encode(image_data).decode("ascii")
    # Preserve natural aspect ratio and render at 2x pixel density for sharp WezTerm output
    print(
        f"\033]1337;File=inline=1;width={DISPLAY_WIDTH_PX}px;preserveAspectRatio=1:"
        f"{encoded}\a",
        end="",
        flush=True,
    )


def display_grid(images: List[bytes], start_number: int):
    for index, image_data in enumerate(images, start=start_number):
        print(f"\nImage {index}:")
        display_image(image_data)
        if (index - start_number + 1) % GRID_COLUMNS == 0:
            print("\n")


_IMAGE_CMD_RE = re.compile(
    r"(?:^|\s)(?:please\s+)?(?:show|give|find|search|display)\s+(?:me\s+)?(?:an?\s+)?(?:images?|photos?|pics?|pictures?|gifs?)(?:\s+(?:of|for))?(?=\s|$)",
    re.IGNORECASE,
)


def clean_query(query: str) -> str:
    cleaned = _IMAGE_CMD_RE.sub(" ", (query or "").strip())
    cleaned = re.sub(r"^(?:please|of|for)\s+", "", cleaned.strip(), flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+(?:please)$", "", cleaned.strip(), flags=re.IGNORECASE)
    return " ".join(cleaned.split())


def _safe_slug(text: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")
    return slug[:40] or "image"


def fetch_next_batch(batch_size: int = BATCH_SIZE, save_to_disk: bool = False) -> List[Dict]:
    global current_page

    items: List[Dict] = []
    pages_scanned = 0
    slug = _safe_slug(current_query or "image")
    is_gif_mode = current_filters.get("type_image") == "gif"

    if save_to_disk:
        DOWNLOADED_IMAGES_DIR.mkdir(parents=True, exist_ok=True)

    while len(items) < batch_size and pages_scanned < MAX_PAGES_PER_BATCH:
        results = search_images(
            current_query,
            current_page,
            size=current_filters.get("size"),
            layout=current_filters.get("layout"),
            type_image=current_filters.get("type_image"),
        )
        current_page += 1
        pages_scanned += 1

        if not results:
            break

        candidates = []
        for result in results:
            url = result.get("image")
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)
            candidates.append(result)

        if is_gif_mode:
            candidates.sort(
                key=lambda r: (
                    0 if ".gif" in (r.get("image") or "").lower()
                    or "giphy" in (r.get("image") or "").lower()
                    or "tenor" in (r.get("image") or "").lower()
                    else 1
                )
            )
            candidates = candidates[:max(batch_size * 4, 24)]
        else:
            candidates = candidates[:batch_size * 2]

        if not candidates:
            continue

        pool = ThreadPoolExecutor(max_workers=MAX_WORKERS)
        try:
            future_map = {
                pool.submit(download_thumbnail, r.get("image"), r.get("thumbnail"), is_gif_mode): r
                for r in candidates
            }
            for future in as_completed(future_map, timeout=DOWNLOAD_TIMEOUT + 1.5):
                result = future_map[future]
                try:
                    image_bytes = future.result()
                except Exception:
                    continue
                if not image_bytes:
                    continue

                saved_path = None
                if save_to_disk:
                    idx = displayed_count + len(items) + 1
                    ext = "gif" if (is_gif_mode and image_bytes[:3] == b"GIF") else "jpg"
                    target = DOWNLOADED_IMAGES_DIR / f"{slug}_{idx}.{ext}"
                    target.write_bytes(image_bytes)
                    saved_path = str(target)

                items.append({
                    "url": result.get("image"),
                    "title": result.get("title", ""),
                    "bytes": image_bytes,
                    "path": saved_path,
                    "is_gif": image_bytes[:3] == b"GIF",
                })
                if len(items) >= batch_size:
                    break
        except TimeoutError:
            pass
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    return items


def _prepare_search(
    query: str,
    size: Optional[str] = None,
    layout: Optional[str] = None,
    type_image: Optional[str] = None,
) -> str:
    global current_query, current_filters, current_page, seen_urls, displayed_count

    # Extract filters BEFORE stripping prefixes like "show me a gif of"
    _, auto_filters = parse_image_filters(query)
    stripped = clean_query(query)
    parsed_query, stripped_filters = parse_image_filters(stripped)
    resolved_type = type_image or stripped_filters.get("type_image") or auto_filters.get("type_image")
    if resolved_type == "gif" and "gif" not in parsed_query.lower():
        parsed_query = f"{parsed_query} gif"
    current_query = parsed_query
    current_filters = {
        "size": size or stripped_filters.get("size") or auto_filters.get("size"),
        "layout": layout or stripped_filters.get("layout") or auto_filters.get("layout"),
        "type_image": resolved_type,
    }
    current_page = 1
    seen_urls = set()
    displayed_count = 0
    return current_query


def fetch_images(
    query: str,
    max_results: int = 6,
    save_to_disk: bool = True,
    size: Optional[str] = None,
    layout: Optional[str] = None,
    type_image: Optional[str] = None,
) -> List[Dict]:
    """Structured image search helper for GUI and agent tools."""
    global displayed_count
    prepared = _prepare_search(query, size=size, layout=layout, type_image=type_image)
    if not prepared:
        return []
    items = fetch_next_batch(batch_size=max_results, save_to_disk=save_to_disk)
    displayed_count += len(items)
    return items


def fetch_more_images(max_results: int = 6, save_to_disk: bool = True) -> List[Dict]:
    global displayed_count
    if not current_query:
        return []
    items = fetch_next_batch(batch_size=max_results, save_to_disk=save_to_disk)
    displayed_count += len(items)
    return items


def show_images(query: str, max_results: int = BATCH_SIZE):
    global displayed_count
    prepared = _prepare_search(query)
    if not prepared:
        print("Z.E.N.I.T.H: Please specify what to search for.")
        return []

    active_filters = [f"{k}={v}" for k, v in current_filters.items() if v]
    filter_note = f" ({', '.join(active_filters)})" if active_filters else ""
    print(f"\nZ.E.N.I.T.H: Searching images of {prepared}{filter_note}...")
    items = fetch_next_batch(batch_size=max_results, save_to_disk=False)

    if not items:
        print("Z.E.N.I.T.H: No accessible images found.")
        return []

    display_grid([item["bytes"] for item in items], 1)
    displayed_count = len(items)
    print(f"\nZ.E.N.I.T.H: Displayed {len(items)} images.")
    print("Z.E.N.I.T.H: Type 'more' for the next batch.")
    return items


def show_more_images(max_results: int = BATCH_SIZE):
    global displayed_count
    if not current_query:
        print("Z.E.N.I.T.H: Search for images first.")
        return []

    print(f"\nZ.E.N.I.T.H: Loading more images of {current_query}...")
    items = fetch_next_batch(batch_size=max_results, save_to_disk=False)

    if not items:
        print("Z.E.N.I.T.H: No more accessible images found.")
        return []

    start_number = displayed_count + 1
    display_grid([item["bytes"] for item in items], start_number)
    displayed_count += len(items)
    print(f"\nZ.E.N.I.T.H: Displayed {len(items)} additional images.")
    print("Z.E.N.I.T.H: Type 'more' to continue.")
    return items
