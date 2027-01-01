FROM python:3.15-slim-bookworm AS builder
RUN pip install --no-cache-dir uv
WORKDIR /srv
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --no-python-downloads

FROM python:3.15-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends fonts-noto-color-emoji fonts-noto-cjk fonts-dejavu-core ca-certificates \
    && rm -rf /var/lib/apt/lists/* && useradd --no-create-home --uid 10051 bot
ENV PATH="/srv/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
COPY --from=builder /srv/.venv /srv/.venv
# Source files may have been created with umask 077. Keep the runtime user read-only.
COPY --chmod=u=rwX,go=rX app ./app
COPY --chmod=0444 LICENSE NOTICE.md ASSETS.txt ./
USER bot
EXPOSE 8080
CMD ["python","-m","app"]
