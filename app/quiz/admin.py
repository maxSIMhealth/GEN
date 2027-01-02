from html import unescape

from adminsortable2.admin import SortableAdminMixin, SortableInlineAdminMixin
from import_export import resources
from import_export.admin import ExportActionMixin
from import_export.fields import Field
from modeltranslation.admin import (
    TabbedTranslationAdmin,
    TranslationStackedInline,
    TranslationTabularInline,
)

from django.contrib import admin
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils.html import format_html, format_html_join, strip_tags
from django.utils.text import Truncator
from django.utils.translation import gettext_lazy as _

# from django.contrib.admin.options import InlineModelAdmin
from django.forms import ModelForm

from .forms import QuizAdminForm
from .models import (
    Likert,
    LikertAnswer,
    LikertAttempt,
    MCAnswer,
    MCQuestion,
    MCQuestionAttempt,
    OpenEnded,
    OpenEndedAttempt,
    Question,
    QuestionAttempt,
    QuestionGroupHeader,
    Quiz,
    QuizScore,
)


def refresh(modeladmin, request, queryset):
    for item in queryset:
        item.save()


refresh.short_description = "Refresh selected items (update content type)"


def duplicate(modeladmin, request, queryset):
    for item in queryset:
        item.duplicate(suffix="(copy)", published=False)


duplicate.short_description = "Duplicate selected items"


def duplicate_question(modeladmin, request, queryset):
    for item in queryset:
        item.duplicate(suffix="(copy)")


duplicate.short_description = "Duplicate selected items"


# Classes AlwaysChangedModelForm and CheckerInline were based on:
# https://stackoverflow.com/questions/34355406/django-admin-not-saving-\
# pre-populated-inline-fields-which-are-left-in-their-init


class AlwaysChangedModelForm(ModelForm):
    """
    Should returns True if data differs from initial.
    By always returning true even unchanged inlines will get validated and saved.
    """

    def has_changed(self):
        return True


class CheckerInline(TranslationStackedInline):
    """
    Base class for checker inlines
    """

    extra = 1  # defines the initial number of fields
    form = AlwaysChangedModelForm


# each question type has its own admin page (Question itself isn't registered)
QUESTION_TYPE_ADMINS = {
    "M": ("mcquestion", _("Multiple choice")),
    "L": ("likert", _("Likert")),
    "O": ("openended", _("Open ended")),
    "H": ("questiongroupheader", _("Header")),
}
# question pages opened from a quiz return to it after "Save"
RETURN_TO_QUIZ = "return_to=quiz"


class QuestionInline(SortableInlineAdminMixin, admin.TabularInline):
    """
    The quiz page's questions, as a compact sortable list: drag to reorder,
    "Edit" opens the question's own page (text, answers, feedback).

    Editing every question here meant a rich-text editor per field and row, and
    the full user and video lists in every row, which made long quizzes slow.
    """

    model = Question
    fields = ("question_text", "question_type", "value", "edit_link")
    readonly_fields = fields
    extra = 0

    class Media:
        # hides the row label above each row, which repeats the question as raw HTML
        css = {"all": ("css/admin.css",)}

    def has_add_permission(self, request, obj=None):
        # added from the quiz page's "Add question" links
        return False

    @admin.display(description=_("question"))
    def question_text(self, obj):
        text = unescape(strip_tags(obj.content or "")).strip()
        return Truncator(text).chars(120) or "-"

    @admin.display(description="")
    def edit_link(self, obj):
        admin_name = QUESTION_TYPE_ADMINS.get(obj.question_type, (None,))[0]
        if not obj.pk or not admin_name:
            return "-"
        url = reverse(f"admin:quiz_{admin_name}_change", args=[obj.pk])
        return format_html('<a href="{}?{}">{}</a>', url, RETURN_TO_QUIZ, _("Edit"))


