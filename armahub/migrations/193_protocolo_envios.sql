-- 193: Protocolo de cubicación › registro de envíos (caluga Obras › Protocolos, 7-dic-2026, programa fila 8.4)
-- Cada fila es un correo con el PDF de una versión del protocolo de una obra: quién lo mandó, a quién, cuándo,
-- qué versión y en qué estado estaba. Sólo crea (IF NOT EXISTS): repetirla no hace nada y no toca los protocolos
-- que ya existen. RLS: db._cerrar_rls la cierra al arrancar, como a toda tabla nueva.
CREATE TABLE IF NOT EXISTS protocolo_envios (
    id           SERIAL PRIMARY KEY,
    id_proyecto  TEXT NOT NULL,                   -- la obra (protocolos.id_proyecto)
    version      INTEGER NOT NULL,                -- la versión del protocolo que se mandó
    estado       TEXT,                            -- borrador | revisado | cerrado, al momento de mandarla
    para         TEXT NOT NULL,                   -- los destinatarios, separados por coma
    asunto       TEXT,
    enviado_por  TEXT,                            -- el correo de quien lo mandó
    enviado_el   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_protocolo_envios_obra ON protocolo_envios (id_proyecto);
