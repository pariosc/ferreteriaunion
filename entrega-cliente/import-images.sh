#!/bin/bash
set -e

BASE_DIR="$(cd "$(dirname "$0")" && pwd)"
IMAGE_TAR="$BASE_DIR/saavedra-pos-images.tar"

if [ ! -f "$IMAGE_TAR" ]; then
  echo "No se encontro saavedra-pos-images.tar en $BASE_DIR"
  exit 1
fi

docker load -i "$IMAGE_TAR"
