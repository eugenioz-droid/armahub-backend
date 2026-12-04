/* obras_registro/protocolo.js — el Protocolo de cubicación de una obra (3-dic, programa fila 8.2; SPECS §5.3), en la
 * pestaña Protocolo de la ficha de la obra (caluga Obras). Rescatado de la rama `protocolo` del 22-nov.
 *
 * Los criterios vienen de la plantilla de la empresa (nada fijo acá): cada uno se responde según su tipo: una
 * opción, varias, sí / no, número, texto o tabla. Las opciones con croquis se eligen con un clic sobre el croquis.
 * Lo que el sistema ya sabe de la obra (cliente y código de aSa en la cabecera de la ventana; pisos y ciclos del
 * programa) se muestra y no se pide.
 *
 *   GET  /protocolo/obra/{id}?version=n       la ficha, las versiones y el protocolo
 *   POST /protocolo/obra/{id}/crear           versión 1 desde la plantilla vigente
 *   POST …/guardar                            sólo los criterios cambiados (guardado no destructivo)
 *   POST …/estado                             borrador ⇄ revisado → cerrado
 *   POST …/nueva-version                      desde un cerrado; hereda las respuestas
 *   POST …/actualizar-plantilla               el borrador pasa a la plantilla vigente
 *
 * Sólo el borrador de la última versión se edita. Lo edita cualquier usuario interno (usuario 3-dic).
 */
