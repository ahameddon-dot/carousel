import csv
import html
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from openpyxl import load_workbook


BASE = Path(__file__).resolve().parent
INPUT_DIR = BASE / "input"
OUTPUT_DIR = BASE / "output"
WORK_DIR = BASE / "_work"

PLATFORM_SHEETS = {
    "youtube": ("youtube", "youtube"),
    "linkedin": ("linkedin", "LinkedIn"),
    "linkdin": ("linkedin", "LinkedIn"),
    "instagram": ("instagram", "Instagram"),
    "facebook": ("facebook", "facebook"),
    "tiktok": ("tiktok", "tiktok"),
    "tik tok": ("tiktok", "tiktok"),
    "twitter": ("twitter", "twitter"),
    "x": ("twitter", "twitter"),
}

FIELDS = [
    "platform", "url", "account_name", "account_handle",
    "category_1", "category_2", "category_3",
    "followers_display", "top_percentage_display", "viral_rank_display",
    "resonance", "boost_reach", "profile_image_url", "banner_image_url",
    "creator_badge", "badge_description", "ai_insight",
    "hashtag_1", "hashtag_2", "hashtag_3", "output_filename",
]

BADGE_RANKINGS = [
    (0.03, "GOAT CREATOR"),
    (0.10, "ELITE CREATOR"),
    (0.30, "TOP VOICE"),
    (0.75, "RISING AUTHORITY"),
    (1.50, "BREAKOUT CREATOR"),
    (3.00, "ESTABLISHED CREATOR"),
    (5.00, "STRONG CREATOR"),
    (10.00, "GROWING CREATOR"),
    (20.00, "EMERGING CREATOR"),
    (35.00, "DEVELOPING CREATOR"),
    (50.00, "EARLY CREATOR"),
]


def slug(value):
    text = str(value or "").strip().lower()
    text = re.sub(r"[^a-z0-9]+", "_", text)
    return text.strip("_") or "batch"


def clean_batch_name(value):
    value = slug(value)
    date_part = datetime.now().strftime("%Y%m%d_%H%M")
    return value if value and value != "batch" else f"batch_{date_part}"


def cell_text(cell):
    value = cell.value
    if value is None:
        return ""
    return str(value).strip()


def real_value(value):
    text = str(value or "").strip().lower()
    return bool(text) and text not in {"nan", "none", "no", "n/a", "0", "0.0"}


def percent_display(cell):
    value = cell.value
    if value is None or value == "":
        return ""
    text = str(value).strip()
    if text.endswith("%"):
        return text
    if isinstance(value, (int, float)) and "%" in str(cell.number_format):
        return f"{value * 100:.2f}%"
    return text if text.endswith("%") else f"{text}%"


def percent_value(percent_text):
    text = str(percent_text or "").strip().replace("%", "").replace(",", "")
    try:
        return float(text)
    except ValueError:
        return None


def badge_from_top_percent(percent_text):
    value = percent_value(percent_text)
    if value is None:
        return ""
    for threshold, badge in BADGE_RANKINGS:
        if value <= threshold:
            return badge
    return "NEW CREATOR"


def number_display(cell):
    value = cell.value
    if value is None or value == "":
        return ""
    if isinstance(value, (int, float)):
        if float(value).is_integer():
            return f"{int(value):,}"
        return str(value).rstrip("0").rstrip(".")
    text = str(value).strip()
    try:
        numeric = float(text.replace(",", "").replace("#", ""))
    except ValueError:
        return text
    if numeric.is_integer():
        return f"{int(numeric):,}"
    return text


def clean_image_url(url):
    if not real_value(url):
        return ""
    text = str(url).strip()
    page_prefixes = (
        "https://x.com/", "https://www.x.com/",
        "https://twitter.com/", "https://www.twitter.com/",
        "https://linkedin.com/", "https://www.linkedin.com/",
    )
    if text.startswith(page_prefixes):
        return ""
    return text


def normalise_header(name):
    return re.sub(r"[^a-z0-9]+", " ", str(name or "").strip().lower()).strip()


