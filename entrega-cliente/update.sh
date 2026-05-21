#!/bin/bash
set -e

cd /opt/saavedra-pos
bash /opt/saavedra-pos/ensure-docker.sh
docker compose -f docker-compose.prod.yml down
docker compose -f docker-compose.prod.yml up -d
docker compose -f docker-compose.prod.yml exec backend alembic upgrade head
