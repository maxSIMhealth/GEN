"""
Quizzes: scoring by question type, assessment methods, attempt and submission
limits, results, and how a quiz completes its section.
"""

from core.testing import (
    make_course,
    make_mc_question,
    make_quiz,
    make_section,
    make_user,
)
from courses.models import Status
from quiz.models import LikertAnswer, OpenEnded, QuestionAttempt, QuizScore

from django.test import TestCase


class QuizTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.learner = make_user()
        cls.course = make_course(learners=[cls.learner])
        cls.section = make_section(cls.course, section_type="Q")

    def setUp(self):
        self.client.force_login(self.learner)

    def quiz_url(self, quiz):
        return f"/courses/{self.course.pk}/section/{self.section.pk}/quiz/{quiz.pk}/"

    def submit(self, quiz, answers):
        """Open the quiz, then post answers: {field name: value or list of values}."""
        self.assertEqual(self.client.get(self.quiz_url(quiz)).status_code, 200)
        # quiz_submission drops the first posted field, which the form always sends as the CSRF token
        data = {"csrfmiddlewaretoken": "x"}
        data.update(answers)
        return self.client.post(self.quiz_url(quiz), data)

    def section_completed(self, section=None):
        return Status.objects.filter(
            learner=self.learner, section=section or self.section, completed=True
        ).exists()

    def latest_score(self, quiz):
        return QuizScore.objects.filter(student=self.learner, quiz=quiz).latest(
            "attempt_number"
        )


class DirectLinkTests(QuizTestCase):
    def test_submitting_a_quiz_opened_from_its_link(self):
        quiz = make_quiz(self.section)
        question, (right, wrong) = make_mc_question(
            quiz, [("right", True), ("wrong", False)]
        )
        response = self.submit(quiz, {f"mcquestion_{question.pk}": str(right.pk)})
        self.assertRedirects(
            response, self.quiz_url(quiz) + "result/", fetch_redirect_response=False
        )
        self.assertTrue(
            Status.objects.get(learner=self.learner, section=self.section).completed
        )

    def test_results_page_before_any_submission(self):
        quiz = make_quiz(self.section)
        response = self.client.get(self.quiz_url(quiz) + "result/")
        self.assertRedirects(
            response,
            f"/courses/{self.course.pk}/section/{self.section.pk}/",
            fetch_redirect_response=False,
        )


def make_likert(quiz, value=1, check_answer=True, answer_range=(4, 5)):
    from psycopg2.extras import NumericRange
    from quiz.models import Likert

    question = Likert.objects.create(
        quiz=quiz, author=quiz.author, content="Likert", value=value
    )
    LikertAnswer.objects.create(
        question=question,
        scale_range=NumericRange(1, 5),
        check_answer=check_answer,
        answer_range=NumericRange(*answer_range),
    )
    return question


class MultipleChoiceScoringTests(QuizTestCase):
    def test_right_answer_scores_the_question_value(self):
        quiz = make_quiz(self.section)
        question, (right, _wrong) = make_mc_question(
            quiz, [("right", True), ("wrong", False)], value=3
        )
        self.submit(quiz, {f"mcquestion_{question.pk}": str(right.pk)})
        score = self.latest_score(quiz)
        self.assertEqual((score.score, score.max_score, score.num_mistakes), (3, 3, 0))
        attempt = QuestionAttempt.objects.get(quiz_score=score)
        self.assertTrue(attempt.correct)
        self.assertEqual(attempt.answer_content, "right")

    def test_wrong_answer_scores_nothing_and_counts_a_mistake(self):
        quiz = make_quiz(self.section)
        question, (_right, wrong) = make_mc_question(
            quiz, [("right", True), ("wrong", False)], value=3
        )
        self.submit(quiz, {f"mcquestion_{question.pk}": str(wrong.pk)})
        score = self.latest_score(quiz)
        self.assertEqual((score.score, score.num_mistakes), (0, 1))

    def test_unanswered_question_counts_a_mistake(self):
        quiz = make_quiz(self.section)
        make_mc_question(quiz, [("right", True), ("wrong", False)])
        self.submit(quiz, {})
        score = self.latest_score(quiz)
        self.assertEqual((score.score, score.max_score, score.num_mistakes), (0, 1, 1))

    def test_multiple_correct_answers_need_every_choice_right(self):
        quiz = make_quiz(self.section)
        question, (a, b, c) = make_mc_question(
            quiz,
            [("a", True), ("b", True), ("c", False)],
            value=2,
            multiple_correct_answers=True,
        )
        self.submit(quiz, {f"mcquestion_{question.pk}": [str(a.pk), str(b.pk)]})
        self.assertEqual(self.latest_score(quiz).score, 2)
        # one attempt row per choice, each marked by whether it was answered correctly
        self.assertEqual(
            QuestionAttempt.objects.filter(quiz_score=self.latest_score(quiz)).count(),
            3,
        )

    def test_multiple_correct_answers_partly_right_scores_nothing(self):
        quiz = make_quiz(
            self.section, allow_multiple_attempts=True, attempts_max_number=2
        )
        question, (a, _b, c) = make_mc_question(
            quiz,
            [("a", True), ("b", True), ("c", False)],
            value=2,
            multiple_correct_answers=True,
        )
        self.submit(quiz, {f"mcquestion_{question.pk}": [str(a.pk)]})
        self.assertEqual(self.latest_score(quiz).score, 0)
        self.submit(quiz, {f"mcquestion_{question.pk}": [str(a.pk), str(c.pk)]})
        self.assertEqual(self.latest_score(quiz).score, 0)