(function (global) {
  'use strict';
  var A = global.Obr, esc = A.esc, el = A.el, poner = A.poner;
  // cambios: {clave: {valor?, obs?}} sin guardar. tablas: filas en edición de cada criterio de tabla.
  var est = { obra: '', vista: null, cambios: {}, tablas: {}, obsAbiertas: {}, filtro: '', listo: false, ocupado: false };

  function caja() { return el('obrProtocolo'); }
  function prot() { return est.vista && est.vista.protocolo; }
  function ruta(fin) { return '/protocolo/obra/' + encodeURIComponent(est.obra) + (fin || ''); }
  function editable() {
    var p = prot();
    return !!(p && est.vista.puede_editar && p.estado === 'borrador' && p.ultima);
  }
  function hayCambios() { return Object.keys(est.cambios).length > 0; }
  function conOpciones(c) { return c.tipo === 'opcion' || c.tipo === 'opciones'; }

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
  // Mismo criterio que el servidor (protocolo.avance): vacío no cuenta como respondido.
  function respondido(v) {
    if (v == null) return false;
    if (Array.isArray(v)) return v.some(celdaConTexto);
    return String(v).trim() !== '';
  }
  function numero(v) {
    if (typeof v === 'number') return v.toLocaleString('es-CL', { maximumFractionDigits: 6 });
    return v == null ? '' : String(v);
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

  function cabezaTabla(c, fijas, quitar) {
    return '<thead><tr>' + (fijas ? '<th></th>' : '') + c.columnas.map(function (k) {
      return '<th>' + esc(k.titulo) + (k.unidad ? ' <span class="obr-linea">' + esc(k.unidad) + '</span>' : '') + '</th>';
    }).join('') + (quitar ? '<th></th>' : '') + '</tr></thead>';
  }

  function tabla(c, ed) {
    var filas = filasDe(c), fijas = !!(c.filas && c.filas.length), dis = ed ? '' : ' disabled', quitar = ed && !fijas;
    return '<table class="arm-table obr-tabla">' + cabezaTabla(c, fijas, quitar) + '<tbody>' +
      filas.map(function (f, i) {
        return '<tr>' + (fijas ? '<td class="obr-fija">' + esc(f._fila) + '</td>' : '') + celdaTabla(c, f, i, dis) +
          (quitar ? '<td><button type="button" class="arm-button obr-mini" data-accion="quitar-fila" data-fila="' + i +
            '">Quitar</button></td>' : '') + '</tr>';
      }).join('') + '</tbody></table>' +
      (quitar ? '<div><button type="button" class="arm-button obr-mini" data-accion="agregar-fila">Agregar fila</button></div>' : '');
  }

  function botonOpcion(o, elegidas, dis, conCroquis) {
    var on = elegidas.indexOf(o.id) !== -1;
    var atr = ' data-accion="opcion" data-op="' + esc(o.id) + '" aria-pressed="' + on + '"' + dis + '>';
    if (!conCroquis) return '<button type="button" class="arm-button' + (on ? ' is-on' : '') + '"' + atr + esc(o.texto) + '</button>';
    return '<button type="button" class="obr-opcion' + (on ? ' is-on' : '') + '"' + atr +
      (o.croquis_url ? '<img src="' + esc(o.croquis_url) + '" alt="' + esc(o.texto) + '">' : '<span></span>') +
      '<span class="obr-opcion__texto">' + esc(o.texto) + '</span></button>';
  }

  function controlOpciones(c, v, dis) {
    var elegidas = Array.isArray(v) ? v : (v == null ? [] : [v]);
    var conCroquis = c.opciones.some(function (o) { return o.croquis_url; });
    return '<div class="' + (conCroquis ? 'obr-opciones' : 'obr-seg') + '">' + c.opciones.map(function (o) {
      return botonOpcion(o, elegidas, dis, conCroquis);
    }).join('') + '</div>';
  }

  var SI_NO = { tipo: 'opcion', opciones: [{ id: 'si', texto: 'Sí' }, { id: 'no', texto: 'No' }] };

  var CONTROLES = {
    opcion: controlOpciones,
    opciones: controlOpciones,
    si_no: function (c, v, dis) { return controlOpciones(SI_NO, v, dis); },
    numero: function (c, v, dis) {
      return '<div class="obr-num-fila"><input type="text" inputmode="decimal" class="arm-input obr-num" data-campo="valor" value="' +
        esc(numero(v)) + '" aria-label="' + esc(c.texto) + '"' + dis + '>' +
        (c.unidad ? '<span class="obr-rotulo">' + esc(c.unidad) + '</span>' : '') + '</div>';
    },
    tabla: function (c, v, dis) { return tabla(c, !dis); },
    texto: function (c, v, dis) {
      return '<textarea class="arm-input" rows="1" data-campo="valor" aria-label="' + esc(c.texto) + '"' + dis + '>' +
        esc(v == null ? '' : v) + '</textarea>';
    }
  };

  function control(c, ed) {
    return (CONTROLES[c.tipo] || CONTROLES.texto)(c, valorDe(c.clave), ed ? '' : ' disabled');
  }

  // Respuesta corta (número, sí / no, pocas opciones sin croquis): va en la misma línea del criterio.
  function enLinea(c) {
    if (c.tipo === 'numero' || c.tipo === 'si_no') return true;
    if (!conOpciones(c) || c.opciones.some(function (o) { return o.croquis_url; })) return false;
    return c.opciones.map(function (o) { return o.texto; }).join('').length <= 40;
  }

  function bloqueObs(c, ed, abierta) {
    var obs = obsDe(c.clave);
    if (ed && abierta) {
      return '<div class="obr-obs"><span class="obr-rotulo">Observación</span>' +
        '<textarea class="arm-input" rows="1" aria-label="Observación" data-campo="obs">' + esc(obs) + '</textarea></div>';
    }
    return !ed && obs ? '<div class="obr-obs"><span class="obr-rotulo">Observación</span><div>' + esc(obs) + '</div></div>' : '';
  }

  function criterio(c, n, ed) {
    var abierta = !!(est.obsAbiertas[c.clave] || obsDe(c.clave)), linea = enLinea(c);
    return '<div class="obr-criterio' + (respondido(valorDe(c.clave)) ? ' is-ok' : '') + '" data-clave="' + esc(c.clave) +
      '" data-n="' + n + '"><span class="obr-n">' + n + '</span><div class="obr-criterio__cuerpo">' +
        '<div class="obr-criterio__cabeza"><div class="obr-criterio__texto">' + esc(c.texto) + '</div>' +
          (linea ? control(c, ed) : '') +
          (ed && !abierta ? '<button type="button" class="arm-button obr-mini" data-accion="obs">Observación</button>' : '') + '</div>' +
        (c.ayuda ? '<div class="obr-ayuda">' + esc(c.ayuda) + '</div>' : '') +
        (c.croquis_url ? '<img class="obr-croquis" src="' + esc(c.croquis_url) + '" alt="">' : '') +
        (linea ? '' : control(c, ed)) + bloqueObs(c, ed, abierta) +
      '</div></div>';
  }

  function seccion(s, i, ed) {
    var filas = '', ok = 0;
    s.criterios.forEach(function (c, j) {
      var r = respondido(valorDe(c.clave));
      if (r) ok += 1;
      if (est.filtro !== 'pendientes' || !r) filas += criterio(c, j + 1, ed);
    });
    return filas ? '<div class="arm-card obr-seccion"><h3>' + esc(s.titulo) + '<span class="obr-linea" data-cuenta="' + i + '">' +
      ok + ' / ' + s.criterios.length + '</span></h3>' + filas + '</div>' : '';
  }

  function secciones() {
    var ed = editable();
    var html = prot().contenido.secciones.map(function (s, i) { return seccion(s, i, ed); }).join('');
    return html || '<div class="arm-card obr-vacio">Sin criterios pendientes.</div>';
  }

  // ── La barra de acciones ──
  function botonesBorrador(v, p) {
    return (p.plantilla_al_dia ? '' : '<button type="button" class="arm-button" data-accion="actualizar-plantilla">' +
        'Actualizar a plantilla v' + esc(v.plantilla_vigente) + '</button>') +
      (hayCambios() ? '<span class="arm-tag arm-tag--warning">Sin guardar</span>' : '') +
      '<button type="button" class="arm-button" data-accion="estado" data-estado="revisado">Marcar revisado</button>' +
      '<button type="button" class="arm-button arm-button--primary" data-accion="guardar"' + (hayCambios() ? '' : ' disabled') +
      '>Guardar</button>';
  }

  var BOTONES = {
    borrador: botonesBorrador,
    revisado: function () {
      return '<button type="button" class="arm-button" data-accion="estado" data-estado="borrador">Volver a borrador</button>' +
        '<button type="button" class="arm-button arm-button--primary" data-accion="estado" data-estado="cerrado">Cerrar protocolo</button>';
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

  function barra() {
    var v = est.vista, p = prot();
    return '<div class="arm-card obr-barra-prot">' +
      '<span class="obr-grupo">' + A.tagEstado(p.estado) + '<strong>v' + esc(p.version) + '</strong>' +
        '<strong id="obrProtAvance"></strong>' +
        '<span class="obr-linea">Plantilla v' + esc(p.plantilla_version) + ' · ' + esc(sello(p)) + '</span></span>' +
      segVersiones(v, p) +
      '<span class="obr-grupo"><span class="obr-rotulo">Ver</span><span class="obr-seg">' +
        '<button type="button" class="arm-button' + (est.filtro ? '' : ' is-on') + '" data-accion="ver" data-ver="" id="obrVerTodos"></button>' +
        '<button type="button" class="arm-button' + (est.filtro ? ' is-on' : '') + '" data-accion="ver" data-ver="pendientes" id="obrVerPend"></button>' +
      '</span></span>' +
      '<span class="obr-derecha" id="obrProtBotones"></span></div>';
  }

  // Lo que el programa ya sabe de la obra (pisos y ciclos con su despacho): se muestra, no se pide.
  function lista(items, max) {
    return items.slice(0, max).join(', ') + (items.length > max ? ' y ' + (items.length - max) + ' más' : '');
  }
  function ficha(o) {
    var pisos = o.pisos || [], ciclos = o.ciclos || [];
    if (!pisos.length && !ciclos.length) return '';
    return '<div class="arm-card obr-ficha"><span class="obr-rotulo">Del programa</span>' +
      (pisos.length ? '<span><b>Pisos</b> ' + esc(lista(pisos, 12)) + '</span>' : '') +
      (ciclos.length ? '<span><b>Ciclos</b> ' + esc(lista(ciclos.map(function (c) {
        return c.ciclo + (c.despacho ? ' (' + c.despacho + ')' : '');
      }), 8)) + '</span>' : '') + '</div>';
  }

  // Lo que cambia al responder: cuentas y botones. Los campos no se vuelven a dibujar (se perdería el cursor).
  function cuentas() {
    var total = 0, ok = 0;
    prot().contenido.secciones.forEach(function (s, i) {
      var n = s.criterios.filter(function (c) { return respondido(valorDe(c.clave)); }).length;
      total += s.criterios.length; ok += n;
      var cuenta = caja().querySelector('[data-cuenta="' + i + '"]');
      if (cuenta) cuenta.textContent = n + ' / ' + s.criterios.length;
    });
    poner('obrProtAvance', ok + ' de ' + total);
    poner('obrVerTodos', 'Todos ' + total);
    poner('obrVerPend', 'Pendientes ' + (total - ok));
    var b = el('obrProtBotones');
    if (b) b.innerHTML = botones();
    return { total: total, ok: ok };
  }

  function alto(t) { t.style.height = 'auto'; t.style.height = (t.scrollHeight + 2) + 'px'; }

  function sinProtocolo(v) {
    if (v.plantilla_vigente) {
      return '<div class="arm-card obr-vacio">Sin protocolo.<div><button type="button" class="arm-button arm-button--primary" ' +
        'data-accion="crear">Crear protocolo</button></div></div>';
    }
    return '<div class="arm-card obr-vacio">Sin plantilla publicada.' + (A.esAdmin()
      ? '<div><button type="button" class="arm-button" data-accion="ir-plantilla">Abrir Plantilla</button></div>' : '') + '</div>';
  }

  function pintar() {
    var v = est.vista, c = caja();
    if (!v) { c.innerHTML = '<div class="arm-card obr-vacio">No se pudo leer el protocolo. Recarga la página.</div>'; return; }
    if (!v.protocolo) { c.innerHTML = ficha(v.obra) + sinProtocolo(v); return; }
    c.innerHTML = barra() + ficha(v.obra) + '<div id="obrSecciones" class="obr-vista">' + secciones() + '</div>';
    cuentas();
    c.querySelectorAll('textarea').forEach(alto);
  }

  function repintarCriterio(clave, foco) {
    var nodo = caja().querySelector('.obr-criterio[data-clave="' + clave + '"]');
    if (!nodo) return;
    var envoltorio = document.createElement('div');
    envoltorio.innerHTML = criterio(criterioDe(clave), nodo.getAttribute('data-n'), editable());
    var nuevo = envoltorio.firstChild;
    nodo.parentNode.replaceChild(nuevo, nodo);
    nuevo.querySelectorAll('textarea').forEach(alto);
    var f = foco && nuevo.querySelector(foco);
    if (f) f.focus();
  }

  function cambiar(clave, campo, valor) {
    (est.cambios[clave] = est.cambios[clave] || {})[campo] = valor;
    var nodo = caja().querySelector('.obr-criterio[data-clave="' + clave + '"]');
    if (nodo) nodo.classList.toggle('is-ok', respondido(valorDe(clave)));
    cuentas();
  }

  // ── Acciones ──
  function limpiar() { est.cambios = {}; est.tablas = {}; est.obsAbiertas = {}; }

  function recibir(d) {
    est.vista = d;
    limpiar();
    pintar();
  }

  async function cargar(obra, version) {
    unaVez();
    est.obra = obra;
    limpiar();
    if (!version) est.filtro = '';
    caja().innerHTML = '<div class="arm-card obr-vacio">Cargando…</div>';
    var d = await global.apiGet(ruta(version ? '?version=' + encodeURIComponent(version) : ''));
    if (est.obra === obra) recibir(d);
  }

  // Tras guardar o cambiar de estado, la columna Protocolo de la lista de Obras queda al día.
  function alDia(d) {
    var p = d && d.protocolo;
    if (p) A.est.protocolos[est.obra] = { version: p.version, estado: p.estado, respondidos: p.avance.respondidos, total: p.avance.total };
  }

  async function pedir(fin, cuerpo) {
    var d = await A.enviar(ruta(fin), cuerpo);
    if (d) { recibir(d); alDia(d); }
    return d;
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
    global.showToast(base + (d.perdidas ? ' ' + d.perdidas + ' respuestas no aplican a la plantilla vigente.' : ''),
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
    if (!global.confirm('¿Actualizar a la plantilla v' + est.vista.plantilla_vigente + '?\n\nLas respuestas de criterios ' +
                        'eliminados o modificados se descartan.')) return;
    var d = await pedir('/actualizar-plantilla');
    if (d) avisoPerdidas('Plantilla actualizada.', d);
  }

  function elegir(boton) {
    var nodo = boton.closest('.obr-criterio'), clave = nodo.getAttribute('data-clave');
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

  function ver(b) {
    est.filtro = b.getAttribute('data-ver') || '';
    el('obrVerTodos').classList.toggle('is-on', !est.filtro);
    el('obrVerPend').classList.toggle('is-on', !!est.filtro);
    el('obrSecciones').innerHTML = secciones();
    cuentas();
    caja().querySelectorAll('textarea').forEach(alto);
  }

  function irPlantilla() {
    if (!salir()) return;
    global.hideModal('obrObraModal');
    A.est.obra = null;
    global.switchTab('obr_plantilla');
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
    'crear': function () { pedir('/crear'); },
    'ir-plantilla': irPlantilla,
    'version': function (b) { if (salir()) cargar(est.obra, b.getAttribute('data-v')); },
    'ver': ver
  };

  function alClic(ev) {
    var b = ev.target.closest('[data-accion]');
    if (!b || b.disabled) return;
    var nodo = b.closest('.obr-criterio');
    var hacer = ACCIONES[b.getAttribute('data-accion')];
    if (hacer) hacer(b, nodo && nodo.getAttribute('data-clave'));
  }

  function alEscribir(ev) {
    var campo = ev.target.getAttribute && ev.target.getAttribute('data-campo');
    if (!campo) return;
    var clave = ev.target.closest('.obr-criterio').getAttribute('data-clave');
    if (ev.target.tagName === 'TEXTAREA') alto(ev.target);
    if (campo !== 'celda') { cambiar(clave, campo, ev.target.value); return; }
    var filas = filasDe(criterioDe(clave));
    filas[Number(ev.target.getAttribute('data-fila'))][ev.target.getAttribute('data-col')] = ev.target.value;
    cambiar(clave, 'valor', filas);
  }

  // Salir de la obra o cambiar de versión con cambios sin guardar: se pregunta.
  function salir() {
    if (hayCambios() && !global.confirm('Hay cambios sin guardar en el protocolo.\n\n¿Salir sin guardar?')) return false;
    limpiar();
    return true;
  }

  // Al abrir otra obra: el protocolo se vuelve a leer cuando se abra su sección.
  function olvidar() { est.obra = ''; est.vista = null; limpiar(); }

  function unaVez() {
    if (est.listo) return;
    est.listo = true;
    caja().addEventListener('click', alClic);
    caja().addEventListener('input', alEscribir);
    global.addEventListener('beforeunload', function (ev) {
      if (hayCambios()) { ev.preventDefault(); ev.returnValue = ''; }
    });
  }

  A.protocolo = { cargar: cargar, salir: salir, hayCambios: hayCambios, olvidar: olvidar,
                  obra: function () { return est.obra; } };
})(window);
