FROM python:3.13-slim AS build
RUN apt-get update && apt-get install -y --no-install-recommends build-essential pkg-config default-libmysqlclient-dev \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
# Exact versions with their hashes, so a build next year installs the same code.
COPY requirements.lock .
RUN pip wheel --no-cache-dir --require-hashes --wheel-dir /wheels -r requirements.lock

FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends libmariadb3 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home app
WORKDIR /app
COPY --from=build /wheels /wheels
RUN pip install --no-cache-dir /wheels/* && rm -rf /wheels
COPY --chown=app:app . .
RUN DJANGO_SECRET_KEY=build-only python manage.py collectstatic --noinput
USER app
# Where the demo keeps its SQLite file (DB_ENGINE=sqlite); /app itself is read-only to this user.
ENV SQLITE_PATH=/home/app/helpdesk.sqlite3
EXPOSE 8000
# Migrates, loads the demo data when HELPDESK_DEMO=true, then serves on $PORT (Render) or 8000.
CMD ["sh", "-c", "python manage.py migrate --noinput && python manage.py setup_roles && if [ \"$HELPDESK_DEMO\" = true ]; then python manage.py seed_demo; fi && exec gunicorn config.wsgi --bind 0.0.0.0:${PORT:-8000} --workers ${WEB_CONCURRENCY:-3} --access-logfile -"]
