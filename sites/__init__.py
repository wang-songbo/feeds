"""Registry of site adapters. To add a site, write sites/<name>.py and list it here."""
from .ant_alignment_blog import AntAlignmentBlog
from .tml_blog import TmlBlog

SITES = {s.slug: s for s in (TmlBlog(), AntAlignmentBlog())}
