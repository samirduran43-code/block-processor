from pathlib import Path
from urllib.parse import urljoin, urlparse, unquote
import html
import re
import time

from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright


INDEX_URL = (
    "https://borderlands.fandom.com/wiki/"
    "List_of_pistols_in_Borderlands_4"
)

OUTPUT_DIR = Path("borderlands_pistols")
IMAGE_DIR = OUTPUT_DIR / "images"
HTML_FILE = OUTPUT_DIR / "pistols_grid.html"

IMAGE_EXTENSIONS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".gif",
    ".bmp",
}


def clean_filename(name):
    name = unquote(name)
    name = re.sub(r"[^\w\s.-]", "", name)
    name = re.sub(r"\s+", "_", name).strip("_")

    return name[:120] or "pistol"


def get_page_title_from_url(url):
    path = urlparse(url).path

    if "/wiki/" not in path:
        return ""

    title = path.split("/wiki/", 1)[1]
    title = title.replace("_", " ")
    title = unquote(title)

    return title.strip()


def is_pistol_page(url):
    parsed = urlparse(url)

    if parsed.netloc.lower() != "borderlands.fandom.com":
        return False

    if not parsed.path.startswith("/wiki/"):
        return False

    lowered = url.lower()

    excluded_terms = (
        "file:",
        "category:",
        "template:",
        "special:",
        "help:",
        "list_of_pistols_in_borderlands_4",
        "action=edit",
        "redlink=1",
    )

    return not any(term in lowered for term in excluded_terms)


def get_pistol_links(page):
    page.wait_for_load_state("domcontentloaded")
    page.wait_for_timeout(3000)

    links = {}

    anchors = page.locator(
        '#mw-content-text a[href], '
        '.mw-parser-output a[href], '
        'main a[href]'
    )

    for index in range(anchors.count()):
        anchor = anchors.nth(index)

        try:
            href = anchor.get_attribute("href")
        except Exception:
            continue

        if not href:
            continue

        full_url = urljoin(INDEX_URL, href)

        if not is_pistol_page(full_url):
            continue

        title = get_page_title_from_url(full_url)

        if title:
            links[title] = full_url

    return links


def choose_image_url(page):
    """
    Finds the most likely main image on an individual pistol page.
    """

    selectors = [
        'meta[property="og:image"]',
        '.pi-image img',
        '.portable-infobox img',
        '.infobox img',
        '#mw-content-text img',
        '.mw-parser-output img',
    ]

    for selector in selectors:
        images = page.locator(selector)

        for index in range(images.count()):
            image = images.nth(index)

            try:
                image_url = (
                    image.get_attribute("content")
                    or image.get_attribute("src")
                    or image.get_attribute("data-src")
                )
            except Exception:
                continue

            if not image_url:
                continue

            image_url = urljoin(page.url, image_url)
            lowered = image_url.lower()

            if any(
                ignored in lowered
                for ignored in (
                    "logo",
                    "avatar",
                    "icon",
                    "loading",
                    "fandom.com/static",
                )
            ):
                continue

            return image_url

    return None


def get_image_extension(image_url, content_type=""):
    extension = Path(urlparse(image_url).path).suffix.lower()

    if extension in IMAGE_EXTENSIONS:
        return extension

    content_type = content_type.lower()

    if "png" in content_type:
        return ".png"

    if "webp" in content_type:
        return ".webp"

    if "gif" in content_type:
        return ".gif"

    return ".jpg"


def download_image(context, image_url, destination):
    response = context.request.get(
        image_url,
        headers={
            "Referer": INDEX_URL,
            "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
        },
        timeout=60000,
        fail_on_status_code=False,
    )

    if not response.ok:
        raise RuntimeError(
            f"image request returned HTTP {response.status}"
        )

    content_type = response.headers.get("content-type", "")
    data = response.body()

    if not data:
        raise RuntimeError("image response was empty")

    if "text/html" in content_type.lower():
        raise RuntimeError(
            "server returned HTML instead of an image"
        )

    destination.write_bytes(data)

    return content_type


