#!/bin/bash
set -euo pipefail

cd /opt/saavedra-pos

set -a
source .env
set +a

BACKUP_DIR="/opt/saavedra-pos/backups"
WINDOWS_BACKUP_DIR="/mnt/c/RespaldosPOS"

mkdir -p "$BACKUP_DIR"
mkdir -p "$WINDOWS_BACKUP_DIR"

TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
BACKUP_FILE="$BACKUP_DIR/saavedra_colors_${TIMESTAMP}.dump"
ARCHIVE_FILE="$BACKUP_FILE.gz"

echo "[backup] Generando respaldo: $BACKUP_FILE"

docker compose -f docker-compose.prod.yml exec -T db \
  pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc \
  > "$BACKUP_FILE"

gzip -f "$BACKUP_FILE"

cp "$ARCHIVE_FILE" "$WINDOWS_BACKUP_DIR/"

echo "[backup] Respaldo copiado a Windows: $WINDOWS_BACKUP_DIR"

# Eliminar respaldos Linux de más de 7 días
find "$BACKUP_DIR" -type f -name "saavedra_colors_*.dump.gz" -mtime +7 -delete

# Eliminar respaldos Windows de más de 14 días
find "$WINDOWS_BACKUP_DIR" -type f -name "saavedra_colors_*.dump.gz" -mtime +14 -delete

echo "[backup] Limpieza completada"
