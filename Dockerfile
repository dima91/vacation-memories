# syntax=docker/dockerfile:1
ARG PYTHON_IMAGE=python:3.12-slim-bookworm
ARG NODE_IMAGE=node:24.20.0-bookworm-slim
ARG PLAYWRIGHT_IMAGE=mcr.microsoft.com/playwright:v1.65.1-noble
# An old glibc on purpose: a PyInstaller binary runs only on a glibc at least as new as the one it was built on.
ARG LAUNCHER_BUILD_IMAGE=python:3.12-slim-bullseye

# The audio classifier (SPEC.md, section 5b): Google's official YAMNet, converted to ONNX in this throwaway stage. The files
# are downloaded once at build time and checked against pinned digests; TensorFlow never reaches the other stages.
# The sources come from a fixed commit, so that a change upstream cannot break the build.
FROM python:3.11-slim-bookworm AS yamnet-model
ARG YAMNET_SOURCE=https://raw.githubusercontent.com/tensorflow/models/2dd332f51fda25f291331af4dca125f5fb9674d6/research/audioset/yamnet
ARG YAMNET_WEIGHTS=https://storage.googleapis.com/audioset/yamnet.h5
RUN pip install --no-cache-dir tensorflow-cpu==2.16.2 tf_keras==2.16.0 tf2onnx==1.16.1 onnx==1.16.2 \
        onnxruntime==1.20.1 numpy==1.26.4 "protobuf<5"
RUN --mount=type=bind,source=scripts/fetch_yamnet.py,target=/fetch.py python /fetch.py /yamnet \
    "${YAMNET_SOURCE}/params.py=925bb1e62461016031f98aea09aeac28975dd516f5747513767de5d1b06b6145" \
    "${YAMNET_SOURCE}/features.py=e6cd53f81d072c7c43be4c7fff2b9dd0c5ccc7d64f2fbcfc85b44013d6d2ed5e" \
    "${YAMNET_SOURCE}/yamnet.py=7ef3df32b7ecb782490b5a04d7581a23cfcf701dbf476bc4d03deefe22cdb040" \
    "${YAMNET_SOURCE}/yamnet_class_map.csv=cdf24d193e196d9e95912a2667051ae203e92a2ba09449218ccb40ef787c6df2" \
    "${YAMNET_WEIGHTS}=13c3308955bbfaef262f175ac9c40e47b134573a93984f009220dd7cc12a1744"
RUN --mount=type=bind,source=scripts/convert_yamnet.py,target=/convert.py python /convert.py /yamnet /yamnet/yamnet.h5 /out

# `docker buildx build --target yamnet-export -o <folder> .` writes the files of the stage, e.g. the reference scores.
FROM scratch AS yamnet-export
COPY --from=yamnet-model /out /

FROM ${PYTHON_IMAGE} AS base
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    LANG=C.UTF-8 \
    HOME=/work \
    XDG_CACHE_HOME=/work/.cache \
    USER=app \
    LOGNAME=app \
    PATH=/opt/venv/bin:$PATH
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*
# Keep this list aligned with the filters checked by `doctor` (zscale and tonemap are optional there).
RUN ffmpeg -hide_banner -encoders 2>/dev/null | grep -q libx264 \
    && ffmpeg -hide_banner -encoders 2>/dev/null | grep -qE '^ A[^ ]* +aac ' \
    && for f in zoompan fps scale boxblur overlay format setsar afade acrossfade anullsrc amultiply amix alimiter; do \
         ffmpeg -hide_banner -filters 2>/dev/null | grep -qE "^ [A-Z.]+ +$f " || { echo "missing FFmpeg filter: $f" >&2; exit 1; }; \
       done
# The audio classifier and its class names (read by analysis/audio_classifier.py, `VACATION_MEMORIES_MODELS` overrides the folder).
COPY --from=yamnet-model /out/yamnet.onnx /out/yamnet_class_map.csv /opt/models/
RUN useradd --uid 10001 --no-create-home --home-dir /work --shell /usr/sbin/nologin app \
    && mkdir /work \
    && chown app:app /work
