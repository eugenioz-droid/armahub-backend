// PROGRAMA C&D › Pegar desde Excel (2-dic, SPECS §18.5): el bloque de la planta se lee bien.
// Correr con: node tests/test_programa_cyd_pegar.js
'use strict';
require('../armahub/static/js/features/programa_cyd/pegar.js');
var P = globalThis.PCydPegar;
var fallos = 0;
function check(nombre, cond, detalle) {
  console.log((cond ? '  OK  ' : '  XX  ') + nombre + (cond ? '' : '  -- ' + JSON.stringify(detalle)));
  if (!cond) fallos++;
}
var HOY = new Date(2026, 11, 3);

// El bloque de la planta tal cual se copia: día de la semana, fecha, total, fino, 4 finos,
// una fila vacía, grueso y 3 gruesos (como el pantallazo de diciembre).
var PLANTA = [
  'm\tm\tj\tv\ts\td\tl',
  '01-dic\t02-dic\t03-dic\t04-dic\t05-dic\t06-dic\t07-dic',
  '108\t108\t108\t108\t55\t0\t65',
  '58\t58\t58\t58\t29\t0\t29',
  '17,0\t17,0\t17,0\t17,0\t8,5\t0,0\t8,5',
  '13,0\t13,0\t13,0\t13,0\t6,5\t0,0\t6,5',
  '17,0\t17,0\t17,0\t17,0\t8,5\t0,0\t8,5',
  '11,5\t11,5\t11,5\t11,5\t5,7\t0,0\t5,7',
  '\t\t\t\t\t\t',
  '49\t49\t49\t49\t26\t0\t36',
  '22,2\t22,2\t22,2\t22,2\t14,8\t0,0\t14,8',
  '16,7\t16,7\t16,7\t16,7\t11,1\t0,0\t11,1',
  '10,4\t10,4\t10,4\t10,4\t0,0\t0,0\t10,4'
].join('\r\n');

var r = P.leer(PLANTA, HOY);
check('lee los 7 días del bloque de la planta', !r.error && r.dias.length === 7, r);
check('el 01-dic es de 2026', r.dias[0].fecha === '2026-12-01', r.dias[0]);
check('los diámetros salen de su fila, no los totales',
  JSON.stringify(r.dias[0].t) === JSON.stringify({ '8': 17, '10': 13, '12': 17, '16': 11.5, '18': 22.2, '22-25': 16.7, '28-32': 10.4 }), r.dias[0].t);
check('07-dic con su capacidad especial', r.dias[6].t['28-32'] === 10.4 && r.dias[6].t['8'] === 8.5, r.dias[6]);
check('domingo en 0', r.dias[5].t['8'] === 0 && r.dias[5].t['18'] === 0, r.dias[5]);

// Sólo las 7 filas de diámetros (sin totales), con etiquetas a la izquierda.
var SOLO7 = ['\t15-dic\t16-dic', '8\t17\t17', '10\t13\t13', '12\t17\t17', '16\t11,5\t11,5', '18\t22,2\t22,2',
             '22/25\t16,7\t16,7', '28/32\t10,4\t0'].join('\n');
r = P.leer(SOLO7, HOY);
check('7 filas con etiqueta: lee los días', !r.error && r.dias.length === 2 && r.dias[1].t['28-32'] === 0, r);

// Los días hacia abajo, como la hoja de ArmaHub.
var VERTICAL = ['Día\t8\t10\t12\t16\t18\t22-25\t28-32', '21-dic\t17\t13\t17\t11,5\t22,2\t16,7\t10,4',
                '22-dic\t17\t13\t17\t11,5\t22,2\t16,7\t10,4'].join('\n');
r = P.leer(VERTICAL, HOY);
check('días hacia abajo también', !r.error && r.dias.length === 2 && r.dias[0].fecha === '2026-12-21' && r.dias[0].t['16'] === 11.5, r);

// Fechas y números.
check('enero pegado en diciembre es del año siguiente', P.fecha('05-ene', HOY) === '2027-01-05');
check('fecha con año', P.fecha('01/12/2026', HOY) === '2026-12-01' && P.fecha('2026-12-01', HOY) === '2026-12-01');
check('número con coma y vacío', P.numero('17,5') === 17.5 && P.numero('') === null && isNaN(P.numero('abc')));

// Lo que no se puede leer, se dice.
check('sin fechas: error claro', /fechas/.test(P.leer('hola\tmundo', HOY).error));
var MAL = ['01-dic\t02-dic', '1\t1', '2\t2', '3\t3'].join('\n');
check('cantidad de filas rara: error claro', /3 filas/.test(P.leer(MAL, HOY).error || ''), P.leer(MAL, HOY));

console.log(fallos ? '\n' + fallos + ' FALLOS' : '\nTODO OK');
process.exit(fallos ? 1 : 0);
