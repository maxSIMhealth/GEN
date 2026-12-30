from courses.models import Course, Section, SectionItem

from django.contrib.auth.mixins import AccessMixin
from django.shortcuts import get_object_or_404


class BlockPeersAccessMixin(AccessMixin):
    """
    CBV mixin that blocks regular users/peers from accessing a page
    (course, section, or section item).
    It allows access to: author, instructor, editor, admin/staff.
    """

    def dispatch(self, request, *args, **kwargs):
        # defines objects based on type (section item, section, or course)
        if "sectionitem_pk" in kwargs:
            restricted_object = get_object_or_404(
                SectionItem, pk=kwargs["sectionitem_pk"]
            )
            course_object = restricted_object.section.course
        elif "section_pk" in kwargs:
            restricted_object = get_object_or_404(Section, pk=kwargs["section_pk"])
            course_object = restricted_object.course
        else:
            restricted_object = get_object_or_404(Course, pk=kwargs["pk"])
            course_object = restricted_object

        # initialize empty array
        allow_access = []

        # check if user is author/owner
        if not restricted_object.author == request.user:
            allow_access.append(False)
        else:
            allow_access.append(True)

        # check if user is admin or staff
        if not request.user.is_superuser or not request.user.is_staff:
            allow_access.append(False)
        else:
            allow_access.append(True)

        # check if user is course instructor
        if request.user in course_object.instructors.all():
            allow_access.append(True)

        # check if user is course editor
        if request.user in course_object.editors.all():
            allow_access.append(True)
        else:
            allow_access.append(False)

        # allow access if ANY of the conditions above is true
        if True in allow_access:
            return super().dispatch(request, *args, **kwargs)

        return self.handle_no_permission()
