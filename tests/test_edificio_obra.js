// TEST DEL EDIFICIO DE OBRA, EL COMPONENTE COMÚN (7-dic, SPECS §5 y §16.1) — ejecuta el archivo de verdad.
//
// shared/edificio_obra.js (global EdificioObra) lo pintan Deep Audit (con sus opciones: color, hallazgos, Reubicar, ventana del CC; eso
// lo prueba test_deep_audit.js) y el Estado de obra de Obras, sin opciones: sólo el estado, sin hallazgos, sin
// mover y sin nada que abrir. Acá, esa segunda forma.
//
// Correr con: node tests/test_edificio_obra.js
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

let fallos = 0;
function check(nombre, cond) {
  console.log((cond ? '  OK  ' : '  XX  ') + nombre);
  if (!cond) fallos++;
}

const sandbox = { console, document: { getElementById: () => null } };
sandbox.window = sandbox;
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(path.join(__dirname, '..', 'armahub', 'static', 'js', 'shared', 'edificio_obra.js'), 'utf8'), sandbox);
const E = sandbox.EdificioObra;
check('el archivo carga y expone la pieza', !!E && typeof E.mapa === 'function' && typeof E.detalleAlPasar === 'function');

const foto = [
  { cc: 'SU1S', descr: 'ELEV Z1 P1', estado: 'Shipped', kg: 19913, sector: 'ELEV', piso: 'P1', ciclo: 'Z1', tipo: 'normal',
    cubicador: 'hmondaca', fecha: '2026-10-01', envio: '2026-10-20', remitos: ['REM-1'], reciente: false },
  { cc: 'SU6F', descr: 'ELEV Z2 P2', estado: 'Processed', kg: 8034, sector: 'ELEV', piso: 'S1', ciclo: 'Z2', tipo: 'normal',
    planta: 'Scheduled', fab: '2026-12-01', envio_plan: '2026-12-09',
    reubicado: { sector: 'ELEV', piso: 'P2', ciclo: 'Z2', nombre: 'Eugenio', el: '2026-12-07T12:00:00+00:00' } },
  { cc: 'SUQC', descr: 'FUND C1', estado: 'Shipped', kg: 9292, sector: 'FUND', piso: null, ciclo: 'C1', tipo: 'normal',
    envio: '2026-12-01', reciente: true },
  { cc: 'SVN9', descr: 'REP CB', estado: 'Open', kg: 90, tipo: 'reproceso', fecha: '2026-11-09' },
  { cc: 'SVAT', descr: 'BARRAS STOCK', estado: 'Shipped', kg: 1513, tipo: 'aparte', fecha: '2026-10-22' }
];
const e = E.armar(foto);
const mapa = E.mapa(e, {});

console.log('El edificio, sin opciones (Estado de obra)');
check('los pisos como la obra: la torre, la línea de terreno, los subterráneos y la fundación al fondo',
      e.pisos.join() === 'P1,S1,Fundación' && mapa.indexOf('>P1<') < mapa.indexOf('edo-terreno')
      && mapa.indexOf('edo-terreno') < mapa.indexOf('>S1<') && mapa.indexOf('>S1<') < mapa.indexOf('>Fundación<'));
check('cada ficha: código, descripción, kilos y el estado con palabra',
      mapa.includes('<b>SU1S</b>') && mapa.includes('ELEV Z1 P1 · 19.913 kg') && mapa.includes('>Despachado 20-10<')
      && mapa.includes('edo-est--Processed">En producción<'));
check('el color es el del estado (despachado las últimas 3 semanas, el verde intenso)',
      mapa.includes('border-left-color:' + E.ESTADO.Shipped) && mapa.includes('border-left-color:' + E.ESTADO.reciente)
      && mapa.includes('border-left-color:' + E.ESTADO.Processed));
check('sin hallazgos: ni la marca ⚠ ni fichas apagadas', !mapa.includes('⚠') && !mapa.includes('apagada'));
check('sin «Reubicar»: nada se arrastra y no aparecen «+ Ciclo» ni «+ Piso»',
      !mapa.includes('draggable') && !mapa.includes('edo-mas'));
check('sin nada que abrir: la ficha es una caja quieta, no un botón', !mapa.includes('<button') && mapa.includes('edo-ficha edo-quieta'));
check('lo reubicado a mano en Deep Audit se ve donde se puso, con su marca', mapa.indexOf('SU6F') > mapa.indexOf('>S1<')
      && mapa.includes('Reubicado'));

