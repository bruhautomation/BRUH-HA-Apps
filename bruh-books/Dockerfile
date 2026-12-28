# Default base: Supervisor 2026.04.0+ no longer reads build.yaml or passes
# BUILD_FROM, so the default must stand on its own.
ARG BUILD_FROM=ghcr.io/home-assistant/base:3.24
ARG ADDON_VERSION=dev
FROM ${BUILD_FROM}

ARG ADDON_VERSION
ENV ADDON_VERSION=${ADDON_VERSION} \
    LANG=C.UTF-8 \
    BOOKS_HOME=/opt/bruh-books

# What turns a dropped file into a book:
#   ffmpeg         a video is made playable on every tablet (faststart, or
#                  re-encoded when its codec is not one Safari plays), its
#                  cover is a frame of it, and its page turns are found in
#                  small grey frames of it, as is the painting inside its frame
#                  (panel/pagebreaks.py and pictureframe.py, with numpy)
#   poppler-utils  a PDF's pages are drawn (pdftoppm) and its words located
#                  (pdftotext -bbox), so a held finger can have one read out
#   pillow         covers and page pictures are resized and re-saved
#   markdown       a Markdown manuscript becomes chapters
RUN apk add --no-cache \
    bash \
    curl \
    tzdata \
    python3 \
    py3-aiohttp \
    py3-numpy \
    py3-pillow \
    py3-markdown \
    py3-yaml \
    ffmpeg \
    poppler-utils

RUN mkdir -p /opt/bruh-books/panel /data

WORKDIR /opt/bruh-books

COPY run.sh /run.sh
COPY panel/ /opt/bruh-books/panel/
COPY config.yaml /opt/bruh-books/config.yaml
# The panel's version number opens it.
COPY CHANGELOG.md /opt/bruh-books/CHANGELOG.md

RUN chmod +x /run.sh

# run.sh is the entrypoint, run by bashio directly: config.yaml's
# `init: false` keeps Docker from putting tini in front of it.
ENTRYPOINT ["/run.sh"]
CMD []
