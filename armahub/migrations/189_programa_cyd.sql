-- PROGRAMA C&D (2-dic, SPECS §18): la capacidad de la planta de cortado y doblado contra lo
-- que aSa tiene confirmado, día por día y por diámetro. Reemplaza la planilla «Pedidos
-- programados ASA Studio» de Planificación.
--
-- Lo programado NO se guarda acá: sale de los espejos que ya existen (asa_pedidos con la
-- fecha de fabricación de getScheduling × asa_consumo con los kilos de C&D por diámetro).
-- Acá vive sólo lo que escribe Planificación (capacidad, margen, pedidos) y la foto con la
-- que se detectan los cambios.

-- La capacidad de un día tipo, en kg, por grupo: 8, 10, 12 y 16 mm (fino) y el grueso
-- (18 mm y más) en uno, como la planilla. Los valores de partida son los de la planilla.
CREATE TABLE IF NOT EXISTS cyd_plantilla (
    tipo         TEXT PRIMARY KEY,                 -- 'habil' | 'sabado' | 'reducido'
    c8           NUMERIC(10,0) NOT NULL DEFAULT 0,
    c10          NUMERIC(10,0) NOT NULL DEFAULT 0,
    c12          NUMERIC(10,0) NOT NULL DEFAULT 0,
    c16          NUMERIC(10,0) NOT NULL DEFAULT 0,
    cg           NUMERIC(10,0) NOT NULL DEFAULT 0,
    editado_por  TEXT,
    editado_el   TIMESTAMPTZ NOT NULL DEFAULT now()
);
INSERT INTO cyd_plantilla (tipo, c8, c10, c12, c16, cg) VALUES
    ('habil',    16000, 12000, 16000, 10500, 47000),
    ('sabado',    7500,  5500,  7500,  4700, 24000),
    ('reducido',  3300,  2200,  3300,  1900, 10000)
ON CONFLICT (tipo) DO NOTHING;

-- Margen de seguridad (%, lo llena Planificación) y desde qué ocupación se avisa.
CREATE TABLE IF NOT EXISTS cyd_config (
    clave        TEXT PRIMARY KEY,
    valor        TEXT NOT NULL DEFAULT '',
    editado_por  TEXT,
    editado_el   TIMESTAMPTZ NOT NULL DEFAULT now()
);
INSERT INTO cyd_config (clave, valor) VALUES ('margen_pct', '0'), ('umbral_pct', '85')
ON CONFLICT (clave) DO NOTHING;

-- Un día que no sigue al calendario: sábado que se trabaja como hábil, día reducido,
-- planta cerrada o una capacidad escrita a mano ('manual', con sus kilos).
CREATE TABLE IF NOT EXISTS cyd_dias (
    fecha        DATE PRIMARY KEY,
    tipo         TEXT NOT NULL,                    -- 'habil'|'sabado'|'reducido'|'cerrado'|'manual'
    c8           NUMERIC(10,0),
    c10          NUMERIC(10,0),
    c12          NUMERIC(10,0),
    c16          NUMERIC(10,0),
    cg           NUMERIC(10,0),
    nota         TEXT,
    editado_por  TEXT,
    editado_el   TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- LA FOTO: cada código confirmado de hoy en adelante, con su fecha y sus kilos por grupo.
-- En cada carga se compara con la anterior y lo distinto va a cyd_cambios.
CREATE TABLE IF NOT EXISTS cyd_foto (
    control_code TEXT PRIMARY KEY,
    fecha        DATE,
    kg           JSONB NOT NULL DEFAULT '{}'::jsonb,   -- {"8":…, "10":…, "12":…, "16":…, "g":…}
    obra         TEXT,
    descr        TEXT,
    cubicador    TEXT,
    visto_el     TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- LA BANDEJA DE CAMBIOS: lo que se movió en un código ya programado. Planificación lo
-- acepta o lo marca para revisar (con nota). aSa no informa quién editó: va el cubicador.
CREATE TABLE IF NOT EXISTS cyd_cambios (
    id            BIGSERIAL PRIMARY KEY,
    control_code  TEXT NOT NULL,
    tipo          TEXT NOT NULL,                   -- 'nuevo'|'fecha'|'kilos'|'fecha_kilos'|'fuera'
    obra          TEXT,
    descr         TEXT,
    cubicador     TEXT,
    fecha_antes   DATE,
    fecha_despues DATE,
    kg_antes      JSONB,
    kg_despues    JSONB,
    detectado_el  TIMESTAMPTZ NOT NULL DEFAULT now(),
    estado        TEXT NOT NULL DEFAULT 'pendiente',   -- 'pendiente'|'aceptado'|'revisar'
    nota          TEXT,
    revisado_por  TEXT,
    revisado_el   TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_cyd_cambios_estado ON cyd_cambios (estado);
CREATE INDEX IF NOT EXISTS idx_cyd_cambios_detectado ON cyd_cambios (detectado_el);

-- LOS PEDIDOS QUE PLANIFICACIÓN REGISTRA al darles fecha (reemplaza la hoja «+ 10 días»).
CREATE TABLE IF NOT EXISTS cyd_pedidos (
    id                BIGSERIAL PRIMARY KEY,
    fecha_correo      DATE,
    cliente           TEXT NOT NULL DEFAULT '',
    kg                JSONB NOT NULL DEFAULT '{}'::jsonb,   -- por grupo; del Excel, sólo el total
    kg_total          NUMERIC(12,0) NOT NULL DEFAULT 0,
    fecha_solicitada  DATE,
    fecha_programada  DATE,
    diametros         TEXT,
    comentario        TEXT,
    origen            TEXT NOT NULL DEFAULT 'armahub',      -- 'armahub' | 'excel'
    creado_por        TEXT,
    creado_el         TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_cyd_pedidos_correo ON cyd_pedidos (fecha_correo);