def find_header_row(ws):
    for row_number in range(1, min(ws.max_row, 30) + 1):
        headers = [cell_text(cell) for cell in ws[row_number]]
        normalized = {normalise_header(value) for value in headers}
        if "url" in normalized and ("account name" in normalized or "account" in normalized):
            return row_number, headers
    return None, []


def get_cell(row, index, names):
    for name in names:
        key = normalise_header(name)
        if key in index:
            return row[index[key]]
    return None


def get_text(row, index, names):
    cell = get_cell(row, index, names)
    return cell_text(cell) if cell else ""


def platform_from_sheet(sheet_name):
    name = normalise_header(sheet_name)
    for key, value in PLATFORM_SHEETS.items():
        if key in name:
            return value
    return None


def platform_from_row(row, index, url):
    platform_text = get_text(row, index, ["platform", "Platform"])
    text = f"{platform_text} {url}".lower()
    if "youtube.com" in text or "youtu.be" in text or "youtube" in text:
        return ("youtube", "youtube")
    if "linkedin.com" in text or "linkedin" in text or "linkdin" in text:
        return ("linkedin", "LinkedIn")
    if "instagram.com" in text or "instagram" in text:
        return ("instagram", "Instagram")
    if "facebook.com" in text or "facebook" in text:
        return ("facebook", "facebook")
    if "tiktok.com" in text or "tiktok" in text or "tik tok" in text:
        return ("tiktok", "tiktok")
    if "twitter.com" in text or "x.com" in text or platform_text.lower() in {"x", "twitter"}:
        return ("twitter", "twitter")
    return None


def row_to_card(row, index, folder_slug, platform):
    url = get_text(row, index, ["URL", "url"])
    account_name = get_text(row, index, ["Account name", "account_name", "creator_name", "Name"])
    handle = get_text(row, index, ["Account handle", "account_handle", "handle"])
    if not real_value(url) or not real_value(account_name):
        return None

    top_cell = get_cell(row, index, ["Top percentage", "top_percentage_display", "top_percentage", "Top %"])
    rank_cell = get_cell(row, index, ["Viral rank", "viral_rank_display", "viral_rank"])
    followers_cell = get_cell(row, index, ["Subscribe", "Subscribers", "Followers", "followers_display"])

    profile_url = clean_image_url(get_text(row, index, ["Profile URL", "profile_image_url", "profile_url"]))
    banner_url = clean_image_url(get_text(row, index, ["Banner URL", "banner_image_url", "banner_url"]))
    if folder_slug in {"instagram", "tiktok"} and not real_value(banner_url):
        banner_url = ""

    top_percent = percent_display(top_cell) if top_cell else ""
    auto_badge = badge_from_top_percent(top_percent)

    return {
        "platform": platform,
        "url": url,
        "account_name": account_name,
        "account_handle": handle,
        "category_1": get_text(row, index, ["Category 1", "category_1"]),
        "category_2": get_text(row, index, ["Category 2", "category_2"]),
        "category_3": get_text(row, index, ["Category 3", "category_3"]),
        "followers_display": number_display(followers_cell) if followers_cell else "",
        "top_percentage_display": top_percent,
        "viral_rank_display": number_display(rank_cell) if rank_cell else "",
        "resonance": get_text(row, index, ["Resonance", "resonance"]),
        "boost_reach": get_text(row, index, ["Boost reach", "boost_reach"]),
        "profile_image_url": profile_url,
        "banner_image_url": banner_url,
        "creator_badge": auto_badge,
        "badge_description": get_text(row, index, ["Badge description", "badge_description"]),
        "ai_insight": get_text(row, index, ["AI Insight", "ai_insight"]),
        "hashtag_1": get_text(row, index, ["Hashtag 1", "hashtag_1"]),
        "hashtag_2": get_text(row, index, ["Hashtag 2", "hashtag_2"]),
        "hashtag_3": get_text(row, index, ["Hashtag 3", "hashtag_3"]),
        "output_filename": f"{folder_slug}_{slug(handle or account_name)}.png",
    }


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def split_workbook_to_platform_csvs(input_path, batch_name):
    wb = load_workbook(input_path, data_only=True)
    csv_dir = WORK_DIR / batch_name / "csv"
    grouped = {folder: [] for folder, _platform in set(PLATFORM_SHEETS.values())}
    seen = set()

    for ws in wb.worksheets:
        header_row, headers = find_header_row(ws)
        if not header_row:
            continue
        index = {normalise_header(name): idx for idx, name in enumerate(headers) if normalise_header(name)}
        sheet_platform = platform_from_sheet(ws.title)
        for row in ws.iter_rows(min_row=header_row + 1):
            url = get_text(row, index, ["URL", "url"])
            platform_info = sheet_platform or platform_from_row(row, index, url)
            if not platform_info:
                continue
            folder_slug, platform = platform_info
            card = row_to_card(row, index, folder_slug, platform)
            if not card:
                continue
            key = (folder_slug, (card["account_handle"] or card["url"] or card["account_name"]).lower())
            if key in seen:
                continue
            seen.add(key)
            grouped[folder_slug].append(card)

    csv_paths = {}
    for folder_slug, rows in grouped.items():
        if rows:
            csv_path = csv_dir / f"{folder_slug}.csv"
            write_csv(csv_path, rows)
            csv_paths[folder_slug] = csv_path
    return csv_paths