def build_html(items):
    cards = []

    for item in items:
        title = html.escape(item["title"])
        page_url = html.escape(item["page_url"], quote=True)
        image_path = html.escape(item["image_path"], quote=True)

        cards.append(
            f"""
            <article class="card">
                <a
                    href="{page_url}"
                    target="_blank"
                    rel="noopener noreferrer"
                >
                    <img
                        src="{image_path}"
                        alt="{title}"
                        loading="lazy"
                    >
                    <div class="title">{title}</div>
                </a>
            </article>
            """
        )

    cards_html = "\n".join(cards)

    document = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta
        name="viewport"
        content="width=device-width, initial-scale=1.0"
    >
    <title>Borderlands 4 Pistols</title>

    <style>
        :root {{
            color-scheme: dark;
            font-family:
                system-ui,
                -apple-system,
                BlinkMacSystemFont,
                "Segoe UI",
                sans-serif;
        }}

        * {{
            box-sizing: border-box;
        }}

        body {{
            margin: 0;
            min-height: 100vh;
            background: #111827;
            color: #f9fafb;
        }}

        header {{
            position: sticky;
            top: 0;
            z-index: 10;
            padding: 1rem 1.25rem;
            background: rgba(31, 41, 55, 0.96);
            border-bottom: 1px solid #374151;
            backdrop-filter: blur(8px);
        }}

        h1 {{
            margin: 0;
            font-size: 1.4rem;
        }}

        .count {{
            margin-top: 0.25rem;
            color: #9ca3af;
            font-size: 0.9rem;
        }}

        .grid {{
            display: grid;
            grid-template-columns: repeat(
                auto-fill,
                minmax(190px, 1fr)
            );
            gap: 1rem;
            padding: 1rem;
        }}

        .card {{
            overflow: hidden;
            min-width: 0;
            background: #1f2937;
            border: 1px solid #374151;
            border-radius: 12px;
            transition:
                transform 0.15s ease,
                border-color 0.15s ease,
                box-shadow 0.15s ease;
        }}

        .card:hover {{
            transform: translateY(-4px);
            border-color: #60a5fa;
            box-shadow: 0 8px 24px rgba(0, 0, 0, 0.3);
        }}

        .card a {{
            display: block;
            color: inherit;
            text-decoration: none;
        }}

        .card img {{
            display: block;
            width: 100%;
            height: 190px;
            object-fit: contain;
            background: #0b1020;
        }}

        .title {{
            min-height: 3.5rem;
            padding: 0.75rem;
            font-size: 0.95rem;
            font-weight: 600;
            line-height: 1.3;
            text-align: center;
        }}

        @media (max-width: 600px) {{
            .grid {{
                grid-template-columns: repeat(
                    auto-fill,
                    minmax(145px, 1fr)
                );
                gap: 0.75rem;
                padding: 0.75rem;
            }}

            .card img {{
                height: 150px;
            }}

            .title {{
                font-size: 0.85rem;
            }}
        }}
    </style>
</head>

<body>
    <header>
        <h1>Borderlands 4 Pistols</h1>
        <div class="count">{len(items)} images found</div>
    </header>

    <main class="grid">
        {cards_html}
    </main>
</body>
</html>
"""

    HTML_FILE.write_text(document, encoding="utf-8")


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    IMAGE_DIR.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True
        )

        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            viewport={
                "width": 1440,
                "height": 1000,
            },
            locale="en-US",
        )

        index_page = context.new_page()

        print("Opening pistol index in Chromium...")

        try:
            index_page.goto(
                INDEX_URL,
                wait_until="domcontentloaded",
                timeout=60000,
            )
        except Exception as error:
            print(f"Could not open the pistol index: {error}")
            browser.close()
            return

        pistol_links = get_pistol_links(index_page)

        if not pistol_links:
            print("No pistol links were found.")
            print(
                "The site may be showing a CAPTCHA or blocking "
                "automated browsers."
            )
            browser.close()
            return

        print(f"Found {len(pistol_links)} linked pages.")
        print()

        items = []

        for number, (title, page_url) in enumerate(
            pistol_links.items(),
            start=1,
        ):
            print(
                f"[{number}/{len(pistol_links)}] "
                f"{title}"
            )

            pistol_page = context.new_page()

            try:
                pistol_page.goto(
                    page_url,
                    wait_until="domcontentloaded",
                    timeout=60000,
                )

                pistol_page.wait_for_timeout(1500)

                image_url = choose_image_url(pistol_page)

                if not image_url:
                    print("  No image found.")
                    pistol_page.close()
                    continue

                extension = get_image_extension(image_url)
                filename = clean_filename(title) + extension
                destination = IMAGE_DIR / filename

                if destination.exists():
                    print("  Already downloaded.")
                else:
                    print("  Downloading image...")
                    download_image(
                        context,
                        image_url,
                        destination,
                    )

                items.append({
                    "title": title,
                    "page_url": page_url,
                    "image_path": f"images/{filename}",
                })

                time.sleep(1)

            except Exception as error:
                print(f"  Skipped: {error}")

            finally:
                pistol_page.close()

        browser.close()

    build_html(items)

    print()
    print(f"Downloaded or found {len(items)} images.")
    print(f"Image folder: {IMAGE_DIR}")
    print(f"HTML grid:    {HTML_FILE}")
    print()
    print("Open this file in your browser:")
    print(HTML_FILE)


if __name__ == "__main__":
    main()
