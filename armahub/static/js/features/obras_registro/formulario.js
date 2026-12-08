/* obras_registro/formulario.js — «Datos de la obra» como formulario compacto (8-dic, SPECS §5.3). [Usuario 8-dic: «Los
 * datos de la obra debieran ser un formulario compacto (como una UI) no líneas sobre líneas»; y seguir el acta del
 * Excel «Protocolo 2025» (hoja «Protocolo 2024», filas 3-14): los datos de la obra a la izquierda, los datos generales
 * (las cifras) a la derecha y debajo, en una fila cada uno, los ciclos constructivos con su fecha de entrega al lado.]
 *
 * Acá sólo se decide dónde va cada campo; protocolo.js lo llena con sus controles y plantilla.js lo muestra en la
 * vista previa de la base. Nada fijo por clave, sólo reglas generales sobre lo que dice la base:
 *   Izquierda  los textos (lo que identifica la obra; protocolo.js pone arriba lo que ya saben ArmaHub y aSa).
 *   Derecha    los números (con su unidad).
 *   Abajo      lo demás, una fila cada uno: el campo con su complemento al lado, un sí / no, una fecha, pocas opciones.
 *              Una tabla o un criterio con croquis o figura, a lo ancho.
 *   Complemento: el criterio que repite el texto del anterior seguido de dos puntos («Ciclos constructivos torre:
 *   fecha de entrega» tras «Ciclos constructivos torre») va al lado, rotulado con lo que sigue («Fecha de entrega»).
 * Lo mismo que protocolo.py (acta_de_la_obra), que arma el PDF.
 */
(function (global) {
  'use strict';
  var A = global.Obr;
  var DATOS_DE_LA_OBRA = 'Datos de la obra';
  var CORTOS = { texto: true, numero: true, si_no: true, fecha: true };
  var LADOS = { texto: 'izquierda', numero: 'derecha' };

  function esDatosDeLaObra(titulo) { return A.sinTildes(titulo).trim() === A.sinTildes(DATOS_DE_LA_OBRA); }
  function conImagen(x) { return !!(x.croquis_url || x.croquis || x.figura); }
  function conOpciones(c) { return c.tipo === 'opcion' || c.tipo === 'opciones'; }

  // Pocas opciones sin croquis ni figura: botones en línea.
  function opcionesCortas(c) {
    return !c.opciones.some(conImagen) && c.opciones.map(function (o) { return o.texto; }).join('').length <= 40;
  }

  // Un dato corto (texto, número, sí / no, fecha, pocas opciones), sin croquis ni figura.
  function esCampo(c) {
    if (conImagen(c)) return false;
    return conOpciones(c) ? opcionesCortas(c) : !!CORTOS[c.tipo];
  }

  // Lo que sigue a «<texto del anterior>:», con mayúscula; vacío si no lo completa.
  function complemento(anterior, c) {
    var base = A.sinTildes(anterior.texto).trim(), t = A.sinTildes(c.texto).trim();
    if (!base || t.indexOf(base + ':') !== 0) return '';
    var resto = c.texto.trim().slice(anterior.texto.trim().length).replace(/^\s*:\s*/, '');
    return resto ? resto.charAt(0).toUpperCase() + resto.slice(1) : '';
  }

  // Los criterios en filas: [{c, etiqueta}], o dos si el segundo completa al primero.
  function filas(criterios) {
    var out = [];
    (criterios || []).forEach(function (c) {
      var fila = out[out.length - 1], anterior = fila && fila.length === 1 && fila[0].c;
      var resto = anterior && esCampo(anterior) && esCampo(c) ? complemento(anterior, c) : '';
      if (resto) fila.push({ c: c, etiqueta: resto });
      else out.push([{ c: c, etiqueta: c.texto }]);
    });
    return out;
  }

  function acta(criterios) {
    var out = { izquierda: [], derecha: [], abajo: [] };
    filas(criterios).forEach(function (fila) {
      var solo = fila.length === 1 && esCampo(fila[0].c);
      out[(solo && LADOS[fila[0].c.tipo]) || 'abajo'].push(fila);
    });
    return out;
  }

  // El acta en HTML. `celda({c, etiqueta})` dibuja un campo; `sistema` = {izquierda: [html], derecha: [html]}: lo que
  // ya se sabe de la obra, antes de los textos (izquierda) y después de las cifras (derecha).
  function html(criterios, celda, sistema) {
    var a = acta(criterios), s = sistema || { izquierda: [], derecha: [] };
    var cols = [s.izquierda.concat(a.izquierda.map(function (f) { return celda(f[0]); })),
                a.derecha.map(function (f) { return celda(f[0]); }).concat(s.derecha)].filter(function (l) { return l.length; });
    return '<div class="obr-acta">' + cols.map(function (l) {
      return '<div class="obr-acta__col' + (cols.length === 1 ? ' obr-acta__col--sola' : '') + '">' + l.join('') + '</div>';
    }).join('') + a.abajo.map(function (f) {
      return '<div class="obr-acta__' + (esCampo(f[0].c) ? 'par' : 'fila') + '">' + f.map(celda).join('') + '</div>';
    }).join('') + '</div>';
  }

  A.formulario = { DATOS_DE_LA_OBRA: DATOS_DE_LA_OBRA, esDatosDeLaObra: esDatosDeLaObra, esCampo: esCampo,
                   opcionesCortas: opcionesCortas, acta: acta, html: html };
})(window);
