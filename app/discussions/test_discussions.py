"""
Discussions: commenting and section completion, requirements, creating
discussions, and votes on discussions and comments.
"""

from core.testing import make_course, make_discussion, make_section, make_user
from courses.models import Status
from discussions.models import Comment, Discussion

from django.test import TestCase


class DiscussionTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.learner = make_user()
        cls.peer = make_user()
        cls.editor = make_user()
        cls.course = make_course(learners=[cls.learner, cls.peer])
        cls.course.members.add(cls.editor)
        cls.course.editors.add(cls.editor)
        cls.section = make_section(cls.course, section_type="D")
        cls.discussion = make_discussion(cls.section, author=cls.peer)
        cls.other_course = make_course()
        cls.other_section = make_section(cls.other_course, section_type="D")
        cls.other_discussion = make_discussion(
            cls.other_section, author=cls.other_course.author
        )

    def section_url(self, section=None):
        return f"/courses/{self.course.pk}/section/{(section or self.section).pk}/"

    def discussion_url(self, discussion=None):
        return self.section_url() + f"discussion/{(discussion or self.discussion).pk}/"


class CommentTests(DiscussionTestCase):
    def setUp(self):
        self.client.force_login(self.learner)

    def comment(self, discussion=None, message="My view"):
        url = self.discussion_url(discussion)
        return self.client.post(url, {"message": message})

    def test_commenting_from_a_direct_link(self):
        response = self.comment()
        self.assertRedirects(
            response, self.discussion_url(), fetch_redirect_response=False
        )
        self.assertTrue(
            Comment.objects.filter(
                discussion=self.discussion, author=self.learner
            ).exists()
        )

    def test_commenting_on_every_discussion_completes_the_section(self):
        second = make_discussion(self.section, author=self.peer)
        self.client.get(f"/courses/{self.course.pk}/")
        self.comment()
        status = Status.objects.get(learner=self.learner, section=self.section)
        self.assertFalse(status.completed)
        self.comment(second)
        status.refresh_from_db()
        self.assertTrue(status.completed)

    def test_empty_comment_is_refused(self):
        self.comment(message="")
        self.assertFalse(Comment.objects.filter(author=self.learner).exists())

    def test_discussion_with_a_requirement(self):
        locked = make_discussion(
            self.section, author=self.peer, requirement=self.discussion
        )
        response = self.client.get(self.discussion_url(locked))
        self.assertRedirects(
            response, self.section_url(), fetch_redirect_response=False
        )
        self.comment()
        self.assertEqual(self.client.get(self.discussion_url(locked)).status_code, 200)

    def test_unpublished_discussion(self):
        hidden = make_discussion(self.section, author=self.peer)
        Discussion.objects.filter(pk=hidden.pk).update(published=False)
        response = self.client.get(self.discussion_url(hidden))
        self.assertRedirects(
            response, self.section_url(), fetch_redirect_response=False
        )


class NewDiscussionTests(DiscussionTestCase):
    def url(self, section=None):
        return self.section_url(section) + "discussion/new/"

    def data(self, name="New board"):
        return {"name": name, "description": "Talk here", "submit": "Submit"}

    def test_editors_create_discussions(self):
        self.client.force_login(self.editor)
        response = self.client.post(self.url(), self.data())
        self.assertRedirects(
            response, self.section_url(), fetch_redirect_response=False
        )
        discussion = Discussion.objects.get(name="New board")
        self.assertEqual(
            (discussion.section, discussion.author), (self.section, self.editor)
        )

    def test_learners_cannot_create_discussions(self):
        # the "new discussion" button is only shown to course editors
        self.client.force_login(self.learner)
        self.assertEqual(self.client.get(self.url()).status_code, 403)
        self.assertEqual(self.client.post(self.url(), self.data()).status_code, 403)
        self.assertFalse(Discussion.objects.filter(name="New board").exists())

    def test_not_in_a_section_of_another_course(self):
        self.client.force_login(self.editor)
        response = self.client.post(self.url(self.other_section), self.data())
        self.assertEqual(response.status_code, 404)
        self.assertFalse(Discussion.objects.filter(name="New board").exists())

    def test_invalid_form_is_shown_again(self):
        self.client.force_login(self.editor)
        response = self.client.post(self.url(), self.data(name=""))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)


class VoteTests(DiscussionTestCase):
    def setUp(self):
        self.client.force_login(self.learner)
        self.comment = Comment.objects.create(
            discussion=self.discussion, author=self.peer, message="Hi"
        )

    def post(self, url):
        return self.client.post(
            url, HTTP_REFERER="http://testserver" + self.discussion_url()
        )

    def test_upvoting_and_removing_a_vote(self):
        self.post(self.discussion_url() + "vote/add/")
        self.assertTrue(self.discussion.votes.exists(self.learner.pk))
        self.post(self.discussion_url() + "vote/clear/")
        self.assertFalse(self.discussion.votes.exists(self.learner.pk))

    def test_upvoting_a_comment(self):
        self.post(self.discussion_url() + f"comment/{self.comment.pk}/vote/add/")
        self.assertTrue(self.comment.votes.exists(self.learner.pk))

    def test_no_votes_on_own_submissions(self):
        self.client.force_login(self.peer)
        self.post(self.discussion_url() + "vote/add/")
        self.post(self.discussion_url() + f"comment/{self.comment.pk}/vote/add/")
        self.assertFalse(self.discussion.votes.exists(self.peer.pk))
        self.assertFalse(self.comment.votes.exists(self.peer.pk))

    def test_votes_need_a_post_request(self):
        # a plain link (GET) could be triggered by another site
        referer = "http://testserver" + self.discussion_url()
        self.client.get(self.discussion_url() + "vote/add/", HTTP_REFERER=referer)
        self.client.get(self.discussion_url() + f"comment/{self.comment.pk}/vote/add/")
        self.assertFalse(self.discussion.votes.exists(self.learner.pk))
        self.assertFalse(self.comment.votes.exists(self.learner.pk))

    def test_no_votes_on_another_course_s_discussion(self):
        url = self.section_url() + f"discussion/{self.other_discussion.pk}/vote/add/"
        self.assertEqual(self.post(url).status_code, 404)
        self.assertFalse(self.other_discussion.votes.exists(self.learner.pk))

    def test_no_votes_on_a_comment_through_another_discussion(self):
        other_comment = Comment.objects.create(
            discussion=self.other_discussion, author=self.peer, message="x"
        )
        url = self.discussion_url() + f"comment/{other_comment.pk}/vote/add/"
        self.assertEqual(self.post(url).status_code, 404)
        self.assertFalse(other_comment.votes.exists(self.learner.pk))