class LikertAndOpenEndedTests(QuizTestCase):
    def test_likert_inside_the_expected_range_scores(self):
        quiz = make_quiz(self.section)
        question = make_likert(quiz, value=2, answer_range=(4, 5))
        self.submit(quiz, {f"likert_{question.pk}": "5"})
        self.assertEqual(self.latest_score(quiz).score, 2)

    def test_likert_outside_the_expected_range_scores_nothing(self):
        quiz = make_quiz(self.section)
        question = make_likert(quiz, value=2, answer_range=(4, 5))
        self.submit(quiz, {f"likert_{question.pk}": "2"})
        score = self.latest_score(quiz)
        self.assertEqual((score.score, score.num_mistakes), (0, 1))

    def test_likert_without_answer_checking_always_scores(self):
        quiz = make_quiz(self.section)
        question = make_likert(quiz, value=2, check_answer=False)
        self.submit(quiz, {f"likert_{question.pk}": "1"})
        self.assertEqual(self.latest_score(quiz).score, 2)

    def test_open_ended_answer_is_stored_without_score_or_mistake(self):
        quiz = make_quiz(self.section)
        question = OpenEnded.objects.create(
            quiz=quiz, author=quiz.author, question_type="O", content="Why?", value=0
        )
        self.submit(quiz, {f"openended_{question.pk}": "Because."})
        score = self.latest_score(quiz)
        self.assertEqual((score.score, score.num_mistakes), (0, 0))
        self.assertEqual(
            QuestionAttempt.objects.get(quiz_score=score).answer_content, "Because."
        )


class AssessmentTests(QuizTestCase):
    def two_questions(self, quiz):
        q1, (r1, w1) = make_mc_question(quiz, [("right", True), ("wrong", False)])
        q2, (r2, w2) = make_mc_question(quiz, [("right", True), ("wrong", False)])
        return {
            f"mcquestion_{q1.pk}": str(r1.pk),
            f"mcquestion_{q2.pk}": str(w2.pk),
        }  # 1 of 2 right

    def test_without_assessment_method_every_submission_completes(self):
        quiz = make_quiz(self.section)
        self.submit(quiz, self.two_questions(quiz))
        self.assertTrue(self.latest_score(quiz).completed)

    def test_minimum_percentage_fails_below_the_threshold(self):
        quiz = make_quiz(
            self.section, assessment_method="MP", assessment_min_percentage=80
        )
        self.submit(quiz, self.two_questions(quiz))
        score = self.latest_score(quiz)
        self.assertEqual(score.score_percentage(), 50)
        self.assertFalse(score.completed)
        self.assertFalse(self.section_completed())

    def test_minimum_percentage_passes_at_the_threshold(self):
        quiz = make_quiz(
            self.section, assessment_method="MP", assessment_min_percentage=50
        )
        self.submit(quiz, self.two_questions(quiz))
        self.assertTrue(self.latest_score(quiz).completed)
        self.assertTrue(
            Status.objects.get(learner=self.learner, section=self.section).completed
        )

    def test_maximum_mistakes(self):
        strict = make_quiz(
            self.section, assessment_method="MN", assessment_max_mistakes=0
        )
        self.submit(strict, self.two_questions(strict))
        self.assertFalse(self.latest_score(strict).completed)
        lenient = make_quiz(
            self.section, assessment_method="MN", assessment_max_mistakes=1
        )
        self.submit(lenient, self.two_questions(lenient))
        self.assertTrue(self.latest_score(lenient).completed)

    def test_section_completes_only_when_every_quiz_is_completed(self):
        first = make_quiz(self.section)
        second = make_quiz(self.section)
        make_mc_question(first, [("right", True)])
        make_mc_question(second, [("right", True)])
        self.submit(first, {})
        self.assertFalse(self.section_completed())
        self.submit(second, {})
        self.assertTrue(
            Status.objects.get(learner=self.learner, section=self.section).completed
        )

    def test_unpublished_quizzes_dont_block_section_completion(self):
        # issue #524
        quiz = make_quiz(self.section)
        make_mc_question(quiz, [("right", True)])
        draft = make_quiz(self.section, published=False)
        make_mc_question(draft, [("right", True)])
        self.submit(quiz, {})
        self.assertTrue(self.section_completed())


