
from io import BytesIO
import base64
import requests
from PIL import Image
from ddgs import DDGS

BATCH_SIZE = 20
SEARCH_PAGE_SIZE = 50
MAX_PAGES_PER_BATCH = 5

IMAGE_WIDTH = 320
IMAGE_HEIGHT = 220
GRID_COLUMNS = 3

current_query = None
current_page = 1
seen_urls = set()


def search_images(query, page):
    try:
        with DDGS() as ddgs:
            return list(ddgs.images(
                query,
                region="in-en",
                safesearch="moderate",
                max_results=SEARCH_PAGE_SIZE,
                page=page
            ))
    except Exception as error:
        print(f"JARVIS: Search error: {error}")
        return []


def download_thumbnail(url):
    try:
        response = requests.get(
            url,
            timeout=15,
            headers={"User-Agent": "Mozilla/5.0"}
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


def display_image(image_data):
    encoded = base64.b64encode(image_data).decode("ascii")

    # WezTerm inline image protocol
    print(
        f"\033]1337;File=inline=1;width=320px;height=220px:"
        f"{encoded}\a",
        end="",
        flush=True
    )


def display_grid(images, start_number):
    for index, image_data in enumerate(images, start=start_number):
        print(f"\nImage {index}:")
        display_image(image_data)

        if (index - start_number + 1) % GRID_COLUMNS == 0:
            print("\n")


def fetch_next_batch():
    global current_page

    images = []
    pages_scanned = 0

    while len(images) < BATCH_SIZE and pages_scanned < MAX_PAGES_PER_BATCH:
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
            image = download_thumbnail(url)

            if image:
                images.append(image)

            if len(images) >= BATCH_SIZE:
                break

    return images


def clean_query(query):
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
    ]

    query = query.strip()

    for prefix in prefixes:
        if query.lower().startswith(prefix):
            return query[len(prefix):].strip()

    return query


def show_images(query):
    global current_query, current_page, seen_urls

    current_query = clean_query(query)
    current_page = 1
    seen_urls = set()

    if not current_query:
        print("JARVIS: Please specify what to search for.")
        return

    print(f"\nJARVIS: Searching images of {current_query}...")

    images = fetch_next_batch()

    if not images:
        print("JARVIS: No accessible images found.")
        return

    display_grid(images, 1)
    print(f"\nJARVIS: Displayed {len(images)} images.")
    print("JARVIS: Type 'more' for the next batch.")


def show_more_images():
    if not current_query:
        print("JARVIS: Search for images first.")
        return

    print(f"\nJARVIS: Loading more images of {current_query}...")

    images = fetch_next_batch()

    if not images:
        print("JARVIS: No more accessible images found.")
        return

    start_number = len(seen_urls) - len(images) + 1
    display_grid(images, start_number)

    print(f"\nJARVIS: Displayed {len(images)} additional images.")
    print("JARVIS: Type 'more' to continue.")
