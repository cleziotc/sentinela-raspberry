#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
tag="v$(cat VERSION)"
[[ $tag =~ ^v[0-9]+\.[0-9]+\.[0-9]+(-alpha\.[0-9]+)?$ ]]
mkdir -p dist
artifact="sentinela-raspberry-$tag.tar.gz"
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
install -m 644 VERSION appliance.py monitor.py usb_radio.py painel.html admin.html presets.json "$stage/"
python3 -I scripts/bundle.py "$stage"
tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner -czf "dist/$artifact" -C "$stage" VERSION appliance.py monitor.py radio.py usb_radio.py painel.html admin.html presets.json
(cd dist && sha256sum "$artifact" > "$artifact.sha256")
