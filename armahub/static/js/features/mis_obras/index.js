/* mis_obras/index.js — la caluga Obras (3-dic, SPECS §5): la obra de suministro (corte y doblado; después
 * pre-armado y mallas). Obras y Proyectos (detallamiento, BIM) son calugas distintas (usuario 3-dic).
 *
 * Pestañas (templates/tabs/mis_obras.html):
 *   Mis obras  la lista de obras con sus KPIs y el estado de su protocolo; cada obra abre su ventana con
 *              Planos, Por piso, aSa, Protocolo y Terreno. La caluga ArmaScanner muestra esta misma pantalla
 *              (su botón «Mis obras» abre tab-obr_obras; usuario 4-dic): un solo código, dos entradas. Sus
 *              rutas siguen siendo /armascanner/obras-linea, /armascanner/planos-linea…
 *   Plantilla  la plantilla del protocolo de cubicación (sólo administración, shell.js).
 *
 * Archivos, cargados en este orden por app.html (después de armascanner/comun.js, de donde toma los formatos):
 *   comun.js      el estado y lo que comparten (global.Obr)
 *   obras.js      Mis obras: la lista, Agregar obra, Limpiar y Eliminar
 *   obra.js       la ventana de la obra: cabecera, Por piso, secciones, recarga
 *   planos.js     la sección Planos · asa.js la sección aSa · protocolo.js la sección Protocolo
 *   plantilla.js  la pestaña Plantilla
 *   visor.js      el PDF del plano en una ventana
 *   index.js      (éste, el último) lo que llama shell.js al abrir cada pestaña
 */
(function (global) {
  'use strict';
  var A = global.Obr;

  global.loadObrasModule = function () {};  // cada pestaña carga lo suyo (shell.js, tabLoaders)
  global.obrCargarObras = A.cargarObras;
})(window);
