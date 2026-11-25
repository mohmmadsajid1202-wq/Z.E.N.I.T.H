from io import BytesIO
from pathlib import Path
import base64
import re
from typing import Dict, List, Optional

import requests
from PIL import Image
from ddgs import DDGS

from config import DOWNLOADED_IMAGES_DIR

BATCH_SIZE = 20
SEARCH_PAGE_SIZE = 50
MAX_PAGES_PER_BATCH = 5

IMAGE_WIDTH = 320
IMAGE_HEIGHT = 220
GRID_COLUMNS = 3

current_query = None
current_page = 1
seen_urls = set()


def search_images(query: str, page: int = 1):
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


def download_thumbnail(url: str) -> Optional[bytes]:
    try:
        response = requests.get(
            url,
            timeout=15,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        response.raise_for_status()

        if len(response.content) > 15 * 1024 * 1024:
            return None

        image = Image.open(BytesIO(response.content)).convert("RGB")
        image.thumbnail((IMAGE_WIDTH, IMAGE_HEIGHT))

        buffer = BytesIO()
        image.save(buffer, format="JPEG", quality=85)
        return buffer.getvalue()
    except Exception:
        return None


def display_image(image_data: bytes):
    encoded = base64.b64encode(image_data).decode("ascii")
    print(
        f"\033]1337;File=inline=1;width=320px;height=220px:"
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


def clean_query(query: str) -> str:
    prefixes = [
        "show me an image of",
        "show me image of",
        "show me a photo of",
        "show me photo of",
        "show image of",
        "show photo of",
        "give me an image of",
        "give me a photo of",
        "find an image of",
        "find me a photo of",
        "search image of",
        "search images of",
        "display image of",
        "display photo of",
    ]
    cleaned = (query or "").strip()
    lowered = cleaned.lower()
    for prefix in prefixes:
        if lowered.startswith(prefix):
            return cleaned[len(prefix):].strip()
    return cleaned


def _safe_slug(text: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")
    return slug[:40] or "image"


def fetch_next_batch(batch_size: int = BATCH_SIZE, save_to_disk: bool = False) -> List[Dict]:
    global current_page

    items: List[Dict] = []
    pages_scanned = 0
    slug = _safe_slug(current_query or "image")

    if save_to_disk:
        DOWNLOADED_IMAGES_DIR.mkdir(parents=True, exist_ok=True)

    while len(items) < batch_size and pages_scanned < MAX_PAGES_PER_BATCH:
        results = search_images(current_query, current_page)
        current_page += 1
        pages_scanned += 1

        if not results:
            break

        for result in results:
            url = result.get("image")
            if not url or url in seen_urls:
                continue

            seen_urls.add(url)
            image_bytes = download_thumbnail(url)
            if not image_bytes:
                continue

            saved_path = None
            if save_to_disk:
                idx = len(seen_urls)
                target = DOWNLOADED_IMAGES_DIR / f"{slug}_{idx}.jpg"
                target.write_bytes(image_bytes)
                saved_path = str(target)

            items.append({
                "url": url,
                "title": result.get("title", ""),
                "bytes": image_bytes,
                "path": saved_path,
            })

            if len(items) >= batch_size:
                break

    return items


def fetch_images(query: str, max_results: int = 6, save_to_disk: bool = True) -> List[Dict]:
    """Structured image search helper for GUI and agent tools."""
    global current_query, current_page, seen_urls
    current_query = clean_query(query)
    current_page = 1
    seen_urls = set()

    if not current_query:
        return []
    return fetch_next_batch(batch_size=max_results, save_to_disk=save_to_disk)


def fetch_more_images(max_results: int = 6, save_to_disk: bool = True) -> List[Dict]:
    if not current_query:
        return []
    return fetch_next_batch(batch_size=max_results, save_to_disk=save_to_disk)


def show_images(query: str, max_results: int = BATCH_SIZE):
    global current_query, current_page, seen_urls

    current_query = clean_query(query)
    current_page = 1
    seen_urls = set()

    if not current_query:
        print("Z.E.N.I.T.H: Please specify what to search for.")
        return []

    print(f"\nZ.E.N.I.T.H: Searching images of {current_query}...")
    items = fetch_next_batch(batch_size=max_results, save_to_disk=False)

    if not items:
        print("Z.E.N.I.T.H: No accessible images found.")
        return []

    display_grid([item["bytes"] for item in items], 1)
    print(f"\nZ.E.N.I.T.H: Displayed {len(items)} images.")
    print("Z.E.N.I.T.H: Type 'more images' for the next batch.")
    return items


def show_more_images(max_results: int = BATCH_SIZE):
    if not current_query:
        print("Z.E.N.I.T.H: Search for images first.")
        return []

    print(f"\nZ.E.N.I.T.H: Loading more images of {current_query}...")
    items = fetch_next_batch(batch_size=max_results, save_to_disk=False)

    if not items:
        print("Z.E.N.I.T.H: No more accessible images found.")
        return []

    start_number = len(seen_urls) - len(items) + 1
    display_grid([item["bytes"] for item in items], start_number)
    print(f"\nZ.E.N.I.T.H: Displayed {len(items)} additional images.")
    print("Z.E.N.I.T.H: Type 'more images' to continue.")
    return items