console.log('Abajo, en lista y por tipo');
const lista = E.listaFuera(e.fuera, {});
check('reposiciones y barra en punta, cada una con su cantidad y sus kilos',
      lista.includes('Reposiciones · 1 · 90 kg') && lista.includes('Barra en punta (stock) · 1 · 1.513 kg'));
check('sin la columna de hallazgos y sin filas que se abran', !lista.includes('<th></th>') && !lista.includes('class="fila'));

console.log('El detalle al pasar el mouse');
const tj = E.tarjeta(foto[1], {});
check('planta, fabricación, despacho programado y dónde está; sin hallazgos',
      tj.includes('Scheduled') && tj.includes('01-12') && tj.includes('Programado 09-12')
      && tj.includes('A mano en S1 · Z2 · el nombre dice P2 · Z2') && !tj.includes('Hallazgos'));
check('la leyenda del estado, con las palabras de las fichas',
      E.leyenda(E.paresEstado()).includes('En producción') && E.leyenda(E.paresEstado()).includes('Despachado últimas 3 semanas'));

console.log('Por cubicador (la pieza común; Deep Audit y el Estado de obra)');
const cubs = E.colorCubicador(foto.concat([{ cc: 'X1', cubicador: 'nlopez' }]));
check('un color por persona, por kilos en la obra', cubs.hmondaca === '#104F9E' && cubs.nlopez === '#8344AD');
check('sin DetailPerson: «—», con un gris propio que no es de nadie',
      cubs['—'] === '#C3C8D0' && Object.keys(cubs).filter(n => n !== '—').every(n => cubs[n] !== cubs['—']));
check('la leyenda nombra a cada cubicador con nom() y «—» al final',
      JSON.stringify(E.paresCubicador(cubs).map(p => p[1])) === JSON.stringify(['hmondaca', 'nlopez', '—']));
check('con color por cubicador, cada ficha lleva el de quien la cubicó',
      E.mapa(e, { color: c => cubs[E.cubicadorDe(c)] }).includes('data-cc="SU1S" style="border-left-color:#104F9E'));
const tabla = E.listaCubicadores([{ cubicador: 'jrodriguez', cc: 356, kg: 3840228.5, pct: 86.8 }, { cubicador: '—', cc: 2, kg: 1613, pct: 0.4 }]);
check('la tabla «Por cubicador»: Cubicador, CC, kg y % de la obra, en el orden que llega',
      tabla.includes('Por cubicador · 2') && tabla.includes('<th class="num">% de la obra</th>')
      && tabla.indexOf('jrodriguez') < tabla.indexOf('<td>—</td>') && tabla.includes('3.840.229') && tabla.includes('>87 %<'));
check('sin cubicadores, nada', E.listaCubicadores([]) === '');

console.log('Por cubicador: colores distintos, por kilos, y «Otros» (7-dic, cuarta tanda)');
const ocho = ['aa', 'Bb', 'cc', 'DD', 'ee', 'ff', 'gg', 'hh'].map((n, i) => ({ cc: 'K' + i, cubicador: n, kg: 1000 * (i + 1),
  descr: 'ELEV P1 Z' + (i + 1), estado: 'Open', sector: 'ELEV', piso: 'P1', ciclo: 'Z' + (i + 1), tipo: 'normal' }));
const c8 = E.colorCubicador(ocho.concat([{ cc: 'S1', cubicador: null, kg: 99999 }]));
check('el que más cubicó, el primer color; después por kilos (no por el abecedario)',
      c8.hh === E.SERIES[0] && c8.gg === E.SERIES[1] && c8.cc === E.SERIES[5]);
check('los colores no se repiten: del séptimo en adelante, «Otros» en gris',
      c8.Bb === '#687582' && c8.aa === '#687582' && new Set(['hh', 'gg', 'ff', 'ee', 'DD', 'cc'].map(n => c8[n])).size === 6);
check('sin DetailPerson, «—» en su gris claro aunque sea lo que más pesa', c8['—'] === '#C3C8D0');
check('a igual kilos, por el login (el mismo orden de la tabla del servidor)',
      E.colorCubicador([{ cubicador: 'b', kg: 5 }, { cubicador: 'a', kg: 5 }]).a === E.SERIES[0]);
check('la leyenda: uno por color en el orden de los kilos, «Otros · 2» y «—» al final',
      JSON.stringify(E.paresCubicador(c8).map(p => p[1])) === JSON.stringify(['hh', 'gg', 'ff', 'ee', 'DD', 'cc', 'Otros · 2', '—']));
