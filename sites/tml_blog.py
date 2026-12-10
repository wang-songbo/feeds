"""Thinking Machines Lab blog (Connectionism): https://thinkingmachines.ai/blog/

Each post on the index is an <a class="post-item-link"> card with an
h2.post-title, an .author-date line and a <time datetime="..."> element.
Post pages carry og:description, og:image and usually datePublished.
"""
from bs4 import BeautifulSoup

from feedkit import Post, Site, clean, parse_date


class TmlBlog(Site):
    slug = "tml-blog"
    title = "Connectionism - Thinking Machines Lab"
    home = "https://thinkingmachines.ai/blog/"
    subtitle = "Unofficial feed generated from thinkingmachines.ai/blog. Not affiliated with Thinking Machines Lab."
    icon = "https://thinkingmachines.ai/favicon.ico"
    default_author = "Thinking Machines Lab"
    min_entries = 3

    def parse_index(self, html: str) -> list[Post]:
        posts = []
        for a in BeautifulSoup(html, "lxml").select("a.post-item-link[href]"):
            heading = a.select_one(".post-title") or a.find(["h2", "h3"])
            title = clean(heading.get_text() if heading else "")
            if not title:
                continue
            time_el = a.find("time")
            byline = a.select_one(".author-date")
            author = ""
            if byline:
                for t in byline.find_all("time"):  # keep just the names
                    t.extract()
                author = clean(byline.get_text()).strip(" ·|,-–—")
            posts.append(Post(
                url=self.abs(a["href"]),
                title=title,
                authors=[author] if author else [],
                published=parse_date(time_el.get("datetime")) if time_el else None,
            ))
        return posts