class QuizAdmin(SortableAdminMixin, TabbedTranslationAdmin):
    # list_display = ("name", "course", "quiz_actions")
    list_display = (
        "name",
        "item_type",
        "published",
        "course",
        "section",
        "video",
        "access_restriction",
        "author",
        "created",
    )
    list_filter = (
        "published",
        "course",
        "section",
        "author",
        "video",
        "access_restriction",
    )
    # also used by the course page's "clone quiz reference" search box
    search_fields = ("name_en", "name_fr")
    inlines = (QuestionInline,)
    actions = [duplicate, refresh]
    form = QuizAdminForm
    save_as = True

    readonly_fields = ["max_score", "created", "modified", "add_questions"]

    @admin.display(description=_("add a question"))
    def add_questions(self, obj):
        if not obj or not obj.pk:
            return _("Save the quiz first, then add its questions.")
        return format_html_join(
            " · ",
            '<a href="{}?quiz={}&amp;{}">{}</a>',
            (
                (reverse(f"admin:quiz_{name}_add"), obj.pk, RETURN_TO_QUIZ, label)
                for name, label in QUESTION_TYPE_ADMINS.values()
            ),
        )

    fieldsets = (
        (
            None,
            {
                "fields": (
                    "name",
                    "description",
                    "author",
                    "start_date",
                    "end_date",
                    "course",
                    "section",
                    "published",
                    "video",
                    "requirement",
                )
            },
        ),
        (
            "Additional information",
            {
                "fields": (
                    "created",
                    "modified",
                )
            },
        ),
        (
            "Access control",
            {
                "fields": (
                    "access_restriction",
                    "author_access_override",
                )
            },
        ),
        (
            "Questions options",
            {
                "fields": (
                    "show_question_number",
                    "show_question_value",
                    "paginate",
                    "randomize",
                    "subset",
                    "subset_number",
                )
            },
        ),
        (
            "Answer submission options",
            {
                "fields": (
                    "require_answers",
                    "allow_multiple_attempts",
                    "attempts_max_number",
                )
            },
        ),
        (
            "Scoring options",
            {
                "fields": (
                    "max_score",
                    "graded",
                    "show_score",
                    "show_correct_answers",
                )
            },
        ),
        (
            "Assessment options",
            {
                "fields": (
                    "assessment_method",
                    "assessment_min_percentage",
                    "assessment_max_mistakes",
                )
            },
        ),
        (
            "Submissions info and limit options",
            {
                "fields": (
                    "show_submissions_count",
                    "limit_submissions",
                    "limit_submissions_max",
                )
            }
        ),
        (
            "Feedback options",
            {
                "fields": (
                    "feedback",
                )
            }
        ),
        (
            "Questions",
            {
                "fields": ("add_questions",),
                "description": _(
                    "Drag the questions below to reorder them, then save the quiz. "
                    "Use Edit to change a question's text, answers and feedback."
                ),
            },
        ),
    )

    # filter_horizontal = ('questions', )

    # def get_urls(self):
    #     urls = super().get_urls()
    #     custom_urls = [path("copy/", self.duplicate_quiz)]
    #     return custom_urls + urls

    # def quiz_actions(self, obj):
    #     return format_html('<a class="button" href="#">Make a copy</a>',)


class QuizScoreResource(resources.ModelResource):
    quiz = Field(attribute="quiz__name", column_name="quiz_name")
    course = Field(attribute="course__name", column_name="course_name")
    course_code = Field(attribute="course__code", column_name="course_code")
    section = Field(attribute="quiz__section__name", column_name="section_name")
    video = Field(attribute="quiz__video__name", column_name="video_name")
    video_internal_name = Field(
        attribute="quiz__video__internal_name", column_name="video_internal_name"
    )

    class Meta:
        model = QuizScore
        fields = (
            "id",
            "created",
            "student",
            "quiz",
            "video",
            "video_internal_name",
            "course",
            "course_code",
            "section",
            "score",
            "max_score",
        )
        export_order = (
            "id",
            "created",
            "student",
            "course",
            "course_code",
            "section",
            "quiz",
            "video",
            "video_internal_name",
            "score",
            "max_score",
        )


class MCAnswerInline(SortableInlineAdminMixin, TranslationTabularInline):
    """
    Class to show multiple choice answers inline (tabular)
    """

    model = MCAnswer
    extra = 0


class LikertAnswerInline(CheckerInline):
    """
    Class to show likert answers inline (stacked), and based on
    CheckerInline to always save while submitting/creating a Likert
    object (even if the LikertAnswer fields are using the default values)
    """

    model = LikertAnswer


