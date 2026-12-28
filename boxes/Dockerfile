# Default base: Supervisor 2026.04.0+ no longer reads build.yaml or passes
# BUILD_FROM, so the default must stand on its own.
ARG BUILD_FROM=ghcr.io/home-assistant/base:3.24
ARG ADDON_VERSION=dev
FROM ${BUILD_FROM}

ARG ADDON_VERSION
ENV ADDON_VERSION=${ADDON_VERSION} \
    LANG=C.UTF-8 \
    BOXES_HOME=/opt/boxes

# Python with its own sqlite3, and aiohttp for the page. tzdata because a
# due date is a day in the house's time zone.
RUN apk add --no-cache \
    bash \
    curl \
    jq \
    coreutils \
    tzdata \
    python3 \
    py3-aiohttp \
    py3-yaml

RUN mkdir -p /opt/boxes/panel /opt/boxes/custom_components /data

WORKDIR /opt/boxes

COPY run.sh /run.sh
COPY panel/ /opt/boxes/panel/
COPY custom_components/ /opt/boxes/custom_components/
COPY config.yaml /opt/boxes/config.yaml
# The panel's version number opens it.
COPY CHANGELOG.md /opt/boxes/CHANGELOG.md

RUN chmod +x /run.sh

# run.sh is the entrypoint, run by bashio directly: the Supervisor's token
# reaches it as an ordinary environment variable, and config.yaml's
# `init: false` keeps Docker from putting tini in front of it.
ENTRYPOINT ["/run.sh"]
CMD []