class AttemptLimitTests(QuizTestCase):
    def test_a_single_attempt_quiz_cannot_be_taken_twice(self):
        quiz = make_quiz(self.section)
        make_mc_question(quiz, [("right", True)])
        self.submit(quiz, {})
        response = self.client.get(self.quiz_url(quiz))
        self.assertRedirects(
            response,
            f"/courses/{self.course.pk}/section/{self.section.pk}/",
            fetch_redirect_response=False,
        )
        self.client.post(self.quiz_url(quiz), {"csrfmiddlewaretoken": "x"})
        self.assertEqual(
            QuizScore.objects.filter(student=self.learner, quiz=quiz).count(), 1
        )

    def test_multiple_attempts_up_to_the_maximum(self):
        quiz = make_quiz(
            self.section, allow_multiple_attempts=True, attempts_max_number=2
        )
        make_mc_question(quiz, [("right", True)])
        self.submit(quiz, {})
        self.submit(quiz, {})
        self.assertEqual(self.latest_score(quiz).attempt_number, 2)
        response = self.client.get(self.quiz_url(quiz))
        self.assertEqual(response.status_code, 302)

    def test_submission_limit_counts_every_learner(self):
        quiz = make_quiz(self.section, limit_submissions=True, limit_submissions_max=1)
        make_mc_question(quiz, [("right", True)])
        self.submit(quiz, {})
        other = make_user()
        self.course.members.add(other)
        self.course.learners.add(other)
        self.client.force_login(other)
        self.assertEqual(self.client.get(self.quiz_url(quiz)).status_code, 302)

    def test_superusers_are_not_limited(self):
        admin = make_user(superuser=True)
        self.course.members.add(admin)
        quiz = make_quiz(self.section, author=make_user(superuser=True))
        make_mc_question(quiz, [("right", True)])
        self.client.force_login(admin)
        for _ in range(2):
            self.client.get(self.quiz_url(quiz))
            self.client.post(self.quiz_url(quiz), {"csrfmiddlewaretoken": "x"})
        self.assertEqual(QuizScore.objects.filter(student=admin, quiz=quiz).count(), 2)

    def test_the_author_cannot_submit(self):
        author = make_user()
        self.course.members.add(author)
        self.course.learners.add(author)
        quiz = make_quiz(self.section, author=author)
        make_mc_question(quiz, [("right", True)])
        self.client.force_login(author)
        self.client.get(self.quiz_url(quiz))
        self.client.post(self.quiz_url(quiz), {"csrfmiddlewaretoken": "x"})
        self.assertFalse(QuizScore.objects.filter(quiz=quiz).exists())

    def test_a_quiz_with_a_requirement_opens_after_it_is_completed(self):
        required = make_quiz(self.section)
        make_mc_question(required, [("right", True)])
        locked = make_quiz(self.section, requirement=required)
        make_mc_question(locked, [("right", True)])
        self.assertEqual(self.client.get(self.quiz_url(locked)).status_code, 302)
        self.submit(required, {})
        self.assertEqual(self.client.get(self.quiz_url(locked)).status_code, 200)


