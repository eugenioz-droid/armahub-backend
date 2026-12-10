// ÍTEMS (10-dic) — el sub-tab de aSa Data que cuenta cuántos ítems cubica cada cubicador.
//
// El pedido del usuario: «un gráfico con la cantidad de items producidos y ojalá algunos KPIs
// asociados (como peso promedio por item)… separar esos números por obra y por segmento».
// Copia el patrón del «Resumen mensual» (mensual.js): su propio año, los cubicadores como
// chips de color, y el año anterior como referencia en el gráfico. Toda la cuenta la hace
// el servidor (/programacion/asa/items); acá sólo se pinta.
//
// Tres filtros propios, porque sus valores por defecto no son los del resto del tab:
//   · Tipo: Cubicación por defecto (las digitaciones no son ítems cubicados).
//   · Copias: contar o no los códigos copiados (misma obra, ítems y kilos que uno anterior).
//   · Cubicadores: botones como en los otros sub-tabs; sin ninguno marcado, toda la data.
// Obra y segmento sí son los compartidos del tab.
(function (global) {
  'use strict';

  var ITM = null, ANIO = null, CUBS = [], POR_CUB = false, TIPO = 'Cubicación', COPIAS = 'contar', BUSCA = '';
  var CH = {};
  // La misma paleta y la misma regla de color que el Resumen mensual: el color sale de la
  // posición en la lista COMPLETA, así sacar a uno no le cambia el color a los demás.
  var PALETA = ['#1565C0', '#43a047', '#fb8c00', '#8e24aa', '#00897b', '#e53935',
                '#3949ab', '#c0ca33', '#6d4c41', '#00acc1', '#f4511e', '#5e35b1'];
  var MESN = ['Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic'];
  var COLOR_SEG = { '1 y 2': '#42a5f5', '4 y 5': '#7EBA27', 'YPS': '#ffa726',
                    'Otros': '#90a4ae', '(sin segmento)': '#cfd8dc' };
  var TIPOS = [['Cubicación', 'Cubicación'], ['Digitación', 'Digitación'], ['', 'Todos']];
  var MODOS = [['contar', 'Contar'], ['no', 'No contar']];

  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; });
  }
  function n0(v) { return Math.round(Number(v) || 0).toLocaleString('es-CL'); }
  function n1(v) {
    return (Number(v) || 0).toLocaleString('es-CL', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  }
  function sumar(a) { return (a || []).reduce(function (s, v) { return s + (v || 0); }, 0); }

  function url() {
    var f = global.asaFiltros ? global.asaFiltros() : { obras: [], segmentos: [] };
    var p = ['tipos=' + encodeURIComponent(TIPO), 'copias=' + COPIAS];
    if (ANIO) p.push('anio=' + ANIO);
    if (CUBS.length) p.push('personas=' + encodeURIComponent(CUBS.join(',')));
    ['obras', 'segmentos'].forEach(function (k) {
      if (f[k] && f[k].length) p.push(k + '=' + encodeURIComponent(f[k].join(',')));
    });
    return '/programacion/asa/items?' + p.join('&');
  }

  async function cargar() {
    var r = await fetch(global.apiUrl(url()), { headers: global.authHeaders() });
    if (r.status === 401) { global.logout(); return null; }
    var d = null;
    try { d = await r.json(); } catch (e) {}
    if (!r.ok) throw new Error((d && d.detail && (d.detail.msg || d.detail)) || ('Error ' + r.status));
    return d;
  }

  function colorDe(nombre) {
    // Estable entre filtros (manual: «no depender de la posición en el arreglo»): orden alfabético.
    var nombres = (ITM.cubicadores || []).map(function (c) { return c.nombre; }).sort();
    var i = nombres.indexOf(nombre);
    return PALETA[(i < 0 ? 0 : i) % PALETA.length];
  }

  // ── Filtros propios ──────────────────────────────────────────────────────────
  function chips(el, opciones, actual, alElegir) {
    el.innerHTML = opciones.map(function (o) {
      return '<button data-v="' + esc(o[0]) + '" class="' + (o[0] === actual ? 'on' : '') + '">' +
             esc(o[1]) + '</button>';
    }).join('');
    el.querySelectorAll('button').forEach(function (b) {
      b.addEventListener('click', function () { alElegir(b.dataset.v); });
    });
  }

  function pintarFiltros() {
    chips($('itmAnios'), (ITM.anios || []).map(function (a) { return [String(a), String(a)]; }),
          String(ITM.anio), function (v) { ANIO = Number(v); CUBS = []; recargar(); });
    chips($('itmTipos'), TIPOS, TIPO, function (v) { TIPO = v; recargar(); });
    chips($('itmCopias'), MODOS, COPIAS, function (v) { COPIAS = v; recargar(); });
    pintarCubChips();
  }

  // Botones de cubicador, con el mismo trato que los otros sub-tabs (dashboards.js · alternar):
  // clic = sólo ése; clic sobre el único marcado = se suelta y vuelven todos; Ctrl/Cmd+clic suma
  // o quita. Sin ninguno marcado se ve toda la data (usuario 10-dic).
  function alternar(nombre, ev) {
    var i = CUBS.indexOf(nombre);
    if (ev.ctrlKey || ev.metaKey || ev.shiftKey) {
      if (i === -1) CUBS.push(nombre); else CUBS.splice(i, 1);
    } else {
      CUBS = (CUBS.length === 1 && i === 0) ? [] : [nombre];
    }
  }

  function pintarCubChips() {
    var el = $('itmCubs');
    el.innerHTML = (ITM.cubicadores || []).map(function (c) {
      return '<button type="button" data-v="' + esc(c.nombre) + '" class="' +
             (CUBS.indexOf(c.nombre) !== -1 ? 'on' : '') + '" title="' + n0(c.total) + ' ítems">' +
             esc(c.nombre) + '</button>';
    }).join('');
    el.querySelectorAll('button').forEach(function (b) {
      b.addEventListener('click', function (ev) { alternar(b.dataset.v, ev); recargar(); });
    });
  }

  // ── Contenido ────────────────────────────────────────────────────────────────
  // La tarjeta de KPI del manual (02_componentes_ui · 03_graficos): etiqueta breve arriba, cifra con unidad.
  function kpi(etiqueta, valor) {
    return '<div class="arm-kpi"><div class="arm-kpi__label">' + esc(etiqueta) + '</div>' +
           '<div class="arm-kpi__value">' + esc(valor) + '</div></div>';
  }

  function pintarKpis() {
    var k = ITM.kpis;
    $('itmKpis').innerHTML =
      kpi('Ítems ' + ITM.anio, n0(k.items)) +
      kpi('Ítems / cubicador / mes', n0(k.por_mes)) +
      kpi('Ítems / cubicador / día', n1(k.por_dia)) +
      kpi('PPI', n1(k.kg_item) + ' kg') +
      kpi('En copias', n1(k.pct_copias) + '%');
  }

  // Sin «Por cubicador» el gráfico es UNA serie, el total del mes, en el verde principal del manual
  // (03_graficos: «verde para la serie destacada»), sin nombres (usuario 10-dic). Con el check, apilado
  // por cubicador con su color estable. El mes en curso va más claro: todavía no termina.
  var VERDE = '#88C425', VERDE_CLARO = '#D8EFAC';

  function serieTotal(totales) {
    return [{ label: String(ITM.anio), data: totales, order: 2, borderRadius: 2,
              backgroundColor: totales.map(function (_, i) {
                return (ITM.en_curso && i + 1 === ITM.en_curso) ? VERDE_CLARO : VERDE; }) }];
  }

  function seriesPorCubicador() {
    return Object.keys(ITM.serie).sort(function (a, b) {
      return sumar(ITM.serie[b]) - sumar(ITM.serie[a]);
    }).map(function (p) {
      return { label: p, data: ITM.serie[p], stack: 's', order: 2, borderRadius: 2,
               backgroundColor: ITM.serie[p].map(function (_, i) {
                 return (ITM.en_curso && i + 1 === ITM.en_curso) ? colorDe(p) + '80' : colorDe(p); }) };
    });
  }

  function datasetsMes(totales) {
    var ds = POR_CUB ? seriesPorCubicador() : serieTotal(totales);
    if (sumar(ITM.previo)) {
      ds.push({ label: String(ITM.anio - 1) + ' · ' + n0(sumar(ITM.previo)), data: ITM.previo,
                type: 'line', order: 1, borderColor: '#6B7280', borderWidth: 2, borderDash: [4, 3],
                pointRadius: 2, pointBackgroundColor: '#6B7280', fill: false, tension: 0.25 });
    }
    return ds;
  }

  // Una barra por mes con el total bajo el eje (apilada por cubicador si se marca el check).
  // El año anterior, línea de referencia gris (03_graficos: «gris = base / referencia»).
  function pintarGrafico() {
    if (typeof Chart === 'undefined' || !global.replaceChart) return;
    var totales = MESN.map(function (_, i) {
      return Object.keys(ITM.serie).reduce(function (s, p) { return s + ITM.serie[p][i]; }, 0);
    });
    $('itmMesN').textContent = '· ' + n0(sumar(totales)) + ' ítems';
    CH.mes = global.replaceChart(CH.mes, $('itmMesChart'), {
      type: 'bar',
      data: { labels: MESN.map(function (m, i) { return [m, totales[i] ? n0(totales[i]) : '']; }),
              datasets: datasetsMes(totales) },
      options: {
        responsive: true, maintainAspectRatio: false, animation: false,
        plugins: {
          legend: { position: 'bottom', labels: { boxWidth: 10, font: { size: 10 } } },
          datalabels: { display: false },
          tooltip: { callbacks: { label: function (t) { return ' ' + t.dataset.label + ': ' + n0(t.raw); } } }
        },
        scales: { x: { stacked: true, grid: { display: false }, ticks: { font: { size: 10 } } },
                  y: { stacked: true, beginAtZero: true, grid: { color: '#f0f2f5' },
                       ticks: { font: { size: 10 } } } }
      }
    });
  }

  function tabla(el, cols, filas) {
    $(el).innerHTML = '<thead><tr>' + cols.map(function (c) {
      return '<th class="' + (c[2] ? 'num' : '') + '"' + (c[3] ? ' style="width:' + c[3] + '"' : '') + '>' +
             c[0] + '</th>'; }).join('') + '</tr></thead><tbody>' +
      filas.map(function (f) {
        return '<tr>' + cols.map(function (c) {
          return '<td class="' + (c[2] ? 'num' : '') + '">' + c[1](f) + '</td>'; }).join('') + '</tr>';
      }).join('') + '</tbody>';
  }

  function seg(s) {
    return '<span style="display:inline-block;width:8px;height:8px;border-radius:2px;margin-right:5px;background:' +
           (COLOR_SEG[s] || '#b0bec5') + '"></span>' + esc(s === '(sin segmento)' ? 'Sin segmento' : s);
  }

  function pintarTablas() {
    tabla('itmCubT', [
      ['Cubicador', function (f) { return esc(f.nombre); }, false, '26%'],
      ['Ítems', function (f) { return n0(f.items); }, true],
      ['Meses', function (f) { return n1(f.meses); }, true],
      ['Ítems/mes', function (f) { return n0(f.por_mes); }, true],
      ['Ítems/día', function (f) { return n1(f.por_dia); }, true],
      ['kg/ítem', function (f) { return n1(f.kg_item); }, true],
      ['Copias', function (f) { return n0(f.pct_copias) + '%'; }, true]], ITM.por_cubicador);
    tabla('itmSegT', [
      ['Segmento', function (f) { return seg(f.segmento); }, false, '26%'],
      ['Ítems', function (f) { return n0(f.items); }, true],
      ['CC', function (f) { return n0(f.cc); }, true],
      ['t', function (f) { return n0(f.kg / 1000); }, true],
      ['kg/ítem', function (f) { return n1(f.kg_item); }, true],
      ['Part.', function (f) { return n0(f.part) + '%'; }, true]], ITM.por_segmento);
    pintarObras();
  }

  function pintarObras() {
    var q = BUSCA.toLowerCase();
    var filas = (ITM.por_obra || []).filter(function (f) {
      return !q || (f.obra || '').toLowerCase().indexOf(q) !== -1 ||
             (f.principal || '').toLowerCase().indexOf(q) !== -1;
    });
    $('itmObrasN').textContent = '· ' + filas.length;
    tabla('itmObrasT', [
      ['Obra', function (f) { return esc(f.obra); }, false, '34%'],
      ['Segmento', function (f) { return seg(f.segmento); }, false, '12%'],
      ['Ítems', function (f) { return n0(f.items); }, true],
      ['CC', function (f) { return n0(f.cc); }, true],
      ['t', function (f) { return n0(f.kg / 1000); }, true],
      ['kg/ítem', function (f) { return n1(f.kg_item); }, true],
      ['Cubicador', function (f) { return esc(f.principal); }, false, '13%']], filas);
  }

  // ── Estados ──────────────────────────────────────────────────────────────────
  function estado(msg) {
    $('itmEstado').textContent = msg || '';
    $('itmEstado').style.display = msg ? '' : 'none';
    $('itmCuerpo').style.display = msg ? 'none' : 'flex';
  }

  function mensajeVacio() {
    if (ITM.kpis.items) return '';
    return 'Sin ítems para ' + ITM.anio + '.' +
           (ITM.sin_dato ? ' ' + n0(ITM.sin_dato) + ' CC del año sin dato de ítems.' : '');
  }

  function pintar() {
    pintarFiltros();
    var vacio = mensajeVacio();
    estado(vacio);
    if (vacio) return;
    pintarKpis();
    pintarGrafico();
    pintarTablas();
  }

  // Dos clics seguidos lanzan dos pedidos y el que llega último no siempre es el último
  // que se pidió: sólo se pinta la respuesta del pedido más reciente.
  var PEDIDO = 0;

  async function recargar() {
    var mio = ++PEDIDO;
    try {
      var d = await cargar();
      if (!d || mio !== PEDIDO) return;
      ITM = d;
      ANIO = d.anio;
      CUBS = d.personas || [];   // lo que el servidor aplicó (vacío = todos)
      pintar();
    } catch (e) {
      if (mio === PEDIDO) estado('No se pudo cargar: ' + e.message);
    }
  }

  var _montado = false;
  function montar() {
    _montado = true;
    $('itmPorCub').addEventListener('change', function () { POR_CUB = this.checked; if (ITM) pintarGrafico(); });
    $('itmBusca').addEventListener('input', function () { BUSCA = this.value.trim(); if (ITM) pintarObras(); });
  }

  // Lo llama dashboards.js al abrir el sub-tab y cuando cambian obra o segmento del tab.
  global.loadItems = function () {
    if (!$('asaPanelItems')) return;
    if (!_montado) montar();
    recargar();
  };

})(window);
