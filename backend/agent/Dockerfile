FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY --from=ghcr.io/astral-sh/uv:0.13.0 /uv /usr/local/bin/uv

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY . .
ENV PATH="/app/.venv/bin:$PATH"

# 9092: phone audio from Asterisk (AudioSocket, private network only). 8765: browser test calls (WebSocket /ws).
EXPOSE 9092 8765
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('MEDIA_WS_PORT', '8765') + '/healthz')"
# Calls in progress get this long to finish when the container stops (match `stop_grace_period` in compose).
STOPSIGNAL SIGTERM
CMD ["python", "main.py"]
