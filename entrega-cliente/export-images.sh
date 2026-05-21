#!/bin/bash
set -e

docker save saavedra-pos-backend:latest saavedra-pos-frontend:latest postgres:17-alpine -o saavedra-pos-images.tar
echo "Archivo generado: saavedra-pos-images.tar"
