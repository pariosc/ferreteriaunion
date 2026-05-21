#!/bin/bash
set -e

if [ ! -f saavedra-pos-images.tar ]; then
  echo "No se encontro saavedra-pos-images.tar en el directorio actual"
  exit 1
fi

docker load -i saavedra-pos-images.tar
