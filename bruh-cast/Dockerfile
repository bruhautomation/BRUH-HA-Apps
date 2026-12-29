# Default base: Supervisor 2026.04.0+ no longer reads build.yaml or passes
# BUILD_FROM, so the default must stand on its own.
ARG BUILD_FROM=ghcr.io/home-assistant/base:3.24
ARG ADDON_VERSION=dev

# The room controls: a program for TECHO5 devices, which are arm whatever this
# machine is, so nothing here runs it.
FROM golang:1.27-alpine AS controls
COPY controls/ /src/
RUN /src/build.sh

FROM ${BUILD_FROM}

ARG ADDON_VERSION
# CAST_CHROME is the browser itself, not the script in front of it: the
# script adds flags of its own.
ENV ADDON_VERSION=${ADDON_VERSION} \
    LANG=C.UTF-8 \
    CAST_HOME=/opt/bruh-cast \
    CAST_CHROME=/usr/lib/chromium/chromium

# Chromium draws the dashboards, headless. numpy and Pillow compare one
# picture with the next and pack what changed. cryptography is the channel an
# Echo Show speaks (panel/noise.py). The fonts are for names and emoji Home
# Assistant's own font has no letters for.
RUN apk add --no-cache \
    bash \
    curl \
    jq \
    coreutils \
    tzdata \
    python3 \
    py3-aiohttp \
    py3-cryptography \
    py3-numpy \
    py3-pillow \
    py3-yaml \
    chromium \
    font-noto \
    font-noto-emoji

# Pages run as this user, which owns nothing and can read no secret.
RUN addgroup -S cast && adduser -S -D -H -h /nonexistent -s /sbin/nologin -G cast cast

RUN mkdir -p /opt/bruh-cast/panel /opt/bruh-cast/custom_components /data

WORKDIR /opt/bruh-cast

COPY run.sh /run.sh
COPY panel/ /opt/bruh-cast/panel/
COPY --from=controls /src/dist/ /opt/bruh-cast/controls/dist/
COPY custom_components/ /opt/bruh-cast/custom_components/
COPY config.yaml /opt/bruh-cast/config.yaml
# The panel's version number opens it.
COPY CHANGELOG.md /opt/bruh-cast/CHANGELOG.md

RUN chmod +x /run.sh

# run.sh is the entrypoint, run by bashio directly (Task Manager's pattern):
# the Supervisor's token reaches it as an ordinary environment variable, and
# config.yaml's `init: false` keeps Docker from putting tini in front of it.
ENTRYPOINT ["/run.sh"]
CMD []
