# /// script
# requires-python = "==3.13.*"
# dependencies = ["trafilatura==2.4.0", "requests==2.34.2"]
# ///
import argparse
import re
import time
import urllib.robotparser
from urllib.parse import urljoin, urlparse

import requests
import trafilatura

from common import emit, redact, work_dir, write_chunks

UA = "consume-skill/1.0 (personal knowledge tool)"
session = requests.Session()
session.headers["User-Agent"] = UA


def get(url: str) -> requests.Response | str:
    for attempt in range(3):
        try:
            r = session.get(url, timeout=30)
        except requests.RequestException as e:
            if attempt == 2:
                return f"network error: {e}"
            time.sleep(2 ** attempt)
            continue
        if r.status_code in (429, 500, 502, 503, 504) and attempt < 2:
            wait = r.headers.get("Retry-After", "")
            time.sleep(min(int(wait), 30) if wait.isdigit() else 2 ** (attempt + 1))
            continue
        return r if r.ok else f"HTTP {r.status_code}"
    return "gave up"


def robots(url: str) -> urllib.robotparser.RobotFileParser:
    rp = urllib.robotparser.RobotFileParser(urljoin(url, "/robots.txt"))
    try:
        rp.read()
    except Exception:
        rp.parse([])
    return rp


def page(url: str) -> dict:
    r = get(url)
    if isinstance(r, str):
        return {"url": url, "error": r}
    html = r.text
    text = trafilatura.extract(html, url=url, output_format="markdown", include_links=True, include_tables=True, include_images=True, favor_recall=True) or ""
    meta = trafilatura.extract_metadata(html, default_url=url)
    return {"url": r.url, "title": meta.title if meta else None, "date": meta.date if meta else None, "text": text, "html_chars": len(html)}


def site_map(start: str, limit: int) -> list[str]:
    base = urlparse(start)
    scope = base.path.rsplit("/", 1)[0] + "/" if not base.path.endswith("/") else base.path
    found: list[str] = []

    def keep(u: str) -> bool:
        p = urlparse(u)
        return p.netloc == base.netloc and p.path.startswith(scope) and not re.search(r"\.(png|jpe?g|gif|svg|zip|pdf|css|js|ico|webp)$", p.path, re.I)

    for candidate in (urljoin(start, "/llms.txt"), urljoin(start, scope + "llms.txt")):
        r = get(candidate)
        if not isinstance(r, str) and "text" in r.headers.get("content-type", ""):
            found += [u for u in re.findall(r"\((https?://[^)\s]+)\)", r.text) if keep(u)]
    if not found:
        r = get(urljoin(start, "/sitemap.xml"))
        if not isinstance(r, str):
            locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", r.text)
            for loc in [l for l in locs if l.endswith(".xml")][:20]:
                sub = get(loc)
                if not isinstance(sub, str):
                    locs += re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", sub.text)
            found += [u for u in locs if keep(u)]
    if not found:
        seen, queue = {start}, [start]
        while queue and len(seen) < limit * 3:
            r = get(queue.pop(0))
            if isinstance(r, str):
                continue
            for href in re.findall(r'href="([^"#]+)', r.text):
                u = urljoin(r.url, href).split("?")[0]
                if keep(u) and u not in seen:
                    seen.add(u)
                    queue.append(u)
        found = sorted(seen)
    return list(dict.fromkeys(found))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--id", required=True)
    ap.add_argument("--map", action="store_true", help="list the site's pages instead of fetching one")
    ap.add_argument("--pages", nargs="*", help="fetch these URLs (from --map) into one extract")
    ap.add_argument("--limit", type=int, default=500)
    a = ap.parse_args()
    if a.map:
        urls = site_map(a.url, a.limit)
        emit({"ok": True, "pages": len(urls), "urls": urls[: a.limit]})
        return
    rp = robots(a.url)
    urls = a.pages or [a.url]
    out = work_dir(a.id)
    parts, errors, blocked, empty = [], [], [], []
    for i, u in enumerate(urls):
        if not rp.can_fetch(UA, u):
            blocked.append(u)
            continue
        if i:
            time.sleep(1)
        res = page(u)
        if "error" in res:
            errors.append(res)
        elif not res["text"].strip():
            empty.append(u)
        else:
            heading = "" if res["text"].lstrip().startswith("#") else f"# {res['title'] or res['url']}\n\n"
            parts.append(f"<!-- source {res['url']} -->\n{heading}{res['text']}")
    text, secrets = redact("\n\n".join(parts))
    (out / "text.md").write_text(text, encoding="utf-8")
    emit({
        "ok": bool(parts), "fetched": len(parts), "chars": len(text), "chunks": write_chunks(text, out / "chunks") if parts else [],
        "errors": errors, "robots_blocked": blocked, "empty_needs_js": empty, "secrets_redacted": secrets,
    })


if __name__ == "__main__":
    main()
