"""Receives Content-Security-Policy violation reports and logs them.

Browsers POST a report when a page breaks the report-only policy (see
CONTENT_SECURITY_POLICY_REPORT_ONLY in settings). Each distinct violation
(directive, blocked source, page path, script location) is logged once an hour
as a warning on the "GEN.csp" logger, so a busy page doesn't flood the logs, and
at most MAX_LINES_PER_MINUTE lines are logged per process.
Reports come from browsers without a session or CSRF token, and anyone can send
one, so this view only logs a few short, cleaned fields and stores nothing.
"""

import hashlib
import json
import logging
import time
from urllib.parse import urlsplit

from django.core.cache import cache
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

logger = logging.getLogger("GEN.csp")

MAX_BODY = 16 * 1024
FIELD_LIMIT = 200
MAX_LINES_PER_MINUTE = 60


def _short(value):
    """A printable, single-line value without query strings (which may hold tokens)."""
    text = str(value or "")
    if "://" in text:
        parts = urlsplit(text)
        text = f"{parts.scheme}://{parts.netloc}{parts.path}"
    text = "".join(ch if ch.isprintable() else "?" for ch in text)
    return text[:FIELD_LIMIT]


def _violations(payload):
    """Report bodies from either format: report-uri (one object) or Reporting API (a list)."""
    if isinstance(payload, dict) and isinstance(payload.get("csp-report"), dict):
        return [payload["csp-report"]]
    if isinstance(payload, list):
        return [r.get("body") for r in payload if isinstance(r, dict) and isinstance(r.get("body"), dict)]
    return []


def _under_line_limit():
    bucket = f"csp-report-lines:{int(time.time() // 60)}"
    cache.add(bucket, 0, timeout=120)
    return cache.incr(bucket) <= MAX_LINES_PER_MINUTE


@csrf_exempt
@require_POST
def csp_report(request):
    if int(request.META.get("CONTENT_LENGTH") or 0) > MAX_BODY:
        return HttpResponse(status=413)
    try:
        payload = json.loads(request.body[:MAX_BODY] or b"null")
    except (ValueError, UnicodeDecodeError):
        return HttpResponse(status=400)

    for report in _violations(payload)[:10]:
        get = lambda *keys: next((report[k] for k in keys if report.get(k)), "")  # noqa: E731
        fields = {
            "directive": _short(get("effective-directive", "effectiveDirective", "violated-directive")),
            "blocked": _short(get("blocked-uri", "blockedURL")),
            "page": urlsplit(_short(get("document-uri", "documentURL"))).path,
            "source": _short(get("source-file", "sourceFile")),
            "line": _short(get("line-number", "lineNumber")),
            "sample": _short(get("script-sample", "sample"))[:80],
        }
        key = "csp-report:" + hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()
        if cache.add(key, 1, timeout=3600) and _under_line_limit():
            logger.warning("CSP violation %s", " ".join(f"{k}={v!r}" for k, v in fields.items() if v))
    return HttpResponse(status=204)
