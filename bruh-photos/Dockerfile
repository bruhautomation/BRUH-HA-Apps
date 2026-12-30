# Default base: Supervisor 2026.04.0+ no longer reads build.yaml or passes
# BUILD_FROM, so the default must stand on its own.
ARG BUILD_FROM=ghcr.io/home-assistant/base:3.24
ARG ADDON_VERSION=dev
FROM ${BUILD_FROM}

ARG ADDON_VERSION
ENV ADDON_VERSION=${ADDON_VERSION} \
    LANG=C.UTF-8 \
    PHOTOS_HOME=/opt/bruh-photos

# Python and aiohttp for the panel and the downloads, and Pillow for the small
# pictures the panel shows. No Google or Apple library: panel/sources.py reads
# an album's public page.
RUN apk add --no-cache \
    bash \
    curl \
    jq \
    coreutils \
    tzdata \
    python3 \
    py3-aiohttp \
    py3-pillow \
    py3-yaml

RUN mkdir -p /opt/bruh-photos/panel /opt/bruh-photos/custom_components /data

WORKDIR /opt/bruh-photos

COPY run.sh /run.sh
COPY panel/ /opt/bruh-photos/panel/
COPY custom_components/ /opt/bruh-photos/custom_components/
COPY config.yaml /opt/bruh-photos/config.yaml
# The panel's version number opens it.
COPY CHANGELOG.md /opt/bruh-photos/CHANGELOG.md

RUN chmod +x /run.sh

# run.sh is the entrypoint, run by bashio directly (Task Manager's pattern):
# the Supervisor's token reaches it as an ordinary environment variable, and
# config.yaml's `init: false` keeps Docker from putting tini in front of it.
ENTRYPOINT ["/run.sh"]
CMD []
