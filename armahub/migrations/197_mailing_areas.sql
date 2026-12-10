-- Mailing en Administración (10-dic): área de cada plantilla y asunto en la bitácora de envíos automáticos
--
-- EL PEDIDO. Mailing sale de Calidad y pasa a Administración, con una subpestaña por área. Qué correo es de qué área,
-- qué pestaña lo origina y cuándo sale lo dice el catálogo en código (armahub/mailing.py: describe el código que manda
-- cada correo). Acá sólo lo que es dato: el área de cada plantilla, para las que se crean a mano en Mailing (ningún
-- envío las usa, así que el catálogo no las conoce), y el asunto en la bitácora, que ahora anota también los correos
-- de auditorías (antes no quedaban en ningún lado).

ALTER TABLE correo_templates ADD COLUMN IF NOT EXISTS area TEXT NOT NULL DEFAULT '';
UPDATE correo_templates SET area = 'Calidad'
 WHERE area = '' AND clave IN ('informe_validado', 'aviso_reclamo_externo', 'aviso_reclamo_interno');
UPDATE correo_templates SET area = 'Auditorías' WHERE area = '' AND clave = 'cc_modificados_diario';

ALTER TABLE correo_envios_auto ADD COLUMN IF NOT EXISTS asunto TEXT;
CREATE INDEX IF NOT EXISTS idx_correo_envios_auto_fecha ON correo_envios_auto (enviado_el DESC);
