"""Publishing, unpublishing, deleting and playing videos."""

from core.testing import make_course, make_section, make_user, make_video
from videos.models import VideoFile

from django.test import TestCase


class VideoActionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.learner = make_user()
        cls.peer = make_user()
        cls.instructor = make_user()
        cls.course = make_course(
            learners=[cls.learner, cls.peer], instructors=[cls.instructor]
        )
        cls.upload_section = make_section(cls.course, section_type="U")
        cls.video_section = make_section(cls.course, section_type="V")

    def url(self, video, action=""):
        return f"/courses/{self.course.pk}/section/{video.section.pk}/videos/{video.pk}/{action}"

    def section_url(self, section):
        return f"/courses/{self.course.pk}/section/{section.pk}/"

    def test_the_author_publishes_their_upload(self):
        video = make_video(self.upload_section, self.learner, published=False)
        self.client.force_login(self.learner)
        self.assertEqual(self.client.get(self.url(video, "publish")).status_code, 200)
        response = self.client.post(self.url(video, "publish"), {"confirm": "1"})
        self.assertRedirects(
            response,
            self.section_url(self.upload_section),
            fetch_redirect_response=False,
        )
        video.refresh_from_db()
        self.assertTrue(video.published)

    def test_others_cannot_publish_someone_s_upload(self):
        video = make_video(self.upload_section, self.learner, published=False)
        for user in (self.peer, self.instructor):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                self.client.post(self.url(video, "publish"), {"confirm": "1"})
                video.refresh_from_db()
                self.assertFalse(video.published)

    def test_the_author_deletes_an_unpublished_upload(self):
        video = make_video(self.upload_section, self.learner, published=False)
        self.client.force_login(self.learner)
        self.client.post(self.url(video, "delete"), {"confirm": "1"})
        self.assertFalse(VideoFile.objects.filter(pk=video.pk).exists())

    def test_a_published_upload_cannot_be_deleted_by_its_learner_author(self):
        video = make_video(self.upload_section, self.learner, published=True)
        self.client.force_login(self.learner)
        self.client.post(self.url(video, "delete"), {"confirm": "1"})
        self.assertTrue(VideoFile.objects.filter(pk=video.pk).exists())

    def test_others_cannot_delete_a_video(self):
        video = make_video(self.upload_section, self.learner, published=False)
        for user in (self.peer, self.instructor):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                self.client.post(self.url(video, "delete"), {"confirm": "1"})
                self.assertTrue(VideoFile.objects.filter(pk=video.pk).exists())

    def test_editor_unpublishes_and_deletes_a_video(self):
        editor = make_user()
        self.course.members.add(editor)
        self.course.editors.add(editor)
        video = make_video(self.video_section, self.instructor, published=True)
        self.client.force_login(editor)
        self.client.post(self.url(video, "unpublish"), {"confirm": "1"})
        video.refresh_from_db()
        self.assertFalse(video.published)
        video.published = True
        video.save()
        self.client.post(self.url(video, "delete"), {"confirm": "1"})
        self.assertFalse(VideoFile.objects.filter(pk=video.pk).exists())

    def test_learners_cannot_unpublish(self):
        video = make_video(self.upload_section, self.learner, published=True)
        self.client.force_login(self.learner)
        self.client.post(self.url(video, "unpublish"), {"confirm": "1"})
        video.refresh_from_db()
        self.assertTrue(video.published)

    def test_unpublished_video_is_hidden_from_others(self):
        video = make_video(self.upload_section, self.learner, published=False)
        self.client.force_login(self.peer)
        self.assertEqual(self.client.get(self.url(video)).status_code, 404)
        self.client.force_login(self.learner)
        self.assertEqual(self.client.get(self.url(video)).status_code, 200)
