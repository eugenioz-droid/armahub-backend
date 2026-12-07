/* obras_registro/index.js — la caluga Obras (SPECS §5): la obra de suministro (corte y doblado; después pre-armado
 * y mallas). Obras y Proyectos (detallamiento, BIM) son calugas distintas (usuario 3-dic). No es Mis obras de
 * ArmaScanner (el control de lo que se sube con la herramienta), que sigue en su caluga (usuario 4-dic).
 *
 * Pestañas (templates/tabs/obras_registro.html):
 *   Obras      las obras agregadas desde aSa, con su estado global: lo cubicado con cada herramienta (ArmaScanner,
 *              A Detailer, Despieces, Despieces 3D), Solo aSa, Total en aSa y, al lado, Barras (el gemelo
 *              «- BARRAS»); y el estado del protocolo. Cada obra abre su ventana: Estado de obra y Protocolo.
 *   Plantilla  la plantilla del protocolo de cubicación (sólo administración, shell.js).
 *
 * Archivos, cargados en este orden por app.html (después de armascanner/comun.js, de donde toma los formatos):
 *   comun.js      el estado y lo que comparten (global.Obr)
 *   lista.js      la pestaña Obras y «Agregar obra»
 *   ficha.js      la ventana de la obra: Estado de obra (con el Edificio de obra, shared/edificio_obra.js) y las
 *                 pestañas que se habilitan
 *   protocolo.js  la pestaña Protocolo de la ficha
 *   plantilla.js  la pestaña Plantilla
 *   index.js      (éste, el último) lo que llama shell.js al abrir cada pestaña
 */
(function (global) {
  'use strict';
  var A = global.Obr;

  global.loadObrasModule = function () {};  // cada pestaña carga lo suyo (shell.js, tabLoaders)
  global.obrCargarObras = A.cargarObras;
})(window);
