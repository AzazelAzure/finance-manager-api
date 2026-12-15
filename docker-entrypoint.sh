#!/bin/sh
set -eu

# Migrations are an explicit release step (`manage.py migrate` as a one-off),
# so two colors starting together never race on the schema. Local dev
# compose sets RUN_MIGRATIONS=1 and DJANGO_SERVER=runserver.
if [ "${RUN_MIGRATIONS:-0}" = "1" ]; then
    python manage.py migrate --noinput
fi

if [ "${DJANGO_SERVER:-gunicorn}" = "runserver" ]; then
    exec python manage.py runserver 0.0.0.0:"${PORT:-8000}"
fi

exec gunicorn finance_api.wsgi:application \
    --bind 0.0.0.0:"${PORT:-8000}" \
    --workers "${GUNICORN_WORKERS:-3}" \
    --timeout 60 \
    --access-logfile -
