// PROGRAMA C&D › REPORTES (2-dic, SPECS §18.6) — el control en gráficos y el Excel del programa.
// Colores estables (DESIGN_RULES): fino verde, grueso azul, capacidad gris, cambios naranja,
// pedidos morado. Mismo color para la misma serie en todos los gráficos.
(function (global) {
  'use strict';

  var C = global.PCyd;
  var EST = { periodo: 'proximas4', graficos: {} };
  var COLOR = { fino: '#7EBA27', grueso: '#104F9E', cap: '#687582', cambios: '#FF8A00', pedidos: '#8344AD', sobre: '#DB3B3B' };

  function ejes(apilado, horizontal) {
    var kilos = { stacked: apilado, ticks: { callback: global.chartTickNumber }, grid: { color: '#EEF0F3' } };
    var cat = { stacked: apilado, grid: { display: false } };
    return horizontal ? { x: kilos, y: cat } : { x: cat, y: kilos };
  }

  function grafico(id, config) {
    EST.graficos[id] = global.replaceChart(EST.graficos[id], C.$(id), config);
  }

  function semanaCorta(iso) { return C.fechaCorta(iso).slice(4); }

  function graficoSemanas(semanas) {
    grafico('pcydGrSemanas', { type: 'bar', data: { labels: semanas.map(function (s) { return semanaCorta(s.semana); }),
      datasets: [{ label: 'Fino', data: semanas.map(function (s) { return Math.round(s.fino); }), backgroundColor: COLOR.fino, stack: 'p' },
                 { label: 'Grueso', data: semanas.map(function (s) { return Math.round(s.grueso); }), backgroundColor: COLOR.grueso, stack: 'p' },
                 { label: 'Capacidad', type: 'line', data: semanas.map(function (s) { return Math.round(s.cap); }),
                   borderColor: COLOR.cap, backgroundColor: COLOR.cap, borderDash: [6, 4], pointRadius: 3 }] },
      options: { maintainAspectRatio: false, scales: ejes(true, false), plugins: { legend: { position: 'bottom' } } } });
  }

  function graficoRanking(id, filas, color) {
    grafico(id, { type: 'bar', data: { labels: filas.map(function (f) { return f.nombre; }),
      datasets: [{ label: 'Cambios', data: filas.map(function (f) { return f.n; }), backgroundColor: color }] },
      options: { indexAxis: 'y', maintainAspectRatio: false, scales: ejes(false, true), plugins: { legend: { display: false } } } });
  }

  function graficoPedidos(meses, limite) {
    C.$('pcydGrPedTitulo').textContent = 'Pedidos por mes · más de ' + limite + ' días hábiles';
    grafico('pcydGrPed', { type: 'bar', data: { labels: meses.map(function (m) { return m.mes; }),
      datasets: [{ label: 'Registrados', data: meses.map(function (m) { return m.total; }), backgroundColor: COLOR.pedidos },
                 { label: 'Más de ' + limite + ' días', data: meses.map(function (m) { return m.sobre; }), backgroundColor: COLOR.sobre }] },
      options: { maintainAspectRatio: false, scales: ejes(false, false), plugins: { legend: { position: 'bottom' } } } });
  }

  function tablaSemanas(semanas) {
    C.$('pcydRepTabla').innerHTML = semanas.length ? '<table class="arm-table"><thead><tr><th>Semana</th><th class="num">Capacidad</th>' +
      '<th class="num">Fino</th><th class="num">Grueso</th><th>Ocupación</th></tr></thead><tbody>' +
      semanas.map(function (s) {
        var nivel = s.pct > 100 ? 'lleno' : (s.pct >= 85 ? 'alto' : 'ok');
        return '<tr><td>' + C.esc(semanaCorta(s.semana)) + '</td><td class="num">' + C.num(s.cap) + '</td><td class="num">' +
          C.num(s.fino) + '</td><td class="num">' + C.num(s.grueso) + '</td><td>' + C.barraOcupacion(s.pct, nivel) + '</td></tr>';
      }).join('') + '</tbody></table>' : '<div class="pcyd-vacio">Sin datos.</div>';
  }

  async function cargar() {
    C.seg('pcydRepPeriodo', [['proximas4', 'Próximas 4 semanas'], ['ultimas4', 'Últimas 4 semanas'], ['ultimos3m', 'Últimos 3 meses']],
          EST.periodo, function (v) { EST.periodo = v; cargar(); });
    var d = await global.apiGet('/programa-cyd/reportes?periodo=' + EST.periodo);
    if (!d) { C.aviso('No se pudieron cargar los reportes.'); return; }
    graficoSemanas(d.semanas);
    graficoRanking('pcydGrObra', d.cambios_obra, COLOR.cambios);
    graficoRanking('pcydGrCub', d.cambios_cubicador, COLOR.cambios);
    graficoPedidos(d.pedidos_mes, d.limite);
    tablaSemanas(d.semanas);
  }

  // Con fetch y no con un enlace, porque el token va en la cabecera.
  async function excel() {
    var semanas = EST.periodo === 'ultimos3m' ? 13 : 4;
    var desde = EST.periodo === 'proximas4' ? C.hoyIso() : haceDias(semanas * 7);
    var res = await fetch(global.apiUrl('/programa-cyd/excel?semanas=' + semanas + '&desde=' + desde),
                          { headers: global.authHeaders() });
    if (!res.ok) { C.aviso('No se pudo generar el Excel.'); return; }
    var a = document.createElement('a');
    a.href = URL.createObjectURL(await res.blob());
    a.download = 'Programa C&D ' + desde + '.xlsx';
    document.body.appendChild(a);
    a.click();
    a.remove();
  }

  function haceDias(n) {
    var d = new Date();
    d.setDate(d.getDate() - n);
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
  }

  function enganchar() { C.$('pcydRepExcel').addEventListener('click', excel); }

  C.paneles.rep = { cargar: cargar, enganchar: enganchar };
})(window);
