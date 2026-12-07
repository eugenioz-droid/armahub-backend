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
check('un color estable por persona, en orden alfabético', cubs.hmondaca === '#7EBA27' && cubs.nlopez === '#104F9E');
check('sin DetailPerson: «—», con un gris propio que no es de nadie',
      cubs['—'] === '#C3C8D0' && Object.keys(cubs).filter(n => n !== '—').every(n => cubs[n] !== cubs['—']));
check('la leyenda nombra a cada cubicador con nom() y «—» al final',
      JSON.stringify(E.paresCubicador(cubs).map(p => p[1])) === JSON.stringify(['hmondaca', 'nlopez', '—']));
check('con color por cubicador, cada ficha lleva el de quien la cubicó',
      E.mapa(e, { color: c => cubs[E.cubicadorDe(c)] }).includes('data-cc="SU1S" style="border-left-color:#7EBA27'));
const tabla = E.listaCubicadores([{ cubicador: 'jrodriguez', cc: 356, kg: 3840228.5, pct: 86.8 }, { cubicador: '—', cc: 2, kg: 1613, pct: 0.4 }]);
check('la tabla «Por cubicador»: Cubicador, CC, kg y % de la obra, en el orden que llega',
      tabla.includes('Por cubicador · 2') && tabla.includes('<th class="num">% de la obra</th>')
      && tabla.indexOf('jrodriguez') < tabla.indexOf('<td>—</td>') && tabla.includes('3.840.229') && tabla.includes('>87 %<'));
check('sin cubicadores, nada', E.listaCubicadores([]) === '');

console.log(fallos ? '\nFALLOS: ' + fallos : '\nTodo OK');
process.exit(fallos ? 1 : 0);
