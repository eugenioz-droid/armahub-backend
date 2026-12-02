-- PROGRAMA C&D (2-dic, SPECS §18.5): la capacidad es un dato de la PLANTA, día por día.
--
-- Reunión con Planificación (2-dic): la planta manda la capacidad de cada día en toneladas
-- por diámetro (8, 10, 12, 16, 18, 22-25 y 28-32); Planificación la escribe o la pega y la
-- valida día por día. No hay plantilla de día hábil/sábado/reducido ni margen en % (el margen
-- vendrá después, en toneladas). Un día nuevo queda vacío hasta que se llena.
-- Se guarda en kg; la pantalla muestra toneladas.
CREATE TABLE IF NOT EXISTS cyd_capacidad (
    fecha         DATE PRIMARY KEY,
    c8            NUMERIC(10,0),
    c10           NUMERIC(10,0),
    c12           NUMERIC(10,0),
    c16           NUMERIC(10,0),
    c18           NUMERIC(10,0),
    c22           NUMERIC(10,0),            -- 22 y 25 mm
    c28           NUMERIC(10,0),            -- 28 y 32 mm (y el 36, que es inusual)
    editado_por   TEXT,
    editado_el    TIMESTAMPTZ NOT NULL DEFAULT now(),
    validada_por  TEXT,                     -- NULL = sin validar; se borra al cambiar una celda
    validada_el   TIMESTAMPTZ
);

-- La plantilla y los días ajustados de la versión 1 quedan reemplazados por lo anterior.
DROP TABLE IF EXISTS cyd_plantilla;
DROP TABLE IF EXISTS cyd_dias;
DELETE FROM cyd_config WHERE clave = 'margen_pct';