def run_command(args):
    process = subprocess.run(
        args,
        cwd=BASE,
        text=True,
        capture_output=True,
    )
    output = (process.stdout or "") + (process.stderr or "")
    if process.returncode != 0:
        raise RuntimeError(output.strip() or "The generator failed.")
    return output


def create_cards(input_path, batch_name, make_resizes):
    batch_name = clean_batch_name(batch_name)
    batch_output = OUTPUT_DIR / batch_name
    batch_output.mkdir(parents=True, exist_ok=True)

    csv_paths = split_workbook_to_platform_csvs(input_path, batch_name)
    if not csv_paths:
        raise RuntimeError("No usable rows found. Check that the Excel has URL and Account name columns.")

    logs = []
    counts = {}
    for folder_slug, csv_path in sorted(csv_paths.items()):
        platform_output = batch_output / folder_slug
        logs.append(run_command([sys.executable, "generate_cards.py", str(csv_path), str(platform_output)]))
        counts[folder_slug] = len(list(platform_output.glob("*.png")))

    resize_output = None
    if make_resizes:
        resize_output = OUTPUT_DIR / f"{batch_name} resize"
        logs.append(run_command([sys.executable, "resize_cards.py", str(batch_output), str(resize_output)]))

    return batch_output, resize_output, counts, "\n".join(logs)


def parse_multipart(body, content_type):
    boundary_match = re.search(r"boundary=(.+)", content_type)
    if not boundary_match:
        return {}, None, ""
    boundary = ("--" + boundary_match.group(1).strip().strip('"')).encode()
    fields = {}
    file_bytes = None
    file_name = ""
    for part in body.split(boundary):
        if b"\r\n\r\n" not in part:
            continue
        raw_headers, data = part.split(b"\r\n\r\n", 1)
        data = data.rstrip(b"\r\n-")
        headers = raw_headers.decode("utf-8", "ignore")
        name_match = re.search(r'name="([^"]+)"', headers)
        if not name_match:
            continue
        name = name_match.group(1)
        file_match = re.search(r'filename="([^"]*)"', headers)
        if file_match:
            file_name = Path(file_match.group(1)).name
            file_bytes = data
        else:
            fields[name] = data.decode("utf-8", "ignore").strip()
    return fields, file_bytes, file_name


