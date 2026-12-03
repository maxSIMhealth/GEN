#!/bin/sh
# Local development startup for the "gen" compose service.
# Prepares the local S3 bucket, applies migrations and uploads static files,
# then runs the given command (default: gunicorn with auto-reload).
# Production does NOT use this script (see the Dockerfile CMD).
set -e

python /gen/scripts/s3_init_local.py
python manage.py migrate --noinput
echo "collectstatic (first run uploads all files and can take a minute)..."
python manage.py collectstatic --noinput -v 0

if [ "$#" -gt 0 ]; then
    exec "$@"
fi

exec gunicorn GEN.asgi:application \
    --bind :8000 \
    --workers 2 \
    --worker-class uvicorn_worker.UvicornWorker \
    --worker-tmp-dir /dev/shm \
    --timeout 1000 \
    --log-level info \
    --reload
