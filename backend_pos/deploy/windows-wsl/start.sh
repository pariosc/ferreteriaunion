#!/bin/bash
set -e

cd /opt/saavedra-pos
docker compose -f docker-compose.prod.yml up -d
