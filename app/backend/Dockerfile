FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.8.15 /uv /bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY . .
RUN uv sync --frozen --no-dev && chmod +x entrypoint.sh

ARG BUILD_SHA=local
ARG BUILD_EM=""
ENV LAB_BUILD_SHA=$BUILD_SHA \
    LAB_BUILD_EM=$BUILD_EM

EXPOSE 8000
CMD ["./entrypoint.sh"]
