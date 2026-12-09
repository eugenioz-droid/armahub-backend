-- 194: Protocolo de cubicación › la base v2, en BORRADOR (9-dic-2026, SPECS §5.3, programa fila 8.6). Un administrador la
-- revisa y la publica en Obras › Protocolos › Base; esta migración no la publica ni toca ningún protocolo: los que
-- nacieron de la v1 la siguen usando tal cual.
-- Lo que cambia respecto de la vigente (protocolo_detalle.base_v2 hace lo mismo y tests/test_protocolo.py compara):
--   · Muros: los 8 criterios con croquis «Tipo 1-4» pasan a ser los 6 casos mínimos dibujados (tipo «detalle»,
--     obligatorios: Detalle de armadura, static/js/shared/detalle_armadura.js), cada uno con los croquis del Excel
--     como referencia; los ángulos α y β quedan al final de la sección.
--   · Datos de la obra: las dos fechas de entrega, de tipo fecha.
--   · Losas: las tablas de trabas de muro y soportes de losa, con su figura (103B y 105A).
-- Sólo si hay una vigente con la forma de la v1 (secciones y claves en su lugar), sin borrador abierto y sin
-- detalles todavía; si no, no hace nada. Una sola vez: queda en schema_migrations.
INSERT INTO protocolo_plantillas (version, estado, contenido, creada_por, guardada_por, guardada_el)
SELECT (SELECT MAX(version) FROM protocolo_plantillas) + 1, 'borrador',
       jsonb_set(jsonb_set(jsonb_set(jsonb_set(jsonb_set(v.contenido,
         '{secciones,0,criterios,9,tipo}', '"fecha"'),
         '{secciones,0,criterios,11,tipo}', '"fecha"'),
         '{secciones,1,criterios,1,figura}', '"103B"'),
         '{secciones,1,criterios,5,figura}', '"105A"'),
         '{secciones,2,criterios}', jsonb_build_array(
           jsonb_set('{"clave":"figuras_mh","texto":"Figuras para MH","tipo":"detalle","unidad":"","ayuda":"","croquis":"","figura":"","obligatorio":true,"opciones":[],"columnas":[],"filas":[],"detalle":{"vista":"planta","phi":10,"rec":2.5,"ventana":[-15,-22,215,42],"piezas":[[0,0,200,20]],"barras":[{"id":"a","nombre":"Cara 1","caja":[0,0,200,20],"rumbo":"h","lado":1,"remate":"fin"},{"id":"b","nombre":"Cara 2","caja":[0,0,200,20],"rumbo":"h","lado":-1,"remate":"ini"}],"sugeridos":[{"id":"s1","texto":"2 × 104B","figuras":{"a":"104B","b":"104B"}},{"id":"s2","texto":"2 × 105B","figuras":{"a":"105B","b":"105B"}}]},"referencias":[]}'::jsonb, '{referencias}',
             jsonb_path_query_array(v.contenido, '$.secciones[2].criterios[0].opciones[*].croquis ? (@ != "")')),
           jsonb_set('{"clave":"figuras_mh_l","texto":"Figuras para MH – Cruce en L","tipo":"detalle","unidad":"","ayuda":"","croquis":"","figura":"","obligatorio":true,"opciones":[],"columnas":[],"filas":[],"detalle":{"vista":"planta","phi":10,"rec":2.5,"ventana":[-10,-25,125,130],"piezas":[[-100,0,100,20],[80,20,100,200]],"barras":[{"id":"a","nombre":"Muro 1 · exterior","caja":[-100,0,100,60],"rumbo":"h","lado":-1,"remate":"fin"},{"id":"b","nombre":"Muro 1 · interior","caja":[-100,0,98.8,20],"rumbo":"h","lado":1,"remate":"fin"},{"id":"c","nombre":"Muro 2 · exterior","caja":[40,1.2,98.8,200],"rumbo":"v","lado":1,"remate":"ini"},{"id":"d","nombre":"Muro 2 · interior","caja":[80,2.4,100,200],"rumbo":"v","lado":-1,"remate":"ini"}],"sugeridos":[{"id":"s1","texto":"4 × 102A","figuras":{"a":"102A","b":"102A","c":"102A","d":"102A"}},{"id":"s2","texto":"4 × 104B","figuras":{"a":"104B","b":"104B","c":"104B","d":"104B"},"ajustes":{"a":{"caja":[-100,0,100,20]},"c":{"caja":[80,1.2,98.8,200]}}}]},"referencias":[]}'::jsonb, '{referencias}',
             jsonb_path_query_array(v.contenido, '$.secciones[2].criterios[3].opciones[*].croquis ? (@ != "")')),
           jsonb_set('{"clave":"figuras_mh_t","texto":"Figuras para MH – Cruce en T","tipo":"detalle","unidad":"","ayuda":"","croquis":"","figura":"","obligatorio":true,"opciones":[],"columnas":[],"filas":[],"detalle":{"vista":"planta","phi":10,"rec":2.5,"ventana":[-10,-45,125,65],"piezas":[[80,-100,100,160],[-100,0,80,20]],"barras":[{"id":"a","nombre":"Cara 1","caja":[-100,15,100,60],"rumbo":"h","lado":-1,"remate":"fin"},{"id":"b","nombre":"Cara 2","caja":[-100,-40,98.8,5],"rumbo":"h","lado":1,"remate":"fin"}],"sugeridos":[{"id":"s1","texto":"2 × 102A","figuras":{"a":"102A","b":"102A"}},{"id":"s2","texto":"2 × 104B","figuras":{"a":"104B","b":"104B"},"ajustes":{"a":{"caja":[-100,0,100,20],"lado":1},"b":{"caja":[-100,0,98.8,20],"lado":-1}}}]},"referencias":[]}'::jsonb, '{referencias}',
             jsonb_path_query_array(v.contenido, '$.secciones[2].criterios[4].opciones[*].croquis ? (@ != "")')),
           jsonb_set('{"clave":"figuras_mv","texto":"Figuras para MV","tipo":"detalle","unidad":"","ayuda":"","croquis":"","figura":"","obligatorio":true,"opciones":[],"columnas":[],"filas":[],"detalle":{"vista":"elevacion","phi":10,"rec":2.5,"ventana":[-60,-70,80,165],"piezas":[[-50,-60,70,0],[0,0,20,150]],"barras":[{"id":"a","nombre":"Arriba · cara 1","caja":[0,40,20,150],"rumbo":"v","lado":-1,"remate":"fin","ver":[-60,55,80,165]},{"id":"b","nombre":"Arriba · cara 2","caja":[0,40,20,148.8],"rumbo":"v","lado":1,"remate":"fin","ver":[-60,55,80,165]},{"id":"c","nombre":"Abajo · cara 1","caja":[-40,-57.5,6.2,95],"rumbo":"v","lado":1,"remate":"ini","ver":[-60,-70,80,80]},{"id":"d","nombre":"Abajo · cara 2","caja":[13.8,-57.5,60,95],"rumbo":"v","lado":-1,"remate":"ini","ver":[-60,-70,80,80]}],"sugeridos":[{"id":"s1","texto":"4 × 102A","figuras":{"a":"102A","b":"102A","c":"102A","d":"102A"}},{"id":"s2","texto":"4 × 104B","figuras":{"a":"104B","b":"104B","c":"104B","d":"104B"},"ajustes":{"c":{"caja":[1.2,-57.5,20,95],"lado":-1},"d":{"caja":[0,-56.3,18.8,95],"lado":1}}}]},"referencias":[]}'::jsonb, '{referencias}',
             jsonb_path_query_array(v.contenido, '$.secciones[2].criterios[5 to 7].opciones[*].croquis ? (@ != "")')),
           jsonb_set('{"clave":"figuras_mv_excentrico","texto":"Figuras para MV con cambio de espesor (excéntrico)","tipo":"detalle","unidad":"","ayuda":"","croquis":"","figura":"","obligatorio":true,"opciones":[],"columnas":[],"filas":[],"detalle":{"vista":"elevacion","phi":10,"rec":2.5,"ventana":[-15,15,45,185],"piezas":[[0,0,30,100],[10,100,30,220]],"barras":[{"id":"a","nombre":"Muro inferior · cara 1","caja":[0,0,30,100],"rumbo":"v","lado":-1,"remate":"fin"},{"id":"b","nombre":"Muro inferior · cara 2","caja":[0,0,30,160],"rumbo":"v","lado":1,"remate":"fin","ver":[-15,15,45,140]},{"id":"c","nombre":"Muro superior · cara 1","caja":[10,40,30,220],"rumbo":"v","lado":-1,"remate":"ini"},{"id":"d","nombre":"Muro superior · cara 2","caja":[10,60,28.8,220],"rumbo":"v","lado":1,"remate":"ini"}],"sugeridos":[{"id":"s1","texto":"1 × 104B · 3 × 101A","figuras":{"a":"104B","b":"101A","c":"101A","d":"101A"}},{"id":"s2","texto":"1 × 102A · 3 × 101A","figuras":{"a":"102A","b":"101A","c":"101A","d":"101A"}}]},"referencias":[]}'::jsonb, '{referencias}',
             jsonb_path_query_array(v.contenido, '$.secciones[2].criterios[9].opciones[*].croquis ? (@ != "")')),
           jsonb_set('{"clave":"figuras_mv_concentrico","texto":"Figuras para MV con cambio de espesor (concéntrico)","tipo":"detalle","unidad":"","ayuda":"","croquis":"","figura":"","obligatorio":true,"opciones":[],"columnas":[],"filas":[],"detalle":{"vista":"elevacion","phi":10,"rec":2.5,"ventana":[-15,15,45,185],"piezas":[[0,0,30,100],[5,100,25,220]],"barras":[{"id":"a","nombre":"Muro inferior · cara 1","caja":[0,0,30,100],"rumbo":"v","lado":-1,"remate":"fin"},{"id":"b","nombre":"Muro inferior · cara 2","caja":[0,0,30,98.8],"rumbo":"v","lado":1,"remate":"fin"},{"id":"c","nombre":"Muro superior · cara 1","caja":[5,40,25,220],"rumbo":"v","lado":-1,"remate":"ini"},{"id":"d","nombre":"Muro superior · cara 2","caja":[5,40,25,220],"rumbo":"v","lado":1,"remate":"ini"}],"sugeridos":[{"id":"s1","texto":"2 × 104B · 2 × 101A","figuras":{"a":"104B","b":"104B","c":"101A","d":"101A"}},{"id":"s2","texto":"2 × 102A · 2 × 101A","figuras":{"a":"102A","b":"102A","c":"101A","d":"101A"}}]},"referencias":[]}'::jsonb, '{referencias}',
             jsonb_path_query_array(v.contenido, '$.secciones[2].criterios[8].opciones[*].croquis ? (@ != "")')),
           v.contenido #> '{secciones,2,criterios,1}',
           v.contenido #> '{secciones,2,criterios,2}')),
       'migracion_194', 'migracion_194', NOW()
  FROM protocolo_plantillas v
 WHERE v.estado = 'vigente'
   AND NOT EXISTS (SELECT 1 FROM protocolo_plantillas b WHERE b.estado = 'borrador')
   AND v.contenido #>> '{secciones,0,titulo}' = 'Datos de la obra'
   AND v.contenido #>> '{secciones,1,titulo}' = 'Losas'
   AND v.contenido #>> '{secciones,2,titulo}' = 'Muros'
   AND jsonb_array_length(v.contenido #> '{secciones,2,criterios}') = 10
   AND v.contenido #>> '{secciones,0,criterios,9,clave}' = 'ciclos_subterraneo_entrega'
   AND v.contenido #>> '{secciones,0,criterios,11,clave}' = 'ciclos_torre_entrega'
   AND v.contenido #>> '{secciones,1,criterios,1,clave}' = 'trabas_muro'
   AND v.contenido #>> '{secciones,1,criterios,5,clave}' = 'soportes_losa'
   AND v.contenido #>> '{secciones,2,criterios,0,clave}' = 'mh_muro_simple'
   AND v.contenido #>> '{secciones,2,criterios,1,clave}' = 'mh_gancho_alfa'
   AND v.contenido #>> '{secciones,2,criterios,2,clave}' = 'mh_gancho_beta'
   AND v.contenido #>> '{secciones,2,criterios,3,clave}' = 'mh_encuentro_l'
   AND v.contenido #>> '{secciones,2,criterios,4,clave}' = 'mh_encuentro_t'
   AND v.contenido #>> '{secciones,2,criterios,5,clave}' = 'mv_remate_superior'
   AND v.contenido #>> '{secciones,2,criterios,6,clave}' = 'mv_remate_inferior_perimetral'
   AND v.contenido #>> '{secciones,2,criterios,7,clave}' = 'mv_remate_inferior_interior'
   AND v.contenido #>> '{secciones,2,criterios,8,clave}' = 'muro_espesor_concentrico'
   AND v.contenido #>> '{secciones,2,criterios,9,clave}' = 'muro_espesor_excentrico'
   AND NOT jsonb_path_exists(v.contenido, '$.secciones[*].criterios[*] ? (@.tipo == "detalle")');
