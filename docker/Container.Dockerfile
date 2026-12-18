FROM metacubex/mihomo:v1.19.34 AS proxy
FROM python:3.12
ARG PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
WORKDIR /app
COPY pyproject.toml README.md LICENSE THIRD_PARTY_NOTICES.md ./
COPY LICENSES ./LICENSES
LABEL org.opencontainers.image.source="https://github.com/xiumueye/tg-signer-panel" \
    org.opencontainers.image.licenses="GPL-3.0-only"
COPY tg_signer ./tg_signer
RUN pip install --no-cache-dir --index-url "${PIP_INDEX_URL}" ".[gui]" "nicegui==4.1.0"
COPY --from=proxy /mihomo /usr/local/bin/mihomo
COPY runtime-config ./runtime-config
COPY docker/init_data.py docker/run_container.py ./docker/
ENV TG_SIGNER_WORKDIR=/data TG_SIGNER_LOG_DIR=/app/logs TZ=Asia/Shanghai PYTHONUNBUFFERED=1
ENV TG_SIGNER_RUNNER=/app/runtime-config/run_hourly.py
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=10s --start-period=45s --retries=3 CMD ["python", "/app/docker/run_container.py", "--healthcheck"]
CMD ["python", "/app/docker/run_container.py"]
