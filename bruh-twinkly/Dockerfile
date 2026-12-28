# Default base: Supervisor 2026.04.0+ no longer reads build.yaml or passes
# BUILD_FROM, so the default must stand on its own.
ARG BUILD_FROM=ghcr.io/home-assistant/base:3.24
ARG ADDON_VERSION=dev
FROM ${BUILD_FROM}

ARG ADDON_VERSION
ENV ADDON_VERSION=${ADDON_VERSION} \
    LANG=C.UTF-8 \
    TWINKLY_HOME=/opt/bruh-twinkly

# Python, aiohttp for the panel and the lights' HTTP API, and numpy for the
# effect engine: a look is rendered as a whole array of frames (a 400-bulb,
# 600-frame loop is 720 KB), which numpy does in tens of milliseconds and
# plain Python in seconds. No Twinkly library: the client is panel/twinkly.py.
RUN apk add --no-cache \
    bash \
    curl \
    jq \
    coreutils \
    tzdata \
    python3 \
    py3-aiohttp \
    py3-numpy \
    py3-yaml

RUN mkdir -p /opt/bruh-twinkly/panel /opt/bruh-twinkly/custom_components /data

WORKDIR /opt/bruh-twinkly

COPY run.sh /run.sh
COPY panel/ /opt/bruh-twinkly/panel/
COPY custom_components/ /opt/bruh-twinkly/custom_components/
COPY config.yaml /opt/bruh-twinkly/config.yaml
# The panel's version number opens it.
COPY CHANGELOG.md /opt/bruh-twinkly/CHANGELOG.md

RUN chmod +x /run.sh

# run.sh is the entrypoint, run by bashio directly (Task Manager's pattern):
# the Supervisor's token reaches it as an ordinary environment variable, and
# config.yaml's `init: false` keeps Docker from putting tini in front of it.
ENTRYPOINT ["/run.sh"]
CMD []
