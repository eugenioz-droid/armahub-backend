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
  // Los grupos de la planta: el grueso abierto en 18, 22-25 y 28-32 (como la capacidad).
  var G7 = ['8', '10', '12', '16', '18', '22-25', '28-32'];
  var ESTADO_ASA = { Open: ['Por fabricar', 'info'], Processed: ['En proceso', 'warning'], Shipped: ['Despachado', 'success'],
                     Incomplete: ['Incompleto', 'danger'] };
  var DIAS = ['dom', 'lun', 'mar', 'mié', 'jue', 'vie', 'sáb'];
  var MESES = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];
  var EST = { mes: '', datos: null, irHoy: true };
  var MESES_LARGOS = ['Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio', 'Julio', 'Agosto', 'Septiembre', 'Octubre',
                      'Noviembre', 'Diciembre'];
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

  // ── EL PERIODO: «Hoy» (6 semanas alrededor de hoy) o un mes entero, con ‹ › ──────
  // Común a Programa y Capacidad (usuario, 3-dic). Desde «Hoy», ‹ abre el mes en curso entero y
  // › el siguiente; en un mes, ‹ › mueven de a uno.
  function mesMas(mes, n) {
    var p = mes.split('-').map(Number), d = new Date(p[0], p[1] - 1 + n, 1);
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0');
  }
  function nombreMes(mes) { var p = mes.split('-'); return MESES_LARGOS[+p[1] - 1] + ' ' + p[0]; }

  function navegar(id, est, alCambiar) {
    var actual = hoyIso().slice(0, 7);
    var titulo = est.mes ? nombreMes(est.mes) : 'Últimas y próximas semanas';
    var caja = $(id);
    caja.innerHTML = '<button type="button" class="arm-button' + (est.mes ? '' : ' is-on') + '" data-nav="hoy">Hoy</button>' +
      '<button type="button" class="arm-button" data-nav="-1" aria-label="Mes anterior">‹</button>' +
      '<span class="pcyd-titulo pcyd-nav__mes">' + esc(titulo) + '</span>' +
      '<button type="button" class="arm-button" data-nav="1" aria-label="Mes siguiente">›</button>';
    caja.onclick = function (e) {
      var b = e.target.closest('[data-nav]');
      if (!b) return;
      if (b.dataset.nav === 'hoy') { est.mes = ''; est.irHoy = true; }
      else if (!est.mes) est.mes = b.dataset.nav === '1' ? mesMas(actual, 1) : actual;
      else est.mes = mesMas(est.mes, +b.dataset.nav);
      alCambiar();
    };
  }

  function consulta(est) { return est.mes ? '?mes=' + est.mes : '?'; }

  // La fila de hoy, al medio de la pantalla (al entrar y al volver a «Hoy»).
  function centrarHoy(tabla, est) {
    if (!est.irHoy) return;
    est.irHoy = false;
    var tr = tabla.querySelector('tr.pcyd-hoy');
    if (tr && tr.scrollIntoView) tr.scrollIntoView({ block: 'center' });
  }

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

  // ── PROGRAMA: EL TABLERO ─────────────────────────────────────────────────────
  // Como la hoja «Programado» de la planilla de Planificación: un día por fila y tres bloques —
  // capacidad de la planta, lo programado en aSa (los dos por diámetro, el grueso abierto) y el
  // resumen por fino y grueso: programado, capacidad restante y % programado, con color.
  function suma7(kg) { return G7.reduce(function (s, g) { return s + (Number(kg[g]) || 0); }, 0); }
  function kgCelda(v, clase) { return '<td class="num' + (clase ? ' ' + clase : '') + '">' + (v ? num(v) : '') + '</td>'; }

  function bloqueCapacidad(dia) {
    if (!dia.cargada) return '<td class="num pcyd-sep pcyd-linea" colspan="7">Sin capacidad</td>';
    return G7.map(function (g, i) { return kgCelda(dia.cap7[g], 'pcyd-cap' + (i === 0 ? ' pcyd-sep' : '')); }).join('');
  }

  function bloqueProgramado(dia) {
    return G7.map(function (g, i) { return kgCelda(dia.prog7[g], i === 0 ? 'pcyd-sep' : ''); }).join('');
  }

  function celdaRestante(v, dia) {
    if (!dia.cargada) return '<td class="num pcyd-linea">—</td>';
    return '<td class="num ' + (v < 0 ? 'pcyd-r-neg' : 'pcyd-r-pos') + '">' + num(v) + '</td>';
  }

  function celdaPct(pct, umbral, dia) {
    if (!dia.cargada || pct == null || pct >= 999) return '<td class="num pcyd-linea">—</td>';
    return '<td class="num pcyd-pct--' + nivelDe(pct, umbral) + '">' + pct + '%</td>';
  }

  function bloqueResumen(dia, umbral) {
    return kgCelda(fino(dia.prog), 'pcyd-sep') + kgCelda(dia.prog.g) +
      celdaRestante(dia.libre_fino, dia).replace('class="num', 'class="num pcyd-sep') + celdaRestante(dia.libre_grueso, dia) +
      celdaPct(dia.pct_fino, umbral, dia).replace('class="num', 'class="num pcyd-sep') + celdaPct(dia.pct_grueso, umbral, dia);
  }

  function filaDia(dia, umbral) {
    var vacio = !dia.cargada && total(dia.prog) === 0;
    return '<tr class="pcyd-clic' + (vacio ? ' pcyd-apagado' : '') + (dia.fecha === hoyIso() ? ' pcyd-hoy' : '') +
      '" data-dia="' + esc(dia.fecha) + '">' +
      '<td class="pcyd-fijo">' + etiquetaDia(dia) + '</td>' + bloqueCapacidad(dia) + bloqueProgramado(dia) +
      bloqueResumen(dia, umbral) + '<td class="pcyd-sep">' + (dia.cambios ? tag(dia.cambios + ' por revisar', 'warning') : '') +
      '</td></tr>';
  }

  // Un domingo o feriado sin capacidad ni nada programado no se muestra: sólo mete ruido.
  function visibles(dias) {
    return dias.filter(function (d) { return !(d.domingo || d.feriado) || d.cargada || total(d.prog) > 0; });
  }

  function cabecera() {
    var dia7 = G7.map(function (g, i) { return '<th class="num' + (i === 0 ? ' pcyd-sep' : '') + '">' + g + '</th>'; }).join('');
    var fg = '<th class="num pcyd-sep">Fino</th><th class="num">Grueso</th>';
    return '<thead><tr><th class="pcyd-fijo" rowspan="2">Día</th>' +
      '<th class="pcyd-banda pcyd-banda--cap pcyd-sep" colspan="7">Capacidad producción C&amp;D (kg)</th>' +
      '<th class="pcyd-banda pcyd-banda--prog pcyd-sep" colspan="7">Programado en aSa (kg)</th>' +
      '<th class="pcyd-banda pcyd-sep" colspan="2">Programado</th><th class="pcyd-banda pcyd-sep" colspan="2">Capacidad restante</th>' +
      '<th class="pcyd-banda pcyd-sep" colspan="2">% Programado</th><th class="pcyd-sep" rowspan="2">Cambios</th></tr>' +
      '<tr>' + dia7 + dia7 + fg + fg + fg + '</tr></thead>';
  }

  // Lo más nuevo arriba (usuario, 3-dic).
  function pintarTabla(d) {
    var dias = visibles(d.dias).slice().reverse();
    if (!dias.length) { $('pcydTabla').innerHTML = '<div class="pcyd-vacio">Sin días en el periodo.</div>'; return; }
    $('pcydTabla').innerHTML = '<table class="arm-table pcyd-tablero">' + cabecera() + '<tbody>' +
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
    navegar('pcydNav', EST, cargarPrograma);
    var d = await global.apiGet('/programa-cyd/programa' + consulta(EST));
    if (!d) { $('pcydTabla').innerHTML = '<div class="pcyd-vacio">No se pudo cargar el programa.</div>'; return; }
    EST.datos = d;
    pintarKpis(d.kpis);
    pintarTabla(d);
    centrarHoy($('pcydTabla'), EST);
    $('pcydActualizado').textContent = d.actualizado ? 'Actualizado ' + fechaHora(d.actualizado) : '';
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
      G7.map(function (g) { return '<td class="num">' + (c.kg[g] ? num(c.kg[g]) : '') + '</td>'; }).join('') +
      '<td class="num"><b>' + num(c.total) + '</b></td></tr>';
  }

  function tablaCcs(titulo, ccs) {
    if (!ccs.length) return '';
    var suma = {};
    G7.forEach(function (g) { suma[g] = ccs.reduce(function (s, c) { return s + (c.kg[g] || 0); }, 0); });
    return '<div class="pcyd-titulo" style="margin:12px 0 8px;">' + esc(titulo) + ' · ' + ccs.length + '</div>' +
      '<div class="pcyd-tabla"><table class="arm-table"><thead><tr><th>CC</th><th>Obra</th><th>Cubicador</th><th>Estado</th>' +
      G7.map(function (g) { return '<th class="num">' + g + '</th>'; }).join('') +
      '<th class="num">Total</th></tr></thead><tbody>' + ccs.map(filaCc).join('') + '</tbody><tfoot><tr><td colspan="4">Total</td>' +
      G7.map(function (g) { return '<td class="num">' + num(suma[g]) + '</td>'; }).join('') +
      '<td class="num">' + num(suma7(suma)) + '</td></tr></tfoot></table></div>';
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

  function enganchar() {
    document.querySelectorAll('#pcydSubs .arm-tab').forEach(function (b) {
      b.addEventListener('click', function () { elegirSub(b.dataset.sub); });
    });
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
                  fechaHora: fechaHora, hoyIso: hoyIso, navegar: navegar, consulta: consulta, centrarHoy: centrarHoy, fino: fino, total: total, GRUPOS: GRUPOS, NOMBRE: NOMBRE,
                  barraOcupacion: barraOcupacion, recargarPrograma: function () { return cargarPrograma(); },
                  paneles: {} };

  global.__programaCydTest = { filaDia: filaDia, visibles: visibles, nivelDe: nivelDe, fechaCorta: fechaCorta,
                               tablaCcs: tablaCcs, EST: EST };
})(window);
