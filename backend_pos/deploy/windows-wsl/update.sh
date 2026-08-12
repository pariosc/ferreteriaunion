#!/bin/bash
set -e

cd /opt/saavedra-pos
docker compose -f docker-compose.prod.yml down
docker compose -f docker-compose.prod.yml up -d db
docker compose -f docker-compose.prod.yml run --rm backend alembic upgrade head
docker compose -f docker-compose.prod.yml up -d
