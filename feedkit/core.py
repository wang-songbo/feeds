"""Shared machinery for building Atom feeds from sites that publish none.

A site adapter (see sites/) only knows how to turn its index page into a list
of Post objects. Everything else lives here:

* fetching, politely (one request per post page, ever; state remembers the rest),
* reading metadata from post pages (JSON-LD, Distill front matter, meta tags),
* choosing a date for each post when the index gives none,
* writing a deterministic Atom file, so unchanged runs change no bytes.

Dates, in order of preference:
  1. a date the index page gives,
  2. a date the post page gives (JSON-LD, Distill, article:published_time ...),
  3. the time this tool first saw the post (for posts that appear later),
  4. for posts already listed when a feed is created and still undated:
     a time inside the month the index lists them under (Post.month),
     kept in the index's order; failing that, the first-seen time.
"""
from __future__ import annotations

import calendar
import html as htmlmod
import json
import re
import sys
import time
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse
from xml.etree import ElementTree as ET

from bs4 import BeautifulSoup

REPO = "wang-songbo/feeds"
PAGES_BASE = "https://wang-songbo.github.io/feeds"
USER_AGENT = f"Mozilla/5.0 (compatible; feeds/1.0; +https://github.com/{REPO})"
ATOM = "http://www.w3.org/2005/Atom"
MAX_META_ATTEMPTS = 3
MONTHS = {m: i for i, m in enumerate(calendar.month_name) if m}


# ---------------------------------------------------------------- data types

@dataclass
class Post:
    """One entry as the index page lists it. Only url and title are required."""
    url: str
    title: str
    summary: str = ""
    authors: list[str] = field(default_factory=list)
    published: datetime | None = None   # if the index page gives a date
    month: str = ""                     # "November 2026", if the index groups posts by month
    categories: list[str] = field(default_factory=list)


class Site:
    """Base class for site adapters. Subclasses set the attributes and parse_index()."""
    slug: str            # folder name under docs/ and file name under state/
    title: str           # feed title
    home: str            # page the feed is generated from
    subtitle: str = ""
    icon: str | None = None
    default_author: str = ""
    min_entries: int = 1          # refuse to publish fewer: the layout probably changed
    fetch_post_pages: bool = True  # read each post page once for metadata
    own_hosts: tuple[str, ...] = ()  # hosts whose pages may be read (default: home's host)

    def parse_index(self, html: str) -> list[Post]:
        raise NotImplementedError

    # -- helpers for subclasses
    def abs(self, href: str) -> str:
        return urljoin(self.home, href.strip())

    @property
    def feed_url(self) -> str:
        return f"{PAGES_BASE}/{self.slug}/feed.xml"

    def is_own(self, url: str) -> bool:
        hosts = self.own_hosts or (urlparse(self.home).netloc,)
        return urlparse(url).netloc in hosts


# ------------------------------------------------------------------- helpers

def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_date(s: str | None) -> datetime | None:
    """Parse the date formats sites actually use; naive values are taken as UTC."""
    if not s:
        return None
    s = s.strip()
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        dt = None
        for fmt in ("%B %d, %Y", "%b %d, %Y", "%d %B %Y", "%a, %d %b %Y %H:%M:%S %z"):
            try:
                dt = datetime.strptime(s, fmt)
                break
            except ValueError:
                continue
        if dt is None:
            return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def clean(text: str | None) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def fetch(url: str, timeout: int = 30) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode(r.headers.get_content_charset() or "utf-8", "replace")


def month_bounds(label: str) -> tuple[datetime, datetime] | None:
    m = re.fullmatch(r"([A-Za-z]+)\s+(\d{4})", (label or "").strip())
    if not m or m.group(1) not in MONTHS:
        return None
    year, month = int(m.group(2)), MONTHS[m.group(1)]
    last = calendar.monthrange(year, month)[1]
    return (datetime(year, month, 1, tzinfo=timezone.utc),
            datetime(year, month, last, 23, 59, tzinfo=timezone.utc))


# ------------------------------------------------------- post page metadata

def _names(value) -> list[str]:
    """Author names from JSON-LD / Distill author values (str, dict or list)."""
    if not value:
        return []
    if isinstance(value, (str, dict)):
        value = [value]
    out = []
    for a in value:
        if isinstance(a, str):
            out.append(clean(a))
        elif isinstance(a, dict):
            out.append(clean(a.get("name") or a.get("author") or ""))
    return [n for n in out if n]