class QuestionAdmin(SortableAdminMixin, TabbedTranslationAdmin):
    """
    Base class for questions admin layout (editing).
    """

    list_display = (
        "custom_order",
        "content",
        "additional_content",
        "author",
        "quiz",
        "value",
        "image",
        "created",
    )
    list_filter = ("quiz",)
    search_fields = ("content", "feedback")

    def _back_to_quiz(self, request, obj, response):
        """After "Save" on a question opened from its quiz, go back to the quiz."""
        stays = {"_continue", "_addanother", "_saveasnew"} & set(request.POST)
        if request.GET.get("return_to") == "quiz" and obj.quiz_id and not stays:
            return HttpResponseRedirect(
                reverse("admin:quiz_quiz_change", args=[obj.quiz_id])
            )
        return response

    def response_change(self, request, obj):
        return self._back_to_quiz(request, obj, super().response_change(request, obj))

    def response_add(self, request, obj, post_url_continue=None):
        response = super().response_add(request, obj, post_url_continue)
        return self._back_to_quiz(request, obj, response)
    actions = [duplicate_question]
    readonly_fields = ["created", "modified"]
    # filter_horizontal = ('quiz',)

    class Media:
        css = {"all": ("css/admin.css",)}


class MCQuestionAdmin(QuestionAdmin):
    """
    Class for multiple choice question editing
    """

    # list_display = ('quiz',
    #                 'content', 'created')
    # list_filter = ('quiz', 'content')
    fields = (
        "question_type",
        "content",
        "additional_content",
        "author",
        "quiz",
        "value",
        "image",
        "feedback",
        "feedback_video",
        "feedback_image",
        "multiple_correct_answers",
        "created",
        "modified",
    )
    inlines = [MCAnswerInline]

    class Media:
        css = {"all": ("css/admin.css",)}

    # setting question_type value to Multiple Choice
    def get_form(self, request, obj=None, **kwargs):
        form = super(MCQuestionAdmin, self).get_form(request, obj, **kwargs)
        form.base_fields["question_type"].initial = "M"
        return form


class MCAnswerAdmin(admin.ModelAdmin):
    list_display = ("question", "content", "mark")
    list_filter = ("question",)

    class Media:
        css = {"all": ("css/admin.css",)}


class LikertAdmin(QuestionAdmin):
    """
    Class for likert question editing
    """

    fields = (
        "question_type",
        "content",
        "additional_content",
        "author",
        "quiz",
        "value",
        "image",
        "feedback",
        "feedback_video",
        "feedback_image",
        "created",
        "modified",
    )
    inlines = [LikertAnswerInline]
    # readonly_fields = ["question_type"]

    class Media:
        css = {"all": ("css/admin.css",)}

    # setting question_type value to Likert
    def get_form(self, request, obj=None, **kwargs):
        form = super(LikertAdmin, self).get_form(request, obj, **kwargs)
        form.base_fields["question_type"].initial = "L"
        return form


class LikertAnswerAdmin(TabbedTranslationAdmin):
    list_display = ("question", "scale_range", "check_answer", "answer_range")
    list_filter = ("question__quiz__course", "question__quiz", "question__quiz__video")

    class Media:
        css = {"all": ("css/admin.css",)}


class OpenEndedAdmin(QuestionAdmin):
    fields = (
        "question_type",
        "openended_type",
        "content",
        "additional_content",
        "author",
        "quiz",
        "value",
        "image",
        "feedback",
        "feedback_video",
        "feedback_image",
        "created",
        "modified",
    )

    class Media:
        css = {"all": ("css/admin.css",)}

    # setting question_type value to Open Ended
    def get_form(self, request, obj=None, **kwargs):
        form = super(OpenEndedAdmin, self).get_form(request, obj, **kwargs)
        form.base_fields["question_type"].initial = "O"
        return form


