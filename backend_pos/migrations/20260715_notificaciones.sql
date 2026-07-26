BEGIN;

CREATE TABLE IF NOT EXISTS notificaciones (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario_id UUID NOT NULL REFERENCES usuarios(id),
    tipo VARCHAR(50) NOT NULL,
    titulo VARCHAR(200) NOT NULL,
    mensaje TEXT,
    referencia_tipo VARCHAR(50),
    referencia_id UUID,
    leida BOOLEAN DEFAULT FALSE,
    creado_en TIMESTAMP DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ix_notificaciones_usuario_creado ON notificaciones(usuario_id, creado_en DESC);
CREATE INDEX IF NOT EXISTS ix_notificaciones_no_leidas ON notificaciones(usuario_id, leida) WHERE leida = FALSE;

COMMIT;
