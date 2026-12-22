# /// script
# requires-python = "==3.13.*"
# dependencies = ["trafilatura==2.4.0", "requests==2.34.2"]
# ///
import argparse
import re
import time
import urllib.robotparser
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
import trafilatura

from common import emit, fail, redact, work_dir, write_chunks

UA = "consume-skill/1.0 (personal knowledge tool)"
THIN_TEXT, MAP_SHOWN = 400, 200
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
    r = get(urljoin(url, "/robots.txt"))
    if isinstance(r, str):
        rp.disallow_all = r.startswith("HTTP 5")
        rp.allow_all = not rp.disallow_all
    else:
        rp.parse(r.content.decode("utf-8", errors="replace").splitlines())
    return rp


def raw_github(url: str) -> str:
    return re.sub(r"^https://github\.com/([^/]+/[^/]+)/blob/", r"https://raw.githubusercontent.com/\1/", url)


def is_markup(r: requests.Response) -> bool:
    kind = r.headers.get("content-type", "").lower()
    return "html" in kind or "xml" in kind or bool(re.match(rb"\s*<(!doctype|html)", r.content[:200], re.I))


def shorten_internal_links(text: str, host: str) -> str:
    return re.sub(rf"(?<!!)\[([^\]\n]+)\]\((?:https?://{re.escape(host)}|/|#)[^)\s]*\)", r"\1", text)


def page(url: str) -> dict:
    r = get(raw_github(url))
    if isinstance(r, str):
        return {"url": url, "error": r}
    if not is_markup(r):
        text = r.content.decode("utf-8", errors="replace")
        if "\x00" in text:
            return {"url": url, "error": f"not text: {r.headers.get('content-type')}"}
        return {"url": url, "landed": r.url, "title": None, "text": text}
    html = r.content
    text = trafilatura.extract(html, url=url, output_format="markdown", include_links=True, include_tables=True, include_images=True, favor_recall=True) or ""
    meta = trafilatura.extract_metadata(html, default_url=url)
    return {"url": url, "landed": r.url, "title": meta.title if meta else None, "text": shorten_internal_links(text, urlparse(r.url).netloc)}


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
            found += [u for u in (urljoin(r.url, link) for link in re.findall(r"\]\(([^)\s]+)\)", r.text)) if keep(u)]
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


def parse_picks(spec: str, total: int) -> list[int]:
    picks = []
    for part in spec.split(","):
        first, _, last = part.strip().partition("-")
        picks += range(int(first), int(last or first) + 1)
    return [n for n in picks if 1 <= n <= total]


def show_map(url: str, urls: list[str], target: Path) -> None:
    target.write_text("\n".join(urls), encoding="utf-8")
    root = "{0.scheme}://{0.netloc}".format(urlparse(url))
    emit({"ok": bool(urls), "pages": len(urls), "map": str(target), "root": root, "shown": min(len(urls), MAP_SHOWN)})
    print("\n".join(f"{n} {u.removeprefix(root)}" for n, u in enumerate(urls[:MAP_SHOWN], 1)))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--id", required=True)
    ap.add_argument("--map", action="store_true", help="list the site's pages instead of fetching one")
    ap.add_argument("--pages", nargs="*", help="fetch these URLs (from --map) into one extract")
    ap.add_argument("--pick", help="fetch these numbers from the last --map, such as 1-20,33")
    ap.add_argument("--limit", type=int, default=500)
    a = ap.parse_args()
    if a.map:
        return show_map(a.url, site_map(a.url, a.limit)[: a.limit], work_dir(a.id) / "map.txt")
    out = work_dir(a.id)
    urls = a.pages or [a.url]
    if a.pick:
        if not (out / "map.txt").exists():
            fail("run --map first; --pick reads its numbers")
        mapped = (out / "map.txt").read_text(encoding="utf-8").splitlines()
        urls = [mapped[n - 1] for n in parse_picks(a.pick, len(mapped))]
    rp = robots(a.url)
    parts, errors, blocked, empty, thin, redirected = [], [], [], [], [], []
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
            if len(res["text"]) < THIN_TEXT:
                thin.append(u)
            if urlparse(res["landed"]).path.rstrip("/") != urlparse(raw_github(u)).path.rstrip("/"):
                redirected.append({"from": u, "to": res["landed"]})
            heading = "" if res["text"].lstrip().startswith("#") else f"# {res['title'] or u}\n\n"
            parts.append(f"<!-- source {res['landed']} -->\n{heading}{res['text']}")
    text, secrets = redact("\n\n".join(parts))
    (out / "text.md").write_text(text, encoding="utf-8")
    emit({
        "ok": bool(parts), "fetched": len(parts), "text": str(out / "text.md"), "chunks": write_chunks(text, out / "chunks"),
        "errors": errors, "robots_blocked": blocked, "empty_needs_js": empty, "thin": thin, "redirected": redirected, "secrets_redacted": secrets,
    })


if __name__ == "__main__":
    main()
