-- Correo diario de CC confirmados modificados (10-dic): destinatarios por plantilla, marca de avisado y la plantilla
--
-- EL PEDIDO. Cuando se modifica un código ya confirmado en planta, que les llegue un correo a Planificación y Calidad:
-- a la mañana siguiente, con lo del día anterior; un día sin cambios no se envía nada. El formato se edita en
-- Calidad › Configuración › Plantillas de correo (Mailing).

-- Los destinatarios fijos de una plantilla de envío automático (separados por coma). Las plantillas que se mandan a
-- mano (informe de reclamo) no lo usan: ahí se eligen al enviar.
ALTER TABLE correo_templates ADD COLUMN IF NOT EXISTS destinatarios TEXT NOT NULL DEFAULT '';

-- Cada cambio entra a UN correo: el del día siguiente. Lo detectado antes del día de esta migración no se manda (sería
-- un correo con semanas de historia); si un cambio se vuelve a editar, se reabre y vuelve a avisarse (cc_confirmados.py).
ALTER TABLE cc_modificados ADD COLUMN IF NOT EXISTS avisado_el TIMESTAMPTZ;
UPDATE cc_modificados SET avisado_el = now() WHERE avisado_el IS NULL AND modificado_el < date_trunc('day', now() AT TIME ZONE 'America/Santiago') AT TIME ZONE 'America/Santiago';

-- La bitácora de los envíos automáticos: uno por plantilla y día como máximo.
CREATE TABLE IF NOT EXISTS correo_envios_auto (
    id             SERIAL PRIMARY KEY,
    clave          TEXT NOT NULL,
    dia            DATE NOT NULL,             -- el día del envío, hora de Chile
    enviado_el     TIMESTAMPTZ NOT NULL DEFAULT now(),
    destinatarios  TEXT,
    cantidad       INTEGER,
    estado         TEXT NOT NULL,             -- enviado | error
    error          TEXT
);
CREATE INDEX IF NOT EXISTS idx_correo_envios_auto ON correo_envios_auto (clave, dia);

-- La plantilla, APAGADA: se enciende en Mailing después de ver el correo de prueba. Destinatarios iniciales: José
-- Acacio, Constanza Retamal y Eugenio Zalazar, buscados por apellido entre los usuarios activos (se corrigen en Mailing).
INSERT INTO correo_templates (clave, nombre, asunto, cuerpo, activo, destinatarios)
SELECT 'cc_modificados_diario',
       'Auditorías · CC confirmados modificados (diario)',
       'CC confirmados modificados · {{fecha}} · {{cantidad}} código(s)',
       '<p>Estos códigos de control ya estaban confirmados en planta y se modificaron en aSa el {{fecha}}. Los kilos programados pueden no calzar con el pedido.</p>
{{tabla}}
<p><a href="{{enlace}}">Ver en ArmaHub</a> · Auditorías › CC Confirmados Modificados</p>
<p style="color:#687582;font-size:12px;">Correo automático de ArmaHub: llega sólo los días con cambios. «Cubicador a cargo»: aSa no informa quién editó.</p>',
       FALSE,
       COALESCE((SELECT string_agg(email, ', ' ORDER BY apellido)
                   FROM users
                  WHERE activo AND (CONCAT(nombre, ' ', apellido) ILIKE ANY (ARRAY['%acacio%', '%retamal%', '%zalazar%']))), '')
WHERE NOT EXISTS (SELECT 1 FROM correo_templates WHERE clave = 'cc_modificados_diario');