// La paleta: seis tonos sin dos parecidos (ΔE OKLab ×100 en visión normal ≥ 15, el piso del validador de paletas) y sin gris.
function oklab(h) {
  const l = [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16) / 255).map(c => c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
  const [L, M, S] = [[0.4122214708, 0.5363325363, 0.0514459929], [0.2119034982, 0.6806995451, 0.1073969566],
                     [0.0883024619, 0.2817188376, 0.6299787005]].map(f => Math.cbrt(f[0] * l[0] + f[1] * l[1] + f[2] * l[2]));
  return [0.2104542553 * L + 0.7936177850 * M - 0.0040720468 * S, 1.9779984951 * L - 2.4285922050 * M + 0.4505937099 * S,
          0.0259040371 * L + 0.7827717662 * M - 0.8086757660 * S];
}
const dE = (a, b) => 100 * Math.hypot(...oklab(a).map((v, i) => v - oklab(b)[i]));
const pares = [];
E.SERIES.forEach((a, i) => E.SERIES.slice(i + 1).forEach(b => pares.push(dE(a, b))));
check('la paleta: ' + E.SERIES.length + ' tonos, el par más parecido a ΔE ' + Math.min(...pares).toFixed(1) + ' (piso 15), ninguno gris',
      E.SERIES.length === 6 && Math.min(...pares) >= 15 && E.SERIES.every(h => Math.hypot(...oklab(h).slice(1)) >= 0.09));
// 7-dic, quinta tanda: partía por el verde de «Despachado» y el modo Cubicador se veía igual que el modo Estado.
const ESTADOS = ['#9CA3AF', '#D97706', '#7EBA27', '#2E7D0F'];
const lejos = h => Math.min(...ESTADOS.map(s => dE(h, s)));
check('la paleta parte por el azul y deja al final el naranjo y el verde (los de En producción y Despachado)',
      E.SERIES[0] === '#104F9E' && E.SERIES[4] === '#FF8A00' && E.SERIES[5] === '#7EBA27');
check('los dos primeros, lejos de todo color de estado (ΔE ≥ 25), y del más lejano al más cercano',
      lejos(E.SERIES[0]) >= 25 && lejos(E.SERIES[1]) >= 25
      && E.SERIES.every((h, i) => i === 0 || lejos(E.SERIES[i - 1]) >= lejos(h)));
const op8 = { color: c => c8[E.cubicadorDe(c)], fuerte: true };
check('por cubicador, la ficha va teñida (25 %) además del borde; la pastilla de estado no cambia',
      E.ficha(ocho[7], op8).includes('style="border-left-color:' + E.SERIES[0] + ';background:' + E.SERIES[0] + '40"')
      && E.ficha(ocho[7], op8).includes('<span class="edo-est edo-est--Open">Open</span>'));
check('por estado, igual que antes (13 %)', E.ficha(ocho[7], {}).includes(';background:#9CA3AF22"'));
const t8 = E.listaCubicadores([{ cubicador: 'hh', cc: 1, kg: 8000, pct: 20 }, { cubicador: 'aa', cc: 1, kg: 1000, pct: 2.5 },
                               { cubicador: '—', cc: 1, kg: 99999, pct: 70 }], c8);
check('la tabla «Por cubicador», con los colores: cada fila con su punto (Otros y «—» en gris)',
      t8.includes('<td><i class="edo-punto" style="background:' + E.SERIES[0] + '"></i>hh</td>')
      && t8.includes('background:#687582"></i>aa<') && t8.includes('background:#C3C8D0"></i>—<'));
check('...y sin colores (por estado), como antes', !tabla.includes('edo-punto'));
sandbox.nomCub = l => ({ hh: 'H Hache', aa: 'A Ache' })[l] || l;
check('el nombre de la persona, el de toda ArmaHub (nomCub: jrodriguez → J Rodriguez) en la leyenda, la tabla y el detalle',
      E.paresCubicador(c8)[0][1] === 'H Hache' && E.listaCubicadores([{ cubicador: 'hh', cc: 1, kg: 1, pct: 1 }]).includes('H Hache')
      && E.tarjeta(ocho[7], {}).includes('<th>Cubicador</th><td>H Hache</td>'));
delete sandbox.nomCub;

console.log(fallos ? '\nFALLOS: ' + fallos : '\nTodo OK');
process.exit(fallos ? 1 : 0);
