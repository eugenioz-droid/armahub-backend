/* obras_registro/protocolos.js — la pestaña Protocolos de la caluga Obras (7-dic, SPECS §5.3). [Usuario 7-dic: «me parece
 * bien tener el tab de protocolos, ahí no agregamos obras. Solo podemos agregarle protocolo a las obras que están
 * disponibles y sin este… mostramos listado solo de las obras que tienen protocolo, si agregamos protocolo, ahí nos
 * permite seleccionar la obra»]
 *
 * Tres vistas en la misma pestaña, como Cursos (la lista y, al abrir, «← Todos los protocolos»):
 *   lista      sólo las obras con protocolo: estado, versión, avance y cuándo se tocó. «Agregar protocolo» busca entre
 *              las obras de Obras que no lo tienen; «Protocolo de cubicación (base)», sólo administración.
 *   obra       el protocolo de una obra (protocolo.js)
 *   base       la base de la empresa (plantilla.js)
 * El protocolo vive sólo acá: «Llenar protocolo» (lista de Obras) y «Ver protocolo» (ventana de la obra) traen a esta
 * pestaña con la obra abierta.
 *
 *   GET /protocolo/obras     el protocolo de cada obra que lo tiene (nombre, cliente, estado, versión, avance)
 *   GET /obras/registro      las obras de Obras (para «Agregar protocolo»; lista.js las lee)
 */
