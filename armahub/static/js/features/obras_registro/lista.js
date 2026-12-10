/* obras_registro/lista.js — la pestaña Obras de la caluga Obras (4-dic, SPECS §5): las obras agregadas con su
 * estado global y «Agregar obra» (de la lista de aSa; cualquier usuario interno). La ficha está en ficha.js.
 * [Usuario 4-dic: «Ahí agregamos una obra y ahí recién podemos visualizar el estado global de la obra… Solo vemos
 * lo que vamos agregando»]
 *
 *   GET  /obras/registro          las obras agregadas, con su resumen (obras_registro.resumen) y sus kg por
 *                                 estado de aSa (asa_estados: la Producción)
 *   GET  /protocolo/obras         el estado del protocolo de cada obra (por id_proyecto); sin protocolo, «Llenar
 *                                 protocolo» lleva a la pestaña Protocolos con la obra abierta (usuario 7-dic)
 *   GET  /obras/registro/asa      las obras de aSa para agregar (sin los gemelos «- BARRAS»)
 *   POST /obras/registro/agregar  {asa}
 */
(function (global) {
  'use strict';
  var A = global.Obr;
  var est = A.est, esc = A.esc, entero = A.entero, poner = A.poner, ton = A.ton, sinTildes = A.sinTildes;

  function obrasFiltradas() {
    var palabras = sinTildes(A.el('obrObraBuscar').value).split(/\s+/).filter(Boolean);
    return est.obras.filter(function (o) {
      var t = sinTildes(o.nombre + ' ' + o.cliente + ' ' + o.asa);
      return palabras.every(function (w) { return t.indexOf(w) !== -1; });
    });
  }

  // El protocolo de la obra: su estado y cuántos criterios tienen respuesta. Sin protocolo (y con base publicada), en
  // la lista va el botón para llenarlo (`id`: la obra).
  function celdaProtocolo(p, id) {
    if (!p && id && est.hayPlantilla) {
      return '<button type="button" class="arm-button obr-mini" data-llenar="' + esc(id) + '">Llenar protocolo</button>';
    }
    if (!p) return '<span class="arm-tag obr-tag-neutra">Sin protocolo</span>';
    var pct = p.total ? Math.round(100 * p.respondidos / p.total) : 0;
    return '<div class="obr-tags">' + A.tagEstado(p.estado) + '<span class="obr-linea">v' + esc(p.version) + '</span></div>' +
      '<div class="obr-avance"><div style="width:' + pct + '%;"></div></div>';
  }

  // Solo aSa: lo ingresado directo en aSa y su parte del total; si ArmaHub tiene más que aSa, lo que falta pasar.
  function celdaSoloAsa(r) {
    var pct = r.asa > 0 ? Math.round(100 * r.solo_asa / r.asa) : null;
    return ton(r.solo_asa) + (pct == null ? '' : '<div class="obr-linea">' + pct + ' %</div>') +
      (r.por_pasar > 0 ? '<div><span class="arm-tag arm-tag--warning">' + ton(r.por_pasar) + ' t por pasar</span></div>' : '');
  }

  function celda(kg) { return kg > 0 ? ton(kg) : '<span class="obr-linea">—</span>'; }

  function shipped(o) { return (o.asa_estados || {}).Shipped || 0; }

  // Producción en aSa, los estados tal cual (usuario 4-dic); en Shipped, cuánto del total ya salió.
  function celdasProduccion(o) {
    var e = o.asa_estados || {}, r = o.resumen;
    var pct = r.asa > 0 && e.Shipped > 0 ? '<div class="obr-linea">' + Math.round(100 * e.Shipped / r.asa) + ' %</div>' : '';
    return '<td class="num obr-sep">' + celda(e.Open) + '</td>' +
      '<td class="num">' + celda(e.Processed) + '</td>' +
      '<td class="num">' + celda(e.Shipped) + pct + '</td>' +
      '<td class="num obr-inc">' + celda(e.Incomplete) + '</td>';
  }

  function fila(o) {
    var r = o.resumen, f = r.fuentes;
    var sub = [o.cliente, 'aSa ' + o.asa].filter(Boolean).join(' · ');
    return '<tr data-asa="' + esc(o.asa) + '">' +
      '<td class="obr-obra__nom">' + esc(o.nombre) + '<div class="obr-linea">' + esc(sub) + '</div></td>' +
      '<td class="num obr-sep">' + celda(f.armascanner) + '</td>' +
      '<td class="num">' + celda(f.armadetailer) + '</td>' +
      '<td class="num">' + celda(f.despieces) + '</td>' +
      '<td class="num">' + celda(f.despieces_3d) + '</td>' +
      '<td class="num">' + celdaSoloAsa(r) + '</td>' +
      '<td class="num obr-total obr-sep">' + ton(r.asa) + '</td>' +
      '<td class="num">' + celda(r.barras) + '</td>' +
      '<td class="obr-sep">' + celdaProtocolo(est.protocolos[o.id], o.id) + '</td>' +
      celdasProduccion(o) +
      '<td class="obr-acciones"><div><button type="button" class="arm-button">Abrir</button></div></td>' +
      '</tr>';
  }

  // EL TOTAL (usuario 10-dic: «un resumen con los totales cubicados con cada sistema»). Suma las obras a la vista
  // (sigue a la búsqueda); bajo cada sistema, su parte del total en aSa.
  var SISTEMAS = ['armascanner', 'armadetailer', 'despieces', 'despieces_3d'];

  function sumar(filas) {
    var t = { asa: 0, solo: 0, barras: 0, est: {} };
    SISTEMAS.forEach(function (k) { t[k] = 0; });
    filas.forEach(function (o) {
      var r = o.resumen, e = o.asa_estados || {};
      SISTEMAS.forEach(function (k) { t[k] += r.fuentes[k] || 0; });
      t.asa += r.asa || 0; t.solo += r.solo_asa || 0; t.barras += r.barras || 0;
      ['Open', 'Processed', 'Shipped', 'Incomplete'].forEach(function (k) { t.est[k] = (t.est[k] || 0) + (e[k] || 0); });
    });
    return t;
  }

  function conParte(kg, total) {
    if (!(kg > 0 && total > 0)) return celda(kg);
    var pct = 100 * kg / total;
    return celda(kg) + '<div class="obr-linea">' + (pct < 0.5 ? '< 1' : Math.round(pct)) + ' %</div>';
  }

  function pintarTotal(filas) {
    var pie = A.el('obrObrasTotal');
    if (!filas.length) { pie.innerHTML = ''; return; }
    var t = sumar(filas);
    pie.innerHTML = '<tr><td>Total · ' + entero(filas.length) + ' obra' + (filas.length > 1 ? 's' : '') + '</td>' +
      SISTEMAS.map(function (k, i) { return '<td class="num' + (i ? '' : ' obr-sep') + '">' + conParte(t[k], t.asa) + '</td>'; }).join('') +
      '<td class="num">' + conParte(t.solo, t.asa) + '</td>' +
      '<td class="num obr-total obr-sep">' + ton(t.asa) + '</td>' +
      '<td class="num">' + celda(t.barras) + '</td>' +
      '<td class="obr-sep"></td>' +
      '<td class="num obr-sep">' + celda(t.est.Open) + '</td>' +
      '<td class="num">' + celda(t.est.Processed) + '</td>' +
      '<td class="num">' + conParte(t.est.Shipped, t.asa) + '</td>' +
      '<td class="num obr-inc">' + celda(t.est.Incomplete) + '</td><td></td></tr>';
  }

  // Incomplete es raro: su columna aparece sólo si alguna obra agregada lo tiene (no cambia al buscar).
  function columnaIncomplete() {
    var hay = est.obras.some(function (o) { return (o.asa_estados || {}).Incomplete > 0; });
    A.el('obrObrasTabla').classList.toggle('obr-con-inc', hay);
    A.el('obrColProduccion').colSpan = hay ? 4 : 3;
  }

  function pintarObras() {
    var filas = obrasFiltradas();
    columnaIncomplete();
    A.el('obrObras').innerHTML = filas.map(fila).join('');
    var vacio = A.el('obrObrasVacio');
    vacio.style.display = filas.length ? 'none' : '';
    // Si ArmaHub no contestó, se dice: la lista vacía haría creer que no hay obras.
    vacio.textContent = est.sinRespuesta ? 'No se pudieron leer las obras. Recarga la página.'
      : est.obras.length ? 'Sin obras con ese nombre.' : 'Sin obras agregadas.';
    pintarKpis(filas);
    pintarTotal(filas);
  }

  // Los KPIs, de las obras a la vista (siguen a la búsqueda).
  function pintarKpis(filas) {
    var t = { asa: 0, solo: 0, shipped: 0, cerrados: 0 };
    filas.forEach(function (o) {
      t.asa += o.resumen.asa; t.solo += o.resumen.solo_asa; t.shipped += shipped(o);
      var p = est.protocolos[o.id];
      if (p && p.estado === 'cerrado') t.cerrados += 1;
    });
    var leido = !est.sinRespuesta;
    poner('obrKpiObras', leido ? entero(filas.length) : '—');
    poner('obrKpiAsa', leido ? ton(t.asa) : '—');
    poner('obrKpiShipped', leido ? ton(t.shipped) : '—');
    poner('obrKpiShippedPct', leido && t.asa > 0 ? Math.round(100 * t.shipped / t.asa) + ' % del total' : '');
    poner('obrKpiSolo', leido ? ton(t.solo) : '—');
    poner('obrKpiSoloPct', leido && t.asa > 0 ? Math.round(100 * t.solo / t.asa) + ' % del total' : '');
    poner('obrKpiProt', leido ? entero(t.cerrados) + ' de ' + entero(filas.length) : '—');
  }

  function prepararPantalla() {
    if (est.listo) return;
    est.listo = true;
    A.el('obrObraBuscar').addEventListener('input', pintarObras);
    A.el('obrObras').addEventListener('click', function (ev) {
      var llenar = ev.target.closest('[data-llenar]'), tr = ev.target.closest('tr[data-asa]');
      if (llenar) A.protocolos.ir(llenar.getAttribute('data-llenar'));
      else if (tr) A.abrirObra(tr.getAttribute('data-asa'));
    });
    A.el('obrAgregarObra').addEventListener('click', abrirAgregar);
    A.el('obrAgregarCerrar').addEventListener('click', cerrarAgregar);
    A.el('obrAgregarModal').addEventListener('click', function (ev) { if (ev.target === this) cerrarAgregar(); });
    A.el('obrAgregarBuscar').addEventListener('input', pintarAgregar);
    A.el('obrAgregarLista').addEventListener('click', function (ev) {
      var b = ev.target.closest('button[data-asa]');
      if (b) agregarObra(b.getAttribute('data-asa'), b);
    });
    A.prepararFicha();
    // Esc cierra lo de más arriba: Agregar y, si no, la ficha.
    document.addEventListener('keydown', function (ev) {
      if (ev.key !== 'Escape' || !global.isModalOpen) return;
      if (global.isModalOpen('obrAgregarModal')) cerrarAgregar();
      else if (global.isModalOpen('obrObraModal')) A.cerrarObra();
    });
  }

  // Las obras agregadas y el protocolo de cada una (también las lee «Agregar protocolo», protocolos.js).
  async function leerObras() {
    var res = await Promise.all([global.apiGet('/obras/registro'), global.apiGet('/protocolo/obras')]);
    var d = res[0], p = res[1];
    est.obras = (d && d.obras) || [];
    est.admin = !!(d && d.admin);
    est.sinRespuesta = !d;
    est.protocolos = (p && p.obras) || {};
    est.hayPlantilla = !p || !!p.hay_plantilla;
  }

  async function cargarObras() {
    prepararPantalla();
    await leerObras();
    pintarObras();
  }

  // ── Agregar obra (cualquier usuario interno): de la lista de aSa Studio ──
  var MAX_AGREGAR = 60;  // la lista de aSa es larga: se ven las primeras y se afina con el filtro

  async function abrirAgregar() {
    A.el('obrAgregarBuscar').value = '';
    global.showModal('obrAgregarModal');
    A.el('obrAgregarBuscar').focus();
    if (!est.asaObras) {
      A.el('obrAgregarLista').innerHTML = '';
      poner('obrAgregarVacio', 'Cargando obras de aSa…');
      A.el('obrAgregarVacio').style.display = '';
      var d = await global.apiGet('/obras/registro/asa');
      est.asaObras = (d && d.obras) || null;
    }
    pintarAgregar();
  }

  function cerrarAgregar() { global.hideModal('obrAgregarModal'); }

  function pintarAgregar() {
    var vacio = A.el('obrAgregarVacio');
    var palabras = sinTildes(A.el('obrAgregarBuscar').value).split(/\s+/).filter(Boolean);
    var filas = (est.asaObras || []).filter(function (o) {
      var t = sinTildes(o.nombre + ' ' + o.cliente + ' ' + o.asa);
      return palabras.every(function (w) { return t.indexOf(w) !== -1; });
    });
    A.el('obrAgregarLista').innerHTML = filas.slice(0, MAX_AGREGAR).map(function (o) {
      return '<tr><td>' + esc(o.nombre) + '</td><td>' + esc(o.cliente) + '</td><td>' + esc(o.asa) + '</td>' +
        '<td class="obr-acciones"><div>' + (o.agregada ? '<span class="arm-tag">Agregada</span>'
          : '<button type="button" class="arm-button arm-button--primary" data-asa="' + esc(o.asa) + '">Agregar</button>') +
        '</div></td></tr>';
    }).join('');
    vacio.style.display = filas.length > MAX_AGREGAR || !filas.length ? '' : 'none';
    vacio.textContent = !est.asaObras ? 'No se pudieron leer las obras de aSa. Cierra y vuelve a abrir.'
      : !filas.length ? 'Sin obras con ese nombre.'
      : entero(filas.length - MAX_AGREGAR) + ' obras más: afina la búsqueda.';
  }

  async function agregarObra(asa, boton) {
    boton.disabled = true;
    var data = await A.enviar('/obras/registro/agregar', { asa: asa });
    if (!data) { boton.disabled = false; return; }
    est.asaObras.forEach(function (o) { if (o.asa === asa) o.agregada = true; });
    pintarAgregar();
    global.showToast(data.ya_estaba ? 'La obra ya estaba agregada.' : 'Obra agregada.', 'success');
    await cargarObras();
  }

  A.cargarObras = cargarObras;
  A.leerObras = leerObras;
  A.pintarObras = pintarObras;
  A.celdaProtocolo = celdaProtocolo;   // la ficha lo muestra igual, en Gestión
  A.olvidarAsa = function () { est.asaObras = null; };
})(window);
