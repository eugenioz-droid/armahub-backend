/* obras_registro/protocolo.js — el Protocolo de cubicación de una obra (3-dic, programa fila 8.2; SPECS §5.3), en la
 * pestaña Protocolos de la caluga Obras (7-dic; antes, en la ventana de la obra). Rescatado de la rama `protocolo`.
 *
 * En el formato de los Cursos (usuario 7-dic: «Usemos el mismo formato de los cursos… con las distintas secciones del
 * protocolo. Siendo la primera la data general de la obra»): el índice de secciones a la izquierda, con su avance, y
 * una sección a la vez, con Anterior / Siguiente (y las flechas del teclado). La primera, «Datos de la obra», junta lo
 * que ArmaHub y aSa ya saben de la obra (se muestra, no se pide) con la sección de la base que se llama así, y es un
 * formulario compacto como el acta del Excel: la obra a la izquierda, las cifras a la derecha y debajo cada ciclo con
 * su fecha de entrega (8-dic; formulario.js decide dónde va cada campo).
 *
 * Los criterios vienen de la base de la empresa (nada fijo acá): cada uno se responde según su tipo: una opción,
 * varias, sí / no, número, texto, tabla o detalle. Las opciones con croquis o figura se eligen con un clic sobre la
 * tarjeta, que queda marcada «Elegida». La figura es la barra dibujada con el render de ArmaHub (figura.js). El
 * detalle (9-dic) es un Detalle de armadura dibujado (shared/detalle_armadura.js): se elige una solución sugerida o
 * «Especial», la figura de cada barra. Un criterio obligatorio (los casos mínimos de Muros) tiene que estar
 * respondido para marcar el protocolo revisado o cerrarlo.
 *
 *   GET  /protocolo/obra/{id}?version=n       la ficha, las versiones y el protocolo
 *   POST /protocolo/obra/{id}/crear           versión 1 desde la base vigente
 *   POST …/guardar                            sólo los criterios cambiados (guardado no destructivo)
 *   POST …/estado                             borrador ⇄ revisado → cerrado
 *   POST …/nueva-version                      desde un cerrado; hereda las respuestas
 *   POST …/actualizar-plantilla               el borrador pasa a la base vigente
 *   GET  …/pdf · POST …/enviar                el PDF y el correo con el PDF (envio.js; 7-dic, programa fila 8.4)
 *
 * Sólo el borrador de la última versión se edita. Lo edita cualquier usuario interno (usuario 3-dic).
 *
 * Modo reunión (7-dic, programa fila 8.3): el protocolo a pantalla completa, una sección a la vez y con letra grande,
 * para revisarlo con el cliente; se sigue respondiendo y guardando. Sale con el mismo botón o con Esc.
 */
