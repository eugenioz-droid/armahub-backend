/* obras_registro/ficha.js — la ficha de una obra de la caluga Obras (4-dic, SPECS §5): su estado global y lo que
 * se va habilitando en ella (hoy el Protocolo de cubicación, protocolo.js; después control documental).
 *
 *   GET  /obras/registro/{asa}    estado global, aSa por estado (también el gemelo «- BARRAS»), obras de ArmaHub
 *   POST /obras/registro/quitar   {asa} (administración): sale de Obras; no borra nada más
 */
(function (global) {
  'use strict';
  var A = global.Obr;
  var est = A.est, esc = A.esc, entero = A.entero, poner = A.poner, ton = A.ton;

  var FUENTES = [['armascanner', 'ArmaScanner'], ['armadetailer', 'A Detailer'], ['despieces', 'Despieces'],
                 ['despieces_3d', 'Despieces 3D']];
  // Los estados de un pedido en aSa, con su etiqueta (DESIGN_RULES: estado = etiqueta de color).
  var ESTADO_ASA = {
    Open: ['Abierto', 'arm-tag'], Processed: ['En proceso', 'arm-tag arm-tag--warning'],
    Shipped: ['Despachado', 'arm-tag arm-tag--success'], Incomplete: ['Incompleto', 'arm-tag arm-tag--danger']
  };

  function pct(kg, total) { return total > 0 ? Math.round(100 * kg / total) + ' %' : ''; }

  function filaKg(nombre, kg, total, clase) {
    return '<tr' + (clase ? ' class="' + clase + '"' : '') + '><td>' + esc(nombre) + '</td>' +
      '<td class="num">' + ton(kg) + '</td><td class="num obr-linea">' + pct(kg, total) + '</td></tr>';
  }

  // Por herramienta: lo de ArmaHub, lo que se ingresó directo en aSa y el total en aSa.
  function tablaFuentes(r) {
    var filas = FUENTES.map(function (f) { return filaKg(f[1], r.fuentes[f[0]], r.asa); });
    if (r.fuentes.otros > 0) filas.push(filaKg('Otros', r.fuentes.otros, r.asa));
    filas.push(filaKg('Total ArmaHub', r.armahub, r.asa, 'obr-subtotal'));
    filas.push(filaKg('Solo aSa', r.solo_asa, r.asa));
    filas.push(filaKg('Total en aSa', r.asa, r.asa, 'obr-subtotal'));
    if (r.por_pasar > 0) filas.push(filaKg('Por pasar a aSa', r.por_pasar, r.asa, 'obr-aviso'));
    A.el('obrFuentes').innerHTML = filas.join('');
  }

  // En aSa por estado: la obra y su gemelo «- BARRAS», lado a lado.
  function tablaAsa(o) {
    var obra = {}, barras = {};
    o.asa_por_estado.forEach(function (e) { obra[e.estado] = e; });
    o.barras_por_estado.forEach(function (e) { barras[e.estado] = e; });
    var filas = Object.keys(ESTADO_ASA).filter(function (k) { return obra[k] || barras[k]; }).map(function (k) {
      var a = obra[k] || { kg: 0, pedidos: 0 }, b = barras[k] || { kg: 0, pedidos: 0 };
      return '<tr><td><span class="' + ESTADO_ASA[k][1] + '">' + ESTADO_ASA[k][0] + '</span></td>' +
        '<td class="num">' + entero(a.pedidos) + '</td><td class="num">' + ton(a.kg) + '</td>' +
        '<td class="num">' + entero(b.pedidos) + '</td><td class="num">' + ton(b.kg) + '</td></tr>';
    });
    A.el('obrAsaEstados').innerHTML = filas.join('');
    A.el('obrAsaEstadosVacio').style.display = filas.length ? 'none' : '';
    poner('obrAsaBarrasCod', 'Barras = aSa ' + o.gemelo_barras);
  }

  // Las obras de ArmaHub que suman en este trabajo de aSa: sólo si son varias (San Pablo son tres).
  function tablaObrasArmahub(o) {
    var varias = o.obras_armahub.length > 1;
    A.el('obrObrasAh').style.display = varias ? '' : 'none';
    A.el('obrObrasAhLista').innerHTML = varias ? o.obras_armahub.map(function (x) {
      return '<tr><td>' + esc(x.nombre) + '</td><td class="num">' + ton(x.kg) + '</td></tr>';
    }).join('') : '';
  }

  function pintarFicha() {
    var o = est.ficha, r = o.resumen;
    poner('obrObraTitulo', o.nombre);
    // El estado de la obra en aSa sólo se dice si no está abierta (lo normal no se anuncia).
    var estado = { Final: 'Cerrada en aSa', Inactive: 'Inactiva en aSa' }[o.estado_asa] || '';
    poner('obrObraDatos', [o.cliente, 'aSa ' + o.asa, estado].filter(Boolean).join(' · '));
    poner('obrFiAsa', ton(r.asa));
    poner('obrFiSolo', ton(r.solo_asa));
    poner('obrFiPct', r.pct_armahub == null ? '—' : entero(r.pct_armahub) + ' %');
    poner('obrFiBarras', ton(r.barras));
    A.el('obrObraQuitar').style.display = est.admin ? '' : 'none';
    tablaFuentes(r);
    tablaAsa(o);
    tablaObrasArmahub(o);
  }

  function elegirSeccion(sec) {
    est.sec = sec;
    A.el('obrObraTabs').querySelectorAll('.arm-tab').forEach(function (b) {
      b.classList.toggle('is-active', b.getAttribute('data-sec') === sec);
    });
    A.el('obrObraModal').querySelectorAll('.obr-sec').forEach(function (s) {
      s.style.display = s.getAttribute('data-sec') === sec ? '' : 'none';
    });
    // El protocolo se lee al abrir su pestaña (cuelga de la obra de ArmaHub: est.ficha.id).
    if (sec === 'protocolo' && est.ficha && A.protocolo.obra() !== est.ficha.id) A.protocolo.cargar(est.ficha.id);
  }

  async function abrirObra(asa) {
    est.obra = asa;
    est.ficha = null;
    A.protocolo.olvidar();
    poner('obrObraTitulo', 'Cargando…');
    poner('obrObraDatos', '');
    elegirSeccion('resumen');
    global.showModal('obrObraModal');
    var d = await global.apiGet('/obras/registro/' + encodeURIComponent(asa));
    if (est.obra !== asa) return;
    if (!d) { cerrarObra(); return; }
    est.ficha = d;
    pintarFicha();
  }

  // Con respuestas del protocolo sin guardar, se pregunta antes de cerrar.
  function cerrarObra() {
    if (!A.protocolo.salir()) return;
    global.hideModal('obrObraModal');
    est.obra = null;
    est.ficha = null;
    A.pintarObras();   // la columna Protocolo, al día
  }

  async function quitarObra() {
    var o = est.ficha;
    if (!o || !global.confirm('¿Quitar «' + o.nombre + '» de Obras?\n\nNo se borra nada: su protocolo y sus barras ' +
                              'quedan, y vuelve con todo si se agrega de nuevo.')) return;
    if (!(await A.enviar('/obras/registro/quitar', { asa: o.asa }))) return;
    global.showToast('Obra quitada de Obras.', 'success');
    A.protocolo.olvidar();
    global.hideModal('obrObraModal');
    est.obra = null;
    est.ficha = null;
    A.olvidarAsa();   // vuelve a «Agregar»
    await A.cargarObras();
  }

  function prepararFicha() {
    A.el('obrObraCerrar').addEventListener('click', cerrarObra);
    A.el('obrObraQuitar').addEventListener('click', quitarObra);
    A.el('obrObraModal').addEventListener('click', function (ev) { if (ev.target === this) cerrarObra(); });
    A.el('obrObraTabs').addEventListener('click', function (ev) {
      var b = ev.target.closest('.arm-tab');
      if (b) elegirSeccion(b.getAttribute('data-sec'));
    });
  }

  A.abrirObra = abrirObra;
  A.cerrarObra = cerrarObra;
  A.prepararFicha = prepararFicha;
})(window);