class ResultsAndAssessmentSectionTests(QuizTestCase):
    def test_results_page_after_submitting(self):
        quiz = make_quiz(self.section)
        question, (right, _) = make_mc_question(
            quiz, [("right", True), ("wrong", False)]
        )
        self.submit(quiz, {f"mcquestion_{question.pk}": str(right.pk)})
        response = self.client.get(self.quiz_url(quiz) + "result/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["user_quiz_score"].score, 1)

    def test_results_page_is_not_reopened_from_the_quiz_page(self):
        quiz = make_quiz(
            self.section, allow_multiple_attempts=True, attempts_max_number=3
        )
        make_mc_question(quiz, [("right", True)])
        self.submit(quiz, {})
        self.client.get(
            self.quiz_url(quiz)
        )  # opening the quiz again starts a new attempt
        response = self.client.get(self.quiz_url(quiz) + "result/")
        self.assertEqual(response.status_code, 302)

    def test_random_subset_asks_only_some_questions(self):
        quiz = make_quiz(self.section, randomize=True, subset=True, subset_number=2)
        for _ in range(4):
            make_mc_question(quiz, [("right", True)])
        response = self.client.get(self.quiz_url(quiz))
        self.assertEqual(len(response.context["questions"]), 2)
        self.client.post(self.quiz_url(quiz), {"csrfmiddlewaretoken": "x"})
        self.assertEqual(self.latest_score(quiz).max_score, 2)

    def test_passing_a_pre_assessment_completes_the_whole_course(self):
        other_section = make_section(self.course)
        pre = make_section(self.course, section_type="Q", pre_assessment=True)
        quiz = make_quiz(pre, assessment_method="MP", assessment_min_percentage=100)
        question, (right, _) = make_mc_question(
            quiz, [("right", True), ("wrong", False)]
        )
        url = f"/courses/{self.course.pk}/section/{pre.pk}/quiz/{quiz.pk}/"
        self.client.get(url)
        self.client.post(
            url,
            {"csrfmiddlewaretoken": "x", f"mcquestion_{question.pk}": str(right.pk)},
        )
        statuses = Status.objects.filter(learner=self.learner, course=self.course)
        self.assertTrue(statuses.get(section=other_section).completed)
        self.assertTrue(statuses.get(section=None).completed)

    def test_unpublished_quizzes_dont_count_in_a_pre_assessment(self):
        # issue #524
        other_section = make_section(self.course)
        pre = make_section(self.course, section_type="Q", pre_assessment=True)
        quiz = make_quiz(pre, assessment_method="MP", assessment_min_percentage=100)
        question, (right, _) = make_mc_question(
            quiz, [("right", True), ("wrong", False)]
        )
        make_quiz(pre, published=False)
        url = f"/courses/{self.course.pk}/section/{pre.pk}/quiz/{quiz.pk}/"
        self.client.get(url)
        self.client.post(
            url,
            {"csrfmiddlewaretoken": "x", f"mcquestion_{question.pk}": str(right.pk)},
        )
        statuses = Status.objects.filter(learner=self.learner, course=self.course)
        self.assertTrue(statuses.get(section=other_section).completed)
        response = self.client.get(url + "result/")
        self.assertEqual(response.context["assessment_status"], "Complete")

    def test_failing_a_pre_assessment_completes_only_that_section(self):
        other_section = make_section(self.course)
        pre = make_section(self.course, section_type="Q", pre_assessment=True)
        quiz = make_quiz(pre, assessment_method="MP", assessment_min_percentage=100)
        question, (_, wrong) = make_mc_question(
            quiz, [("right", True), ("wrong", False)]
        )
        url = f"/courses/{self.course.pk}/section/{pre.pk}/quiz/{quiz.pk}/"
        self.client.get(url)
        self.client.post(
            url,
            {"csrfmiddlewaretoken": "x", f"mcquestion_{question.pk}": str(wrong.pk)},
        )
        statuses = Status.objects.filter(learner=self.learner, course=self.course)
        self.assertTrue(statuses.get(section=pre).completed)
        self.assertFalse(statuses.get(section=other_section).completed)
        self.assertFalse(statuses.get(section=None).completed)


class ResultsExportTests(QuizTestCase):
    def test_instructors_export_question_attempts_as_csv(self):
        quiz = make_quiz(self.section)
        question, (right, _) = make_mc_question(
            quiz, [("right", True), ("wrong", False)]
        )
        self.submit(quiz, {f"mcquestion_{question.pk}": str(right.pk)})
        instructor = make_user()
        self.course.members.add(instructor)
        self.course.instructors.add(instructor)
        self.client.force_login(instructor)
        response = self.client.get(self.quiz_url(quiz) + "result_list/?_export=csv")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response["Content-Type"])
        body = (
            b"".join(response.streaming_content)
            if response.streaming
            else response.content
        )
        self.assertIn(b"right", body)
