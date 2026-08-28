# Despliegue con Tailscale

Esta opcion es recomendada si el POS sera usado por pocos usuarios internos y no quieres pagar dominio ni exponer el sistema a internet publico.

## Arquitectura Recomendada

```text
Usuarios autorizados
  -> Tailscale
  -> Tailscale Serve HTTPS
  -> Frontend Nginx local https://127.0.0.1:4300
  -> Backend interno Docker :8000
  -> PostgreSQL interno Docker
```

El backend y PostgreSQL no se publican a internet. El frontend queda escuchando solo en localhost y Tailscale lo publica dentro del tailnet con HTTPS.

## Variables `.env`

En `backend_pos/deploy/windows-wsl/.env` usar:

```env
FRONTEND_HTTPS_HOST_PORT=4300
ALLOWED_ORIGINS=https://NOMBRE-MAQUINA.TAILNET.ts.net
```

Reemplaza `NOMBRE-MAQUINA.TAILNET.ts.net` por el nombre MagicDNS real de Tailscale.

Si no usas `tailscale serve` y entras por HTTP directo a la IP Tailscale, usa:

```env
FRONTEND_HTTPS_HOST_PORT=4300
ALLOWED_ORIGINS=http://100.x.x.x
```

## Pasos

1. Instalar Tailscale en el servidor.
2. Iniciar sesion:

```bash
sudo tailscale up
```

3. Activar MagicDNS en el panel de Tailscale.
4. Configurar `.env` con `FRONTEND_HTTPS_HOST_PORT=4300`.
5. Levantar el POS:

```bash
docker compose -f backend_pos/deploy/windows-wsl/docker-compose.prod.yml up -d
```

6. Publicar el frontend con Tailscale Serve:

```bash
sudo tailscale serve --https=443 https+insecure://127.0.0.1:4300
```

7. Entrar desde un dispositivo autorizado por Tailscale:

```text
https://NOMBRE-MAQUINA.TAILNET.ts.net
```

## Seguridad

- No abrir puertos publicos del backend ni de PostgreSQL.
- Mantener `FRONTEND_HTTPS_HOST_PORT=4300` si usas `tailscale serve`.
- Agregar solo usuarios/dispositivos confiables al tailnet.
- Rotar `POSTGRES_PASSWORD` y `SECRET_KEY` antes de produccion.
- Mantener backups en `/app/backups`.
- Para guardar en un flash en Windows/WSL, se puede habilitar `/mnt` y pegar rutas como `/mnt/e/RespaldosPOS` en la app.
- Mantener `ENABLE_DB_RESTORE=false`; activarlo solo durante una restauracion controlada y volverlo a apagar.

## Verificacion

En el servidor:

```bash
docker compose -f backend_pos/deploy/windows-wsl/docker-compose.prod.yml ps
sudo tailscale serve status
```

Desde un equipo autorizado:

```text
https://NOMBRE-MAQUINA.TAILNET.ts.net
```

Si la app carga pero no inicia sesion, revisar que `ALLOWED_ORIGINS` coincida exactamente con la URL del navegador.
