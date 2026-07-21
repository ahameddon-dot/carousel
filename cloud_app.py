import html
import os
import shutil
import time
import urllib.parse
import uuid
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock

import app


BASE = Path(__file__).resolve().parent
ZIP_DIR = BASE / "output" / "_zips"
APP_PASSWORD = os.environ.get("CAROUSEL_PASSWORD", "viralizer123")
JOBS = {}
JOBS_LOCK = Lock()
EXECUTOR = ThreadPoolExecutor(max_workers=int(os.environ.get("CAROUSEL_WORKERS", "1")))


def page(title, body):
    return f"""<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(title)}</title>
  <style>
    body {{ margin:0; font-family: Arial, sans-serif; background:#08111f; color:#fff; }}
    .wrap {{ max-width: 860px; margin: 0 auto; padding: 48px 24px; }}
    .panel {{ background:#0d1b2f; border:1px solid #1b7cff; border-radius:14px; padding:28px; box-shadow:0 0 32px rgba(0,160,255,.18); }}
    h1 {{ margin:0 0 10px; font-size:34px; }}
    p {{ color:#bcd1ea; line-height:1.5; }}
    label {{ display:block; margin:20px 0 8px; font-weight:700; }}
    input[type=text], input[type=password], input[type=file] {{ width:100%; box-sizing:border-box; padding:14px; border-radius:10px; border:1px solid #2c4b70; background:#07101d; color:#fff; }}
    .check {{ display:flex; gap:10px; align-items:center; margin:18px 0; color:#d9e8ff; }}
    button, .button {{ display:inline-block; border:0; border-radius:10px; background:#00c2ff; color:#00111f; padding:14px 22px; font-weight:800; cursor:pointer; text-decoration:none; }}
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


def index_page(message=""):
    message_html = f'<p class="error">{html.escape(message)}</p>' if message else ""
    return page("Carousel Creator", f"""
<h1>Viralizer Carousel Creator</h1>
<p>Upload the Excel file, enter a batch name, and the app will create the same locked cards as the local app.</p>
{message_html}
<form method="post" action="/generate" enctype="multipart/form-data">
  <label>Password</label>
  <input type="password" name="password" required>
  <label>Excel file</label>
  <input type="file" name="excel" accept=".xlsx,.xls" required>
  <label>Batch folder name</label>
  <input type="text" name="batch" placeholder="example: vidcon top 20">
  <label class="check"><input type="checkbox" name="resize" value="yes"> Also create 4 resize formats</label>
  <button type="submit">Create Cards</button>
