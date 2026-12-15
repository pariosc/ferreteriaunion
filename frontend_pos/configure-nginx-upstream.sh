#!/bin/sh
set -eu

config=/etc/nginx/conf.d/default.conf
target=${1:-}
[ -n "$target" ] || exit 0

case "$target" in
  backend:8000|*:8000:*|*[!a-z0-9_:-]*)
    echo "API_UPSTREAM debe identificar exclusivamente al backend del VPS." >&2
    exit 1
    ;;
  *:8000)
    host=${target%:8000}
    case "$host" in
      ''|*:*) exit 1 ;;
    esac
    ;;
  *) exit 1 ;;
esac

expected='proxy_pass http://backend:8000;'
[ "$(grep -Fc "$expected" "$config")" -eq 4 ] || {
  echo "Se esperaban cuatro rutas de Nginx al backend." >&2
  exit 1
}

{
  printf 'upstream app_api {\n'
  printf '    zone app_api 64k;\n'
  printf '    resolver 127.0.0.11 valid=10s ipv6=off;\n'
  printf '    resolver_timeout 3s;\n'
  printf '    server %s resolve;\n' "$target"
  printf '}\n\n'
  sed 's|proxy_pass http://backend:8000;|proxy_pass http://app_api;|g' "$config"
} > "$config.new"
mv "$config.new" "$config"
