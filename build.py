#!/usr/bin/env python3
"""Build every feed (or the ones named) into docs/<slug>/feed.xml.

    python build.py                    # all sites
    python build.py tml-blog           # one site
    python build.py --offline tests/   # read pages from tests/<slug>/ instead of the web

A site that fails does not stop the others; the exit status is non-zero if any failed.
"""
import argparse
import html
import sys
import traceback
from pathlib import Path

from feedkit import build
from sites import SITES

ROOT = Path(__file__).resolve().parent


def write_index() -> None:
    """docs/index.html: a small page listing every feed."""
    rows = "\n".join(
        f'  <li><a href="{s.slug}/feed.xml">{html.escape(s.title)}</a>'
        f'<div class="meta">来源：<a href="{s.home}">{html.escape(s.home.split("://", 1)[-1].rstrip("/"))}</a></div></li>'
        for s in SITES.values()
    )
    page = f"""<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Feeds</title>
{chr(10).join(f'<link rel="alternate" type="application/atom+xml" title="{html.escape(s.title)}" href="{s.slug}/feed.xml">' for s in SITES.values())}
<style>
  body {{ font: 16px/1.6 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "PingFang SC", sans-serif; max-width: 42rem; margin: 3rem auto; padding: 0 1.25rem; color: #222; }}
  ul {{ padding-left: 1.2rem; }}
  li {{ margin: 1rem 0; }}
  .meta, footer {{ font-size: .875rem; color: #666; margin-top: .15rem; }}
  .meta a, footer a {{ color: inherit; }}
</style>
</head>
<body>
<h1>Feeds</h1>
<p>为没有提供订阅源的网站生成的非官方 Atom 订阅源，每小时更新。复制下面的链接，添加到 RSS 阅读器即可。</p>
<ul>
{rows}
</ul>
<footer>由 <a href="https://github.com/wang-songbo/feeds">wang-songbo/feeds</a> 自动生成，与各网站无关。内容版权归原作者。</footer>
</body>
</html>
"""
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "docs" / "index.html").write_text(page)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("sites", nargs="*", help=f"site slugs (default: all of {', '.join(SITES)})")
    ap.add_argument("--offline", type=Path, help="read pages from <dir>/<slug>/ instead of the web")
    args = ap.parse_args()

    unknown = [s for s in args.sites if s not in SITES]
    if unknown:
        ap.error(f"unknown site(s): {', '.join(unknown)}")

    failed = []
    for slug in args.sites or SITES:
        try:
            n = build(SITES[slug], ROOT, offline_dir=args.offline / slug if args.offline else None)
            print(f"[{slug}] wrote docs/{slug}/feed.xml ({n} entries)")
        except Exception:
            failed.append(slug)
            print(f"::error title=Feed {slug} failed::see log", file=sys.stderr)
            traceback.print_exc()
    write_index()
    if failed:
        print(f"failed: {', '.join(failed)}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
