#!/bin/bash

# Nombre de la carpeta principal del proyecto
PROJECT_NAME="backend_pos"

echo "🚀 Iniciando la creación de la estructura para $PROJECT_NAME..."

# 1. Crear directorios principales y módulos
mkdir -p $PROJECT_NAME/app/core
mkdir -p $PROJECT_NAME/app/modules/auth
mkdir -p $PROJECT_NAME/app/modules/inventory
mkdir -p $PROJECT_NAME/app/modules/sales
mkdir -p $PROJECT_NAME/app/modules/reports

# 2. Crear archivos en la raíz del backend
touch $PROJECT_NAME/.env
touch $PROJECT_NAME/alembic.ini
touch $PROJECT_NAME/docker-compose.yml
touch $PROJECT_NAME/requirements.txt

# 3. Crear archivos principales de la aplicación
touch $PROJECT_NAME/app/main.py
touch $PROJECT_NAME/app/__init__.py

# 4. Crear archivos del Core (Configuraciones base)
touch $PROJECT_NAME/app/core/__init__.py
touch $PROJECT_NAME/app/core/config.py
touch $PROJECT_NAME/app/core/database.py
touch $PROJECT_NAME/app/core/security.py

# 5. Crear archivos del Módulo: Auth (Usuarios y Login)
touch $PROJECT_NAME/app/modules/auth/__init__.py
touch $PROJECT_NAME/app/modules/auth/router.py
touch $PROJECT_NAME/app/modules/auth/schemas.py
touch $PROJECT_NAME/app/modules/auth/models.py
touch $PROJECT_NAME/app/modules/auth/crud.py

# 6. Crear archivos del Módulo: Inventory (Productos, Categorías, Almacenes)
touch $PROJECT_NAME/app/modules/inventory/__init__.py
touch $PROJECT_NAME/app/modules/inventory/router.py
touch $PROJECT_NAME/app/modules/inventory/schemas.py
touch $PROJECT_NAME/app/modules/inventory/models.py
touch $PROJECT_NAME/app/modules/inventory/crud.py

# 7. Crear archivos del Módulo: Sales (Caja y Ventas)
touch $PROJECT_NAME/app/modules/sales/__init__.py
touch $PROJECT_NAME/app/modules/sales/router.py
touch $PROJECT_NAME/app/modules/sales/schemas.py
touch $PROJECT_NAME/app/modules/sales/models.py
touch $PROJECT_NAME/app/modules/sales/services.py

# 8. Crear archivos del Módulo: Reports (Inteligencia de negocio)
touch $PROJECT_NAME/app/modules/reports/__init__.py
touch $PROJECT_NAME/app/modules/reports/router.py

echo "✅ ¡Estructura creada con éxito en la carpeta /$PROJECT_NAME!"
echo "💻 Siguiente paso: Entra a la carpeta con 'cd $PROJECT_NAME' y crea tu entorno virtual."
