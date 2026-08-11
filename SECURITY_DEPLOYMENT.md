## Checklist de Seguridad Para Produccion

Antes de subir a la nube o entregar una instalacion:

- Rotar `POSTGRES_PASSWORD` y actualizarlo solo en el entorno del servidor.
- Rotar `SECRET_KEY` con un valor aleatorio largo; al cambiarlo se invalidan tokens existentes.
- Rotar `WHATSAPP_ACCESS_TOKEN` si fue usado en desarrollo o compartido.
- Confirmar que archivos `.env` reales no se suben al repositorio ni a imagenes Docker.
- Usar `backend_pos/deploy/windows-wsl/docker-compose.prod.yml` o una variante donde el backend no publique `8000` al exterior.
- Exponer publicamente solo el proxy/frontend con HTTPS.
- Mantener la base de datos y pgAdmin sin exposicion publica directa.
- Configurar `ALLOWED_ORIGINS` con solo el dominio HTTPS real del POS.
- Para pocos usuarios internos, preferir Tailscale y seguir `backend_pos/deploy/TAILSCALE.md`.
- Mantener `ENABLE_DB_RESTORE=false`; activarlo solo durante restauraciones controladas.
- Para uso simple con USB en Windows/WSL, usar `BACKUP_ALLOWED_ROOTS=/app/backups,/mnt` y pegar rutas como `/mnt/e/RespaldosPOS` en la app.
- Para un modo mas cerrado, mantener `BACKUP_ALLOWED_ROOTS=/app/backups` y montar el USB como `/app/backups/usb` con `BACKUP_USB_HOST_PATH`.
- Mantener activos los headers de seguridad del `frontend_pos/nginx.conf`.
- Si se termina TLS fuera de Nginx, habilitar HSTS en el proxy publico cuando el dominio ya funcione por HTTPS.
- Seguir la prueba operativa completa de `DEPLOYMENT_CHECKLIST.md` antes de cerrar la entrega.

Comandos utiles:

```bash
git ls-files -- "*.env" "**/.env" "**/.env.*"
```

Solo deben aparecer archivos de ejemplo, nunca `.env` reales.
