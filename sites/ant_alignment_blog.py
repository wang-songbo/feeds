"""Anthropic Alignment Science Blog: https://alignment.anthropic.com/

The index (div.toc) lists posts (a.note) and papers (a.paper) under month
headings (div.date), newest first. Posts carry no date of their own; a few
post pages give one in Distill front matter.
"""
from bs4 import BeautifulSoup

from feedkit import Post, Site, clean


class AntAlignmentBlog(Site):
    slug = "ant-alignment-blog"
    title = "Alignment Science Blog (Anthropic)"
    home = "https://alignment.anthropic.com/"
    subtitle = "Unofficial feed generated from alignment.anthropic.com. Not affiliated with Anthropic."
    icon = "https://www.anthropic.com/favicon.ico"
    default_author = "Anthropic Alignment Science"
    min_entries = 20

    def parse_index(self, html: str) -> list[Post]:
        toc = BeautifulSoup(html, "lxml").select_one("div.toc")
        if toc is None:
            return []
        posts, month = [], ""
        for el in toc.find_all(["div", "a"], recursive=False):
            classes = el.get("class") or []
            if el.name == "div" and "date" in classes:
                month = clean(el.get_text())
                continue
            if el.name != "a" or not el.get("href"):
                continue
            heading = el.find(["h3", "h2", "h4"])
            title = clean((heading or el).get_text())
            if not title:
                continue
            desc = el.select_one(".description")
            byline = el.select_one(".byline")
            authors = []
            if byline:  # papers: "Qi, Wright, ... et al., 2026"
                text = clean(byline.get_text())
                text = text.rsplit(",", 1)[0] if text[-4:].isdigit() else text
                authors = [text] if text else []
            posts.append(Post(
                url=self.abs(el["href"]),
                title=title,
                summary=clean(desc.get_text()) if desc else "",
                authors=authors,
                month=month,
                categories=["paper"] if "paper" in classes else [],
            ))
        return posts
