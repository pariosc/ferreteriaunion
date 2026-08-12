#!/bin/bash
set -euo pipefail

cd /opt/saavedra-pos

set -a
source .env
set +a

BACKUP_DIR="/opt/saavedra-pos/backups"
mkdir -p "$BACKUP_DIR"

TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
BACKUP_FILE="$BACKUP_DIR/saavedra_colors_${TIMESTAMP}.dump"
ARCHIVE_FILE="$BACKUP_FILE.gz"

echo "[backup] Generando respaldo: $BACKUP_FILE"

docker compose -f docker-compose.prod.yml exec -T db \
  pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc \
  > "$BACKUP_FILE"

gzip -f "$BACKUP_FILE"

echo "[backup] Respaldo comprimido: $ARCHIVE_FILE"

# Eliminar respaldos de más de 7 días
find "$BACKUP_DIR" -type f -name "saavedra_colors_*.dump.gz" -mtime +7 -delete

echo "[backup] Limpieza completada"