(function (global) {
  'use strict';
  var A = global.Obr, esc = A.esc, el = A.el, poner = A.poner;
  // cambios: {clave: {valor?, obs?}} sin guardar. tablas: filas en edición de cada criterio de tabla.
  // partes: las secciones a la vista (la primera, «Datos de la obra»); sec: la que se está viendo.
  // reunion: el modo reunión está puesto.
  var est = { obra: '', vista: null, cambios: {}, tablas: {}, obsAbiertas: {}, partes: [], sec: 0, listo: false, ocupado: false,
              reunion: false };
  var F = A.formulario, DATOS_DE_LA_OBRA = F.DATOS_DE_LA_OBRA;

  function caja() { return el('obrProtocolo'); }
  function prot() { return est.vista && est.vista.protocolo; }
  function ruta(fin) { return '/protocolo/obra/' + encodeURIComponent(est.obra) + (fin || ''); }
  function editable() {
    var p = prot();
    return !!(p && est.vista.puede_editar && p.estado === 'borrador' && p.ultima);
  }
  function hayCambios() { return Object.keys(est.cambios).length > 0; }
  function conOpciones(c) { return c.tipo === 'opcion' || c.tipo === 'opciones'; }

  // Las secciones a la vista: «Datos de la obra» primero (con la sección de la base que se llame así) y después las
  // demás secciones de la base, en su orden.
  function partesDe(contenido) {
    var secs = contenido.secciones || [], primera = secs[0];
    var junta = !!primera && F.esDatosDeLaObra(primera.titulo);
    return [{ titulo: DATOS_DE_LA_OBRA, criterios: junta ? primera.criterios : [], sistema: true }]
      .concat(secs.slice(junta ? 1 : 0).map(function (s) { return { titulo: s.titulo, criterios: s.criterios }; }));
  }

  function criterioDe(clave) {
    var hallado = null;
    prot().contenido.secciones.forEach(function (s) {
      s.criterios.forEach(function (c) { if (c.clave === clave) hallado = c; });
    });
    return hallado;
  }
  function valorDe(clave) {
    var c = est.cambios[clave], r = prot().respuestas[clave];
    if (c && 'valor' in c) return c.valor;
    return r ? r.valor : null;
  }
  function obsDe(clave) {
    var c = est.cambios[clave], r = prot().respuestas[clave];
    if (c && 'obs' in c) return c.obs;
    return (r && r.obs) || '';
  }
  function celdaConTexto(x) {
    if (typeof x === 'string') return !!x;
    return Object.keys(x || {}).some(function (k) { return k !== '_fila' && String(x[k] || '').trim(); });
  }
  // Mismo criterio que el servidor (protocolo.avance): vacío no cuenta como respondido. Un detalle, con su elección.
  function respondido(v) {
    if (v == null) return false;
    if (Array.isArray(v)) return v.some(celdaConTexto);
    if (typeof v === 'object') return !!v.modo;
    return String(v).trim() !== '';
  }
  function numero(v) {
    if (typeof v === 'number') return v.toLocaleString('es-CL', { maximumFractionDigits: 6 });
    return v == null ? '' : String(v);
  }
  function cuenta(parte) {
    var ok = parte.criterios.filter(function (c) { return respondido(valorDe(c.clave)); }).length;
    var faltan = parte.criterios.filter(function (c) { return c.obligatorio && !respondido(valorDe(c.clave)); }).length;
    return { ok: ok, total: parte.criterios.length, faltan: faltan };
  }
  function faltanTodos() {
    return est.partes.reduce(function (n, p) { return n + cuenta(p).faltan; }, 0);
  }
  function tagFaltan(n) {
    return n ? '<span class="arm-tag arm-tag--warning">Faltan ' + n + (n === 1 ? ' obligatorio' : ' obligatorios') + '</span>' : '';
  }

  // ── Dibujo de cada tipo de respuesta ──
  function filasDe(c) {
    if (est.tablas[c.clave]) return est.tablas[c.clave];
    var v = valorDe(c.clave) || [], filas;
    if (c.filas && c.filas.length) {
      filas = c.filas.map(function (nombre) {
        return Object.assign({}, v.filter(function (x) { return x._fila === nombre; })[0], { _fila: nombre });
      });
    } else {
      filas = v.map(function (x) { return Object.assign({}, x); });
      if (!filas.length) filas.push({});
    }
    est.tablas[c.clave] = filas;
    return filas;
  }

  function celdaTabla(c, f, i, dis) {
    return c.columnas.map(function (k) {
      return '<td><input type="text" class="arm-input" data-campo="celda" data-fila="' + i + '" data-col="' + esc(k.id) +
        '" value="' + esc(f[k.id] || '') + '" aria-label="' + esc(k.titulo) + '"' + dis + '></td>';
    }).join('');
  }

  function cabezaTabla(c, fijas, quitar, dibujo) {
    return '<thead><tr>' + (fijas ? '<th></th>' : '') + c.columnas.map(function (k) {
      return '<th>' + esc(k.titulo) + (k.unidad ? ' <span class="obr-linea">' + esc(k.unidad) + '</span>' : '') + '</th>';
    }).join('') + (dibujo ? '<th>Figura</th>' : '') + (quitar ? '<th></th>' : '') + '</tr></thead>';
  }

  // Una tabla con figura cuyas columnas miden lados de la figura (trabas, soportes): cada fila, dibujada con sus medidas.
  function conDibujo(c) { return !!(c.figura && global.DetalleArmadura.conLados(c.columnas)); }
  function dibujoFila(c, f) {
    return global.DetalleArmadura.figuraFila(c.figura, c.columnas, f, est.reunion ? 'l' : 'm') || '<span class="obr-linea">—</span>';
  }
  function celdaDibujo(c, f, i) { return '<td class="obr-tabla__fig" data-fig-fila="' + i + '">' + dibujoFila(c, f) + '</td>'; }

  function tabla(c, ed) {
    var filas = filasDe(c), fijas = !!(c.filas && c.filas.length), dis = ed ? '' : ' disabled', quitar = ed && !fijas;
    var dibujo = conDibujo(c);
    return '<table class="arm-table obr-tabla">' + cabezaTabla(c, fijas, quitar, dibujo) + '<tbody>' +
      filas.map(function (f, i) {
        return '<tr>' + (fijas ? '<td class="obr-fija">' + esc(f._fila) + '</td>' : '') + celdaTabla(c, f, i, dis) +
          (dibujo ? celdaDibujo(c, f, i) : '') +
          (quitar ? '<td><button type="button" class="arm-button obr-mini" data-accion="quitar-fila" data-fila="' + i +
            '">Quitar</button></td>' : '') + '</tr>';
      }).join('') + '</tbody></table>' +
      (quitar ? '<div><button type="button" class="arm-button obr-mini" data-accion="agregar-fila">Agregar fila</button></div>' : '');
  }

  function conImagen(o) { return !!(o.croquis_url || o.figura); }
  // En el modo reunión la figura va un tamaño más grande, como la letra.
  var MAYOR = { m: 'l', l: 'xl' };
  function tamFigura(tam) { return est.reunion ? MAYOR[tam] : tam; }

  // Una opción con croquis o figura es una tarjeta: el croquis, la barra dibujada y su nombre; la elegida, marcada.
  function botonOpcion(o, elegidas, dis, tarjeta) {
    var on = elegidas.indexOf(o.id) !== -1;
    var atr = ' data-accion="opcion" data-op="' + esc(o.id) + '" aria-pressed="' + on + '"' + dis + '>';
    if (!tarjeta) return '<button type="button" class="arm-button' + (on ? ' is-on' : '') + '"' + atr + esc(o.texto) + '</button>';
    return '<button type="button" class="obr-opcion' + (on ? ' is-on' : '') + '"' + atr +
      '<span class="arm-tag arm-tag--success obr-elegida">Elegida</span>' +
      (o.croquis_url ? '<img src="' + esc(o.croquis_url) + '" alt="' + esc(o.texto) + '">' : '') +
      A.figura.html(o.figura, tamFigura(o.croquis_url ? 'm' : 'l')) +
      '<span class="obr-opcion__texto">' + esc(o.texto) + '</span></button>';
  }

  function controlOpciones(c, v, dis) {
    var elegidas = Array.isArray(v) ? v : (v == null ? [] : [v]);
    var tarjeta = c.opciones.some(conImagen);
    return '<div class="' + (tarjeta ? 'obr-opciones' : 'obr-seg') + '">' + c.opciones.map(function (o) {
      return botonOpcion(o, elegidas, dis, tarjeta);
    }).join('') + '</div>';
  }

  var SI_NO = { tipo: 'opcion', opciones: [{ id: 'si', texto: 'Sí' }, { id: 'no', texto: 'No' }] };

  var CONTROLES = {
    opcion: controlOpciones,
    opciones: controlOpciones,
    si_no: function (c, v, dis) { return controlOpciones(SI_NO, v, dis); },
    // En el formulario, la unidad es el sufijo del campo.
    numero: function (c, v, dis, enFormulario) {
      var unidad = c.unidad ? '<span' + (enFormulario ? '' : ' class="obr-rotulo"') + '>' + esc(c.unidad) + '</span>' : '';
      return '<div class="' + (enFormulario ? 'obr-sufijo' : 'obr-num-fila') + '"><input type="text" inputmode="decimal" ' +
        'class="arm-input obr-num" data-campo="valor" value="' + esc(numero(v)) + '" aria-label="' + esc(c.texto) + '"' + dis + '>' +
        unidad + '</div>';
    },
    // La fecha se guarda como AAAA-MM-DD (lo que da el control del navegador).
    fecha: function (c, v, dis) {
      return '<input type="date" class="arm-input obr-fecha" data-campo="valor" value="' + esc(v == null ? '' : v) +
        '" aria-label="' + esc(c.texto) + '"' + dis + '>';
    },
    tabla: function (c, v, dis) { return tabla(c, !dis); },
    // El detalle se monta después de pintar (montarDetalles): acá, su lugar.
    detalle: function (c) { return '<div class="obr-detalle" data-detalle="' + esc(c.clave) + '"></div>'; },
    texto: function (c, v, dis) {
      return '<textarea class="arm-input" rows="1" data-campo="valor" aria-label="' + esc(c.texto) + '"' + dis + '>' +
        esc(v == null ? '' : v) + '</textarea>';
    }
  };

  function control(c, ed, enFormulario) {
    return (CONTROLES[c.tipo] || CONTROLES.texto)(c, valorDe(c.clave), ed ? '' : ' disabled', enFormulario);
  }

  // Respuesta corta (número, sí / no, fecha, pocas opciones sin croquis ni figura): va en la misma línea del criterio.
  function enLinea(c) {
    return c.tipo === 'numero' || c.tipo === 'si_no' || c.tipo === 'fecha' || (conOpciones(c) && F.opcionesCortas(c));
  }

  function bloqueObs(c, ed, abierta) {
    var obs = obsDe(c.clave);
    if (ed && abierta) {
      return '<div class="obr-obs"><span class="obr-rotulo">Observación</span>' +
        '<textarea class="arm-input" rows="1" aria-label="Observación" data-campo="obs">' + esc(obs) + '</textarea></div>';
    }
    return !ed && obs ? '<div class="obr-obs"><span class="obr-rotulo">Observación</span><div>' + esc(obs) + '</div></div>' : '';
  }

  // El croquis del criterio y su figura, lado a lado.
  function medios(c) {
    if (!c.croquis_url && !c.figura) return '';
    return '<div class="obr-medios">' + (c.croquis_url ? '<img class="obr-croquis" src="' + esc(c.croquis_url) + '" alt="">' : '') +
      A.figura.html(c.figura, tamFigura('l')) + '</div>';
  }

  function criterio(c, n, ed) {
    var abierta = !!(est.obsAbiertas[c.clave] || obsDe(c.clave)), linea = enLinea(c);
    return '<div class="obr-criterio' + (respondido(valorDe(c.clave)) ? ' is-ok' : '') + '" data-clave="' + esc(c.clave) +
      '" data-n="' + n + '"><span class="obr-n">' + n + '</span><div class="obr-criterio__cuerpo">' +
        '<div class="obr-criterio__cabeza"><div class="obr-criterio__texto">' + esc(c.texto) +
          (c.obligatorio ? ' <span class="arm-tag arm-tag--info obr-oblig">Obligatorio</span>' : '') + '</div>' +
          (linea ? control(c, ed) : '') +
          (ed && !abierta ? '<button type="button" class="arm-button obr-mini" data-accion="obs">Observación</button>' : '') + '</div>' +
        (c.ayuda ? '<div class="obr-ayuda">' + esc(c.ayuda) + '</div>' : '') + medios(c) +
        (linea ? '' : control(c, ed)) + bloqueObs(c, ed, abierta) +
      '</div></div>';
  }

  // ── «Datos de la obra»: un formulario compacto, como el acta del Excel (formulario.js decide dónde va cada campo) ──
  // La observación, discreta: un botón pequeño al final de la fila y, abierta o escrita, una línea debajo del campo.
  function obsCampo(c, ed, abierta) {
    var obs = obsDe(c.clave);
    if (ed && abierta) {
      return '<textarea class="arm-input obr-obs-campo" rows="1" placeholder="Observación" aria-label="Observación" ' +
        'data-campo="obs">' + esc(obs) + '</textarea>';
    }
    return !ed && obs ? '<div class="obr-obs obr-obs-campo">' + esc(obs) + '</div>' : '';
  }

  // Un campo: el rótulo a la izquierda y la respuesta a su lado (la tabla o las tarjetas con croquis, debajo y a lo
  // ancho). x: {c, etiqueta}; la etiqueta del complemento es lo que sigue a los dos puntos.
  function campo(x, ed) {
    var c = x.c, abierta = !!(est.obsAbiertas[c.clave] || obsDe(c.clave));
    return '<div class="obr-campo' + (F.esCampo(c) ? '' : ' obr-campo--ancho') + (respondido(valorDe(c.clave)) ? ' is-ok' : '') +
      '" data-clave="' + esc(c.clave) + '" data-etiqueta="' + esc(x.etiqueta) + '"><span class="obr-campo__rot">' +
      esc(x.etiqueta) + '</span><div class="obr-campo__val">' + medios(c) + control(c, ed, true) + '</div>' +
      (ed && !abierta ? '<button type="button" class="arm-button obr-mini obr-obs-btn" data-accion="obs">Observación</button>' : '') +
      (c.ayuda ? '<div class="obr-ayuda">' + esc(c.ayuda) + '</div>' : '') + obsCampo(c, ed, abierta) + '</div>';
  }

  // Lo que el sistema ya sabe de la obra (aSa y el programa): se muestra, no se pide. En el acta, lo que identifica la
  // obra va arriba a la izquierda (como «ID obra» en el Excel) y los pisos y ciclos del programa, con las cifras.
  function lista(items, max) {
    return items.slice(0, max).join(', ') + (items.length > max ? ' y ' + (items.length - max) + ' más' : '');
  }
  function soloLectura(filas) {
    return filas.filter(function (f) { return f[1]; }).map(function (f) {
      return '<div class="obr-campo obr-sistema"><span class="obr-campo__rot">' + esc(f[0]) + '</span><div class="obr-campo__val">' +
        '<div class="obr-ro">' + esc(f[1]) + '</div></div></div>';
    });
  }
  function datosDelSistema(v) {
    var o = v.obra || {}, ciclos = (o.ciclos || []).map(function (c) { return c.ciclo + (c.despacho ? ' (' + c.despacho + ')' : ''); });
    return {
      izquierda: soloLectura([['Obra', o.nombre], ['Código aSa', o.codigo], ['Cliente', o.cliente],
                              ['Constructora', o.constructora !== o.cliente ? o.constructora : '']]),
      derecha: soloLectura([['Pisos', lista(o.pisos || [], 12)], ['Ciclos', lista(ciclos, 8)], ['Protocolo creado', prot().creado]])
    };
  }

  // ── El índice (izquierda) y la sección a la vista (derecha), como en Cursos ──
  function indice() {
    return est.partes.map(function (p, k) {
      var n = cuenta(p), completa = n.total > 0 && n.ok === n.total;
      return '<button type="button" class="obr-ind' + (k === est.sec ? ' is-on' : '') + '" data-accion="ir-seccion" data-sec="' + k + '"' +
        (k === est.sec ? ' aria-current="true"' : '') + '><i>' + (completa ? '✓' : '') + '</i><span>' + (k + 1) + '. ' +
        esc(p.titulo || 'Sin título') + (n.faltan ? ' <b class="obr-ind__faltan">Faltan ' + n.faltan + '</b>' : '') + '</span><em>' +
        (n.total ? n.ok + '/' + n.total : '') + '</em></button>';
    }).join('');
  }

  function navegacion() {
    var n = est.partes.length;
    return '<div class="obr-nav"><button type="button" class="arm-button" data-accion="paso" data-paso="-1"' +
      (est.sec ? '' : ' disabled') + '>Anterior</button><span>' + (est.sec + 1) + ' / ' + n + '</span>' +
      '<button type="button" class="arm-button arm-button--primary" data-accion="paso" data-paso="1"' +
      (est.sec < n - 1 ? '' : ' disabled') + '>Siguiente</button></div>';
  }

  function hoja() {
    var p = est.partes[est.sec], ed = editable();
    return '<div class="obr-hoja__meta">Sección ' + (est.sec + 1) + ' de ' + est.partes.length + '</div>' +
      '<h3 class="obr-hoja__tit">' + esc(p.titulo || 'Sin título') + ' <span id="obrProtFaltanSec">' + tagFaltan(cuenta(p).faltan) +
        '</span></h3>' +
      (p.sistema ? F.html(p.criterios, function (x) { return campo(x, ed); }, datosDelSistema(est.vista))
                 : p.criterios.map(function (c, j) { return criterio(c, j + 1, ed); }).join('')) + navegacion();
  }

  // ── La barra de acciones ──
  // Con obligatorios sin responder no se marca revisado ni se cierra: el botón queda apagado y se dice cuántos faltan.
  function botonesBorrador(v, p) {
    var faltan = faltanTodos();
    return (p.plantilla_al_dia ? '' : '<button type="button" class="arm-button" data-accion="actualizar-plantilla">' +
        'Actualizar a la base v' + esc(v.plantilla_vigente) + '</button>') +
      (hayCambios() ? '<span class="arm-tag arm-tag--warning">Sin guardar</span>' : '') + tagFaltan(faltan) +
      '<button type="button" class="arm-button" data-accion="estado" data-estado="revisado"' + (faltan ? ' disabled' : '') +
        '>Marcar revisado</button>' +
      '<button type="button" class="arm-button arm-button--primary" data-accion="guardar"' + (hayCambios() ? '' : ' disabled') +
      '>Guardar</button>';
  }

  var BOTONES = {
    borrador: botonesBorrador,
    revisado: function () {
      var faltan = faltanTodos();
      return tagFaltan(faltan) + '<button type="button" class="arm-button" data-accion="estado" data-estado="borrador">Volver a borrador</button>' +
        '<button type="button" class="arm-button arm-button--primary" data-accion="estado" data-estado="cerrado"' + (faltan ? ' disabled' : '') +
        '>Cerrar protocolo</button>';
    },
    cerrado: function () {
      return '<button type="button" class="arm-button arm-button--primary" data-accion="nueva-version">Nueva versión</button>';
    }
  };

  function botones() {
    var v = est.vista, p = prot();
    if (!v.puede_editar) return '<span class="arm-tag obr-tag-neutra">Sólo lectura</span>';
    return p.ultima ? BOTONES[p.estado](v, p) : '';
  }

  function sello(p) {
    if (p.estado === 'cerrado') return 'Cerrado ' + p.cerrado;
    if (p.estado === 'revisado') return 'Revisado ' + p.revisado;
    return p.guardado ? 'Guardado ' + p.guardado : 'Creado ' + p.creado;
  }

  function segVersiones(v, p) {
    if (v.versiones.length < 2) return '';
    return '<span class="obr-grupo"><span class="obr-rotulo">Versión</span><span class="obr-seg">' +
      v.versiones.map(function (x) {
        return '<button type="button" class="arm-button' + (x.version === p.version ? ' is-on' : '') +
          '" data-accion="version" data-v="' + esc(x.version) + '">v' + esc(x.version) + '</button>';
      }).join('') + '</span></span>';
  }

  // Modo reunión, PDF y Enviar: para cualquier versión y estado.
  function salidas() {
    return '<span class="obr-grupo"><button type="button" class="arm-button" data-accion="reunion" id="obrProtReunion">' +
      (est.reunion ? 'Salir del modo reunión' : 'Modo reunión') + '</button>' +
      '<button type="button" class="arm-button" data-accion="pdf">PDF</button>' +
      '<button type="button" class="arm-button" data-accion="enviar">Enviar</button></span>';
  }

  function barra() {
    var v = est.vista, p = prot();
    return '<div class="arm-card obr-barra-prot">' +
      '<span class="obr-grupo">' + A.tagEstado(p.estado) + '<strong>v' + esc(p.version) + '</strong>' +
        '<span class="obr-linea">Base v' + esc(p.plantilla_version) + ' · ' + esc(sello(p)) + '</span></span>' +
      segVersiones(v, p) +
      '<span class="obr-derecha">' + salidas() + '<span class="obr-grupo" id="obrProtBotones"></span></span></div>';
  }

  // La cabecera, como la de un curso: volver a la lista, la obra y el avance.
  function cabecera(v) {
    var o = v.obra || {};
    return '<div class="obr-pcab"><button type="button" class="arm-button" data-accion="volver">← Todos los protocolos</button>' +
      '<div class="obr-ptit"><h2>' + esc(o.nombre || '') + '</h2><span class="obr-linea">' +
        esc([o.cliente, o.codigo ? 'aSa ' + o.codigo : ''].filter(Boolean).join(' · ')) + '</span></div>' +
      (v.protocolo ? '<div class="obr-pbar"><i><b id="obrProtBarra"></b></i><span id="obrProtAvance"></span></div>' : '') + '</div>';
  }

  // Lo que cambia al responder: avance, índice y botones. Los campos no se vuelven a dibujar (se perdería el cursor).
  function cuentas() {
    var total = 0, ok = 0;
    est.partes.forEach(function (p) { var n = cuenta(p); total += n.total; ok += n.ok; });
    poner('obrProtAvance', ok + ' de ' + total);
    var b = el('obrProtBarra');
    if (b) b.style.width = (total ? Math.round(100 * ok / total) : 0) + '%';
    var ind = el('obrProtIndice');
    if (ind) ind.innerHTML = indice();
    var bt = el('obrProtBotones');
    if (bt) bt.innerHTML = botones();
    var fs = el('obrProtFaltanSec');
    if (fs) fs.innerHTML = tagFaltan(cuenta(est.partes[est.sec]).faltan);
    return { total: total, ok: ok };
  }

  function alto(t) { t.style.height = 'auto'; t.style.height = (t.scrollHeight + 2) + 'px'; }

  function sinProtocolo(v) {
    if (v.plantilla_vigente) {
      return '<div class="arm-card obr-vacio">Sin protocolo.<div><button type="button" class="arm-button arm-button--primary" ' +
        'data-accion="crear">Crear protocolo</button></div></div>';
    }
    return '<div class="arm-card obr-vacio">Sin base publicada.' + (A.esAdmin()
      ? '<div><button type="button" class="arm-button" data-accion="ir-plantilla">Abrir la base</button></div>' : '') + '</div>';
  }

  // Cada detalle (Detalle de armadura) se monta en su lugar con su respuesta; al elegir, cuenta como un cambio más.
  function montarDetalles(raiz) {
    raiz.querySelectorAll('[data-detalle]').forEach(function (nodo) {
      var clave = nodo.getAttribute('data-detalle');
      global.DetalleArmadura.montar(nodo, {
        detalle: criterioDe(clave).detalle, valor: valorDe(clave), editable: editable(), tam: est.reunion ? 'xl' : 'l',
        alCambiar: function (v) { cambiar(clave, 'valor', v); }
      });
    });
  }

  function pintarHoja() {
    var h = el('obrProtHoja');
    h.innerHTML = hoja();
    h.querySelectorAll('textarea').forEach(alto);
    montarDetalles(h);
  }

  function pintar() {
    var v = est.vista, c = caja();
    if (!v) {
      c.innerHTML = '<div class="obr-pcab"><button type="button" class="arm-button" data-accion="volver">← Todos los protocolos</button></div>' +
        '<div class="arm-card obr-vacio">No se pudo leer el protocolo. Recarga la página.</div>';
      return;
    }
    if (!v.protocolo) { c.innerHTML = cabecera(v) + sinProtocolo(v); return; }
    c.innerHTML = cabecera(v) + barra() + '<div class="obr-pcont"><nav class="arm-card obr-indice" id="obrProtIndice" ' +
      'aria-label="Secciones del protocolo"></nav><section class="arm-card obr-hoja" id="obrProtHoja" aria-live="polite"></section></div>';
    pintarHoja();
    cuentas();
  }

  function irSeccion(k) {
    if (!prot() || k < 0 || k >= est.partes.length || k === est.sec) return;
    est.sec = k;
    pintarHoja();
    cuentas();
    var arriba = el('obrProtHoja').getBoundingClientRect().top;
    if (arriba < 0 && global.scrollBy) global.scrollBy(0, arriba - 96);
  }

  function nodoDe(clave) { return caja().querySelector('[data-clave="' + clave + '"]'); }

  function repintarCriterio(clave, foco) {
    var nodo = nodoDe(clave);
    if (!nodo) return;
    var envoltorio = document.createElement('div'), c = criterioDe(clave), ed = editable();
    envoltorio.innerHTML = nodo.classList.contains('obr-campo') ? campo({ c: c, etiqueta: nodo.getAttribute('data-etiqueta') }, ed)
      : criterio(c, nodo.getAttribute('data-n'), ed);
    var nuevo = envoltorio.firstChild;
    nodo.parentNode.replaceChild(nuevo, nodo);
    nuevo.querySelectorAll('textarea').forEach(alto);
    montarDetalles(nuevo);
    var f = foco && nuevo.querySelector(foco);
    if (f) f.focus();
  }

  function cambiar(clave, campo, valor) {
    (est.cambios[clave] = est.cambios[clave] || {})[campo] = valor;
    var nodo = nodoDe(clave);
    if (nodo) nodo.classList.toggle('is-ok', respondido(valorDe(clave)));
    cuentas();
  }

  // ── Acciones ──
  function limpiar() { est.cambios = {}; est.tablas = {}; est.obsAbiertas = {}; }

  function recibir(d) {
    est.vista = d;
    limpiar();
    est.partes = d && d.protocolo ? partesDe(d.protocolo.contenido) : [];
    if (est.sec >= est.partes.length) est.sec = 0;
    pintar();
  }

  function contenidoDe(d) { return d && d.protocolo && d.protocolo.contenido; }
  function porCrear(d) { return !!(d && !d.protocolo && d.plantilla_vigente); }

  // `crear`: la obra todavía no tiene protocolo y se abre para llenarlo («Llenar protocolo», «Agregar protocolo»).
  async function cargar(obra, version, crear) {
    unaVez();
    if (est.obra !== obra) est.sec = 0;
    est.obra = obra;
    limpiar();
    caja().innerHTML = '<div class="arm-card obr-vacio">Cargando…</div>';
    var d = await global.apiGet(ruta(version ? '?version=' + encodeURIComponent(version) : ''));
    if (est.obra !== obra) return;
    if (crear && porCrear(d)) { crearProtocolo(d); return; }
    await A.figura.preparar(contenidoDe(d));   // las figuras se dibujan con el catálogo ya leído
    if (est.obra === obra) recibir(d);
  }

  // Tras guardar o cambiar de estado, las listas (Obras y Protocolos) quedan al día.
  function alDia(d) {
    var p = d && d.protocolo, o = (d && d.obra) || {};
    if (p) {
      A.est.protocolos[est.obra] = Object.assign({}, A.est.protocolos[est.obra], {
        version: p.version, estado: p.estado, respondidos: p.avance.respondidos, total: p.avance.total,
        nombre: o.nombre, cliente: o.cliente, codigo: o.codigo });
    }
  }

  async function pedir(fin, cuerpo) {
    var d = await A.enviar(ruta(fin), cuerpo);
    if (d) {
      await A.figura.preparar(contenidoDe(d));
      recibir(d);
      alDia(d);
    }
    return d;
  }

  // `antes`: lo leído de la obra, para mostrarlo si no se pudo crear (el servidor ya dijo por qué).
  async function crearProtocolo(antes) {
    if (await pedir('/crear')) global.showToast('Protocolo creado.', 'success');
    else if (antes) recibir(antes);
  }

  async function guardar() {
    if (!hayCambios()) return true;
    if (est.ocupado) return false;
    est.ocupado = true;
    var d = await pedir('/guardar', { version: prot().version, respuestas: est.cambios });
    est.ocupado = false;
    if (d) global.showToast('Protocolo guardado.', 'success');
    return !!d;
  }

  var PREGUNTA_ESTADO = {
    revisado: function (p) { return '¿Marcar el protocolo v' + p.version + ' como revisado con el cliente?'; },
    cerrado: function (p) {
      return '¿Cerrar el protocolo v' + p.version + '?\n\nUn protocolo cerrado no se edita: un cambio posterior requiere una versión nueva.';
    },
    borrador: function (p) { return '¿Volver el protocolo v' + p.version + ' a borrador?'; }
  };
  var AVISO_ESTADO = { borrador: 'Protocolo en borrador.', revisado: 'Protocolo revisado con el cliente.', cerrado: 'Protocolo cerrado.' };

  async function cambiarEstado(nuevo) {
    if (!(await guardar())) return;   // lo escrito se guarda antes de cambiar de estado
    var p = prot(), n = cuentas(), faltan = n.total - n.ok, texto = PREGUNTA_ESTADO[nuevo](p);
    if (nuevo !== 'borrador' && faltan) texto += '\n\n' + faltan + (faltan === 1 ? ' criterio' : ' criterios') + ' sin responder.';
    if (!global.confirm(texto)) return;
    if (await pedir('/estado', { version: p.version, estado: nuevo })) global.showToast(AVISO_ESTADO[nuevo], 'success');
  }

  function avisoPerdidas(base, d) {
    global.showToast(base + (d.perdidas ? ' ' + d.perdidas + ' respuestas no aplican a la base vigente.' : ''),
                     d.perdidas ? 'warning' : 'success');
  }

  async function nuevaVersion() {
    var p = prot();
    if (!global.confirm('¿Crear la versión v' + (p.version + 1) + '?\n\nHereda las respuestas de la v' + p.version + '.')) return;
    var d = await pedir('/nueva-version');
    if (d) avisoPerdidas('Versión v' + d.protocolo.version + ' creada.', d);
  }

  async function actualizarPlantilla() {
    if (!(await guardar())) return;
    if (!global.confirm('¿Actualizar a la base v' + est.vista.plantilla_vigente + '?\n\nLas respuestas de criterios ' +
                        'eliminados o modificados se descartan.')) return;
    var d = await pedir('/actualizar-plantilla');
    if (d) avisoPerdidas('Protocolo actualizado a la base v' + est.vista.plantilla_vigente + '.', d);
  }

  // ── Modo reunión: pantalla completa, una sección, letra grande ──
  // La clase basta (la vista queda fija sobre toda la ventana); la pantalla completa del navegador, si la da, es de la
  // página entera: así los avisos y la ventana «Enviar protocolo» se siguen viendo encima.
  function pantallaCompleta(on) {
    var raiz = document.documentElement, pantalla = document.fullscreenElement;
    if (on && !pantalla && raiz.requestFullscreen) raiz.requestFullscreen().catch(function () {});
    if (!on && pantalla && document.exitFullscreen) document.exitFullscreen().catch(function () {});
  }

  function reunion(on) {
    est.reunion = on;
    caja().classList.toggle('is-reunion', on);
    poner('obrProtReunion', on ? 'Salir del modo reunión' : 'Modo reunión');
    if (prot() && el('obrProtHoja')) pintarHoja();   // la figura cambia de tamaño
    pantallaCompleta(on);
  }

  // Esc (o salir de la pantalla completa del navegador) sale también del modo reunión.
  function alCambiarPantalla() { if (!document.fullscreenElement && est.reunion) reunion(false); }

  // El PDF y el correo llevan lo guardado: lo escrito se guarda antes.
  async function salida(hacer) {
    if (await guardar()) hacer({ vista: est.vista, ruta: ruta });
  }

  function elegir(boton) {
    var nodo = boton.closest('[data-clave]'), clave = nodo.getAttribute('data-clave');
    var c = criterioDe(clave), op = boton.getAttribute('data-op'), v = valorDe(clave), nuevo;
    if (c.tipo === 'opciones') {
      nuevo = Array.isArray(v) ? v.slice() : [];
      var i = nuevo.indexOf(op);
      if (i === -1) nuevo.push(op); else nuevo.splice(i, 1);
    } else {
      nuevo = v === op ? null : op;   // otro clic sobre la elegida la quita
    }
    var marcadas = Array.isArray(nuevo) ? nuevo : (nuevo == null ? [] : [nuevo]);
    nodo.querySelectorAll('[data-accion="opcion"]').forEach(function (b) {
      var on = marcadas.indexOf(b.getAttribute('data-op')) !== -1;
      b.classList.toggle('is-on', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    cambiar(clave, 'valor', nuevo);
  }

  function fila(b, clave, agregar) {
    var filas = filasDe(criterioDe(clave));
    if (agregar) filas.push({}); else filas.splice(Number(b.getAttribute('data-fila')), 1);
    if (!filas.length) filas.push({});
    cambiar(clave, 'valor', filas);
    repintarCriterio(clave, agregar ? 'tbody tr:last-child input' : '');
  }

  var ACCIONES = {
    'opcion': function (b) { elegir(b); },
    'obs': function (b, clave) { est.obsAbiertas[clave] = true; repintarCriterio(clave, 'textarea[data-campo="obs"]'); },
    'agregar-fila': function (b, clave) { fila(b, clave, true); },
    'quitar-fila': function (b, clave) { fila(b, clave, false); },
    'guardar': function () { guardar(); },
    'estado': function (b) { cambiarEstado(b.getAttribute('data-estado')); },
    'nueva-version': function () { nuevaVersion(); },
    'actualizar-plantilla': function () { actualizarPlantilla(); },
    'crear': function () { crearProtocolo(); },
    'ir-plantilla': function () { if (salir()) A.protocolos.base(); },
    'volver': function () { if (salir()) A.protocolos.lista(); },
    'ir-seccion': function (b) { irSeccion(Number(b.getAttribute('data-sec'))); },
    'paso': function (b) { irSeccion(est.sec + Number(b.getAttribute('data-paso'))); },
    'version': function (b) { if (salir()) cargar(est.obra, b.getAttribute('data-v')); },
    'reunion': function () { reunion(!est.reunion); },
    'pdf': function () { salida(A.envio.pdf); },
    'enviar': function () { salida(A.envio.abrir); }
  };

  function alClic(ev) {
    var b = ev.target.closest('[data-accion]');
    if (!b || b.disabled) return;
    var nodo = b.closest('[data-clave]');
    var hacer = ACCIONES[b.getAttribute('data-accion')];
    if (hacer) hacer(b, nodo && nodo.getAttribute('data-clave'));
  }

  function alEscribir(ev) {
    var campo = ev.target.getAttribute && ev.target.getAttribute('data-campo');
    if (!campo) return;
    var clave = ev.target.closest('[data-clave]').getAttribute('data-clave');
    if (ev.target.tagName === 'TEXTAREA') alto(ev.target);
    if (campo !== 'celda') { cambiar(clave, campo, ev.target.value); return; }
    var c = criterioDe(clave), filas = filasDe(c), i = Number(ev.target.getAttribute('data-fila'));
    filas[i][ev.target.getAttribute('data-col')] = ev.target.value;
    cambiar(clave, 'valor', filas);
    var fig = conDibujo(c) && ev.target.closest('tr').querySelector('[data-fig-fila]');
    if (fig) fig.innerHTML = dibujoFila(c, filas[i]);   // la figura de la fila sigue a lo que se escribe
  }

  // Un croquis muy apaisado (la malla de un muro entero) ocupa la fila completa: en una tarjeta angosta no se lee.
  function alCargarImagen(ev) {
    var img = ev.target, tarjeta = img.tagName === 'IMG' && img.closest('.obr-opcion');
    if (tarjeta && img.naturalWidth > 3 * img.naturalHeight) tarjeta.classList.add('is-ancha');
  }

  function aLaVista() {
    var tab = el('tab-obr_protocolos');
    return !!(prot() && tab && tab.classList.contains('active') && caja().style.display !== 'none');
  }

  // Las flechas del teclado pasan de sección mientras se mira el protocolo y no se escribe (como en Cursos); Esc sale
  // del modo reunión.
  var FLECHAS = { ArrowRight: 1, ArrowLeft: -1 };
  function alTeclear(ev) {
    if (!aLaVista()) return;
    if (ev.key === 'Escape' && est.reunion && !global.isModalOpen('obrPrEnviarModal')) { reunion(false); return; }
    if (!FLECHAS[ev.key] || /input|textarea|select/i.test((document.activeElement || {}).tagName || '')) return;
    irSeccion(est.sec + FLECHAS[ev.key]);
    ev.preventDefault();
  }

  // Salir del protocolo o cambiar de versión con cambios sin guardar: se pregunta.
  function salir() {
    if (hayCambios() && !global.confirm('Hay cambios sin guardar en el protocolo.\n\n¿Salir sin guardar?')) return false;
    limpiar();
    if (est.reunion) reunion(false);
    return true;
  }

  function unaVez() {
    if (est.listo) return;
    est.listo = true;
    caja().addEventListener('click', alClic);
    caja().addEventListener('input', alEscribir);
    caja().addEventListener('load', alCargarImagen, true);
    document.addEventListener('keydown', alTeclear);
    document.addEventListener('fullscreenchange', alCambiarPantalla);
    global.addEventListener('beforeunload', function (ev) {
      if (hayCambios()) { ev.preventDefault(); ev.returnValue = ''; }
    });
  }

  A.protocolo = { cargar: cargar, salir: salir, hayCambios: hayCambios, obra: function () { return est.obra; } };
})(window);
