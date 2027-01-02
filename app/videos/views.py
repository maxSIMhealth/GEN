import uuid

from GEN.settings import AWS_STORAGE_BUCKET_NAME
from core.support_methods import create_presigned_url, s3_client
from courses.support_methods import closed_reason, edits_course, ensure_status_records
from courses.models import Course, Section, User
from discussions.models import Discussion

import json

from botocore.exceptions import ClientError

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render, reverse
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_POST
from GEN.decorators import check_section_open, course_enrollment_check
from GEN.support_methods import enrollment_test

from .forms import UploadVideoForm
from .models import VideoFile


# WIP: refactoring `upload_video` method into a class-based view `UploadVideoView`.
# The current issue is blocking access if submission is not allowed or if the user is not a student.
# decorators=[login_required, course_enrollment_check(enrollment_test), block_instructor_access]
#
# @method_decorator(decorators, name='dispatch')
# class UploadVideoView(generic.CreateView):
#     model = VideoFile
#     form_class = UploadVideoForm
#     template_name = 'videos/upload_video.html'
#     success_url = '/'
#
#     # def __init__(self, **kwargs):
#     #     super().__init__(kwargs)
#     #     self.course = None
#     #     self.section = None
#
#     def check_if_submission_is_allowed(self, request, *args, **kwargs):
#         self.allow_submission = False
#         # check if section type is upload
#         if self.section.section_type == "U":
#             section_items = self.section.section_items.filter(author=request.user)
#             if not section_items:
#                 self.allow_submission = True
#         elif self.section.section_type == "V":
#             if self.is_instructor:
#                 self.allow_submission = True
#         else:
#             messages.error(
#                 request,
#                 _("This section does not support uploads."),
#             )
#             return HttpResponseRedirect(reverse("section", args=[self.course.pk, self.section.pk]))
#
#     def dispatch(self, request, *args, **kwargs):
#         # Initialize course and section here
#         self.course = get_object_or_404(Course, pk=self.kwargs["pk"])
#         self.section = get_object_or_404(Section, pk=self.kwargs["section_pk"])
#         # Check if user is a course instructor
#         self.is_instructor = bool(self.course in request.user.instructor.all())
#         # self.allow_submission = False
#
#         return super().dispatch(request, *args, **kwargs)
#
#     def get(self, request, *args, **kwargs):
#         # self.block_instructor_access(request)
#         self.check_if_submission_is_allowed(request, *args, **kwargs)
#
#         self.object = None
#         return super().get(request, *args, **kwargs)
#
#     def get_context_data(self, **kwargs):
#         context = super().get_context_data(**kwargs)
#         # Use instance variables set in dispatch
#         context["course"] = self.course
#         context["section"] = self.section
#
#         return context
#
#     def get_success_url(self):
#         course_pk = self.object.course.pk
#         section_pk = self.object.section.pk
#
#         messages.success(self.request, _("Upload successful."))
#
#         return reverse("section", args=[course_pk, section_pk])
#
#     def form_valid(self, form):
#         user = self.request.user
#
#         # Use instance variables set in dispatch
#         form.instance.author = user
#         form.instance.course = self.course
#         form.instance.section = self.section
#         if self.section.mute_audio:
#             form.instance.mute_audio = True
#         else:
#             form.instance.mute_audio = False
#         form.instance.file = None
#
#         return super().form_valid(form)


# Video files the browser may upload straight to storage (signed_url view)
UPLOAD_CONTENT_TYPES = {"mp4": "video/mp4", "mov": "video/quicktime"}
# Session key holding the storage keys issued to this user by signed_url
SESSION_UPLOAD_KEYS = "video_upload_keys"


def upload_permission_error(user, course, section):
    """
    Returns why `user` may not upload a video to `section`, or None if they may.

    - Upload sections ("U"): learners only, one video each.
    - Video sections ("V"): course editors and superusers only (#315).
    - Other section types don't accept uploads.
    """
    is_instructor = course in user.instructor.all()
    if section.section_type == "U":
        if is_instructor:
            return _("Only learners are allowed to upload in this section.")
        # no uploads while the course or section is outside its dates (#157)
        closed = closed_reason(user, course, section)
        if closed:
            return closed[1]
        if section.section_items.filter(author=user).exists():
            return _("You don't have permission to upload.")
        return None
    if section.section_type == "V":
        if edits_course(user, course):
            return None
        return _("You don't have permission to upload.")
    return _("This section does not support uploads.")


def can_change_video(user, course, section, video):
    """
    Who may publish, unpublish or delete `video`.

    - Video sections ("V"): course editors and superusers, for any video (#315).
    - Upload sections ("U"): the learner who uploaded it.
    """
    if section.section_type == "V":
        return edits_course(user, course)
    return video.author == user


def uploaded_object_exists(key):
    try:
        s3_client().head_object(Bucket=settings.AWS_STORAGE_BUCKET_NAME, Key=key)
        return True
    except ClientError:
        return False