(function (global) {
  'use strict';
  var A = global.Obr, est = A.est, esc = A.esc, el = A.el, poner = A.poner, entero = A.entero, sinTildes = A.sinTildes;
  var pr = { vista: 'lista', listo: false, leido: false };
  var VISTAS = { lista: 'obrPrLista', obra: 'obrProtocolo', base: 'obrPrBase' };
  var MAX_AGREGAR = 60;   // como «Agregar obra»: se ven las primeras y se afina con el filtro

  function mostrar(vista) {
    pr.vista = vista;
    Object.keys(VISTAS).forEach(function (v) { el(VISTAS[v]).style.display = v === vista ? '' : 'none'; });
  }

  function coincide(texto, campo) {
    var palabras = sinTildes(el(campo).value).split(/\s+/).filter(Boolean), t = sinTildes(texto);
    return palabras.every(function (w) { return t.indexOf(w) !== -1; });
  }

  // ── La lista: sólo las obras con protocolo ──
  function protocolos() {
    return Object.keys(est.protocolos).map(function (id) { return Object.assign({ id: id }, est.protocolos[id]); })
      .sort(function (a, b) { return String(a.nombre || a.id).localeCompare(String(b.nombre || b.id), 'es'); });
  }

  function avance(p) {
    var pct = p.total ? Math.round(100 * p.respondidos / p.total) : 0;
    return '<div class="obr-pbar"><i><b style="width:' + pct + '%;"></b></i><span>' + entero(p.respondidos) + ' de ' +
      entero(p.total) + '</span></div>';
  }

  function fila(p) {
    var sub = [p.cliente, p.codigo ? 'aSa ' + p.codigo : ''].filter(Boolean).join(' · ');
    return '<tr data-id="' + esc(p.id) + '"><td class="obr-obra__nom">' + esc(p.nombre || p.id) +
      '<div class="obr-linea">' + esc(sub) + '</div></td><td>' + A.tagEstado(p.estado) + '</td>' +
      '<td class="num">v' + esc(p.version) + '</td><td>' + avance(p) + '</td><td class="obr-linea">' + esc(p.actualizado || '') + '</td>' +
      '<td class="obr-acciones"><div><button type="button" class="arm-button">Abrir</button></div></td></tr>';
  }

  function pintarLista() {
    var todos = protocolos(), filas = todos.filter(function (p) {
      return coincide([p.nombre, p.cliente, p.codigo].join(' '), 'obrPrBuscar');
    });
    el('obrPrFilas').innerHTML = filas.map(fila).join('');
    var vacio = el('obrPrVacio');
    vacio.style.display = filas.length ? 'none' : '';
    vacio.textContent = !pr.leido ? 'No se pudieron leer los protocolos. Recarga la página.'
      : todos.length ? 'Sin protocolos con ese nombre.' : 'Sin protocolos.';
    var n = { borrador: 0, revisado: 0, cerrado: 0 };
    filas.forEach(function (p) { n[p.estado] = (n[p.estado] || 0) + 1; });
    poner('obrPrKpiTotal', pr.leido ? entero(filas.length) : '—');
    poner('obrPrKpiBorrador', pr.leido ? entero(n.borrador) : '—');
    poner('obrPrKpiRevisado', pr.leido ? entero(n.revisado) : '—');
    poner('obrPrKpiCerrado', pr.leido ? entero(n.cerrado) : '—');
    el('obrPrVerBase').style.display = A.esAdmin() ? '' : 'none';
  }

  async function leerProtocolos() {
    var p = await global.apiGet('/protocolo/obras');
    pr.leido = !!p;
    est.protocolos = (p && p.obras) || {};
    est.hayPlantilla = !p || !!p.hay_plantilla;
  }

  async function lista() {
    preparar();
    mostrar('lista');
    await leerProtocolos();
    if (pr.vista === 'lista') pintarLista();
  }

  // Al entrar a la pestaña: la lista se vuelve a leer; un protocolo o la base abiertos no se tocan.
  async function cargar() {
    preparar();
    if (pr.vista === 'lista') await lista();
  }

  // Con cambios sin guardar en el protocolo o en la base que se están viendo, se pregunta antes de dejarlos.
  function puedeDejar() {
    if (pr.vista === 'obra') return A.protocolo.salir();
    return pr.vista === 'base' ? A.plantilla.salir() : true;
  }

  // ── Abrir un protocolo (o llenarlo, si la obra todavía no tiene) ──
  function abrir(id, crear) {
    preparar();
    if (!puedeDejar()) return;
    mostrar('obra');
    global.switchTab('obr_protocolos');
    A.protocolo.cargar(id, 0, crear);
  }

  // Desde Obras («Llenar protocolo», «Ver protocolo»): la obra abierta en esta pestaña.
  function ir(id) { abrir(id, !est.protocolos[id]); }

  function base() {
    preparar();
    if (!puedeDejar()) return;
    mostrar('base');
    global.switchTab('obr_protocolos');
    A.plantilla.cargar();
  }

  // ── Agregar protocolo: las obras de Obras que todavía no lo tienen ──
  async function abrirAgregar() {
    el('obrPrAgregarBuscar').value = '';
    el('obrPrAgregarLista').innerHTML = '';
    poner('obrPrAgregarVacio', 'Cargando obras…');
    el('obrPrAgregarVacio').style.display = '';
    global.showModal('obrPrAgregarModal');
    el('obrPrAgregarBuscar').focus();
    await A.leerObras();   // al día: una obra recién agregada en Obras aparece
    pintarAgregar();
  }

  function cerrarAgregar() { global.hideModal('obrPrAgregarModal'); }

  function disponibles() {
    return est.obras.filter(function (o) { return o.id && !est.protocolos[o.id]; });
  }

  function textoVacio(filas) {
    if (!est.hayPlantilla) return 'Sin base publicada.';
    if (est.sinRespuesta) return 'No se pudieron leer las obras. Cierra y vuelve a abrir.';
    if (!filas.length) return disponibles().length ? 'Sin obras con ese nombre.' : 'Todas las obras de Obras tienen protocolo.';
    return entero(filas.length - MAX_AGREGAR) + ' obras más: afina la búsqueda.';
  }

  function pintarAgregar() {
    var filas = est.hayPlantilla ? disponibles().filter(function (o) {
      return coincide([o.nombre, o.cliente, o.asa].join(' '), 'obrPrAgregarBuscar');
    }) : [];
    el('obrPrAgregarLista').innerHTML = filas.slice(0, MAX_AGREGAR).map(function (o) {
      return '<tr><td>' + esc(o.nombre) + '</td><td>' + esc(o.cliente) + '</td><td>' + esc(o.asa) + '</td>' +
        '<td class="obr-acciones"><div><button type="button" class="arm-button arm-button--primary" data-id="' + esc(o.id) +
        '">Agregar</button></div></td></tr>';
    }).join('');
    var vacio = el('obrPrAgregarVacio');
    vacio.style.display = filas.length > MAX_AGREGAR || !filas.length ? '' : 'none';
    vacio.textContent = textoVacio(filas);
  }

  function preparar() {
    if (pr.listo) return;
    pr.listo = true;
    el('obrPrBuscar').addEventListener('input', pintarLista);
    el('obrPrFilas').addEventListener('click', function (ev) {
      var tr = ev.target.closest('tr[data-id]');
      if (tr) abrir(tr.getAttribute('data-id'), false);
    });
    el('obrPrVerBase').addEventListener('click', base);
    el('obrPrAgregar').addEventListener('click', abrirAgregar);
    el('obrPrAgregarCerrar').addEventListener('click', cerrarAgregar);
    el('obrPrAgregarModal').addEventListener('click', function (ev) { if (ev.target === this) cerrarAgregar(); });
    el('obrPrAgregarBuscar').addEventListener('input', pintarAgregar);
    el('obrPrAgregarLista').addEventListener('click', function (ev) {
      var b = ev.target.closest('button[data-id]');
      if (!b) return;
      cerrarAgregar();
      abrir(b.getAttribute('data-id'), true);
    });
    document.addEventListener('keydown', function (ev) {
      if (ev.key === 'Escape' && global.isModalOpen && global.isModalOpen('obrPrAgregarModal')) cerrarAgregar();
    });
  }

  A.protocolos = { cargar: cargar, lista: lista, ir: ir, base: base };
})(window);
