-- 195: Protocolo de cubicación › las tablas de trabas y soportes de la base v2, dibujadas fila por fila (9-dic-2026,
-- SPECS §5.3, programa fila 8.6). Cada columna que mide un lado de la figura lo dice (`lados`): la traba de muro
-- (103B) toma su b en el lado B; el soporte de losa (105A) toma a en A y E, b en B y D, c en C. Con eso, cada fila se
-- dibuja con sus medidas (Detalle de armadura: figuraFila). α y β quedan como dato de la fila.
-- Sólo en la base que dejó la migración 194, si las columnas siguen donde estaban y todavía no tiene lados; si no,
-- no hace nada. Es un dato de dibujo: no cambia criterios ni respuestas. Sube la revisión para que un administrador
-- con la base abierta no lo pise al guardar (el servidor le avisa que la base cambió).
UPDATE protocolo_plantillas
   SET contenido = jsonb_set(jsonb_set(jsonb_set(jsonb_set(contenido,
         '{secciones,1,criterios,1,columnas,4,lados}', '["B"]'),
         '{secciones,1,criterios,5,columnas,2,lados}', '["A", "E"]'),
         '{secciones,1,criterios,5,columnas,3,lados}', '["B", "D"]'),
         '{secciones,1,criterios,5,columnas,4,lados}', '["C"]'),
       revision = revision + 1
 WHERE creada_por = 'migracion_194'
   AND contenido #>> '{secciones,1,titulo}' = 'Losas'
   AND contenido #>> '{secciones,1,criterios,1,clave}' = 'trabas_muro'
   AND contenido #>> '{secciones,1,criterios,1,columnas,4,id}' = 'b'
   AND contenido #>> '{secciones,1,criterios,5,clave}' = 'soportes_losa'
   AND contenido #>> '{secciones,1,criterios,5,columnas,2,id}' = 'a'
   AND contenido #>> '{secciones,1,criterios,5,columnas,3,id}' = 'b'
   AND contenido #>> '{secciones,1,criterios,5,columnas,4,id}' = 'c'
   AND NOT jsonb_path_exists(contenido, '$.secciones[*].criterios[*].columnas[*].lados');
