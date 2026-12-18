FROM python:3.12
ARG PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
WORKDIR /app
COPY pyproject.toml README.md LICENSE THIRD_PARTY_NOTICES.md ./
COPY LICENSES ./LICENSES
COPY tg_signer ./tg_signer
RUN pip install --no-cache-dir --index-url "${PIP_INDEX_URL}" ".[gui]" "nicegui==4.1.0"
COPY runtime-config ./runtime-config
COPY docker/init_data.py ./docker/init_data.py
ENV TG_SIGNER_WORKDIR=/data TG_SIGNER_LOG_DIR=/app/logs TZ=Asia/Shanghai PYTHONUNBUFFERED=1
ENV TG_SIGNER_RUNNER=/app/runtime-config/run_hourly.py
CMD ["tg-signer", "--workdir", "/data", "webgui", "--host", "0.0.0.0", "--port", "8080"]
