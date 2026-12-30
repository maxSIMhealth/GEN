"""Cleans stored HTML before it is shown.

Staff write course content with TinyMCE, and learners write some fields that are
shown the same way (discussion descriptions, descriptions of videos they upload).
`clean_html` keeps the markup TinyMCE produces and removes everything that could
run code or take over the page: scripts, event handlers, `javascript:` and other
unsafe URLs, frames from hosts that aren't allowed, and classes or styles outside
small allowlists (so content can't, for example, cover the page with a fake login).

Templates use it as a filter: `{{ section.description|clean_html }}`. It's a
built-in filter (see TEMPLATES in settings), so no `{% load %}` is needed.

Frames (`<iframe>`, `<video>`, `<audio>`) keep their `src` only when it points to an
origin in settings.HTML_EMBED_ORIGINS: the storage host plus YouTube and Vimeo by
default, extended with the HTML_EMBED_ORIGINS environment variable. To see what
cleaning removes from existing content: `python manage.py check_html_content`.
"""

import re
from urllib.parse import urlsplit

import nh3
from django.conf import settings
from django.utils.safestring import mark_safe

TAGS = {
    "p", "br", "div", "span", "strong", "b", "em", "i", "u", "s", "strike", "sub", "sup", "small",
    "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre", "code", "hr",
    "ul", "ol", "li", "a", "img", "figure", "figcaption",
    "table", "thead", "tbody", "tfoot", "tr", "th", "td", "caption", "colgroup", "col",
    "iframe", "video", "audio", "source",
}

ATTRIBUTES = {
    "*": {"class", "style", "title", "dir", "lang"},
    "a": {"href", "target"},
    "img": {"src", "alt", "width", "height"},
    "iframe": {"src", "width", "height", "allowfullscreen", "frameborder"},
    "video": {"src", "controls", "width", "height", "poster"},
    "audio": {"src", "controls"},
    "source": {"src", "type"},
    "ol": {"type", "start"},
    "li": {"value"},
    "td": {"colspan", "rowspan", "width"},
    "th": {"colspan", "rowspan", "scope", "width"},
    "col": {"span", "width"},
    "table": {"width"},
}

URL_SCHEMES = {"http", "https", "mailto", "tel"}

# What TinyMCE's toolbar can produce (colours, underline, alignment, indent, tables)
STYLE_PROPERTIES = {
    "color", "background-color", "text-decoration", "text-align", "font-weight", "font-style",
    "font-size", "padding-left", "margin-left", "vertical-align", "list-style-type",
    "width", "height", "border", "border-width", "border-style", "border-color", "border-collapse",
}

# Bootstrap classes used in existing content, plus TinyMCE's code-sample language class
CLASS_PATTERNS = re.compile(
    r"^(?:"
    r"[mp][tbsexy]?-(?:[0-5]|auto)"
    r"|ratio|ratio-(?:1x1|4x3|16x9|21x9)"
    r"|embed-responsive(?:-item|-16by9|-4by3|-21by9|-1by1)?"
    r"|text-(?:start|center|end|justify|muted|primary|secondary|success|danger|warning|info|dark|light|white|body)"
    r"|fw-(?:bold|normal|light)|fst-(?:italic|normal)|lead|small"
    r"|img-fluid|rounded|table|table-(?:striped|bordered|sm|hover)"
    r"|language-[a-z0-9+#-]+"
    r")$"
)

EMBED_TAGS = {"iframe", "video", "audio", "source"}


def embed_origins():
    return {origin.rstrip("/").lower() for origin in settings.HTML_EMBED_ORIGINS}


def _origin(url):
    parts = urlsplit(url.strip())
    if not parts.scheme or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}".lower()


def _attribute_filter(tag, attribute, value):
    if attribute == "class":
        kept = [token for token in value.split() if CLASS_PATTERNS.match(token)]
        return " ".join(kept) or None
    if attribute == "target":
        return value if value in ("_blank", "_self") else None
    if attribute in ("src", "poster") and tag in EMBED_TAGS:
        return value if _origin(value) in embed_origins() else None
    return value


def clean_html(value):
    """Returns `value` with unsafe markup removed, marked safe for templates."""
    if not value:
        return ""
    return mark_safe(  # noqa: S308 - the output of nh3 is safe by construction
        nh3.clean(
            str(value),
            tags=TAGS,
            attributes=ATTRIBUTES,
            attribute_filter=_attribute_filter,
            url_schemes=URL_SCHEMES,
            filter_style_properties=STYLE_PROPERTIES,
            link_rel="noopener noreferrer",
            strip_comments=True,
        )
    )
