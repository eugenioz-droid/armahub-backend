-- Cursos (28-nov, SPECS §17): lo de cada persona. El contenido de los cursos vive en archivos
-- (armahub/contenido_cursos/*.json); acá sólo lo que ve y lo que practica cada uno.
CREATE TABLE IF NOT EXISTS curso_vista (
    email     TEXT NOT NULL,                  -- en minúsculas
    curso     TEXT NOT NULL,
    lamina    TEXT NOT NULL,
    visto_el  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (email, curso, lamina)
);

-- Cada vez que alguien rinde una evaluación (las veces que quiera: es para estudiar).
CREATE TABLE IF NOT EXISTS curso_intento (
    id          SERIAL PRIMARY KEY,
    email       TEXT NOT NULL,
    curso       TEXT NOT NULL,
    evaluacion  TEXT NOT NULL,
    version     TEXT,                         -- la del curso cuando se rindió
    correctas   INTEGER NOT NULL,
    total       INTEGER NOT NULL,
    respuestas  JSONB NOT NULL DEFAULT '{}',  -- {pregunta: alternativa elegida}
    creado_el   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_curso_intento ON curso_intento (email, curso);