@login_required
@course_enrollment_check(enrollment_test)
def upload_video(request, pk, section_pk):
    course = get_object_or_404(Course, pk=pk)
    section = get_object_or_404(Section, pk=section_pk, course=course)

    error = upload_permission_error(request.user, course, section)
    if error:
        messages.error(request, error)
        return HttpResponseRedirect(reverse("section", args=[pk, section.pk]))

    if request.method == "POST":
        form = UploadVideoForm(
            request.POST, request.FILES, blind_data=course.blind_data
        )

        # if "Cancel" in request.POST["submit"]:
        #     return redirect("section", pk=course.pk, section_pk=section.pk)
        if form.is_valid():
            # The storage key must be one that signed_url issued to this user
            # (in this session) and the file must be in storage: the key comes
            # back from the browser, so it can't be trusted on its own.
            s3_key = form.cleaned_data.get("s3_key")
            issued_keys = request.session.get(SESSION_UPLOAD_KEYS, [])
            if not s3_key or s3_key not in issued_keys or not uploaded_object_exists(s3_key):
                messages.error(request, _("The video upload failed. Please try again."))
                return redirect("upload_video", pk=course.pk, section_pk=section.pk)
            issued_keys.remove(s3_key)
            request.session[SESSION_UPLOAD_KEYS] = issued_keys

            VideoFile.objects.populate(True).create(
                name=form.cleaned_data.get("name"),
                description=form.cleaned_data.get("description"),
                author=request.user,
                course=course,
                file=form.files.get("file"),
                section=section,
                mute_audio=section.mute_audio,
                s3_key=s3_key,
                original_file_name=form.cleaned_data.get("original_file_name"),
                # if instructor, the video gets published
                published=False,
            )
            messages.success(request, _("Upload successful."))
            return redirect("section", pk=course.pk, section_pk=section.pk)
    else:
        if course.blind_data:
            video_name = "User video (blind data)"
            video_description = "No description"
            form = UploadVideoForm(
                initial={"name": video_name, "description": video_description},
                blind_data=course.blind_data,
            )
        else:
            form = UploadVideoForm(
                blind_data=course.blind_data,
            )

    return render(
        request,
        "videos/upload_video.html",
        {"form": form, "course": course, "section": section},
    )


@login_required
@course_enrollment_check(enrollment_test)
@check_section_open()
def publish_video(request, pk, section_pk, sectionitem_pk):
    course = get_object_or_404(Course, pk=pk)
    section = get_object_or_404(Section, pk=section_pk, course=course)
    video = get_object_or_404(VideoFile, pk=sectionitem_pk, section=section)
    user = get_object_or_404(User, pk=request.user.pk)

    if video.published:
        messages.warning(
            request,
            _("The video is already published."),
        )
        return HttpResponseRedirect(reverse("section", args=[pk, section.pk]))
    elif can_change_video(user, course, section, video):
        if request.method == "POST":
            if "confirm" in request.POST:
                video.published = True
                video.save()

                # if section has parameter 'create_discussion' enabled, create
                # a discussion using the video's parameters and put it on the
                # 'section_output'
                if section.create_discussions:
                    discussion = Discussion.objects.create(
                        course=course,
                        section=section.section_output,
                        access_restriction=section.output_access_restriction,
                        author_access_override=section.output_author_access_override,
                        published=True,
                        name=video.name,
                        description=video.description,
                        video=video,
                        author=request.user,
                    )
                    discussion.save()

                # if section has parameter 'clone_quiz' enabled, clone the reference
                # quiz and set cloned quiz video parameter as the uploaded video
                if section.clone_quiz:
                    cloned_quiz = section.clone_quiz_reference.duplicate()
                    # setting uploaded video as the cloned quiz video
                    cloned_quiz.video = video
                    # setting quiz parameters to the current course (since the reference probably has different values)
                    cloned_quiz.course = course
                    cloned_quiz.section = section.clone_quiz_output_section
                    if section.clone_quiz_update_owner:
                        cloned_quiz.author = request.user
                    # making sure that the quiz is set to published
                    cloned_quiz.published = True
                    cloned_quiz.save()
                    # set cloned_quiz section as not completed to all users
                    # FIXME: find a better way to set status for sections that have user-submitted content
                    if cloned_quiz.section:
                        output_section_status_list = cloned_quiz.section.status.all()
                        for status in output_section_status_list:
                            status.completed = False
                            status.save()

                # set section Status object as completed
                ensure_status_records(user, course)
                section_status, _created = section.status.get_or_create(learner=user, course=course)
                section_status.completed = True
                section_status.save()

                return redirect("section", pk=course.pk, section_pk=section.pk)
        else:
            return render(
                request,
                "videos/publish_video_confirmation.html",
                {"course": course, "section": section, "video": video},
            )
    else:
        messages.error(
            request,
            _("You don't have permission to do that."),
        )
        return HttpResponseRedirect(reverse("section", args=[pk, section.pk]))


