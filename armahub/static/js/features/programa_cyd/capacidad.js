// PROGRAMA C&D › CAPACIDAD (2-dic, SPECS §18.5) — la capacidad que manda la planta, día por día.
// Una fila por día y una celda por diámetro, en toneladas. Se escribe celda a celda (se guarda al
// salir; Enter baja al día siguiente) o se pega el bloque del Excel de la planta (pegar.js), con una
// vista previa de qué recibe cada día. VALIDAR CIERRA EL DÍA (un ticket): sus celdas quedan de sólo
// lectura. Un día futuro se «Reabre» a propósito; uno de hoy o anterior es historia (sólo admin).
(function (global) {
  'use strict';

  var C = global.PCyd;
  var GRUPOS = ['8', '10', '12', '16', '18', '22-25', '28-32'];
  var TITULO = { '8': '8', '10': '10', '12': '12', '16': '16', '18': '18', '22-25': '22-25', '28-32': '28-32' };
  var EST = { semanas: '4', desde: '', pendientes: false, datos: null, leido: null };

  function t1(v) { return v == null ? '' : Number(v).toLocaleString('es-CL', { minimumFractionDigits: 1, maximumFractionDigits: 1 }); }
  function quien(email) { return String(email || '').split('@')[0]; }

  // ── LA TABLA ──────────────────────────────────────────────────────────────────
  function celdaDia(d) {
    var rojo = d.domingo || d.feriado;
    return '<td><span class="' + (rojo ? 'pcyd-rojo' : '') + '">' + C.esc(C.fechaCorta(d.fecha)) + '</span>' +
      (d.feriado ? ' ' + C.tag('Feriado', 'danger') : '') + '</td>';
  }

  function puedeReabrir(d) { return d.bloqueo === 'validado' || global.currentRole === 'admin'; }

  // El ticket: validado (quién y cuándo) con «Reabrir» si corresponde; «Validar» si está completo.
  function celdaValidar(d) {
    if (d.validada_por) {
      var reabrir = puedeReabrir(d) ? ' <button type="button" class="arm-button" data-reabrir="' + d.fecha + '">Reabrir</button>' : '';
      return '<td class="pcyd-acc"><span class="pcyd-validar">' + C.tag(d.bloqueo === 'historia' ? '🔒 Cerrado' : '✓ Validada', 'success') +
        ' ' + C.esc(quien(d.validada_por)) + ' · ' + C.esc(C.fechaHora(d.validada_el)) + '</span>' + reabrir + '</td>';
    }
    if (!d.completa) return '<td class="pcyd-linea">' + (d.vacia ? '' : 'Incompleto') + '</td>';
    return '<td class="pcyd-acc"><button type="button" class="arm-button arm-button--primary" data-validar="' + d.fecha +
      '">Validar</button></td>';
  }

  // Día validado: el número, sin campo. Si no, la celda para escribir.
  function celdaGrupo(d, g) {
    if (d.validada_por) return '<td class="num">' + t1(d.t[g]) + '</td>';
    return '<td class="num"><input type="text" inputmode="decimal" class="arm-input pcyd-cel" data-f="' + d.fecha +
      '" data-g="' + g + '" value="' + t1(d.t[g]) + '" aria-label="' + C.esc(d.fecha + ' ' + g + ' mm') + '"></td>';
  }

  function sinValidar(d) { return !d.validada_por && !d.vacia; }

  function filaDia(d) {
    return '<tr' + (sinValidar(d) ? ' class="pcyd-sinvalidar"' : '') + '>' + celdaDia(d) +
      GRUPOS.map(function (g) { return celdaGrupo(d, g); }).join('') + '<td class="num" data-tot="fino">' + t1(d.fino) + '</td><td class="num" data-tot="grueso">' + t1(d.grueso) +
      '</td><td class="num"><b data-tot="total">' + t1(d.total) + '</b></td>' + celdaValidar(d) + '</tr>';
  }

  function lunesDe(iso) {
    var p = iso.split('-'), d = new Date(+p[0], +p[1] - 1, +p[2]);
    d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
  }

  // Una línea por semana con sus totales, antes de sus días.
  function filaSemana(lunes, dias) {
    var s = { fino: 0, grueso: 0, total: 0 };
    dias.forEach(function (d) { s.fino += d.fino || 0; s.grueso += d.grueso || 0; s.total += d.total || 0; });
    return '<tr class="pcyd-semana"><td colspan="8">Semana del ' + C.esc(C.fechaCorta(lunes)) + '</td><td class="num">' +
      t1(s.fino) + '</td><td class="num">' + t1(s.grueso) + '</td><td class="num">' + t1(s.total) + '</td><td></td></tr>';
  }

  function porSemana(dias) {
    var grupos = [];
    dias.forEach(function (d) {
      var l = lunesDe(d.fecha), ult = grupos[grupos.length - 1];
      if (!ult || ult.lunes !== l) grupos.push(ult = { lunes: l, dias: [] });
      ult.dias.push(d);
    });
    return grupos;
  }

  function pintarTabla(d) {
    if (!d.dias.length) { C.$('pcydCapTabla').innerHTML = '<div class="pcyd-vacio">Todos los días están validados.</div>'; return; }
    C.$('pcydCapTabla').innerHTML = '<table class="arm-table"><thead><tr><th>Día</th>' +
      GRUPOS.map(function (g) { return '<th class="num">' + TITULO[g] + '</th>'; }).join('') +
      '<th class="num">Fino</th><th class="num">Grueso</th><th class="num">Total</th><th>Validada</th></tr></thead><tbody>' +
      porSemana(d.dias).map(function (s) { return filaSemana(s.lunes, s.dias) + s.dias.map(filaDia).join(''); }).join('') +
      '</tbody></table>';
  }

  function pintarKpis(k) {
    C.$('pcydCapKpiHasta').textContent = k.validada_hasta ? C.fechaCorta(k.validada_hasta) : 'Sin validar';
    C.$('pcydCapKpiSin').textContent = C.num(k.sin_validar);
    C.$('pcydCapKpiTotal').textContent = t1(k.total_t) + ' t';
  }

  async function cargar() {
    pintarFiltros();
    var q = '?semanas=' + EST.semanas + (EST.desde ? '&desde=' + EST.desde : '') + (EST.pendientes ? '&solo_pendientes=true' : '');
    var d = await global.apiGet('/programa-cyd/capacidad' + q);
    if (!d) { C.$('pcydCapTabla').innerHTML = '<div class="pcyd-vacio">No se pudo cargar la capacidad.</div>'; return; }
    EST.datos = d;
    if (!EST.desde) C.$('pcydCapDesde').value = d.desde;
    pintarKpis(d.kpis);
    pintarTabla(d);
  }

  // ── ESCRIBIR UNA CELDA ────────────────────────────────────────────────────────
  // Se guarda al salir de la celda y sólo si cambió. De la fila se actualizan los totales y la
  // validación, nada más: la celda vecina puede estar escribiéndose.
  async function guardarCelda(input) {
    if (input.value === input.defaultValue) return;
    var r = await global.apiPostJson('/programa-cyd/capacidad/celda', { fecha: input.dataset.f, grupo: input.dataset.g, t: input.value });
    if (!r || r.detail) { input.classList.add('is-error'); C.aviso((r && r.detail) || 'No se pudo guardar.'); return; }
    input.classList.remove('is-error');
    input.value = input.defaultValue = t1(r.t[input.dataset.g]);
    actualizarFila(input.closest('tr'), r);
    C.recargarPrograma();
  }

  function actualizarFila(tr, dia) {
    ['fino', 'grueso', 'total'].forEach(function (k) { tr.querySelector('[data-tot="' + k + '"]').textContent = t1(dia[k]); });
    var caja = document.createElement('tr');
    caja.innerHTML = celdaValidar(dia);
    tr.lastElementChild.replaceWith(caja.firstElementChild);
    tr.classList.toggle('pcyd-sinvalidar', sinValidar(dia));
  }

  // Enter baja a la misma columna del día siguiente, como en Excel.
  function teclas(e) {
    if (e.key !== 'Enter' || !e.target.matches('.pcyd-cel')) return;
    e.preventDefault();
    var todas = Array.prototype.slice.call(C.$('pcydCapTabla').querySelectorAll('.pcyd-cel[data-g="' + e.target.dataset.g + '"]'));
    var sig = todas[todas.indexOf(e.target) + 1];
    e.target.blur();
    if (sig) { sig.focus(); sig.select(); }
  }

  // ── VALIDAR ───────────────────────────────────────────────────────────────────
  async function validar(fechas) {
    var r = await global.apiPostJson('/programa-cyd/capacidad/validar', { fechas: fechas });
    if (!r || !r.ok) { C.aviso((r && r.detail) || 'No se pudo validar.'); return; }
    if (r.incompletos.length) C.aviso(r.incompletos.length + ' días incompletos quedaron sin validar.');
    else C.ok(r.n === 1 ? 'Día validado y cerrado.' : r.n + ' días validados y cerrados.');
    await cargar();
    C.recargarPrograma();
  }

  async function reabrir(fecha) {
    var r = await global.apiPostJson('/programa-cyd/capacidad/reabrir', { fecha: fecha });
    if (!r || !r.ok) { C.aviso((r && r.detail) || 'No se pudo reabrir.'); return; }
    C.ok('Día reabierto: ya se puede editar.');
    await cargar();
    C.recargarPrograma();
  }

  function validarTodo() {
    var fechas = (EST.datos ? EST.datos.dias : []).filter(function (d) { return d.completa && !d.validada_por; })
      .map(function (d) { return d.fecha; });
    if (!fechas.length) { C.aviso('No hay días completos sin validar en la vista.'); return; }
    validar(fechas);
  }

  // ── PEGAR DESDE EXCEL ─────────────────────────────────────────────────────────
  function abrirPegar() {
    EST.leido = null;
    C.$('pcydPegarTexto').value = '';
    C.$('pcydPegarLeido').textContent = '';
    C.$('pcydPegarPrevia').innerHTML = '';
    C.$('pcydPegarError').textContent = '';
    C.$('pcydPegarGuardar').disabled = true;
    C.$('pcydPegarModal').style.display = '';
    C.$('pcydPegarTexto').focus();
  }
  function cerrarPegar() { C.$('pcydPegarModal').style.display = 'none'; }

  var ESTADO_PEGADO = { nuevo: ['Nuevo', 'info'], reemplaza: ['Reemplaza', 'warning'], igual: ['Sin cambios', ''],
                        bloqueado: ['Validado: no se toca', 'success'] };

  // La vista previa: cada día leído con sus toneladas y qué le pasará al cargar.
  function tablaPrevia(dias) {
    return '<table class="arm-table"><thead><tr><th>Día</th>' + GRUPOS.map(function (g) { return '<th class="num">' + TITULO[g] + '</th>'; }).join('') +
      '<th></th></tr></thead><tbody>' + dias.map(function (d) {
        var e = ESTADO_PEGADO[d.estado] || [d.estado, ''];
        return '<tr><td>' + C.esc(C.fechaCorta(d.fecha)) + '</td>' + GRUPOS.map(function (g) {
          return '<td class="num">' + t1(d.t[g]) + '</td>'; }).join('') + '<td>' + C.tag(e[0], e[1]) + '</td></tr>';
      }).join('') + '</tbody></table>';
  }

  function resumenPrevia(dias) {
    var n = dias.filter(function (d) { return d.estado === 'nuevo' || d.estado === 'reemplaza'; }).length;
    return dias.length + ' días leídos, del ' + C.fechaCorta(dias[0].fecha) + ' al ' + C.fechaCorta(dias[dias.length - 1].fecha) +
      ' · se cargan ' + n + '.';
  }

  var _espera = null;
  function leerPegado() {
    clearTimeout(_espera);
    _espera = setTimeout(previa, 300);
  }

  async function previa() {
    var r = global.PCydPegar.leer(C.$('pcydPegarTexto').value);
    EST.leido = null;
    C.$('pcydPegarGuardar').disabled = true;
    C.$('pcydPegarError').textContent = r.error || '';
    C.$('pcydPegarLeido').textContent = '';
    C.$('pcydPegarPrevia').innerHTML = '';
    if (r.error || !r.dias.length) return;
    var p = await global.apiPostJson('/programa-cyd/capacidad/lote/previa', { dias: r.dias });
    if (!p || !p.dias) { C.$('pcydPegarError').textContent = (p && p.detail) || 'No se pudo revisar lo pegado.'; return; }
    EST.leido = r.dias;
    C.$('pcydPegarLeido').textContent = resumenPrevia(p.dias);
    C.$('pcydPegarPrevia').innerHTML = tablaPrevia(p.dias);
    C.$('pcydPegarGuardar').disabled = !p.dias.some(function (d) { return d.estado === 'nuevo' || d.estado === 'reemplaza'; });
  }

  async function guardarPegado() {
    if (!EST.leido) return;
    var r = await global.apiPostJson('/programa-cyd/capacidad/lote', { dias: EST.leido });
    if (!r || !r.ok) { C.$('pcydPegarError').textContent = (r && r.detail) || 'No se pudo guardar.'; return; }
    cerrarPegar();
    C.ok(r.n + ' días cargados' + (r.bloqueados.length ? ' (' + r.bloqueados.length + ' validados sin tocar)' : '') +
         '. Revísalos y valídalos.');
    EST.desde = EST.leido[0].fecha;
    C.$('pcydCapDesde').value = EST.desde;
    await cargar();
    C.recargarPrograma();
  }

  // ── FILTROS Y EVENTOS ─────────────────────────────────────────────────────────
  function pintarFiltros() {
    C.seg('pcydCapSemanas', [['2', '2 semanas'], ['4', '4 semanas'], ['13', '3 meses']], EST.semanas,
          function (v) { EST.semanas = v; cargar(); });
  }

  function alternarAyuda() {
    var caja = C.$('pcydCapAyuda'), abierta = caja.style.display !== 'none';
    caja.style.display = abierta ? 'none' : '';
    C.$('pcydCapAyudaBtn').setAttribute('aria-expanded', abierta ? 'false' : 'true');
  }

  function enganchar() {
    var tabla = C.$('pcydCapTabla');
    tabla.addEventListener('focusout', function (e) { if (e.target.matches('.pcyd-cel')) guardarCelda(e.target); });
    tabla.addEventListener('keydown', teclas);
    tabla.addEventListener('click', function (e) {
      var v = e.target.closest('[data-validar]'), r = e.target.closest('[data-reabrir]');
      if (v) validar([v.dataset.validar]);
      else if (r) reabrir(r.dataset.reabrir);
    });
    C.$('pcydCapDesde').addEventListener('change', function () { EST.desde = this.value; cargar(); });
    C.$('pcydCapPend').addEventListener('change', function () { EST.pendientes = this.checked; cargar(); });
    C.$('pcydCapAyudaBtn').addEventListener('click', alternarAyuda);
    C.$('pcydCapValidarTodo').addEventListener('click', validarTodo);
    C.$('pcydCapPegar').addEventListener('click', abrirPegar);
    C.$('pcydPegarTexto').addEventListener('input', leerPegado);
    C.$('pcydPegarCancelar').addEventListener('click', cerrarPegar);
    C.$('pcydPegarGuardar').addEventListener('click', guardarPegado);
  }

  C.paneles.cap = { cargar: cargar, enganchar: enganchar };
  global.__programaCydCapacidadTest = { filaDia: filaDia, tablaPrevia: tablaPrevia, resumenPrevia: resumenPrevia, actualizarFila: actualizarFila, porSemana: porSemana, lunesDe: lunesDe, celdaValidar: celdaValidar };
})(window);
