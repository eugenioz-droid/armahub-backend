-- 191: Obras: las obras agregadas a la caluga Obras (4-dic-2026, SPECS §5)
--
-- La caluga Obras muestra sólo las obras que alguien agregó (desde aSa); ahí se ve su estado global y se
-- van habilitando cosas (protocolo de cubicación, después control documental). No es la lista de
-- ArmaScanner (`armascanner_obras`, mig 177): ésa es el control de lo que se sube con la herramienta.
-- [Usuario 4-dic: «En la caluga obras debiéramos tener un buscador. Ahí agregamos una obra y ahí recién
-- podemos visualizar el estado global de la obra… Solo vemos lo que vamos agregando»]
--
-- La obra es el trabajo de aSa (`asa_job_id`), no una fila de `proyectos`: un trabajo puede tener varias
-- obras en ArmaHub (San Pablo son tres) y el estado global las suma todas. Su gemelo «- BARRAS» (mismo
-- código con B al final) va aparte y no se agrega solo. `id_proyecto` es la obra de ArmaHub que devolvió
-- programacion.adoptar_obra (la única puerta): de ahí cuelga el protocolo (protocolos.id_proyecto). Sin
-- llave foránea, como `protocolos`: «Eliminar obra» de Cubicaciones (barras.py) y el reinicio de la base
-- borran filas de `proyectos` y no deben trabarse por esta tabla.
CREATE TABLE IF NOT EXISTS obras_registro (
    asa_job_id    TEXT PRIMARY KEY,
    id_proyecto   TEXT NOT NULL,
    agregada_por  TEXT,
    agregada_el   TIMESTAMPTZ NOT NULL DEFAULT now()
);
