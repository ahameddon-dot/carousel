import asyncio
import html
import shutil
import sys
from pathlib import Path

from playwright.async_api import async_playwright


BASE = Path(__file__).parent

SIZES = {
    "square_1080x1080": (1080, 1080),
    "portrait_1080x1350": (1080, 1350),
    "story_1080x1920": (1080, 1920),
    "landscape_1200x630": (1200, 630),
}

PLATFORMS = {
    "youtube": BASE / "output" / "youtube",
    "instagram": BASE / "output" / "instagram",
    "instagran 2": BASE / "output" / "instagran 2",
    "linkdin": BASE / "output" / "linkdin",
    "linkdin 2": BASE / "output" / "linkdin 2",
    "Facebook": BASE / "output" / "Facebook",
}


def file_uri(path):
    return path.resolve().as_uri()


def wrapper_html(image_path, width, height):
    src = html.escape(file_uri(image_path))
    return f"""<!doctype html>
<html>
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; }}
  html, body {{
    margin: 0;
    width: {width}px;
    height: {height}px;
    overflow: hidden;
    background: #05070c;
  }}
  .stage {{
    position: relative;
    width: {width}px;
    height: {height}px;
    display: grid;
    place-items: center;
    overflow: hidden;
  }}
  .bg {{
    position: absolute;
    inset: 0;
    background-image: linear-gradient(rgba(0,0,0,.32), rgba(0,0,0,.32)), url("{src}");
    background-size: cover;
    background-position: center;
    filter: blur(32px) saturate(1.18) brightness(.62);
    transform: scale(1.08);
  }}
  .vignette {{
    position: absolute;
    inset: 0;
    background:
      radial-gradient(circle at 50% 42%, transparent 0 42%, rgba(0,0,0,.38) 74%, rgba(0,0,0,.68) 100%),
      linear-gradient(180deg, rgba(0,0,0,.16), rgba(0,0,0,.22));
  }}
  .card {{
    position: relative;
    z-index: 2;
    width: min({width * 0.94}px, {height * 0.94}px);
    height: min({width * 0.94}px, {height * 0.94}px);
    display: grid;
    place-items: center;
    filter: drop-shadow(0 28px 45px rgba(0,0,0,.46));
  }}
  .card img {{
    width: 100%;
    height: 100%;
    object-fit: contain;
    display: block;
  }}
</style>
</head>
<body>
  <main class="stage">
    <div class="bg"></div>
    <div class="vignette"></div>
    <div class="card"><img src="{src}" /></div>
  </main>
</body>
</html>"""


async def render_variant(page, source, destination, size_name, width, height, temp_dir):
    destination.parent.mkdir(parents=True, exist_ok=True)
    if size_name == "square_1080x1080":
        shutil.copy2(source, destination)
        return
    html_path = temp_dir / f"{source.stem}_{size_name}.html"
    html_path.write_text(wrapper_html(source, width, height), encoding="utf-8")
    await page.set_viewport_size({"width": width, "height": height})
    await page.goto(file_uri(html_path), wait_until="networkidle")
    await page.screenshot(path=str(destination), full_page=False)


async def main():
    output_root = BASE / "output" / "resized"
    temp_dir = output_root / "_temp_html"
    temp_dir.mkdir(parents=True, exist_ok=True)
    selected = set(sys.argv[1:])

    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page()
        for platform, source_dir in PLATFORMS.items():
            if selected and platform not in selected:
                continue
            if not source_dir.exists():
                continue
            sources = sorted(path for path in source_dir.glob("*.png") if path.is_file())
            for source in sources:
                for size_name, (width, height) in SIZES.items():
                    destination = output_root / platform / size_name / source.name
                    await render_variant(page, source, destination, size_name, width, height, temp_dir)
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
