"""Content-Security-Policy headers, the violation report endpoint, and the stored-HTML check."""

import io
import json
import re
from pathlib import Path

from courses.models import Course
from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase

TEMPLATES_DIR = Path(settings.BASE_DIR) / "templates"


class CspHeaderTests(TestCase):
    def test_enforced_policy(self):
        """Only the rules nothing breaks: no fetch directives such as default-src."""
        policy = self.client.get("/").headers["Content-Security-Policy"]
        directives = sorted(part.split()[0] for part in policy.split(";") if part.strip())
        self.assertEqual(directives, ["base-uri", "frame-ancestors"])
        self.assertIn("frame-ancestors 'self'", policy)
        self.assertIn("base-uri 'self'", policy)

    def test_report_only_policy_uses_the_page_nonce(self):
        response = self.client.get("/")
        policy = response.headers["Content-Security-Policy-Report-Only"]
        self.assertIn("report-uri /csp-report/", policy)
        nonce = re.search(r"'nonce-([^']+)'", policy).group(1)
        # base.html's inline script carries the same nonce
        self.assertIn(f'<script nonce="{nonce}">', response.content.decode())

    def test_templates_have_no_inline_handlers(self):
        """Inline event handlers and javascript: links would break under the policy."""
        pattern = re.compile(r"\son[a-z]+\s*=\s*[\"']|javascript:", re.IGNORECASE)
        offenders = []
        for path in TEMPLATES_DIR.rglob("*.html"):
            text = re.sub(r"{% comment %}.*?{% endcomment %}", "", path.read_text(), flags=re.S)
            for number, line in enumerate(text.splitlines(), 1):
                if pattern.search(line):
                    offenders.append(f"{path.relative_to(TEMPLATES_DIR)}:{number}: {line.strip()}")
        self.assertEqual(offenders, [])

    def test_inline_scripts_have_nonces(self):
        offenders = []
        for path in TEMPLATES_DIR.rglob("*.html"):
            for tag in re.findall(r"<script\b[^>]*>", path.read_text(), flags=re.IGNORECASE):
                lowered = tag.lower()
                if "src=" not in lowered and "csp_nonce" not in lowered and "application/json" not in lowered:
                    offenders.append(f"{path.relative_to(TEMPLATES_DIR)}: {tag}")
        self.assertEqual(offenders, [])


class CspReportTests(TestCase):
    REPORT = {
        "csp-report": {
            "document-uri": "https://gen.example.org/courses/1/?token=secret",
            "violated-directive": "script-src-elem",
            "effective-directive": "script-src-elem",
            "blocked-uri": "https://evil.example/x.js?q=1",
            "source-file": "https://gen.example.org/courses/1/",
            "line-number": 12,
        }
    }

    def setUp(self):
        cache.clear()

    def post(self, payload, content_type="application/csp-report"):
        return self.client.post("/csp-report/", data=json.dumps(payload), content_type=content_type)

    def test_logs_each_violation_once(self):
        with self.assertLogs("GEN.csp", level="WARNING") as logs:
            self.assertEqual(self.post(self.REPORT).status_code, 204)
            self.assertEqual(self.post(self.REPORT).status_code, 204)
        self.assertEqual(len(logs.output), 1)
        line = logs.output[0]
        self.assertIn("script-src-elem", line)
        self.assertIn("https://evil.example/x.js", line)
        self.assertIn("page='/courses/1/'", line)
        self.assertNotIn("secret", line)  # query strings are dropped
        self.assertNotIn("q=1", line)

    def test_reporting_api_format(self):
        body = [{"type": "csp-violation", "body": {
            "documentURL": "https://gen.example.org/home/", "effectiveDirective": "img-src",
            "blockedURL": "https://img.example/a.png",
        }}]
        with self.assertLogs("GEN.csp", level="WARNING") as logs:
            self.assertEqual(self.post(body, "application/reports+json").status_code, 204)
        self.assertIn("img-src", logs.output[0])

    def test_rejects_bad_requests(self):
        self.assertEqual(self.client.get("/csp-report/").status_code, 405)
        self.assertEqual(
            self.client.post("/csp-report/", data="not json", content_type="application/csp-report").status_code, 400
        )
        big = {"csp-report": {"blocked-uri": "x" * 20000}}
        self.assertEqual(self.post(big).status_code, 413)


class CheckHtmlContentTests(TestCase):
    def test_reports_removed_markup(self):
        author = User.objects.create_user("author", "author@example.com", "Corr3ct-Horse-Battery")
        Course.objects.create(
            name="Check", code="CHK1", author=author,
            description='<p>ok</p><iframe src="https://evil.example/page"></iframe><img src=x onerror="alert(1)">',
        )
        out = io.StringIO()
        call_command("check_html_content", "--details", stdout=out)
        output = out.getvalue()
        self.assertIn("<iframe src=https://evil.example>", output)
        self.assertIn("<img onerror>", output)
        self.assertIn("courses.Course.description", output)
