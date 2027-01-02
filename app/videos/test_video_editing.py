"""Only course editors and superusers add, publish, unpublish and delete videos
in video sections; instructors don't (#315)."""

import json

from core.testing import make_course, make_section, make_user, make_video
from videos.models import VideoFile

from django.test import TestCase


class VideoSectionEditingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.learner = make_user()
        cls.instructor = make_user()
        cls.editor = make_user()
        cls.admin = make_user(superuser=True)
        cls.course = make_course(
            learners=[cls.learner],
            instructors=[cls.instructor],
            editors=[cls.editor],
        )
        cls.course.members.add(cls.admin)
        cls.section = make_section(cls.course, section_type="V")

    def video(self, author, published):
        video = make_video(self.section, author, published=published)
        VideoFile.objects.filter(pk=video.pk).update(name=f"Clip number {video.pk}")
        video.refresh_from_db()
        return video

    def url(self, video, action=""):
        return f"/courses/{self.course.pk}/section/{self.section.pk}/videos/{video.pk}/{action}"

    def section_url(self):
        return f"/courses/{self.course.pk}/section/{self.section.pk}/"

    def upload_url(self):
        return f"/courses/{self.course.pk}/section/{self.section.pk}/upload/"

    def signed_url(self):
        return self.client.post(
            f"/courses/{self.course.pk}/section/{self.section.pk}/signed-url/",
            json.dumps({"fileName": "clip.mp4"}),
            content_type="application/json",
        )

    def published(self, video):
        video.refresh_from_db()
        return video.published

    # adding videos

    def test_editors_and_superusers_can_add_videos(self):
        for user in (self.editor, self.admin):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                self.assertEqual(self.client.get(self.upload_url()).status_code, 200)
                self.assertEqual(self.signed_url().status_code, 200)

    def test_instructors_and_learners_cannot_add_videos(self):
        for user in (self.instructor, self.learner):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                self.assertNotEqual(self.client.get(self.upload_url()).status_code, 200)
                self.assertEqual(self.signed_url().status_code, 403)

    # publishing, unpublishing, deleting

    def test_editors_publish_any_video_in_the_section(self):
        video = self.video(self.instructor, published=False)
        self.client.force_login(self.editor)
        self.client.post(self.url(video, "publish"), {"confirm": "1"})
        self.assertTrue(self.published(video))

    def test_instructors_cannot_publish_even_their_own_video(self):
        video = self.video(self.instructor, published=False)
        self.client.force_login(self.instructor)
        self.client.post(self.url(video, "publish"), {"confirm": "1"})
        self.assertFalse(self.published(video))

    def test_editors_and_superusers_unpublish_videos(self):
        for user in (self.editor, self.admin):
            with self.subTest(user=user.username):
                video = self.video(self.instructor, published=True)
                self.client.force_login(user)
                self.client.post(self.url(video, "unpublish"), {"confirm": "1"})
                self.assertFalse(self.published(video))

    def test_instructors_cannot_unpublish_even_their_own_video(self):
        video = self.video(self.instructor, published=True)
        self.client.force_login(self.instructor)
        self.client.post(self.url(video, "unpublish"), {"confirm": "1"})
        self.assertTrue(self.published(video))

    def test_editors_delete_published_videos(self):
        video = self.video(self.instructor, published=True)
        self.client.force_login(self.editor)
        self.client.post(self.url(video, "delete"), {"confirm": "1"})
        self.assertFalse(VideoFile.objects.filter(pk=video.pk).exists())

    def test_instructors_cannot_delete_even_their_own_video(self):
        for published in (True, False):
            with self.subTest(published=published):
                video = self.video(self.instructor, published=published)
                self.client.force_login(self.instructor)
                self.client.post(self.url(video, "delete"), {"confirm": "1"})
                self.assertTrue(VideoFile.objects.filter(pk=video.pk).exists())

    def test_learners_cannot_delete_videos(self):
        video = self.video(self.editor, published=True)
        self.client.force_login(self.learner)
        self.client.post(self.url(video, "delete"), {"confirm": "1"})
        self.assertTrue(VideoFile.objects.filter(pk=video.pk).exists())

    # what each role sees

    def test_editors_see_unpublished_videos_and_the_buttons(self):
        video = self.video(self.instructor, published=False)
        self.client.force_login(self.editor)
        response = self.client.get(self.section_url())
        self.assertContains(response, video.name)
        self.assertContains(response, f'href="{self.upload_url()}"')
        self.assertContains(response, f'href="{self.url(video, "publish")}"')
        self.assertContains(response, f'href="{self.url(video, "delete")}"')
        self.assertEqual(self.client.get(self.url(video)).status_code, 200)

    def test_instructors_no_longer_get_the_buttons(self):
        video = self.video(self.editor, published=True)
        self.client.force_login(self.instructor)
        response = self.client.get(self.section_url())
        self.assertContains(response, video.name)
        self.assertNotContains(response, f'href="{self.upload_url()}"')
        self.assertNotContains(response, f'href="{self.url(video, "unpublish")}"')
        self.assertNotContains(response, f'href="{self.url(video, "delete")}"')

    def test_unpublished_videos_stay_hidden_from_instructors_and_learners(self):
        video = self.video(self.editor, published=False)
        for user in (self.instructor, self.learner):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                self.assertNotContains(self.client.get(self.section_url()), video.name)
                self.assertEqual(self.client.get(self.url(video)).status_code, 404)
