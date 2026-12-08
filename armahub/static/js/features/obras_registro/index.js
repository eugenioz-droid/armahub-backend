/* obras_registro/index.js — la caluga Obras (SPECS §5): la obra de suministro (corte y doblado; después pre-armado
 * y mallas). Obras y Proyectos (detallamiento, BIM) son calugas distintas (usuario 3-dic). No es Mis obras de
 * ArmaScanner (el control de lo que se sube con la herramienta), que sigue en su caluga (usuario 4-dic).
 *
 * Pestañas (templates/tabs/obras_registro.html):
 *   Obras      las obras agregadas desde aSa, con su estado global: lo cubicado con cada herramienta (ArmaScanner,
 *              A Detailer, Despieces, Despieces 3D), Solo aSa, Total en aSa y, al lado, Barras (el gemelo
 *              «- BARRAS»); y el estado del protocolo («Llenar protocolo» si no tiene). Cada obra abre su
 *              ventana: Estado de obra.
 *   Protocolos los protocolos de cubicación (7-dic): la lista de las obras que lo tienen, «Agregar protocolo», cada
 *              protocolo en formato Cursos y la base («Protocolo de cubicación (base)», sólo administración).
 *
 * Archivos, cargados en este orden por app.html (después de armascanner/comun.js, de donde toma los formatos):
 *   comun.js      el estado y lo que comparten (global.Obr)
 *   lista.js      la pestaña Obras y «Agregar obra»
 *   ficha.js      la ventana de la obra: Estado de obra (con el Edificio de obra, shared/edificio_obra.js) y las
 *                 pestañas que se habilitan
 *   figura.js     la figura de la barra en el protocolo (el render de ArmaHub, barmanager.js)
 *   formulario.js «Datos de la obra» como formulario compacto (el acta del Excel): dónde va cada campo
 *   protocolo.js  un protocolo (pestaña Protocolos)
 *   plantilla.js  la base del protocolo (pestaña Protocolos, administración)
 *   protocolos.js la pestaña Protocolos: la lista, «Agregar protocolo» y qué vista se ve
 *   index.js      (éste, el último) lo que llama shell.js al abrir cada pestaña
 */
(function (global) {
  'use strict';
  var A = global.Obr;

  global.loadObrasModule = function () {};  // cada pestaña carga lo suyo (shell.js, tabLoaders)
  global.obrCargarObras = A.cargarObras;
  global.obrCargarProtocolos = A.protocolos.cargar;
})(window);
