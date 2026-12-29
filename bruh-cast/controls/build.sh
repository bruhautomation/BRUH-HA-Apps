#!/bin/sh
# The program for each kind of TECHO5 device, into dist/. The image runs this; so can you.
set -eu
cd "$(dirname "$0")"
mkdir -p dist
version=$(cat VERSION)
for arch in arm arm64; do
    GOOS=linux GOARCH=$arch GOARM=7 CGO_ENABLED=0 go build -trimpath \
        -ldflags "-s -w -X main.Version=$version" -o "dist/roomcontrols-$arch" ./cmd/roomcontrols
done
# And the same drawing for the machine this app is on, which has no screen: it makes pictures.
CGO_ENABLED=0 go build -trimpath -ldflags "-s -w" -o dist/drawroom ./cmd/drawroom
cp VERSION dist/VERSION
