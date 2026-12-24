FROM node:26-bookworm-slim AS frontend
WORKDIR /build/web
COPY web/package*.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.12-slim-bookworm AS libredwg
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential curl ca-certificates xz-utils pkg-config \
    && rm -rf /var/lib/apt/lists/*
RUN curl -fsSL -o /tmp/libredwg.tar.xz https://github.com/LibreDWG/libredwg/releases/download/0.15/libredwg-0.15.tar.xz \
    && echo "fa24ad4798fcb68ac3432bc6658f037a58d094bde764fa2ca32d86a25266b48d  /tmp/libredwg.tar.xz" | sha256sum -c \
    && tar -xf /tmp/libredwg.tar.xz -C /tmp \
    && cd /tmp/libredwg-0.15 \
    && ./configure --disable-bindings --disable-docs --prefix=/opt/libredwg \
    && make -j"$(nproc)" \
    && make install \
    && rm -rf /tmp/libredwg.tar.xz /tmp/libredwg-0.15

FROM python:3.12-slim-bookworm AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DATA_DIR=/data WEB_DIR=/app/web/dist MODELS_DIR=/data/models \
    OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 HOME=/tmp
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg libreoffice-writer libreoffice-calc libreoffice-impress ghostscript qpdf \
    ocrmypdf tesseract-ocr-por tesseract-ocr-eng libmagic1 libcairo2 fonts-dejavu-core \
    fonts-liberation fontconfig ca-certificates tini util-linux \
    && rm -rf /var/lib/apt/lists/*
COPY --from=libredwg /opt/libredwg /opt/libredwg
ENV PATH="/opt/libredwg/bin:${PATH}" LD_LIBRARY_PATH="/opt/libredwg/lib"
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir --upgrade "pip>=26.2" && pip install --no-cache-dir -r requirements.txt
COPY scripts/download_model.py /app/scripts/download_model.py
RUN python /app/scripts/download_model.py /opt/models
COPY app/ /app/app/
COPY scripts/ /app/scripts/
COPY LICENSE THIRD_PARTY_NOTICES.md /app/
COPY docs/atalhos.md /app/docs/atalhos.md
COPY --from=frontend /build/web/dist /app/web/dist
RUN groupadd -g 10001 everyday && useradd -u 10001 -g everyday -M everyday \
    && mkdir -p /data && chown everyday:everyday /data \
    && chmod -R a+rX /app/app /app/scripts /app/web \
    && chmod a+r /app/LICENSE /app/THIRD_PARTY_NOTICES.md
USER 10001:10001
EXPOSE 8000
ENTRYPOINT ["/usr/bin/tini", "-g", "--"]
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--proxy-headers"]
