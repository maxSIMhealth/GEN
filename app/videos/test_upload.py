"""
Tests for direct-to-storage video uploads: the signed_url view and the
upload_video form that saves the video afterwards.

The round-trip tests upload to the S3-compatible storage the app is configured
with (the local SeaweedFS in docker compose), so they are skipped without S3.

Run: docker compose exec gen python manage.py test videos
"""

import json
import unittest
import urllib.request
from urllib.parse import parse_qs, urlparse

from courses.models import Course, Section

from django.conf import settings
from django.contrib.auth.models import User
from django.shortcuts import resolve_url
from django.test import TestCase
from django.urls import reverse

from .models import VideoFile
from .views import SESSION_UPLOAD_KEYS

PASSWORD = "Corr3ct-Horse-Battery"


class VideoUploadTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.instructor = User.objects.create_user("instructor", "instructor@example.com", PASSWORD)
        cls.learner = User.objects.create_user("learner", "learner@example.com", PASSWORD)
        cls.outsider = User.objects.create_user("outsider", "outsider@example.com", PASSWORD)
        cls.course = Course.objects.create(name="Upload course", code="UPL1", author=cls.instructor)
        cls.course.members.add(cls.instructor, cls.learner)
        cls.course.instructors.add(cls.instructor)
        cls.course.learners.add(cls.learner)
        cls.upload_section = cls._section("U")
        cls.video_section = cls._section("V")
        cls.content_section = cls._section("C")
        other_course = Course.objects.create(name="Other course", code="UPL2", author=cls.instructor)
        cls.other_course_section = Section.objects.create(
            name="Other", author=cls.instructor, course=other_course, section_type="U", published=True
        )

    @classmethod
    def _section(cls, section_type):
        return Section.objects.create(
            name=f"Section {section_type}", author=cls.instructor, course=cls.course,
            section_type=section_type, published=True,
        )

    def _signed_url(self, section, file_name="clip.mp4", course=None):
        url = reverse("signed_url", args=[(course or self.course).pk, section.pk])
        return self.client.post(url, data=json.dumps({"fileName": file_name}), content_type="application/json")

    # --- who may get an upload URL (same rules as the upload page) ---

    def test_learner_in_upload_section(self):
        self.client.force_login(self.learner)
        response = self._signed_url(self.upload_section)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["contentType"], "video/mp4")
        self.assertRegex(
            data["key"], rf"^{settings.AWS_PRIVATE_MEDIA_LOCATION}/user_{self.learner.pk}/[0-9a-f]{{32}}\.mp4$"
        )
        self.assertEqual(self.client.session[SESSION_UPLOAD_KEYS], [data["key"]])

    def test_url_uses_the_configured_storage_endpoint(self):
        self.client.force_login(self.learner)
        url = urlparse(self._signed_url(self.upload_section).json()["url"])
        self.assertEqual(url.netloc, urlparse(settings.AWS_S3_ENDPOINT_URL).netloc)
        query = parse_qs(url.query)
        self.assertEqual(query["X-Amz-Algorithm"], ["AWS4-HMAC-SHA256"])
        self.assertIn("content-type", query["X-Amz-SignedHeaders"][0].split(";"))

    def test_mov_files(self):
        self.client.force_login(self.learner)
        data = self._signed_url(self.upload_section, "Clip.MOV").json()
        self.assertEqual(data["contentType"], "video/quicktime")
        self.assertTrue(data["key"].endswith(".mov"))

    def test_other_file_types_are_refused(self):
        self.client.force_login(self.learner)
        for name in ("page.html", "script.js", "noextension", "video.mp4.exe"):
            self.assertEqual(self._signed_url(self.upload_section, name).status_code, 400, name)
        self.assertNotIn(SESSION_UPLOAD_KEYS, self.client.session)

    def test_instructor_in_upload_section_is_refused(self):
        self.client.force_login(self.instructor)
        self.assertEqual(self._signed_url(self.upload_section).status_code, 403)

    def test_learner_who_already_uploaded_is_refused(self):
        VideoFile.objects.create(
            name="Mine", author=self.learner, item_type="VID", course=self.course, section=self.upload_section
        )
        self.client.force_login(self.learner)
        self.assertEqual(self._signed_url(self.upload_section).status_code, 403)

    def test_video_section_editors_only(self):
        editor = User.objects.create_user("editor", "editor@example.com", PASSWORD)
        self.course.members.add(editor)
        self.course.editors.add(editor)
        self.client.force_login(editor)
        self.assertEqual(self._signed_url(self.video_section).status_code, 200)
        # instructors no longer add videos (#315)
        for user in (self.instructor, self.learner):
            self.client.force_login(user)
            self.assertEqual(self._signed_url(self.video_section).status_code, 403)

    def test_section_without_uploads_is_refused(self):
        self.client.force_login(self.instructor)
        self.assertEqual(self._signed_url(self.content_section).status_code, 403)

    def test_not_enrolled_is_refused(self):
        self.client.force_login(self.outsider)
        self.assertEqual(self._signed_url(self.upload_section).status_code, 403)

    def test_section_of_another_course_is_not_found(self):
        self.client.force_login(self.learner)
        self.assertEqual(self._signed_url(self.other_course_section).status_code, 404)

    def test_anonymous_is_sent_to_login(self):
        response = self._signed_url(self.upload_section)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith(resolve_url(settings.LOGIN_URL) + "?next="))

    def test_get_is_not_allowed(self):
        self.client.force_login(self.learner)
        url = reverse("signed_url", args=[self.course.pk, self.upload_section.pk])
        self.assertEqual(self.client.get(url).status_code, 405)

    # --- saving the video: only keys issued to this user are accepted ---

    def _save_form(self, s3_key):
        return self.client.post(
            reverse("upload_video", args=[self.course.pk, self.upload_section.pk]),
            {"name": "My video", "description": "Test", "s3_key": s3_key, "original_file_name": "clip.mp4"},
        )

    def test_key_not_issued_by_the_server_is_refused(self):
        self.client.force_login(self.learner)
        # e.g. another user's video
        response = self._save_form(f"{settings.AWS_PRIVATE_MEDIA_LOCATION}/user_{self.instructor.pk}/x.mp4")
        self.assertRedirects(
            response, reverse("upload_video", args=[self.course.pk, self.upload_section.pk]),
            fetch_redirect_response=False,
        )
        self.assertFalse(VideoFile.objects.exists())

    def test_issued_key_without_uploaded_file_is_refused(self):
        self.client.force_login(self.learner)
        key = self._signed_url(self.upload_section).json()["key"]
        self._save_form(key)  # the browser never uploaded the file
        self.assertFalse(VideoFile.objects.exists())

    @unittest.skipUnless(getattr(settings, "USE_S3", False), "needs the S3-compatible storage")
    def test_round_trip_upload_save_play_delete(self):
        from core.support_methods import create_presigned_url, s3_client

        self.client.force_login(self.learner)
        data = self._signed_url(self.upload_section).json()
        # 1. the browser's PUT, with the Content-Type the URL was signed with
        request = urllib.request.Request(
            data["url"], data=b"not really a video", method="PUT", headers={"Content-Type": data["contentType"]}
        )
        self.assertEqual(urllib.request.urlopen(request, timeout=10).status, 200)
        # 2. the form save creates the video with that key; the key can't be reused
        response = self._save_form(data["key"])
        self.assertRedirects(
            response, reverse("section", args=[self.course.pk, self.upload_section.pk]),
            fetch_redirect_response=False,
        )
        video = VideoFile.objects.get(author=self.learner)
        self.assertEqual(video.s3_key, data["key"])
        self.assertEqual(self.client.session[SESSION_UPLOAD_KEYS], [])
        # 3. playback URL points at the configured storage and serves the file
        play_url = create_presigned_url(settings.AWS_STORAGE_BUCKET_NAME, video.s3_key)
        self.assertEqual(urlparse(play_url).netloc, urlparse(settings.AWS_S3_ENDPOINT_URL).netloc)
        self.assertEqual(urllib.request.urlopen(play_url, timeout=10).read(), b"not really a video")
        # 4. deleting the video deletes the file from storage
        video.delete()
        with self.assertRaises(Exception):
            s3_client().head_object(Bucket=settings.AWS_STORAGE_BUCKET_NAME, Key=data["key"])

    @unittest.skipUnless(getattr(settings, "USE_S3", False), "needs the S3-compatible storage")
    def test_upload_with_another_content_type_is_rejected_by_storage(self):
        self.client.force_login(self.learner)
        data = self._signed_url(self.upload_section).json()
        request = urllib.request.Request(
            data["url"], data=b"<script>alert(1)</script>", method="PUT", headers={"Content-Type": "text/html"}
        )
        with self.assertRaises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(request, timeout=10)
        self.assertEqual(error.exception.code, 403)