class QuestionAttemptResource(resources.ModelResource):
    participant_id = Field(attribute="student_id", column_name="participant_id")
    quiz_name = Field(attribute="quiz__name", column_name="quiz_name")
    # quiz_author = Field(attribute="quiz__author", column_name="quiz_author")
    course_name = Field(attribute="course__name", column_name="course_name")
    course_code = Field(attribute="course__code", column_name="course_code")
    section_name = Field(attribute="section__name", column_name="section_name")
    question_type = Field(
        attribute="question__question_type", column_name="question_type"
    )
    question_content = Field(
        attribute="question__content", column_name="question_content"
    )
    question_value = Field(attribute="question__value", column_name="question_value")
    video_name = Field(attribute="video__name", column_name="video_name")
    video_internal_name = Field(
        attribute="video__internal_name", column_name="video_internal_name"
    )
    video_author_id = Field(attribute="video__author_id", column_name="video_author_id")
    video_section = Field(attribute="video__section", column_name="video_section")

    class Meta:
        model = QuestionAttempt
        fields = (
            "id",
            "created",
            "participant_id",
            "quiz_name",
            # "quiz_author",
            "course_name",
            "course_code",
            "section_name",
            # "attempt_number",
            "question_type",
            "question_content",
            "question_value",
            "multiplechoice_answer__content",
            "video_name",
            "video_internal_name",
            "video_author_id",
            "video_section",
            "answer_content",
            "correct",
        )
        export_order = (
            "id",
            "created",
            "participant_id",
            "course_name",
            "course_code",
            "section_name",
            "quiz_name",
            # "quiz_author",
            # "attempt_number",
            "video_name",
            "video_internal_name",
            "video_author_id",
            "video_section",
            "question_type",
            "question_content",
            "multiplechoice_answer__content",
            "answer_content",
            "question_value",
            "correct",
        )


class QuestionAttemptAdmin(ExportActionMixin, admin.ModelAdmin):
    """
    Base class for quiz questions (likert, multiple choice, and open ended).
    All questions models follow the same naming pattern.
    """

    list_display = (
        "question",
        "student",
        "course",
        "quiz",
        "section",
        # "question",
        "attempt_number",
        "created",
    )
    readonly_fields = ["created", "modified"]
    # list_filter = ("course", "quiz", "question", "attempt_number")
    list_filter = ("course", "student", "quiz", "section", "attempt_number")
    resource_class = QuestionAttemptResource

    # search_fields = ('quiz', 'course', 'question', 'student')


class QuestionGroupHeaderAdmin(QuestionAdmin):
    # list_display = ('content',)
    # filter_horizontal = ('quiz',)
    fields = (
        "question_type",
        "content",
        "additional_content",
        "author",
        "feedback",
        "quiz",
        "created",
        "modified",
    )

    # setting question_type value to Group Header
    def get_form(self, request, obj=None, **kwargs):
        form = super(QuestionGroupHeaderAdmin, self).get_form(request, obj, **kwargs)
        form.base_fields["question_type"].initial = "H"
        return form


class QuestionAttemptInline(admin.TabularInline):
    model = QuestionAttempt


class QuizScoreAdmin(ExportActionMixin, admin.ModelAdmin):
    list_display = ("student", "quiz", "course", "score", "attempt_number")
    list_filter = ("quiz", "course", "student")
    # inlines = [QuestionAttemptInline, ]

    resource_class = QuizScoreResource

    # search_fields = ('student', 'quiz', 'course')
    # filter_horizontal = ('student',)


# Question, MCAnswer, LikertAnswer can be edited using the
# question page and are only useful during testing and development
admin.site.register(Quiz, QuizAdmin)
# admin.site.register(Question, QuestionAdmin)
admin.site.register(MCQuestion, MCQuestionAdmin)
admin.site.register(MCQuestionAttempt, QuestionAttemptAdmin)
# admin.site.register(MCAnswer, MCAnswerAdmin)
admin.site.register(QuizScore, QuizScoreAdmin)
admin.site.register(Likert, LikertAdmin)
# admin.site.register(LikertAnswer, LikertAnswerAdmin)
admin.site.register(LikertAttempt, QuestionAttemptAdmin)
admin.site.register(OpenEnded, OpenEndedAdmin)
admin.site.register(OpenEndedAttempt, QuestionAttemptAdmin)
admin.site.register(QuestionGroupHeader, QuestionGroupHeaderAdmin)
admin.site.register(QuestionAttempt, QuestionAttemptAdmin)
