"""Record the URLs scrapers actually fetch and summarise them as scraped_urls.csv.

Each scraper subprocess appends one JSON line per request (``requests``) or
page load (Selenium) to ``<collection>/scraped_urls.jsonl``. The runner sets
MENUTRACKER_SCRIPT per scraper; without it (e.g. a script run by hand) nothing
is recorded.
"""

import csv
import io
import json
import os
import re
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlsplit

LOG_NAME = "scraped_urls.jsonl"
CSV_NAME = "scraped_urls.csv"
COLUMNS = ("food chain id", "food chain name", "URL", "returned type", "collection wave")
_ID_SEGMENT = re.compile(r"^(\d+|[0-9a-f]{8}-[0-9a-f-]{27}|[0-9a-f]{16,})$", re.I)
_TYPES = {"html": "HTML", "json": "JSON", "pdf": "PDF", "csv": "CSV", "xml": "XML",
          "png": "PNG", "jpeg": "JPG", "jpg": "JPG", "webp": "WEBP", "svg": "SVG"}


def _record(url, status, content_type):
    script, folder = os.environ.get("MENUTRACKER_SCRIPT"), os.environ.get("MENUTRACKER_COLLECTION")
    if not (script and folder):
        return
    line = json.dumps({"script": script, "url": url, "status": status, "content_type": content_type})
    with open(Path(folder) / LOG_NAME, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def install():
    """Patch requests and Selenium so every fetch is logged. Safe to call twice."""
    import requests
    from selenium.webdriver.remote.webdriver import WebDriver

    if getattr(requests.Session.request, "_url_logged", False):
        return
    request = requests.Session.request
    get = WebDriver.get

    def logged_request(self, method, url, *args, **kwargs):
        try:
            response = request(self, method, url, *args, **kwargs)
        except Exception:
            _safe(url, "error", "")
            raise
        _safe(str(url), response.status_code, response.headers.get("Content-Type", ""))
        return response

    def logged_get(self, url):
        get(self, url)
        try:
            content_type = self.execute_script("return document.contentType")
        except Exception:
            content_type = ""
        _safe(url, "browser", content_type or "")

    logged_request._url_logged = True
    requests.Session.request = logged_request
    WebDriver.get = logged_get


def _safe(*args):
    try:  # logging must never break a scrape
        _record(*args)
    except Exception:
        pass


def _kind(content_type):
    sub = content_type.split(";")[0].strip().lower().rsplit("/", 1)[-1].split("+")[-1]
    return _TYPES.get(sub) or sub.upper() or "unknown"


def _template(url):
    """Drop query/fragment and replace id-like path segments, so per-item URLs collapse."""
    parts = urlsplit(url)
    segments = ["{id}" if _ID_SEGMENT.match(s) else s for s in parts.path.split("/")]
    return f"{parts.scheme}://{parts.netloc}{'/'.join(segments)}"


def _chain(script):
    number, _, rest = script.partition("_")
    name = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", rest.split("_")[0].removesuffix(".py"))
    return int(number), name


def build_csv(collection):
    """CSV text of the distinct URL templates each chain fetched in this wave."""
    collection = Path(collection)
    log = collection / LOG_NAME
    seen = defaultdict(Counter)  # (script, url template) -> returned types
    if log.exists():
        for line in log.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            kind = "error" if row["status"] == "error" else _kind(row["content_type"])
            seen[row["script"], _template(row["url"])][kind] += 1
    # A directory of many slugs (hundreds of product pages) becomes one row.
    siblings = Counter((script, url.rsplit("/", 1)[0]) for script, url in seen)
    merged = defaultdict(Counter)
    for (script, url), kinds in seen.items():
        parent = url.rsplit("/", 1)[0]
        if siblings[script, parent] > 5 and "/" in urlsplit(url).path.strip("/"):
            url = parent + "/{slug}"
        merged[script, url].update(kinds)
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(COLUMNS)
    for (script, url), kinds in sorted(merged.items(), key=lambda i: (_chain(i[0][0]), i[0][1])):
        number, name = _chain(script)
        writer.writerow([number, name, url, " / ".join(sorted(kinds)), collection.name])
    return out.getvalue()


def write_csv(collection):
    path = Path(collection) / CSV_NAME
    path.write_text(build_csv(collection), encoding="utf-8")
    return path
