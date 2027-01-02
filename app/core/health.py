"""
Health check endpoints for DigitalOcean App Platform (#462).

App Platform calls these on the container's own address, with a host name
Django doesn't know and over plain HTTP. This middleware is first in
MIDDLEWARE, so it answers them before the host check (ALLOWED_HOSTS) and the
HTTPS redirect run. Every other request goes on unchanged.

- /healthz (app spec `health_check`): "ok" if the database answers, else 503.
  App Platform stops sending traffic to an instance that fails it.
- /livez (app spec `liveness_health_check`): "ok" whenever a worker answers.
  App Platform restarts an instance that fails it, so it doesn't depend on the
  database: an outage there stops traffic without restart loops.
"""

import logging

from django.db import DatabaseError, connection
from django.http import HttpResponse, HttpResponseNotAllowed

logger = logging.getLogger(__name__)

READINESS_PATH = "/healthz"
LIVENESS_PATH = "/livez"


def _plain(text, status=200):
    response = HttpResponse(text, status=status, content_type="text/plain")
    response["Cache-Control"] = "no-store"
    return response


def _database_answers():
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        return True
    except DatabaseError:
        logger.warning("Health check: the database didn't answer", exc_info=True)
        return False


class HealthCheckMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path not in (READINESS_PATH, LIVENESS_PATH):
            return self.get_response(request)
        if request.method not in ("GET", "HEAD"):
            return HttpResponseNotAllowed(["GET", "HEAD"])
        if request.path == READINESS_PATH and not _database_answers():
            return _plain("unavailable", status=503)
        return _plain("ok")
