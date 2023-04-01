FROM python:3.12-slim
RUN pip install --no-cache-dir "uv==0.5.14"
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN uv sync --locked --no-dev && useradd --create-home astrovault \
    && mkdir -p /data && chown astrovault /data
USER astrovault
ENV ASTROVAULT_DB=/data/astrovault.db PATH="/app/.venv/bin:$PATH"
VOLUME /data
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD astrovault health || exit 1
ENTRYPOINT ["astrovault"]
CMD ["health"]
