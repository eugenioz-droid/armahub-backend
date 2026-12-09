/* obras_registro/figura.js — la figura de la barra en el Protocolo de cubicación (7-dic, SPECS §5.3). [Usuario: «Deberíamos
 * renderizar las barras donde necesitemos explicitar el tipo de barra»] Cada criterio y cada opción de la base puede
 * llevar el código de una figura del Catálogo Armacero (`figura`, opcional); se dibuja con el render de ArmaHub, el
 * mismo de Bar Manager y Auditorías (barmanager.js: _bmCargarGeometrias y _bmFiguraSvg), nunca con una imagen.
 *
 *   GET /figuras-catalogo     las figuras activas: su dibujo (lo lee barmanager.js) y sus códigos (para elegir en la base)
 */
(function (global) {
  'use strict';
  var A = global.Obr, esc = A.esc;
  var codigosCatalogo = null;   // promesa con los códigos del catálogo (la lista para elegir en la base)

  // Los códigos de figura que usa una base o un protocolo (criterios y opciones).
  function usadas(contenido) {
    var out = [];
    ((contenido && contenido.secciones) || []).forEach(function (s) {
      (s.criterios || []).forEach(function (c) {
        [c].concat(c.opciones || []).forEach(function (x) { if (x.figura && out.indexOf(x.figura) === -1) out.push(x.figura); });
      });
    });
    return out;
  }

  // Con detalles o con tablas dibujadas (sus columnas miden lados de la figura) hace falta el Detalle de armadura.
  function conDetalle(contenido) {
    return ((contenido && contenido.secciones) || []).some(function (s) {
      return (s.criterios || []).some(function (c) {
        return c.tipo === 'detalle' || (c.tipo === 'tabla' && (c.columnas || []).some(function (k) { return (k.lados || []).length; }));
      });
    });
  }

  // Antes de dibujar: las geometrías del catálogo se leen una vez (barmanager.js guarda el resultado) y, si hay
  // detalles (o en la base, `siempre`), el motor del Detalle de armadura.
  function preparar(contenido, siempre) {
    var tareas = [];
    if (typeof global._bmCargarGeometrias === 'function' && (siempre || usadas(contenido).length)) tareas.push(global._bmCargarGeometrias());
    if (siempre || conDetalle(contenido)) tareas.push(global.DetalleArmadura.preparar());
    return Promise.all(tareas);
  }

  // La figura dibujada con su código debajo; si el código no tiene dibujo, se dice.
  function html(codigo, tam) {
    if (!codigo) return '';
    var svg = typeof global._bmFiguraSvg === 'function' ? global._bmFiguraSvg({ figura: codigo }, tam || 'm') : '';
    return '<span class="obr-figura">' + (svg || '<span class="obr-figura__sin">Sin dibujo</span>') +
      '<span class="obr-figura__cod">' + esc(codigo) + '</span></span>';
  }

  // Los códigos del catálogo, para la lista que se despliega al escribir la figura en la base.
  function catalogo() {
    codigosCatalogo = codigosCatalogo || Promise.resolve(global.apiGet('/figuras-catalogo')).catch(function () { return null; })
      .then(function (d) {
        if (!d) codigosCatalogo = null;   // no contestó: se vuelve a pedir la próxima vez
        return ((d && d.figuras) || []).map(function (f) { return f.codigo; });
      });
    return codigosCatalogo;
  }

  A.figura = { usadas: usadas, preparar: preparar, html: html, catalogo: catalogo };
})(window);
