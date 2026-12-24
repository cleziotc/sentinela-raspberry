#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
tag="v$(cat VERSION)"
[[ $tag =~ ^v[0-9]+\.[0-9]+\.[0-9]+(-alpha\.[0-9]+)?$ ]]
mkdir -p dist
artifact="sentinela-raspberry-$tag.tar.gz"
tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner -czf "dist/$artifact" VERSION appliance.py monitor.py radio.py usb_radio.py painel.html admin.html presets.json
(cd dist && sha256sum "$artifact" > "$artifact.sha256")
