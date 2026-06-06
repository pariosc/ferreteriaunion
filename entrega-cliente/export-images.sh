#!/bin/bash
set -e

BASE_DIR="$(cd "$(dirname "$0")" && pwd)"
docker save saavedra-pos-backend:latest saavedra-pos-frontend:latest postgres:17-alpine -o "$BASE_DIR/saavedra-pos-images.tar"
echo "Archivo generado: $BASE_DIR/saavedra-pos-images.tar"
