FROM python:3.15-slim-bookworm

COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv

USER root

ENV PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONFAULTHANDLER=1 \
    PYTHONHASHSEED=random \
    DJANGO_SETTINGS_MODULE=config.settings \
    UV_PYTHON_DOWNLOADS=never \
    PATH="/undine/.venv/bin:$PATH"

COPY --chown=root:root --chmod=777 . /undine/
WORKDIR /undine

# Install from "uv.lock", like the other CI jobs, so that this job tests the same versions.
RUN uv sync --locked --no-default-groups --extra federation-tracing --no-editable --python /usr/local/bin/python

WORKDIR /undine/tests/test_federation/compatibility

EXPOSE 4001

CMD ["python", "manage.py", "runserver", "0.0.0.0:4001"]