def page(title, body):
    return f"""<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(title)}</title>
  <style>
    body {{ margin:0; font-family: Arial, sans-serif; background:#08111f; color:#fff; }}
    .wrap {{ max-width: 820px; margin: 0 auto; padding: 48px 24px; }}
    .panel {{ background:#0d1b2f; border:1px solid #1b7cff; border-radius:14px; padding:28px; box-shadow:0 0 32px rgba(0,160,255,.18); }}
    h1 {{ margin:0 0 10px; font-size:34px; }}
    p {{ color:#bcd1ea; line-height:1.5; }}
    label {{ display:block; margin:20px 0 8px; font-weight:700; }}
    input[type=text], input[type=file] {{ width:100%; box-sizing:border-box; padding:14px; border-radius:10px; border:1px solid #2c4b70; background:#07101d; color:#fff; }}
    .check {{ display:flex; gap:10px; align-items:center; margin:18px 0; color:#d9e8ff; }}
    button {{ border:0; border-radius:10px; background:#00c2ff; color:#00111f; padding:14px 22px; font-weight:800; cursor:pointer; }}
    .success {{ color:#6fffc2; font-weight:700; }}
    .error {{ color:#ff8585; font-weight:700; white-space:pre-wrap; }}
    .grid {{ display:grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap:12px; margin-top:18px; }}
    .stat {{ background:#07101d; border:1px solid #244967; border-radius:10px; padding:14px; }}
    .stat b {{ display:block; font-size:24px; }}
    a {{ color:#67d9ff; }}
    code {{ background:#07101d; padding:2px 6px; border-radius:5px; }}
  </style>
</head>
<body><div class="wrap"><div class="panel">{body}</div></div></body>
</html>"""


class AppHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = """
<h1>Viralizer Carousel Creator</h1>
<p>Upload the Excel file, enter a batch name, and the app will create platform folders with the locked card design.</p>
<form method="post" action="/generate" enctype="multipart/form-data">
  <label>Excel file</label>
  <input type="file" name="excel" accept=".xlsx,.xls" required>
  <label>Batch folder name</label>
  <input type="text" name="batch" placeholder="example: vidcon top 20">
  <label class="check"><input type="checkbox" name="resize" value="yes"> Also create 4 resize formats</label>
  <button type="submit">Create Cards</button>
</form>
<p>Output is saved inside this project’s <code>output</code> folder.</p>
"""
        self.respond(page("Carousel Creator", body))

    def do_POST(self):
        if self.path != "/generate":
            self.send_error(404)
            return
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        fields, file_bytes, file_name = parse_multipart(body, self.headers.get("Content-Type", ""))
        if not file_bytes or not file_name:
            self.respond(page("No file", '<p class="error">Please upload an Excel file.</p><p><a href="/">Go back</a></p>'))
            return

        INPUT_DIR.mkdir(parents=True, exist_ok=True)
        WORK_DIR.mkdir(parents=True, exist_ok=True)
        saved_input = INPUT_DIR / f"{int(time.time())}_{slug(file_name)}.xlsx"
        saved_input.write_bytes(file_bytes)

        try:
            output, resize_output, counts, _logs = create_cards(
                saved_input,
                fields.get("batch", ""),
                fields.get("resize") == "yes",
            )
            stats = "".join(f'<div class="stat"><b>{count}</b>{html.escape(platform)}</div>' for platform, count in sorted(counts.items()))
            resize_line = f"<p>Resize folder: <code>{html.escape(str(resize_output))}</code></p>" if resize_output else ""
            result = f"""
<h1 class="success">Cards created</h1>
<p>Main folder: <code>{html.escape(str(output))}</code></p>
{resize_line}
<div class="grid">{stats}</div>
<p><a href="/">Create another batch</a></p>
"""
            self.respond(page("Cards created", result))
        except Exception as exc:
            error = f'<h1 class="error">Could not create cards</h1><p class="error">{html.escape(str(exc))}</p><p><a href="/">Go back</a></p>'
            self.respond(page("Error", error), status=500)

    def respond(self, content, status=200):
        data = content.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, _format, *_args):
        return


def main():
    INPUT_DIR.mkdir(exist_ok=True)
    OUTPUT_DIR.mkdir(exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", 8765), AppHandler)
    url = "http://127.0.0.1:8765"
    threading.Timer(1, lambda: webbrowser.open(url)).start()
    print(f"Carousel Creator is running: {url}")
    print("Keep this window open while creating cards.")
    server.serve_forever()


if __name__ == "__main__":
    main()
