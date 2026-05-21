#!/bin/bash
set -e

docker image inspect saavedra-pos-backend:latest >/dev/null 2>&1
docker image inspect saavedra-pos-frontend:latest >/dev/null 2>&1

docker save \
  saavedra-pos-backend:latest \
  saavedra-pos-frontend:latest \
  postgres:17-alpine \
  -o saavedra-pos-images.tar

echo "Archivo generado: saavedra-pos-images.tar"