WORKDIR /

FROM base AS builder
COPY requirements.txt /tmp/requirements.txt
RUN python -m venv /opt/venv \
    && pip install --no-cache-dir -r /tmp/requirements.txt

FROM builder AS dev
COPY requirements-dev.txt /tmp/requirements-dev.txt
RUN pip install --no-cache-dir -r /tmp/requirements-dev.txt
USER app
WORKDIR /src

# The interface (UI-SPEC.md, section 4): React and TypeScript bundled with esbuild. Node lives only in these stages.
FROM ${NODE_IMAGE} AS frontend-deps
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund

FROM frontend-deps AS frontend-build
COPY frontend/ ./
RUN npm run build

# `ui-dev`: the dependencies sit in /node_modules, outside the mounted repository (/src), where Node, tsc and
# esbuild still find them walking up from /src/frontend.
FROM ${NODE_IMAGE} AS ui-dev
COPY frontend/package.json frontend/package-lock.json /deps/
RUN cd /deps && npm ci --ignore-scripts --no-audit --no-fund && mv node_modules /node_modules && cd / && rm -rf /deps
ENV HOME=/tmp
USER node
WORKDIR /src/frontend

# `e2e` (UI-SPEC.md, D14): the browser tests. The Playwright image brings Chromium; the version of `@playwright/test` in
# `frontend/e2e/package.json` must be the image's. Same layout as `ui-dev`: the dependencies sit in /node_modules.
FROM ${PLAYWRIGHT_IMAGE} AS e2e
COPY frontend/e2e/package.json frontend/e2e/package-lock.json /deps/
RUN cd /deps && npm ci --ignore-scripts --no-audit --no-fund && mv node_modules /node_modules && cd / && rm -rf /deps
ENV HOME=/tmp
WORKDIR /src/frontend/e2e

# `launcher-build` (UI-SPEC.md, D15): builds the single-file launcher with PyInstaller. Only the tool is in the image;
# the repository is mounted when it runs (`scripts/build_launcher.py`). Never part of `runtime`.
FROM ${LAUNCHER_BUILD_IMAGE} AS launcher-build
RUN apt-get update \
    && apt-get install -y --no-install-recommends binutils \
    && rm -rf /var/lib/apt/lists/*
COPY requirements-launcher.txt /tmp/requirements-launcher.txt
RUN pip install --no-cache-dir -r /tmp/requirements-launcher.txt && rm /tmp/requirements-launcher.txt
ENV HOME=/tmp \
    PYTHONDONTWRITEBYTECODE=1
WORKDIR /src

# `docs`: builds the documentation site (`mkdocs.yml`, `docs/`) with Zensical. Only the tool is in the image; the
# repository is mounted when it runs. Never part of `runtime`.
FROM ${PYTHON_IMAGE} AS docs
COPY requirements-docs.txt /tmp/requirements-docs.txt
RUN pip install --no-cache-dir -r /tmp/requirements-docs.txt && rm /tmp/requirements-docs.txt
ENV HOME=/tmp \
    PYTHONDONTWRITEBYTECODE=1
WORKDIR /src

FROM base AS runtime
ARG APP_VERSION=dev
LABEL org.opencontainers.image.title="vacation-memories" \
      org.opencontainers.image.description="Creates a memory video from the photos and clips of a vacation, fully local" \
      org.opencontainers.image.version="${APP_VERSION}"
COPY --from=builder /opt/venv /opt/venv
# The image installs nothing at runtime: no package manager.
RUN rm -rf /opt/venv/bin/pip* /opt/venv/lib/python*/site-packages/pip /opt/venv/lib/python*/site-packages/pip-*
COPY vacation_memories /app/vacation_memories
COPY --from=frontend-build /frontend/dist /app/vacation_memories/editor/static
ENV PYTHONPATH=/app \
    IMAGE_VERSION=${APP_VERSION}
USER app
ENTRYPOINT ["python", "-m", "vacation_memories"]
