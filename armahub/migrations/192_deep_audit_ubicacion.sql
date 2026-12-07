-- Deep Audit (7-dic, SPECS §16.5): el CC que alguien reubicó a mano en el edificio.
--
-- El piso y el ciclo de un CC salen de su nombre. Cuando el nombre los dice mal (OPERA: «ELEV Z2
-- P2», donde la P era una partición y no un piso), quien audita arrastra la ficha a su lugar. Lo
-- puesto a mano es de la obra, no de una corrida: vale para las corridas guardadas y para las que
-- vengan. El nombre en aSa no cambia (la regla N1 lo sigue reportando).
CREATE TABLE IF NOT EXISTS deep_audit_ubicacion (
    cc         TEXT PRIMARY KEY,                -- el control code de aSa
    job        TEXT NOT NULL,                   -- su obra en aSa
    piso       TEXT NOT NULL,                   -- 'P2', 'S1' o 'FUND' (la fila de la fundación)
    ciclo      TEXT NOT NULL,                   -- 'Z2'
    puesto_por TEXT NOT NULL,
    puesto_el  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_deep_audit_ubicacion_job ON deep_audit_ubicacion (job);
