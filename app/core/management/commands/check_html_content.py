"""Reports what `clean_html` removes from the HTML stored in the database.

Read-only. Pages show stored HTML through `clean_html` (core/html_sanitizer.py),
so anything listed here is no longer shown. Most often that's an embedded frame
from a host missing from HTML_EMBED_ORIGINS: add the origin to the
HTML_EMBED_ORIGINS environment variable and run this again.

    python manage.py check_html_content            # summary
    python manage.py check_html_content --details  # every affected row
"""

import collections
from html.parser import HTMLParser
from urllib.parse import urlsplit

from django.apps import apps
from django.core.management.base import BaseCommand
from tinymce.models import HTMLField

from core.html_sanitizer import clean_html


class _Inventory(HTMLParser):
    """Collects tags, attributes, class tokens, style properties and embed origins."""

    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.items = collections.Counter()
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        self.items[f"<{tag}>"] += 1
        for name, value in attrs:
            value = value or ""
            if name == "class":
                for token in value.split():
                    self.items[f'<{tag} class="{token}">'] += 1
            elif name == "style":
                for declaration in value.split(";"):
                    if ":" in declaration:
                        prop = declaration.split(":", 1)[0].strip().lower()
                        self.items[f"<{tag} style: {prop}>"] += 1
            elif name in ("src", "href", "poster"):
                parts = urlsplit(value.strip())
                target = f"{parts.scheme}://{parts.netloc}" if parts.netloc else (parts.scheme or "relative") + ":"
                self.items[f"<{tag} {name}={target}>"] += 1
            elif name != "rel":  # clean_html sets rel on links itself
                self.items[f"<{tag} {name}>"] += 1


def html_fields():
    """(model, field name) for every HTMLField and its translation columns."""
    for model in apps.get_models():
        local = model._meta.local_fields  # inherited fields are checked on the parent
        for field in local:
            if isinstance(field, HTMLField):
                yield model, field.name
                for other in local:
                    if other.name.startswith(field.name + "_") and other.name[len(field.name) + 1:] in ("en", "fr"):
                        yield model, other.name


class Command(BaseCommand):
    help = "Reports what clean_html removes from stored HTML (read-only)."

    def add_arguments(self, parser):
        parser.add_argument("--details", action="store_true", help="List every affected row.")

    def handle(self, *args, details=False, **options):
        removed_total = collections.Counter()
        rows_checked = rows_affected = 0
        for model, name in html_fields():
            values = model.objects.exclude(**{f"{name}__isnull": True}).exclude(**{name: ""}).values_list("pk", name)
            for pk, value in values:
                rows_checked += 1
                removed = _Inventory(value).items - _Inventory(str(clean_html(value))).items
                if removed:
                    rows_affected += 1
                    removed_total.update(removed)
                    if details:
                        found = ", ".join(f"{k} ×{v}" for k, v in sorted(removed.items()))
                        self.stdout.write(f"{model._meta.label}.{name} pk={pk}: {found}")

        self.stdout.write(f"Checked {rows_checked} HTML values; {rows_affected} have markup that isn't shown.")
        if removed_total:
            self.stdout.write("Removed (count):")
            for item, count in removed_total.most_common():
                self.stdout.write(f"  {count:5}  {item}")
            self.stdout.write(
                "Embeds (iframe/video/audio src) from a trusted host can be kept by adding the origin to "
                "HTML_EMBED_ORIGINS; see GEN/settings.py."
            )
