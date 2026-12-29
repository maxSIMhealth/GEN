"""
Prepare the LOCAL S3 emulator (SeaweedFS compose service) for GEN:
creates the bucket and lets anonymous users read the static and public-media
prefixes, mirroring production (private media stays signed-URL only).

Only runs against the local emulator: it exits without doing anything when
AWS_S3_ENDPOINT_URL does not point at it, so it can never change the policy
of a real bucket (e.g. when using config/dev-remote.env).
"""

import json
import os
import sys
from urllib.parse import urlparse

import boto3
from botocore.exceptions import ClientError

LOCAL_HOSTS = {"s3.localhost", "s3", "localhost", "127.0.0.1"}

endpoint = os.environ.get("AWS_S3_ENDPOINT_URL", "")
if os.environ.get("USE_S3") != "True" or urlparse(endpoint).hostname not in LOCAL_HOSTS:
    print(f"s3_init_local: skipped (endpoint {endpoint!r} is not the local emulator)")
    sys.exit(0)

bucket = os.environ["AWS_STORAGE_BUCKET_NAME"]
instance = os.environ["GEN_INSTANCE_NAME"]
s3 = boto3.client(
    "s3",
    endpoint_url=endpoint,
    aws_access_key_id=os.environ["AWS_ACCESS_KEY_ID"],
    aws_secret_access_key=os.environ["AWS_SECRET_ACCESS_KEY"],
    region_name=os.environ.get("AWS_S3_REGION_NAME") or "us-east-1",
)

try:
    s3.head_bucket(Bucket=bucket)
except ClientError:
    s3.create_bucket(Bucket=bucket)
    print(f"s3_init_local: created bucket {bucket}")

policy = {
    "Version": "2012-10-17",
    "Statement": [
        {
            "Sid": "PublicReadStaticAndPublicMedia",
            "Effect": "Allow",
            "Principal": "*",
            "Action": ["s3:GetObject"],
            "Resource": [
                f"arn:aws:s3:::{bucket}/{instance}/static/*",
                f"arn:aws:s3:::{bucket}/{instance}/media/public/*",
            ],
        }
    ],
}
s3.put_bucket_policy(Bucket=bucket, Policy=json.dumps(policy))
print(f"s3_init_local: bucket {bucket} ready (public read: {instance}/static, {instance}/media/public)")
