#!/bin/bash
set -euo pipefail

BASE_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$BASE_DIR"
bash "$BASE_DIR/ensure-docker.sh"

set -a
. "$BASE_DIR/.env"
set +a

echo "[backup] Verificando contenedores..."
docker compose -f docker-compose.prod.yml ps

BACKUP_DIR="$BASE_DIR/backups"
mkdir -p "$BACKUP_DIR"

TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
BACKUP_FILE="$BACKUP_DIR/saavedra_colors_${TIMESTAMP}.dump"
ARCHIVE_FILE="$BACKUP_FILE.gz"

docker compose -f docker-compose.prod.yml exec -T db pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc > "$BACKUP_FILE"
gzip -f "$BACKUP_FILE"
find "$BACKUP_DIR" -type f -name "saavedra_colors_*.dump.gz" -mtime +7 -delete

echo "[backup] Backup generado: $ARCHIVE_FILE"
