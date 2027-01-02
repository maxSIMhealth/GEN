"""
Small factories shared by the test suites. Test-only: nothing in the app imports
this module.
"""

from itertools import count

from courses.models import Course, Section

from django.contrib.auth.models import User

PASSWORD = "Corr3ct-Horse-Battery"

_ids = count(1)


def make_user(username=None, superuser=False, **extra):
    username = username or f"user{next(_ids)}"
    email = extra.pop("email", f"{username}@example.com")
    if superuser:
        user = User.objects.create_superuser(username, email, PASSWORD, **extra)
    else:
        user = User.objects.create_user(username, email, PASSWORD, **extra)
    user.emailaddress_set.create(email=email, verified=True, primary=True)
    return user


def make_course(author=None, learners=(), instructors=(), editors=(), **extra):
    author = author or make_user(superuser=True)
    n = next(_ids)
    course = Course.objects.create(
        name=extra.pop("name", f"Course {n}"), code=f"C{n}", author=author, **extra
    )
    for user in learners:
        course.members.add(user)
        course.learners.add(user)
    for user in instructors:
        course.members.add(user)
        course.instructors.add(user)
    for user in editors:
        course.members.add(user)
        course.editors.add(user)
    return course


def make_section(course, section_type="C", **extra):
    return Section.objects.create(
        name=extra.pop("name", f"Section {next(_ids)}"),
        author=extra.pop("author", course.author),
        course=course,
        section_type=section_type,
        published=extra.pop("published", True),
        **extra,
    )


def make_quiz(section, **extra):
    from quiz.models import Quiz

    return Quiz.objects.create(
        name=extra.pop("name", f"Quiz {next(_ids)}"),
        author=extra.pop("author", section.author),
        course=section.course,
        section=section,
        published=extra.pop("published", True),
        **extra,
    )


def make_mc_question(quiz, answers, value=1, multiple_correct_answers=False):
    """answers: list of (content, correct) pairs. Returns (question, [MCAnswer, ...])."""
    from quiz.models import MCAnswer, MCQuestion

    question = MCQuestion.objects.create(
        quiz=quiz,
        author=quiz.author,
        question_type="M",
        content=f"Question {next(_ids)}",
        value=value,
        multiple_correct_answers=multiple_correct_answers,
    )
    created = [
        MCAnswer.objects.create(question=question, content=content, mark=correct)
        for content, correct in answers
    ]
    return question, created


def make_discussion(section, author, **extra):
    from discussions.models import Discussion

    return Discussion.objects.create(
        name=extra.pop("name", "Discussion"),
        description="About this",
        author=author,
        course=section.course,
        section=section,
        published=True,
        **extra,
    )


def make_video(section, author, published=True):
    from videos.models import VideoFile

    return VideoFile.objects.create(
        name="Video",
        internal_name="video",
        author=author,
        course=section.course,
        section=section,
        published=published,
    )