def parse_post_page(html: str, base: str) -> dict:
    """Metadata from a post page: published, authors, description, image (each optional)."""
    soup = BeautifulSoup(html, "lxml")
    meta: dict = {}

    # Distill front matter (alignment.anthropic.com and other Distill-template sites)
    for sc in soup.find_all("script", type="text/json"):
        try:
            data = json.loads(sc.string or "")
        except ValueError:
            continue
        if isinstance(data, dict):
            if data.get("publishedDate"):
                meta["published"] = data["publishedDate"]
            if _names(data.get("authors")):
                meta["authors"] = _names(data.get("authors"))
            if data.get("description"):
                meta["description"] = clean(data["description"])
            break

    # JSON-LD
    for sc in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(sc.string or "")
        except ValueError:
            continue
        nodes = data if isinstance(data, list) else data.get("@graph", [data]) if isinstance(data, dict) else []
        for node in nodes:
            if not isinstance(node, dict):
                continue
            if node.get("datePublished"):
                meta.setdefault("published", node["datePublished"])
            if _names(node.get("author")):
                meta.setdefault("authors", _names(node.get("author")))
            if node.get("description"):
                meta.setdefault("description", clean(node["description"]))

    # meta tags
    tags = {}
    for m in soup.find_all("meta"):
        key = m.get("property") or m.get("name") or m.get("itemprop")
        if key and m.get("content") is not None:
            tags.setdefault(key, m["content"])
    for key in ("article:published_time", "datePublished", "citation_publication_date", "date"):
        if tags.get(key):
            meta.setdefault("published", tags[key])
            break
    for key in ("og:description", "description", "twitter:description"):
        if tags.get(key):
            meta.setdefault("description", clean(tags[key]))
            break
    for key in ("og:image", "twitter:image"):
        if tags.get(key):
            meta["image"] = urljoin(base, tags[key])
            break
    if tags.get("author") and "authors" not in meta:
        meta["authors"] = [clean(tags["author"])]

    if meta.get("published") and not parse_date(meta["published"]):
        del meta["published"]
    return meta


# ---------------------------------------------------------------- the build

def _resolve_dates(site: Site, posts: list[Post], state: dict, bootstrap: bool, now: datetime) -> None:
    upper = now  # an undated post may not be newer than the post listed above it
    for p in posts:
        rec = state[p.url]
        if not rec.get("published"):
            page_date = parse_date(rec.get("meta", {}).get("published"))
            seen = parse_date(rec["first_seen"])
            if p.published and page_date and page_date.date() == p.published.date():
                # same day: the post page usually carries the time of day too
                rec["published"], rec["date_source"] = iso(page_date), "page"
            elif p.published:
                rec["published"], rec["date_source"] = iso(p.published), "index"
            elif page_date:
                # never later than when we first saw it (guards against future-dated pages)
                rec["published"], rec["date_source"] = iso(min(page_date, seen)), "page"
            elif bootstrap and month_bounds(p.month):
                start, end = month_bounds(p.month)
                rec["published"], rec["date_source"] = iso(max(start, min(end, upper - timedelta(minutes=1)))), "month"
            else:
                rec["published"], rec["date_source"] = rec["first_seen"], "first_seen"
        upper = min(upper, parse_date(rec["published"]))


def _entry_html(p: Post, rec: dict, summary: str, authors: list[str]) -> str:
    e = htmlmod.escape
    parts = []
    image = rec.get("meta", {}).get("image")
    if image:
        parts.append(f'<p><img src="{e(image)}" alt="" style="max-width:100%"/></p>')
    if summary:
        parts.append(f"<p>{e(summary)}</p>")
    if authors:
        parts.append(f"<p><em>{e(', '.join(authors))}</em></p>")
    parts.append(f'<p><a href="{e(p.url)}">Read on {e(urlparse(p.url).netloc)} →</a></p>')
    return "\n".join(parts)


