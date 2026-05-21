# Checklist Final de Instalacion - Cliente Windows + WSL

## Antes de ir al cliente

- [ ] Probar `bash build-images.sh`
- [ ] Probar `bash export-images.sh`
- [ ] Tener `saavedra-pos-images.tar`
- [ ] Tener `.env` listo para el cliente
- [ ] Editar estos archivos y reemplazar `Ubuntu` / `TU_USUARIO`:
  - [ ] `start-pos.bat`
  - [ ] `update-pos.bat`
  - [ ] `run-backup.bat`
  - [ ] `run-backup-to-windows.bat`

## En la PC del cliente

### WSL
- [ ] `wsl --status` funciona
- [ ] Ubuntu instalado
- [ ] Docker dentro de WSL funciona: `docker --version`
- [ ] Docker Compose funciona: `docker compose version`

### Copia de archivos
- [ ] Crear `/opt/saavedra-pos`
- [ ] Copiar contenido del paquete a `/opt/saavedra-pos`
- [ ] Copiar `saavedra-pos-images.tar`
- [ ] Crear `.env` a partir de `.env.example`

### Carga y arranque
- [ ] Ejecutar `bash import-images.sh`
- [ ] Ejecutar `bash start.sh`
- [ ] Ejecutar `bash migrate.sh`
- [ ] Verificar `docker compose -f docker-compose.prod.yml ps`

## Pruebas funcionales

- [ ] Abrir `http://localhost`
- [ ] Login exitoso
- [ ] POS abre correctamente
- [ ] Inventario abre correctamente
- [ ] WebSocket conecta
- [ ] Backup manual desde la app funciona
- [ ] Restore manual desde la app funciona

## Pruebas de red local

- [ ] Obtener IP de la PC
- [ ] Abrir desde otro dispositivo `http://IP_DE_LA_PC`
- [ ] Login desde otro dispositivo funciona

## Automatizacion

### Task Scheduler - Sistema
- [ ] Crear tarea `Saavedra POS - Iniciar Sistema`
- [ ] Programa: `start-pos.bat`
- [ ] Trigger: `At log on`
- [ ] Probar manualmente la tarea

### Task Scheduler - Backup
- [ ] Crear tarea `Saavedra POS - Backup Diario`
- [ ] Programa: `run-backup-to-windows.bat`
- [ ] Trigger: diario 20:00
- [ ] Probar manualmente la tarea

## Verificaciones finales

- [ ] Reiniciar Windows
- [ ] Confirmar que el sistema arranca solo
- [ ] Confirmar que `http://localhost` responde
- [ ] Confirmar que existe carpeta `C:\RespaldosPOS`
- [ ] Confirmar que se puede generar un backup automatico

## Entrega al cliente

- [ ] Explicar URL de acceso
- [ ] Explicar backup manual desde la app
- [ ] Explicar que no debe apagar mal la PC
- [ ] Explicar a quien llamar si falla el arranque
