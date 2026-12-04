/* obras_registro/plantilla.js — la plantilla del Protocolo de cubicación (3-dic, programa fila 8.1), pestaña «Plantilla»
 * de la caluga Obras. Rescatada de la rama `protocolo` del 22-nov.
 *
 * Sólo administración. Secciones → criterios → opciones con su croquis: agregar, editar, quitar y reordenar. Se
 * trabaja sobre una copia en la pantalla; «Guardar» la deja como borrador (las obras no la ven) y «Publicar» la
 * deja vigente. Sin plantilla, «Cargar plantilla inicial» sube el Excel «Protocolo 2025» (datos, no código).
 *
 *   GET  /protocolo/plantilla             el borrador si hay uno; si no, la vigente
 *   POST /protocolo/plantilla             guarda el borrador {contenido, revision}
 *   POST /protocolo/plantilla/publicar    el borrador pasa a vigente
 *   POST /protocolo/plantilla/descartar   borra el borrador
 *   POST /protocolo/plantilla/inicial     carga inicial (sólo si no hay ninguna plantilla)
 *   POST /protocolo/plantilla/croquis     sube un croquis (multipart: archivo)
 */
(function (global) {
  'use strict';
  var A = global.Obr, esc = A.esc, el = A.el;
  // cont: la copia en edición. abierto: «sección-criterio» del criterio con el editor abierto.
  var est = { datos: null, cont: null, sucio: false, abierto: '', destino: null, listo: false, ocupado: false };

  var TIPOS = [['opcion', 'Una opción'], ['opciones', 'Varias opciones'], ['si_no', 'Sí / No'], ['numero', 'Número'],
               ['texto', 'Texto'], ['tabla', 'Tabla']];
  var NUEVO = {
    opciones: function () { return { id: '', texto: '', croquis: '', croquis_url: '' }; },
    columnas: function () { return { id: '', titulo: '', unidad: '' }; },
    filas: function () { return ''; }
  };

  function caja() { return el('obrPlantilla'); }
  function copia(x) { return JSON.parse(JSON.stringify(x)); }
  function conOpciones(c) { return c.tipo === 'opcion' || c.tipo === 'opciones'; }
  function plural(n, uno, varios) { return n + ' ' + (n === 1 ? uno : varios); }

  // ── Dibujo ──
  function mover(que, i, n) {
    return '<button type="button" class="arm-button obr-mini" data-accion="subir-' + que + '"' + (i === 0 ? ' disabled' : '') +
      '>↑ Subir</button><button type="button" class="arm-button obr-mini" data-accion="bajar-' + que + '"' +
      (i === n - 1 ? ' disabled' : '') + '>↓ Bajar</button>';
  }
  function quitar(accion, texto) {   // en rojo sólo la sección entera: con una por línea, la pantalla quedaba roja
    return '<button type="button" class="arm-button obr-mini' + (accion === 'quitar-seccion' ? ' arm-button--danger' : '') +
      '" data-accion="' + accion + '">' + texto + '</button>';
  }
  function campo(rotulo, cuerpo) { return '<div class="obr-campo"><span>' + rotulo + '</span>' + cuerpo + '</div>'; }
  function agregar(lista, texto) {
    return '<div><button type="button" class="arm-button obr-mini" data-accion="agregar-item" data-lista="' + lista + '">' +
      texto + '</button></div>';
  }

  function miniatura(item) {
    return item.croquis_url ? '<img class="obr-miniatura" src="' + esc(item.croquis_url) + '" alt="">'
      : '<span class="obr-miniatura obr-miniatura--vacia">' + (item.croquis ? 'Croquis' : 'Sin croquis') + '</span>';
  }
  function botonesCroquis(item) {
    return '<button type="button" class="arm-button obr-mini" data-accion="croquis">' + (item.croquis ? 'Cambiar croquis' : 'Elegir croquis') +
      '</button>' + (item.croquis ? '<button type="button" class="arm-button obr-mini" data-accion="quitar-croquis">Quitar croquis</button>' : '');
  }

  function editorOpciones(c) {
    return campo('Opciones', c.opciones.map(function (o, k) {
      return '<div class="obr-fila" data-lista="opciones" data-o="' + k + '">' + miniatura(o) +
        '<input type="text" class="arm-input" data-campo="item-texto" value="' + esc(o.texto) + '" placeholder="Opción">' +
        botonesCroquis(o) + mover('item', k, c.opciones.length) + quitar('quitar-item', 'Quitar') + '</div>';
    }).join('') + agregar('opciones', 'Agregar opción'));
  }

  function editorTabla(c) {
    return campo('Columnas', c.columnas.map(function (k, n) {
      return '<div class="obr-fila" data-lista="columnas" data-o="' + n + '">' +
        '<input type="text" class="arm-input" data-campo="item-titulo" value="' + esc(k.titulo) + '" placeholder="Columna">' +
        '<input type="text" class="arm-input obr-corto" data-campo="item-unidad" value="' + esc(k.unidad) + '" placeholder="Unidad">' +
        mover('item', n, c.columnas.length) + quitar('quitar-item', 'Quitar') + '</div>';
    }).join('') + agregar('columnas', 'Agregar columna')) +
    campo('Filas fijas', c.filas.map(function (f, n) {
      return '<div class="obr-fila" data-lista="filas" data-o="' + n + '">' +
        '<input type="text" class="arm-input" data-campo="item-fila" value="' + esc(f) + '" placeholder="Fila">' +
        mover('item', n, c.filas.length) + quitar('quitar-item', 'Quitar') + '</div>';
    }).join('') + agregar('filas', 'Agregar fila fija'));
  }

  function editorPorTipo(c) {
    if (c.tipo === 'numero') {
      return campo('Unidad', '<input type="text" class="arm-input" data-campo="unidad" value="' + esc(c.unidad) + '" style="width:140px;">');
    }
    if (conOpciones(c)) return editorOpciones(c);
    return c.tipo === 'tabla' ? editorTabla(c) : '';
  }

  function editor(c, j) {
    return '<div class="obr-editor" data-c="' + j + '">' +
      campo('Texto', '<textarea class="arm-input" rows="2" data-campo="texto">' + esc(c.texto) + '</textarea>') +
      campo('Tipo de respuesta', '<span class="obr-seg">' + TIPOS.map(function (t) {
        return '<button type="button" class="arm-button' + (c.tipo === t[0] ? ' is-on' : '') + '" data-accion="tipo" data-tipo="' + t[0] +
          '">' + t[1] + '</button>';
      }).join('') + '</span>') + editorPorTipo(c) +
      campo('Ayuda', '<input type="text" class="arm-input" data-campo="ayuda" value="' + esc(c.ayuda) + '" style="max-width:760px;">') +
      campo('Croquis del criterio', '<div class="obr-fila" data-lista="criterio">' + miniatura(c) + botonesCroquis(c) + '</div>') + '</div>';
  }

  function resumen(c) {
    var nombre = TIPOS.filter(function (t) { return t[0] === c.tipo; })[0];
    var extra = { opcion: c.opciones.length && plural(c.opciones.length, 'opción', 'opciones'),
                  opciones: c.opciones.length && plural(c.opciones.length, 'opción', 'opciones'),
                  tabla: plural(c.columnas.length, 'columna', 'columnas'), numero: c.unidad }[c.tipo];
    return (nombre ? nombre[1] : c.tipo) + (extra ? ' · ' + extra : '');
  }

  function fila(c, i, j, n) {
    var abierto = est.abierto === i + '-' + j;
    return '<div class="obr-pl-criterio" data-c="' + j + '">' +
      '<span class="obr-n">' + (j + 1) + '</span>' +
      '<span class="obr-pl-criterio__texto' + (c.texto ? '' : ' is-vacio') + '">' + esc(c.texto || 'Sin texto') + '</span>' +
      '<span class="arm-tag obr-tag-neutra">' + esc(resumen(c)) + '</span>' +
      '<button type="button" class="arm-button obr-mini' + (abierto ? ' is-on' : '') + '" data-accion="editar">' +
        (abierto ? 'Cerrar' : 'Editar') + '</button>' +
      mover('criterio', j, n) + quitar('quitar-criterio', 'Quitar') + '</div>' + (abierto ? editor(c, j) : '');
  }

  function seccion(s, i) {
    var n = est.cont.secciones.length;
    return '<div class="arm-card" data-s="' + i + '">' +
      '<div class="obr-barra">' +
        '<input type="text" class="arm-input obr-pl-titulo" data-campo="titulo" value="' + esc(s.titulo) +
          '" placeholder="Título de la sección" aria-label="Título de la sección">' +
        '<span class="obr-linea">' + plural(s.criterios.length, 'criterio', 'criterios') + '</span>' +
        '<span class="obr-derecha">' + mover('seccion', i, n) + quitar('quitar-seccion', 'Quitar sección') + '</span>' +
      '</div>' +
      s.criterios.map(function (c, j) { return fila(c, i, j, s.criterios.length); }).join('') +
      '<div class="obr-pie"><button type="button" class="arm-button obr-mini" data-accion="agregar-criterio">Agregar criterio</button></div></div>';
  }

  function botones() {
    var p = est.datos.plantilla, borrador = !!p && p.estado === 'borrador';
    return (est.sucio ? '<span class="arm-tag arm-tag--warning">Sin guardar</span>' : '') +
      (borrador ? '<button type="button" class="arm-button arm-button--danger" data-accion="descartar">Descartar borrador</button>' : '') +
      '<button type="button" class="arm-button' + (est.sucio ? ' arm-button--primary' : '') + '" data-accion="guardar"' +
        (est.sucio ? '' : ' disabled') + '>Guardar</button>' +
      '<button type="button" class="arm-button' + (borrador && !est.sucio ? ' arm-button--primary' : '') + '" data-accion="publicar"' +
        (borrador || est.sucio ? '' : ' disabled') + '>Publicar</button>';
  }

  function lineaEstado(d, p) {
    if (p && p.estado !== 'borrador') return 'Publicada ' + p.publicada;
    return (d.vigente ? 'Vigente: v' + d.vigente : 'Sin publicar') + (p && p.guardada ? ' · Guardada ' + p.guardada : '');
  }

  function barra() {
    var d = est.datos, p = d.plantilla, borrador = !p || p.estado === 'borrador';
    return '<div class="arm-card obr-barra-prot">' +
      '<span class="obr-grupo">' + (borrador ? '<span class="arm-tag arm-tag--warning">Borrador</span>'
                                             : '<span class="arm-tag arm-tag--success">Vigente</span>') +
        (p ? '<strong>v' + esc(p.version) + '</strong>' : '') + '<span class="obr-linea">' + esc(lineaEstado(d, p)) + '</span></span>' +
      '<span class="obr-grupo"><span class="obr-rotulo">Nombre</span><input type="text" class="arm-input" data-campo="nombre" value="' +
        esc(est.cont.nombre || '') + '" aria-label="Nombre de la plantilla" style="width:220px;"></span>' +
      '<span class="obr-derecha" id="obrPlBotones">' + botones() + '</span></div>';
  }

  function pintar() {
    var d = est.datos, c = caja();
    if (!d) { c.innerHTML = '<div class="arm-card obr-vacio">No se pudo leer la plantilla. Recarga la página.</div>'; return; }
    if (!est.cont) {
      c.innerHTML = '<div class="arm-card obr-vacio">Sin plantilla.<div>' +
        (d.hay_inicial ? '<button type="button" class="arm-button arm-button--primary" data-accion="cargar-inicial">Cargar plantilla inicial</button>' : '') +
        '<button type="button" class="arm-button" data-accion="crear-plantilla">Crear plantilla</button></div></div>';
      return;
    }
    c.innerHTML = barra() + est.cont.secciones.map(seccion).join('') +
      '<div><button type="button" class="arm-button" data-accion="agregar-seccion">Agregar sección</button></div>';
  }

  function marcar() {
    est.sucio = true;
    var b = el('obrPlBotones');
    if (b) b.innerHTML = botones();
  }

  // ── Acciones con el servidor ──
  function recibir(d) {
    est.datos = d;
    est.cont = d && d.plantilla ? copia(d.plantilla.contenido) : null;
    est.sucio = false;
    pintar();
  }

  async function cargar() {
    unaVez();
    if (est.sucio) return;   // volver a la pestaña no pisa lo que se está editando
    est.abierto = '';
    recibir(await global.apiGet('/protocolo/plantilla'));
  }

  async function guardar() {
    if (!est.sucio) return true;
    if (est.ocupado) return false;
    est.ocupado = true;
    var p = est.datos.plantilla;
    var d = await A.enviar('/protocolo/plantilla', { contenido: est.cont, revision: p && p.estado === 'borrador' ? p.revision : null });
    est.ocupado = false;
    if (!d) return false;
    recibir(d);
    global.showToast('Plantilla guardada.', 'success');
    return true;
  }

  async function publicar() {
    if (!(await guardar())) return;
    var p = est.datos.plantilla;
    if (!p || p.estado !== 'borrador') return;
    if (!global.confirm('¿Publicar la plantilla v' + p.version + '?\n\nLos protocolos nuevos nacen con esta versión. Los existentes ' +
                        'conservan la suya.')) return;
    var d = await A.enviar('/protocolo/plantilla/publicar');
    if (!d) return;
    recibir(d);
    global.showToast('Plantilla v' + d.plantilla.version + ' publicada.', 'success');
  }

  async function descartar() {
    var p = est.datos.plantilla;
    if (!global.confirm('¿Descartar el borrador v' + p.version + '?\n\nSe pierden los cambios sin publicar.')) return;
    var d = await A.enviar('/protocolo/plantilla/descartar');
    if (!d) return;
    est.abierto = '';
    recibir(d);
  }

  async function cargarInicial(boton) {
    boton.disabled = true;
    boton.textContent = 'Cargando…';
    var d = await A.enviar('/protocolo/plantilla/inicial');
    if (!d) { boton.disabled = false; boton.textContent = 'Cargar plantilla inicial'; return; }
    recibir(d);
    global.showToast('Plantilla v1 cargada.', 'success');
  }

  async function subirCroquis(archivo) {
    var t = est.destino;
    est.destino = null;
    if (!archivo || !t) return;
    var form = new FormData();
    form.append('archivo', archivo);
    var d = await A.enviar('/protocolo/plantilla/croquis', form, true);
    if (!d) return;
    t.croquis = d.croquis;
    t.croquis_url = d.croquis_url;
    marcar();
    pintar();
  }

  // ── Acciones sobre la copia en edición ──
  function cambiarDeLugar(lista, i, paso) {
    var otro = i + paso;
    if (otro < 0 || otro >= lista.length) return;
    var x = lista[i];
    lista[i] = lista[otro];
    lista[otro] = x;
  }

  // Dónde se hizo clic: la sección, el criterio y el elemento de una lista (opción, columna, fila fija).
  function contexto(b) {
    var ns = b.closest('[data-s]'), nc = b.closest('[data-c]'), nl = b.closest('[data-lista]');
    var x = { i: ns ? Number(ns.getAttribute('data-s')) : -1, j: nc ? Number(nc.getAttribute('data-c')) : -1,
              lista: nl ? nl.getAttribute('data-lista') : '', k: nl ? Number(nl.getAttribute('data-o')) : -1,
              paso: b.getAttribute('data-accion').indexOf('subir-') === 0 ? -1 : 1 };
    x.s = est.cont.secciones[x.i];
    x.c = x.s && x.s.criterios[x.j];
    return x;
  }

  function itemDe(x) { return x.lista === 'criterio' ? x.c : x.c.opciones[x.k]; }

  function quitarSeccion(b, x) {
    if (x.s.criterios.length && !global.confirm('¿Quitar la sección «' + (x.s.titulo || 'sin título') + '» y sus ' +
                                                plural(x.s.criterios.length, 'criterio', 'criterios') + '?')) return false;
    est.cont.secciones.splice(x.i, 1);
    est.abierto = '';
    return true;
  }

  function agregarCriterio(b, x) {
    x.s.criterios.push({ clave: '', texto: '', tipo: 'texto', unidad: '', ayuda: '', croquis: '', croquis_url: '',
                         opciones: [], columnas: [], filas: [] });
    est.abierto = x.i + '-' + (x.s.criterios.length - 1);
    return true;
  }

  function quitarCriterio(b, x) {
    if (x.c.texto && !global.confirm('¿Quitar el criterio «' + x.c.texto.slice(0, 80) + '»?')) return false;
    x.s.criterios.splice(x.j, 1);
    est.abierto = '';
    return true;
  }

  function moverCriterio(b, x) {
    var eraAbierto = est.abierto === x.i + '-' + x.j;
    cambiarDeLugar(x.s.criterios, x.j, x.paso);
    est.abierto = eraAbierto ? x.i + '-' + (x.j + x.paso) : '';
    return true;
  }

  function cambiarTipo(b, x) {
    var c = x.c;
    c.tipo = b.getAttribute('data-tipo');
    while (conOpciones(c) && c.opciones.length < 2) c.opciones.push(NUEVO.opciones());
    if (c.tipo === 'tabla' && !c.columnas.length) c.columnas.push(NUEVO.columnas());
    return true;
  }

  // Cada acción devuelve true si cambió la plantilla (queda «Sin guardar» y se vuelve a dibujar).
  var EDICION = {
    'agregar-seccion': function () { est.cont.secciones.push({ titulo: '', criterios: [] }); return true; },
    'quitar-seccion': quitarSeccion,
    'subir-seccion': function (b, x) { cambiarDeLugar(est.cont.secciones, x.i, x.paso); est.abierto = ''; return true; },
    'agregar-criterio': agregarCriterio,
    'quitar-criterio': quitarCriterio,
    'subir-criterio': moverCriterio,
    'editar': function (b, x) { est.abierto = est.abierto === x.i + '-' + x.j ? '' : x.i + '-' + x.j; pintar(); return false; },
    'tipo': cambiarTipo,
    'agregar-item': function (b, x) { var l = b.getAttribute('data-lista'); x.c[l].push(NUEVO[l]()); return true; },
    'quitar-item': function (b, x) { x.c[x.lista].splice(x.k, 1); return true; },
    'subir-item': function (b, x) { cambiarDeLugar(x.c[x.lista], x.k, x.paso); return true; },
    'croquis': function (b, x) { est.destino = itemDe(x); el('obrCroquisArchivo').click(); return false; },
    'quitar-croquis': function (b, x) { var t = itemDe(x); t.croquis = ''; t.croquis_url = ''; return true; }
  };
  EDICION['bajar-seccion'] = EDICION['subir-seccion'];
  EDICION['bajar-criterio'] = EDICION['subir-criterio'];
  EDICION['bajar-item'] = EDICION['subir-item'];

  var SERVIDOR = {
    'cargar-inicial': cargarInicial,
    'crear-plantilla': function () { est.cont = { nombre: '', secciones: [{ titulo: '', criterios: [] }] }; marcar(); pintar(); },
    'guardar': function () { guardar(); },
    'publicar': function () { publicar(); },
    'descartar': function () { descartar(); }
  };

  function alClic(ev) {
    var b = ev.target.closest('[data-accion]');
    if (!b || b.disabled) return;
    var a = b.getAttribute('data-accion');
    if (SERVIDOR[a]) { SERVIDOR[a](b); return; }
    if (EDICION[a] && EDICION[a](b, contexto(b))) { marcar(); pintar(); }
  }

  var CAMPOS = {
    'titulo': function (x, v) { x.s.titulo = v; },
    'item-texto': function (x, v) { x.c.opciones[x.k].texto = v; },
    'item-titulo': function (x, v) { x.c.columnas[x.k].titulo = v; },
    'item-unidad': function (x, v) { x.c.columnas[x.k].unidad = v; },
    'item-fila': function (x, v) { x.c.filas[x.k] = v; }
  };

  // La línea del criterio sigue a lo que se escribe en su texto.
  function seguirTexto(nodo, v) {
    var linea = nodo.previousElementSibling && nodo.previousElementSibling.querySelector('.obr-pl-criterio__texto');
    if (!linea) return;
    linea.textContent = v || 'Sin texto';
    linea.classList.toggle('is-vacio', !v);
  }

  function alEscribir(ev) {
    var nombre = ev.target.getAttribute && ev.target.getAttribute('data-campo');
    if (!nombre || !est.cont) return;
    var v = ev.target.value;
    if (nombre === 'nombre') { est.cont.nombre = v; marcar(); return; }
    var nl = ev.target.closest('[data-lista]'), nc = ev.target.closest('[data-c]');
    var x = { s: est.cont.secciones[Number(ev.target.closest('[data-s]').getAttribute('data-s'))],
              k: nl ? Number(nl.getAttribute('data-o')) : -1 };
    x.c = nc ? x.s.criterios[Number(nc.getAttribute('data-c'))] : null;
    if (CAMPOS[nombre]) CAMPOS[nombre](x, v); else x.c[nombre] = v;   // texto, unidad, ayuda
    if (nombre === 'texto') seguirTexto(nc, v);
    marcar();
  }

  function unaVez() {
    if (est.listo) return;
    est.listo = true;
    caja().addEventListener('click', alClic);
    caja().addEventListener('input', alEscribir);
    el('obrCroquisArchivo').addEventListener('change', function () {
      var archivo = this.files[0];
      this.value = '';
      subirCroquis(archivo);
    });
    global.addEventListener('beforeunload', function (ev) {
      if (est.sucio) { ev.preventDefault(); ev.returnValue = ''; }
    });
  }

  A.plantilla = { cargar: cargar };
  global.obrCargarPlantilla = cargar;
})(window);
