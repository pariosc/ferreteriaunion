#!/bin/bash
set -euo pipefail

if docker info >/dev/null 2>&1; then
  exit 0
fi

if command -v systemctl >/dev/null 2>&1; then
  sudo -n systemctl start docker >/dev/null 2>&1 || true
fi

if ! docker info >/dev/null 2>&1 && command -v service >/dev/null 2>&1; then
  sudo -n service docker start >/dev/null 2>&1 || true
fi

if ! docker info >/dev/null 2>&1; then
  echo "Docker no esta activo dentro de WSL."
  echo "Activa systemd y habilita docker con:"
  echo "  sudo systemctl enable docker"
  exit 1
fi