def _atom(site: Site, posts: list[Post], state: dict) -> bytes:
    ET.register_namespace("", ATOM)

    def sub(parent, tag, text=None, **attrs):
        el = ET.SubElement(parent, f"{{{ATOM}}}{tag}", attrs)
        if text is not None:
            el.text = text
        return el

    feed = ET.Element(f"{{{ATOM}}}feed")
    sub(feed, "title", site.title)
    if site.subtitle:
        sub(feed, "subtitle", site.subtitle)
    sub(feed, "id", site.home)
    sub(feed, "link", href=site.home, rel="alternate", type="text/html")
    sub(feed, "link", href=site.feed_url, rel="self", type="application/atom+xml")
    if site.icon:
        sub(feed, "icon", site.icon)
    sub(sub(feed, "author"), "name", site.default_author or site.title)
    sub(feed, "generator", f"https://github.com/{REPO}")

    entries = sorted(posts, key=lambda p: state[p.url]["published"], reverse=True)
    # derived from the entries, not the clock, so a run without changes writes the same bytes
    sub(feed, "updated", max(state[p.url].get("updated") or state[p.url]["published"] for p in entries))

    for p in entries:
        rec = state[p.url]
        meta = rec.get("meta", {})
        summary = p.summary or meta.get("description", "")
        authors = p.authors or meta.get("authors") or []  # the index's own credit line wins
        e = sub(feed, "entry")
        sub(e, "title", p.title, type="text")
        sub(e, "id", p.url)
        sub(e, "link", href=p.url, rel="alternate", type="text/html")
        sub(e, "published", rec["published"])
        sub(e, "updated", rec.get("updated") or rec["published"])
        for name in authors:
            sub(sub(e, "author"), "name", name)
        for c in p.categories:
            sub(e, "category", term=c)
        if summary:
            sub(e, "summary", summary, type="text")
        sub(e, "content", _entry_html(p, rec, summary, authors), type="html")

    ET.indent(feed, space="  ")
    return b'<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(feed, encoding="utf-8") + b"\n"


def build(site: Site, root: Path, *, offline_dir: Path | None = None, delay: float = 1.0,
          now: datetime | None = None) -> int:
    """Build docs/<slug>/feed.xml for one site. Returns the number of entries.

    offline_dir: read pages from files instead of the web (for tests):
    <offline_dir>/index.html and <offline_dir>/pages/<url path with / as _>.html
    """
    now = now or utcnow()
    log = lambda msg: print(f"[{site.slug}] {msg}", file=sys.stderr)

    def get(url: str, index: bool = False) -> str:
        if offline_dir is None:
            return fetch(url)
        if index:
            return (offline_dir / "index.html").read_text()
        name = urlparse(url).path.strip("/").replace("/", "_") or "index"
        return (offline_dir / "pages" / f"{name}.html").read_text()

    posts = site.parse_index(get(site.home, index=True))
    seen: set[str] = set()
    posts = [p for p in posts if not (p.url in seen or seen.add(p.url))]
    if len(posts) < site.min_entries:
        raise RuntimeError(f"only {len(posts)} posts on {site.home} (expected ≥ {site.min_entries}); "
                           "layout changed? not publishing")

    state_file = root / "state" / f"{site.slug}.json"
    state = json.loads(state_file.read_text()) if state_file.exists() else {}
    bootstrap = not state
    new = [p for p in posts if p.url not in state]
    for p in new:
        state[p.url] = {"first_seen": iso(now)}
    log(f"{len(posts)} listed, {len(new)} new" + (" (new feed)" if bootstrap else ""))

    if site.fetch_post_pages:
        for p in posts:
            rec = state[p.url]
            if not site.is_own(p.url) or "meta" in rec or rec.get("meta_attempts", 0) >= MAX_META_ATTEMPTS:
                continue
            try:
                rec["meta"] = parse_post_page(get(p.url), p.url)
                rec.pop("meta_attempts", None)
            except Exception as exc:  # retried on later runs
                rec["meta_attempts"] = rec.get("meta_attempts", 0) + 1
                log(f"could not read {p.url}: {exc}")
                if rec["meta_attempts"] >= MAX_META_ATTEMPTS:
                    rec["meta"] = {}
            if offline_dir is None:
                time.sleep(delay)

    # an edited title or summary on the index counts as an update of the entry
    for p in posts:
        rec = state[p.url]
        snap = {"title": p.title, "summary": p.summary}
        if rec.get("snapshot") and rec["snapshot"] != snap:
            rec["updated"] = iso(now)
        rec["snapshot"] = snap
        if p.month:
            rec["month"] = p.month

    _resolve_dates(site, posts, state, bootstrap, now)

    out = root / "docs" / site.slug
    out.mkdir(parents=True, exist_ok=True)
    (out / "feed.xml").write_bytes(_atom(site, posts, state))
    state_file.parent.mkdir(exist_ok=True)
    state_file.write_text(json.dumps(state, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
    return len(posts)
