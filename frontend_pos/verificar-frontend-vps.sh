#!/bin/sh
set -eu

[ "$#" -eq 1 ] || { echo "Uso: $0 IMAGEN_FRONTEND" >&2; exit 2; }
config="$(docker run --rm --pull never --network none --entrypoint cat "$1" /etc/nginx/conf.d/default.conf)"
if ! printf '%s\n' "$config" | grep -Fq 'server ferreteria_union_backend:8000 resolve;' ||
   [ "$(printf '%s\n' "$config" | grep -Fc 'proxy_pass http://app_api;')" -ne 4 ] ||
   printf '%s\n' "$config" | grep -Fq 'proxy_pass http://backend:8000;'; then
  echo "La imagen del frontend no apunta exclusivamente a ferreteria_union_backend. Revisa la configuración antes de continuar." >&2
  exit 1
fi
