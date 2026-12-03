// PROGRAMA C&D › Tablero (3-dic, SPECS §18): semanas marcadas con su fila de totales y sin la cola
// de días futuros vacíos. Correr con: node tests/test_programa_cyd_tablero.js
'use strict';
globalThis.window = globalThis;
require('../armahub/static/js/features/programa_cyd/index.js');
var T = globalThis.__programaCydTest, C = globalThis.PCyd;
var fallos = 0;
function check(nombre, cond, detalle) {
  console.log((cond ? '  OK  ' : '  XX  ') + nombre + (cond ? '' : '  -- ' + JSON.stringify(detalle)));
  if (!cond) fallos++;
}
function vacio() { return { '8': 0, '10': 0, '12': 0, '16': 0, g: 0 }; }
function dia(fecha, cap, prog) {
  return { fecha: fecha, cargada: !!cap, cap: cap || vacio(), prog: prog || vacio(), libre_fino: 0, libre_grueso: 0,
           cap7: {}, prog7: {}, domingo: false, feriado: false, validada: true, cambios: 0 };
}
var K = function (f, g) { return { '8': f, '10': 0, '12': 0, '16': 0, g: g }; };

check('semana ISO 49 = 30-nov-2026', T.numeroSemana('2026-11-30') === 49, T.numeroSemana('2026-11-30'));
check('semana ISO 53 = 28-dic-2026', T.numeroSemana('2026-12-28') === 53, T.numeroSemana('2026-12-28'));
check('nombre de la semana', T.nombreSemana('2026-11-30') === 'Semana 49 · 30-nov al 06-dic', T.nombreSemana('2026-11-30'));

var G = T.porSemana([dia('2026-12-08'), dia('2026-12-07'), dia('2026-12-06'), dia('2026-11-30')]);
check('agrupa por semana en el orden dado', G.length === 2 && G[0].lunes === '2026-12-07' && G[1].dias.length === 2, G);
check('alterna el fondo', G[0].par === false && G[1].par === true);

// La cola futura vacía se corta; los huecos del medio y el pasado quedan.
var lejos = '2099-01-0';
var dias = [dia('2000-01-03'), dia(lejos + '3', K(1000, 1000)), dia(lejos + '4'), dia(lejos + '5', null, K(5, 0)), dia(lejos + '6'), dia(lejos + '7')];
var v = T.visibles(dias).map(function (d) { return d.fecha; });
check('corta la cola futura vacía', v.length === 4 && v[3] === lejos + '5', v);

var fila = T.filaSemana({ lunes: '2026-11-30', dias: [dia('2026-12-01', K(10000, 8000), K(9000, 9000))] }, 85);
check('fila de semana con totales', fila.indexOf('Semana 49') > 0 && fila.indexOf('Capacidad 18 t') > 0 &&
      fila.indexOf('Programado 18 t') > 0, fila);
check('fila de semana: % fino 90 y grueso sobre 100', fila.indexOf('pcyd-pct--alto">90%') > 0 &&
      fila.indexOf('pcyd-pct--lleno">113%') > 0 && fila.indexOf('pcyd-r-neg') > 0, fila);
check('PCyd expone las semanas', typeof C.porSemana === 'function' && typeof C.nombreSemana === 'function');

console.log(fallos ? '\n' + fallos + ' FALLOS' : '\nTODO OK');
process.exit(fallos ? 1 : 0);
