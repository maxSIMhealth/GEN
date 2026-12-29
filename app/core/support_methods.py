import logging
import uuid

import boto3
from botocore.exceptions import ClientError
from botocore.client import Config

from GEN import settings
from courses.models import ADMINS, EDITORS, INSTRUCTORS, LEARNERS, PUBLIC

from django.db.models import Q


def allow_access(user, course, item):
    """
    Verifies if the user has permission to access a specific item.
    """

    access_restriction = item.access_restriction
    access_override = item.author_access_override

    if access_override and item.author == user:
        access_allowed = True
    else:
        if access_restriction == PUBLIC and user in course.members.all():
            access_allowed = True
        elif access_restriction == LEARNERS and user in course.learners.all():
            access_allowed = True
        elif access_restriction == INSTRUCTORS and user in course.instructors.all():
            access_allowed = True
        elif access_restriction == EDITORS and user in course.editors.all():
            access_allowed = True
        elif access_restriction == ADMINS and user.is_staff:
            access_allowed = True
        elif user.is_staff:
            access_allowed = True
        else:
            access_allowed = False

    return access_allowed


def check_is_editor(course_object, user):
    is_editor = bool(course_object in user.editor.all())

    return is_editor


def check_is_instructor(course_object, user):
    is_instructor = bool(course_object in user.instructor.all())

    return is_instructor


def filter_by_access_restriction(course_object, items, user):
    # check if user is a course instructor or editor
    is_instructor = check_is_instructor(course_object, user)
    is_editor = check_is_editor(course_object, user)

    # show all sections if the user is a course instructor, superuser, or staff
    if user.is_superuser or user.is_staff:
        items_filtered = items.all()
    elif is_editor and is_instructor:
        items_filtered = items.filter(
            Q(access_restriction=INSTRUCTORS)
            | Q(access_restriction=EDITORS)
            | Q(access_restriction=PUBLIC)
        )
    elif is_editor:
        items_filtered = items.filter(
            Q(access_restriction=EDITORS) | Q(access_restriction=PUBLIC)
        )
    elif is_instructor:
        items_filtered = items.filter(
            Q(access_restriction=PUBLIC) | Q(access_restriction=INSTRUCTORS)
        )
    else:
        items_filtered = items.filter(
            (Q(access_restriction=PUBLIC) | Q(access_restriction=LEARNERS))
            & Q(published=True)
        )
        items_override = items.filter(Q(author_access_override=True) & Q(author=user))
        items_filtered = items_filtered | items_override

    return items_filtered


def course_sections_list(course_object, user):
    sections = course_object.sections.all()
    filtered_sections = filter_by_access_restriction(course_object, sections, user)

    return filtered_sections


def user_directory_path(instance, filename, randomize_filename: bool = True):
    ext = filename.split(".")[-1]
    if randomize_filename:
        random_filename = str(uuid.uuid4().hex)
        filename = "%s.%s" % (random_filename, ext)
    # file will be uploaded to MEDIA_ROOT/user_<id>/<filename>
    return "user_{0}/{1}".format(instance.author.id, filename)


def user_directory_path_not_random(instance, filename):
    return user_directory_path(instance, filename, randomize_filename=False)


# def generate_presigned_url(file_path):
#     # Get the storage backend
#     storage = PrivateMediaStorage
#
#     # Generate the presigned URL using the url method of the storage backend
#     url = storage.url(file_path)
#     # url = storage.url(name=file_path)
#
#     return url

def s3_client():
    """
    S3 client for the app's file storage (DigitalOcean Spaces in production, the
    local SeaweedFS in development).

    Uses the same settings as django-storages (endpoint, region, signature
    version). Without the endpoint, boto3 talks to AWS S3 instead.
    """
    return boto3.client(
        "s3",
        endpoint_url=getattr(settings, "AWS_S3_ENDPOINT_URL", None) or None,
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
        config=Config(
            region_name=getattr(settings, "AWS_S3_REGION_NAME", None) or None,
            signature_version=getattr(settings, "AWS_S3_SIGNATURE_VERSION", None) or "s3v4",
        ),
    )


def create_presigned_url(bucket_name, object_name, expiration=3600):
    """Generate a presigned URL to share an S3 object

    :param bucket_name: string
    :param object_name: string
    :param expiration: Time in seconds for the presigned URL to remain valid
    :return: Presigned URL as string. If error, returns None.
    """
    try:
        return s3_client().generate_presigned_url(
            "get_object",
            Params={"Bucket": bucket_name, "Key": object_name},
            ExpiresIn=expiration,
        )
    except ClientError as e:
        logging.error(e)
        return None


def delete_file_from_s3(bucket_name, file_key):
    try:
        response = s3_client().delete_object(Bucket=bucket_name, Key=file_key)
        logging.info("File %s deleted from bucket %s.", file_key, bucket_name)
        return response
    except Exception as e:
        logging.error("Error deleting file %s: %s", file_key, e)
