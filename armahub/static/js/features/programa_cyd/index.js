// PROGRAMA C&D (2-dic, SPECS §18) — capacidad de la planta de C&D contra lo confirmado en aSa.
// Este archivo: lo común (PCyd), las subpestañas y la pestaña Programa con el detalle del día.
// Cambios, Pedidos, Capacidad y Reportes viven cada uno en su archivo y se cuelgan de PCyd.
//
// NADA SE ESCRIBE A MANO: lo programado sale de aSa (el reloj lo trae en cada turno, o «Traer de
// aSa»). Planificación sólo escribe la capacidad, el margen y los pedidos que registra.
(function (global) {
  'use strict';

  var GRUPOS = ['8', '10', '12', '16', 'g'];
  var NOMBRE = { '8': '8 mm', '10': '10 mm', '12': '12 mm', '16': '16 mm', g: 'Grueso' };
  var ESTADO_ASA = { Open: ['Por fabricar', 'info'], Processed: ['En proceso', 'warning'], Shipped: ['Despachado', 'success'],
                     Incomplete: ['Incompleto', 'danger'] };
  var DIAS = ['dom', 'lun', 'mar', 'mié', 'jue', 'vie', 'sáb'];
  var MESES = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];
  var EST = { semanas: '4', desde: '', datos: null };
  var _listo = false;

  // ── LO COMÚN ──────────────────────────────────────────────────────────────────
  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; });
  }
  function num(n) { return Math.round(Number(n) || 0).toLocaleString('es-CL'); }
  function aviso(m) { if (global.showToast) global.showToast(m, 'error'); }
  function ok(m) { if (global.showToast) global.showToast(m, 'success'); }
  function hoyIso() {
    var d = new Date();
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
  }
  function aFecha(iso) { var p = String(iso).split('-'); return new Date(+p[0], +p[1] - 1, +p[2]); }
  function fechaCorta(iso) {
    if (!iso) return '—';
    var d = aFecha(iso);
    return DIAS[d.getDay()] + ' ' + String(d.getDate()).padStart(2, '0') + '-' + MESES[d.getMonth()];
  }
  function fechaHora(iso) {
    if (!iso) return '';
    var d = new Date(iso);
    return String(d.getDate()).padStart(2, '0') + '-' + MESES[d.getMonth()] + ' ' +
           String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
  }
  function tag(texto, color) { return '<span class="arm-tag' + (color ? ' arm-tag--' + color : '') + '">' + esc(texto) + '</span>'; }
  function fino(kg) { return ['8', '10', '12', '16'].reduce(function (s, g) { return s + (Number(kg[g]) || 0); }, 0); }
  function total(kg) { return fino(kg) + (Number(kg.g) || 0); }

  // Los botones segmentados del manual: uno encendido a la vez.
  function seg(id, opciones, actual, alElegir) {
    var caja = $(id);
    caja.innerHTML = opciones.map(function (o) {
      return '<button type="button" class="arm-button' + (String(o[0]) === String(actual) ? ' is-on' : '') +
             '" data-v="' + esc(o[0]) + '">' + esc(o[1]) + '</button>';
    }).join('');
    caja.querySelectorAll('button').forEach(function (b) {
      b.addEventListener('click', function () { alElegir(b.dataset.v); });
    });
  }

  function barraOcupacion(pct, nivel) {
    if (pct == null) return '<span class="pcyd-linea">—</span>';
    var ancho = Math.min(100, Math.max(0, pct));
    return '<div class="pcyd-ocup"><div class="pcyd-ocup__barra"><i class="nivel-' + esc(nivel) + '" style="width:' + ancho +
           '%"></i></div><b>' + (pct >= 999 ? '—' : pct + ' %') + '</b></div>';
  }
  function nivelDe(pct, umbral) { return pct == null ? 'ok' : (pct > 100 ? 'lleno' : (pct >= umbral ? 'alto' : 'ok')); }

  // El día en rojo si es domingo o feriado (como la planilla de la planta) y, si la capacidad no
  // está lista, por qué: sin capacidad (vacía o incompleta) o sin validar.
  function etiquetaDia(dia) {
    var rojo = dia.domingo || dia.feriado;
    var nombre = '<span class="' + (rojo ? 'pcyd-rojo' : '') + '">' + esc(fechaCorta(dia.fecha)) + '</span>';
    if (dia.feriado) nombre += ' ' + tag('Feriado', 'danger');
    if (!dia.cargada) return nombre + ' ' + tag('Sin capacidad', '');
    return nombre + (dia.validada ? '' : ' ' + tag('Sin validar', 'warning'));
  }

  // ── PROGRAMA ──────────────────────────────────────────────────────────────────
  function celdaGrupo(dia, g) {
    var libre = dia.libre[g];
    return '<td class="num"><span class="pcyd-libre' + (libre < 0 ? ' pcyd-neg' : '') + '">' + num(libre) + '</span>' +
           '<span class="pcyd-sub">' + num(dia.prog[g]) + ' / ' + num(dia.cap[g]) + '</span></td>';
  }

  function filaDia(dia, umbral) {
    var vacio = !dia.cargada && total(dia.prog) === 0;
    return '<tr class="pcyd-clic' + (vacio ? ' pcyd-apagado' : '') + '" data-dia="' + esc(dia.fecha) + '">' +
      '<td>' + etiquetaDia(dia) + '</td>' +
      ['8', '10', '12', '16'].map(function (g) { return celdaGrupo(dia, g); }).join('') +
      '<td>' + barraOcupacion(dia.pct_fino, nivelDe(dia.pct_fino, umbral)) + '</td>' +
      celdaGrupo(dia, 'g') +
      '<td>' + barraOcupacion(dia.pct_grueso, nivelDe(dia.pct_grueso, umbral)) + '</td>' +
      '<td>' + (dia.cambios ? tag(dia.cambios + ' por revisar', 'warning') : '') + '</td></tr>';
  }

  // Un domingo o feriado sin capacidad ni nada programado no se muestra: sólo mete ruido.
  function visibles(dias) {
    return dias.filter(function (d) { return !(d.domingo || d.feriado) || d.cargada || total(d.prog) > 0; });
  }

  function pintarTabla(d) {
    var dias = visibles(d.dias);
    if (!dias.length) { $('pcydTabla').innerHTML = '<div class="pcyd-vacio">Sin días en el periodo.</div>'; return; }
    $('pcydTabla').innerHTML = '<table class="arm-table"><thead><tr><th>Día</th>' +
      ['8', '10', '12', '16'].map(function (g) { return '<th class="num">' + NOMBRE[g] + '</th>'; }).join('') +
      '<th>Fino</th><th class="num">Grueso</th><th>Grueso</th><th>Cambios</th></tr></thead><tbody>' +
      dias.map(function (x) { return filaDia(x, d.config.umbral_pct); }).join('') + '</tbody></table>';
  }

  function pintarKpis(k) {
    $('pcydKpiOcup').textContent = k.ocupacion_pct == null ? '—' : k.ocupacion_pct + ' %';
    $('pcydKpiLlenos').textContent = num(k.dias_llenos);
    $('pcydKpiLibre').textContent = k.primer_dia_libre ? fechaCorta(k.primer_dia_libre) :
      (k.sin_capacidad ? 'Falta capacidad' : 'Sin espacio');
    $('pcydKpiCambios').textContent = num(k.cambios_pendientes);
    var t = $('pcydSubCambios');
    t.textContent = k.cambios_pendientes;
    t.style.display = k.cambios_pendientes ? '' : 'none';
  }

  async function cargarPrograma() {
    var q = '?semanas=' + EST.semanas + (EST.desde ? '&desde=' + EST.desde : '');
    var d = await global.apiGet('/programa-cyd/programa' + q);
    if (!d) { $('pcydTabla').innerHTML = '<div class="pcyd-vacio">No se pudo cargar el programa.</div>'; return; }
    EST.datos = d;
    pintarKpis(d.kpis);
    pintarTabla(d);
    $('pcydActualizado').textContent = d.actualizado ? 'Actualizado ' + fechaHora(d.actualizado) : '';
    if (!EST.desde) $('pcydDesde').value = d.desde;
  }

  async function traer() {
    var b = $('pcydTraer');
    b.disabled = true;
    b.textContent = 'Trayendo…';
    try {
      var r = await global.apiPostJson('/programa-cyd/traer', {});
      if (!r || r.detail) { aviso((r && r.detail) || 'aSa no respondió.'); return; }
      ok(r.primera ? 'Programa al día. Desde ahora se registran los cambios.' :
         (r.cambios ? r.cambios + ' cambios nuevos.' : 'Programa al día. Sin cambios.'));
      await cargarPrograma();
    } finally {
      b.disabled = false;
      b.textContent = '↻ Traer de aSa';
    }
  }

  // ── EL DETALLE DEL DÍA ───────────────────────────────────────────────────────
  function filaCc(c) {
    var e = ESTADO_ASA[c.estado] || [c.estado, ''];
    return '<tr><td>' + esc(c.cc) + '</td><td>' + esc(c.obra) + '<span class="pcyd-sub">' + esc(c.descr) + '</span></td>' +
      '<td>' + esc(c.cubicador) + '</td><td>' + tag(e[0], e[1]) + '</td>' +
      GRUPOS.map(function (g) { return '<td class="num">' + (c.kg[g] ? num(c.kg[g]) : '') + '</td>'; }).join('') +
      '<td class="num"><b>' + num(c.total) + '</b></td></tr>';
  }

  function tablaCcs(titulo, ccs) {
    if (!ccs.length) return '';
    var suma = {};
    GRUPOS.forEach(function (g) { suma[g] = ccs.reduce(function (s, c) { return s + (c.kg[g] || 0); }, 0); });
    return '<div class="pcyd-titulo" style="margin:12px 0 8px;">' + esc(titulo) + ' · ' + ccs.length + '</div>' +
      '<div class="pcyd-tabla"><table class="arm-table"><thead><tr><th>CC</th><th>Obra</th><th>Cubicador</th><th>Estado</th>' +
      GRUPOS.map(function (g) { return '<th class="num">' + NOMBRE[g] + '</th>'; }).join('') +
      '<th class="num">Total</th></tr></thead><tbody>' + ccs.map(filaCc).join('') + '</tbody><tfoot><tr><td colspan="4">Total</td>' +
      GRUPOS.map(function (g) { return '<td class="num">' + num(suma[g]) + '</td>'; }).join('') +
      '<td class="num">' + num(total(suma)) + '</td></tr></tfoot></table></div>';
  }

  function resumenDia(dia) {
    return '<div class="pcyd-kpis">' +
      '<div class="arm-kpi"><div class="arm-kpi__label">Capacidad</div><div class="arm-kpi__value">' + num(total(dia.cap)) + ' kg</div></div>' +
      '<div class="arm-kpi"><div class="arm-kpi__label">Programado</div><div class="arm-kpi__value">' + num(total(dia.prog)) + ' kg</div></div>' +
      '<div class="arm-kpi"><div class="arm-kpi__label">Fino</div><div class="arm-kpi__value">' + (dia.pct_fino == null ? '—' : dia.pct_fino + ' %') + '</div></div>' +
      '<div class="arm-kpi"><div class="arm-kpi__label">Grueso</div><div class="arm-kpi__value">' + (dia.pct_grueso == null ? '—' : dia.pct_grueso + ' %') + '</div></div></div>';
  }

  async function abrirDia(fecha) {
    $('pcydLista').style.display = 'none';
    $('pcydDetalle').style.display = '';
    $('pcydDetTitulo').textContent = fechaCorta(fecha);
    $('pcydDetCuerpo').innerHTML = '<div class="pcyd-vacio">Cargando…</div>';
    var d = await global.apiGet('/programa-cyd/dia/' + fecha);
    if (!d) { $('pcydDetCuerpo').innerHTML = '<div class="pcyd-vacio">No se pudo cargar el día.</div>'; return; }
    var cuerpo = resumenDia(d.dia) + tablaCcs('Confirmados', d.programados) + tablaCcs('Sin confirmar', d.sin_confirmar);
    if (!d.programados.length && !d.sin_confirmar.length) cuerpo += '<div class="pcyd-vacio">Nada programado este día.</div>';
    $('pcydDetCuerpo').innerHTML = cuerpo;
  }

  function cerrarDia() {
    $('pcydDetalle').style.display = 'none';
    $('pcydLista').style.display = '';
  }

  // ── SUBPESTAÑAS Y CARGA ───────────────────────────────────────────────────────
  var PANELES = { prog: 'pcydPanelProg', cambios: 'pcydPanelCambios', pedidos: 'pcydPanelPedidos', cap: 'pcydPanelCap',
                  rep: 'pcydPanelRep' };
  var CARGAS = { prog: function () { return cargarPrograma(); } };

  function elegirSub(sub) {
    document.querySelectorAll('#pcydSubs .arm-tab').forEach(function (b) {
      var on = b.dataset.sub === sub;
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    Object.keys(PANELES).forEach(function (k) { $(PANELES[k]).style.display = k === sub ? '' : 'none'; });
    if (CARGAS[sub]) CARGAS[sub]();
  }

  function elegirSemanas(v) {
    EST.semanas = v;
    seg('pcydSemanas', [['2', '2 semanas'], ['4', '4 semanas'], ['8', '8 semanas']], v, elegirSemanas);
    cargarPrograma();
  }

  function enganchar() {
    document.querySelectorAll('#pcydSubs .arm-tab').forEach(function (b) {
      b.addEventListener('click', function () { elegirSub(b.dataset.sub); });
    });
    seg('pcydSemanas', [['2', '2 semanas'], ['4', '4 semanas'], ['8', '8 semanas']], EST.semanas, elegirSemanas);
    $('pcydDesde').addEventListener('change', function () { EST.desde = this.value; cargarPrograma(); });
    $('pcydTraer').addEventListener('click', traer);
    $('pcydVolver').addEventListener('click', cerrarDia);
    $('pcydTabla').addEventListener('click', function (e) {
      var tr = e.target.closest('tr[data-dia]');
      if (tr) abrirDia(tr.dataset.dia);
    });
    Object.keys(global.PCyd.paneles).forEach(function (k) {
      var p = global.PCyd.paneles[k];
      CARGAS[k] = p.cargar;
      if (p.enganchar) p.enganchar();
    });
  }

  global.loadProgramaCydModule = function () {};   // la pestaña carga lo suyo (shell.js, tabLoaders)
  global.loadProgramaCyd = async function () {
    if (!$('tab-programa_cyd')) return;
    if (!_listo) { _listo = true; enganchar(); }
    await cargarPrograma();
  };

  // Lo que usan las otras pestañas de la caluga. Cada una se registra en `paneles`.
  global.PCyd = { $: $, esc: esc, num: num, aviso: aviso, ok: ok, seg: seg, tag: tag, fechaCorta: fechaCorta,
                  fechaHora: fechaHora, hoyIso: hoyIso, fino: fino, total: total, GRUPOS: GRUPOS, NOMBRE: NOMBRE,
                  barraOcupacion: barraOcupacion, recargarPrograma: function () { return cargarPrograma(); },
                  paneles: {} };

  global.__programaCydTest = { filaDia: filaDia, visibles: visibles, nivelDe: nivelDe, fechaCorta: fechaCorta,
                               tablaCcs: tablaCcs, EST: EST };
})(window);