@login_required
@course_enrollment_check(enrollment_test)
@check_section_open()
def unpublish_video(request, pk, section_pk, sectionitem_pk):
    course = get_object_or_404(Course, pk=pk)
    section = get_object_or_404(Section, pk=section_pk, course=course)
    video = get_object_or_404(VideoFile, pk=sectionitem_pk, section=section)
    user = get_object_or_404(User, pk=request.user.pk)

    # learners can't take back a published upload; only video sections' editors unpublish
    if not (section.section_type == "V" and can_change_video(user, course, section, video)):
        messages.error(
            request,
            _("You don't have permission to do that."),
        )
        return HttpResponseRedirect(reverse("section", args=[pk, section.pk]))
    elif not video.published:
        messages.warning(
            request,
            _("The requested video is already unpublished."),
        )
        return HttpResponseRedirect(reverse("section", args=[pk, section.pk]))
    else:
        if request.method == "POST":
            if "confirm" in request.POST:
                video.published = False
                video.save()
                return redirect("section", pk=course.pk, section_pk=section.pk)
        else:
            return render(
                request,
                "videos/unpublish_video_confirmation.html",
                {"course": course, "section": section, "video": video},
            )


@login_required
@course_enrollment_check(enrollment_test)
@check_section_open()
def delete_video(request, pk, section_pk, sectionitem_pk):
    course = get_object_or_404(Course, pk=pk)
    section = get_object_or_404(Section, pk=section_pk, course=course)
    video = get_object_or_404(VideoFile, pk=sectionitem_pk, section=section)
    user = get_object_or_404(User, pk=request.user.pk)
    s3_url = None

    if video.s3_key:
        s3_url = create_presigned_url(AWS_STORAGE_BUCKET_NAME, video.s3_key)

    if can_change_video(user, course, section, video):
        # editors delete any video in a video section; learners only their unpublished uploads
        if section.section_type == "V" or not video.published:
            if request.method == "POST":
                if "confirm" in request.POST:
                    video.delete()
                    return redirect("section", pk=course.pk, section_pk=section.pk)
            else:
                return render(
                    request,
                    "videos/delete_video_confirmation.html",
                    {"course": course, "section": section, "video": video, "s3_url": s3_url},
                )
        else:
            messages.error(
                request,
                _("You don't have permission to do that."),
            )
            return HttpResponseRedirect(reverse("section", args=[pk, section.pk]))
    else:
        messages.error(
            request,
            _("You don't have permission to do that."),
        )
        return HttpResponseRedirect(reverse("section", args=[pk, section.pk]))


@login_required
@course_enrollment_check(enrollment_test)
@check_section_open()
def video_player(request, pk, section_pk, sectionitem_pk):
    course = get_object_or_404(Course, pk=pk)
    section = get_object_or_404(Section, pk=section_pk, course=course)
    video = get_object_or_404(VideoFile, pk=sectionitem_pk, section=section)
    user = get_object_or_404(User, pk=request.user.pk)
    s3_url = None

    if video.s3_key:
        s3_url = create_presigned_url(AWS_STORAGE_BUCKET_NAME, video.s3_key)

    if (
        video.published
        or user == video.author
        or (section.section_type == "V" and edits_course(user, course))
    ):
        return render(
            request,
            "videos/video_player.html",
            {
                "course": course,
                "section": section,
                "video": video,
                "s3_url": s3_url
            },
        )
    else:
        raise Http404("This video is not published.")

@login_required
@course_enrollment_check(enrollment_test)
@require_POST
def signed_url(request, pk, section_pk):
    """
    Returns a short-lived URL the browser uses to upload a video straight to
    storage (PUT), with the storage key and the Content-Type it must send.

    Same permission rules as upload_video. The key is generated here and
    remembered in the session, so upload_video only accepts keys issued here.
    """
    course = get_object_or_404(Course, pk=pk)
    section = get_object_or_404(Section, pk=section_pk, course=course)

    error = upload_permission_error(request.user, course, section)
    if error:
        return JsonResponse({"error": str(error)}, status=403)

    try:
        file_name = str(json.loads(request.body)["fileName"])
    except (ValueError, KeyError, TypeError):
        return JsonResponse({"error": "Invalid request."}, status=400)
    ext = file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""
    content_type = UPLOAD_CONTENT_TYPES.get(ext)
    if content_type is None:
        return JsonResponse({"error": str(_("Only MP4 and MOV videos can be uploaded."))}, status=400)

    # Random file name in the user's private folder
    key = f"{settings.AWS_PRIVATE_MEDIA_LOCATION}/user_{request.user.id}/{uuid.uuid4().hex}.{ext}"
    url = s3_client().generate_presigned_url(
        ClientMethod="put_object",
        Params={"Bucket": settings.AWS_STORAGE_BUCKET_NAME, "Key": key, "ContentType": content_type},
        ExpiresIn=300,
    )
    # keep the last few issued keys (several tabs or retries)
    request.session[SESSION_UPLOAD_KEYS] = request.session.get(SESSION_UPLOAD_KEYS, [])[-9:] + [key]
    return JsonResponse({"url": url, "key": key, "contentType": content_type})
