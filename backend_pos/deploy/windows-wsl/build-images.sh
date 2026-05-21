#!/bin/bash
set -e

ROOT_DIR="$(cd "$(dirname "$0")/../../.." && pwd)"

docker build -t saavedra-pos-backend:latest "$ROOT_DIR/backend_pos"
docker build -t saavedra-pos-frontend:latest "$ROOT_DIR/frontend_pos"

echo "Imagenes listas:"
echo "- saavedra-pos-backend:latest"
echo "- saavedra-pos-frontend:latest"