</form>
<p>Keep this tab open while cards are generated. Large batches can take several minutes.</p>
""")


def make_zip(folder):
    ZIP_DIR.mkdir(parents=True, exist_ok=True)
    zip_base = ZIP_DIR / f"{folder.name}_{int(time.time())}"
    return Path(shutil.make_archive(str(zip_base), "zip", folder))


def safe_zip_path(name):
    candidate = (ZIP_DIR / Path(name).name).resolve()
    if ZIP_DIR.resolve() not in candidate.parents or candidate.suffix.lower() != ".zip":
        return None
    return candidate if candidate.exists() else None


def update_job(job_id, **values):
    with JOBS_LOCK:
        if job_id in JOBS:
            JOBS[job_id].update(values)


def get_job(job_id):
    with JOBS_LOCK:
        return JOBS.get(job_id, {}).copy()


def run_job(job_id, input_path, batch_name, make_resizes):
    update_job(job_id, status="running", message="Creating cards. This can take several minutes.")
    try:
        output, resize_output, counts, _logs = app.create_cards(input_path, batch_name, make_resizes)
        main_zip = make_zip(output)
        resize_zip = make_zip(resize_output) if resize_output else None
        update_job(
            job_id,
            status="done",
            message="Cards created.",
            counts=counts,
            main_zip=main_zip.name,
            resize_zip=resize_zip.name if resize_zip else "",
        )
    except Exception as exc:
        update_job(job_id, status="error", message=str(exc))


def job_page(job_id):
    job = get_job(job_id)
    if not job:
        return page("Job not found", '<h1 class="error">Job not found</h1><p><a href="/">Go back</a></p>')
    status = job.get("status", "queued")
    message = html.escape(job.get("message", "Queued."))
    refresh = '<meta http-equiv="refresh" content="5">' if status in {"queued", "running"} else ""
    stats = ""
    if job.get("counts"):
        stats = '<div class="grid">' + "".join(
            f'<div class="stat"><b>{count}</b>{html.escape(platform)}</div>'
            for platform, count in sorted(job["counts"].items())
        ) + "</div>"
    links = ""
    if status == "done":
        links = f'<p><a class="button" href="/download?zip={urllib.parse.quote(job["main_zip"])}">Download cards ZIP</a></p>'
        if job.get("resize_zip"):
            links += f'<p><a class="button" href="/download?zip={urllib.parse.quote(job["resize_zip"])}">Download resized cards ZIP</a></p>'
    return f"""<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  {refresh}
  <title>Carousel Job</title>
  <style>
    body {{ margin:0; font-family: Arial, sans-serif; background:#08111f; color:#fff; }}
    .wrap {{ max-width: 860px; margin: 0 auto; padding: 48px 24px; }}
    .panel {{ background:#0d1b2f; border:1px solid #1b7cff; border-radius:14px; padding:28px; box-shadow:0 0 32px rgba(0,160,255,.18); }}
    h1 {{ margin:0 0 10px; font-size:34px; }}
    p {{ color:#bcd1ea; line-height:1.5; }}
    .button {{ display:inline-block; border:0; border-radius:10px; background:#00c2ff; color:#00111f; padding:14px 22px; font-weight:800; text-decoration:none; margin:8px 8px 8px 0; }}
    .success {{ color:#6fffc2; font-weight:700; }}
    .error {{ color:#ff8585; font-weight:700; white-space:pre-wrap; }}
    .grid {{ display:grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap:12px; margin-top:18px; }}
    .stat {{ background:#07101d; border:1px solid #244967; border-radius:10px; padding:14px; }}
    .stat b {{ display:block; font-size:24px; }}
    a {{ color:#67d9ff; }}
    code {{ background:#07101d; padding:2px 6px; border-radius:5px; }}
  </style>
</head>
<body><div class="wrap"><div class="panel">
  <h1>Card Job: {html.escape(status.upper())}</h1>
  <p>{message}</p>
  <p>Job ID: <code>{html.escape(job_id)}</code></p>
  {links}
  {stats}
  <p><a href="/">Create another batch</a></p>
</div></div></body>
</html>"""


class CloudHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/download":
            self.download(parsed.query)
            return
        if parsed.path == "/job":
            params = urllib.parse.parse_qs(parsed.query)
            self.html(job_page(params.get("id", [""])[0]))
            return
        self.html(index_page())

    def do_POST(self):
        if urllib.parse.urlparse(self.path).path != "/generate":
            self.send_error(404)
            return
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        fields, file_bytes, file_name = app.parse_multipart(body, self.headers.get("Content-Type", ""))
        if fields.get("password") != APP_PASSWORD:
            self.html(index_page("Wrong password."), status=403)
            return
        if not file_bytes or not file_name:
            self.html(index_page("Please upload an Excel file."), status=400)
            return

        app.INPUT_DIR.mkdir(parents=True, exist_ok=True)
        saved_input = app.INPUT_DIR / f"{int(time.time())}_{app.slug(file_name)}.xlsx"
        saved_input.write_bytes(file_bytes)

        job_id = uuid.uuid4().hex[:12]
        with JOBS_LOCK:
            JOBS[job_id] = {
                "status": "queued",
                "message": "Upload received. Waiting to start.",
                "created": time.time(),
                "counts": {},
            }
        EXECUTOR.submit(run_job, job_id, saved_input, fields.get("batch", ""), fields.get("resize") == "yes")
        self.send_response(303)
        self.send_header("Location", f"/job?id={job_id}")
        self.end_headers()

    def download(self, query):
        params = urllib.parse.parse_qs(query)
        zip_path = safe_zip_path(params.get("zip", [""])[0])
        if not zip_path:
            self.text("File not found.", status=404)
            return
        data = zip_path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Disposition", f'attachment; filename="{zip_path.name}"')
        self.end_headers()
        self.wfile.write(data)

    def html(self, content, status=200):
        data = content.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def text(self, content, status=200):
        data = content.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, _format, *_args):
        return


def main():
    app.INPUT_DIR.mkdir(exist_ok=True)
    app.OUTPUT_DIR.mkdir(exist_ok=True)
    port = int(os.environ.get("PORT", "10000"))
    server = ThreadingHTTPServer(("0.0.0.0", port), CloudHandler)
    print(f"Carousel cloud app running on port {port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
