// TEST DEL FRONT DE DEEP AUDIT (26-nov, SPECS §16) — ejecuta el archivo de verdad.
//
// Lo de la pantalla: el edificio (la torre arriba, la fundación al fondo, qué va fuera de la
// grilla), el color de cada ficha según «Color por», las familias de hallazgos (el filtro que
// apaga los CC que no tienen esa familia) y la ventana del CC.
//
// Correr con: node tests/test_deep_audit.js
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

let fallos = 0;
function check(nombre, cond) {
  console.log((cond ? '  OK  ' : '  XX  ') + nombre);
  if (!cond) fallos++;
}

const sandbox = { console, document: { getElementById: () => null }, setTimeout, clearTimeout };
sandbox.window = sandbox;
vm.createContext(sandbox);
// El edificio es el Edificio de obra, el componente común (shared/edificio_obra.js): se carga antes, como en app.html.
[['shared', 'edificio_obra.js'], ['features', 'auditorias', 'deep_audit.js']].forEach(function (f) {
  vm.runInContext(fs.readFileSync(path.join.apply(path, [__dirname, '..', 'armahub', 'static', 'js'].concat(f)), 'utf8'), sandbox);
});
const T = sandbox.__deepAuditTest;
check('el archivo carga y expone su API', !!T && typeof sandbox.loadDeepAudit === 'function');

const foto = [
  { cc: 'SU3O', descr: 'ELEV Z1 S1 P4', estado: 'Shipped', kg: 19913, sector: 'ELEV', piso: 'P4', ciclo: 'Z1', tipo: 'normal', cubicador: 'hmondaca' },
  { cc: 'SVIP', descr: 'ELEVACIONES PISO 1 Z1', estado: 'Open', kg: 14706, sector: 'ELEV', piso: 'P1', ciclo: 'Z1', tipo: 'normal', cubicador: 'nlopez' },
  { cc: 'SUWP', descr: 'ELEV S1 C1', estado: 'Open', kg: 14263, sector: 'ELEV', piso: 'S1', ciclo: 'C1', tipo: 'normal', cubicador: 'nlopez' },
  { cc: 'SUQC', descr: 'FUND C1', estado: 'Shipped', kg: 9292, sector: 'FUND', piso: null, ciclo: 'C1', tipo: 'normal', cubicador: 'nlopez', reciente: true },
  { cc: 'SVN9', descr: 'REP CB', estado: 'Shipped', kg: 90, sector: null, piso: null, ciclo: null, tipo: 'reproceso', cubicador: 'nlopez' }
];

console.log('El edificio');
const e = T.edificio(foto);
check('la torre arriba, los subterráneos abajo, la fundación al fondo', e.pisos.join() === 'P4,P1,S1,Fundación');
check('los ciclos en orden: C1 antes que Z1', e.ciclos.join() === 'C1,Z1');
check('los reprocesos van fuera de la grilla', e.fuera.map(c => c.cc).join() === 'SVN9');
check('una fundación va en su fila aunque no tenga piso', T.filaPiso(foto[3]) === 'Fundación' && T.enGrilla(foto[3]));

console.log('Los hallazgos');
const hs = [{ id: 1, regla: 'D2', gravedad: 'alta', cc: 'SVIP', titulo: 'x', estado: 'pendiente' },
            { id: 2, regla: 'N1', gravedad: 'aviso', cc: 'SVIP', titulo: 'y', estado: 'confirmado' },
            { id: 3, regla: 'N1', gravedad: 'aviso', cc: 'SUWP', titulo: 'z', estado: 'pendiente' },
            { id: 4, regla: 'K1', gravedad: 'aviso', cc: null, titulo: 'w', estado: 'pendiente' }];
const pc = T.porCc(hs);
check('por CC (los de la obra entera no tienen ficha)', pc.SVIP.length === 2 && pc.SUWP.length === 1 && !pc.null);
check('la gravedad que manda es la peor', T.peor(pc.SVIP) === 'alta' && T.peor([]) === 'ninguno');
const fam = T.familias(hs);
check('familias con su cantidad y lo ya revisado, en el orden del diseño',
      fam.map(f => f.regla).join() === 'N1,D2,K1' && fam[0].n === 2 && fam[0].pendientes === 1);

console.log('El color de la ficha');
const cubs = T.colorCubicador(foto);
check('un color estable por cubicador', !!cubs.hmondaca && !!cubs.nlopez && cubs.hmondaca !== cubs.nlopez);
check('por estado, y verde intenso si salió las últimas 3 semanas',
      T.colorDe(foto[1], 'estado', [], cubs) === T.ESTADO.Open && T.colorDe(foto[3], 'estado', [], cubs) === T.ESTADO.reciente);
check('por hallazgos: la peor gravedad', T.colorDe(foto[1], 'hallazgos', pc.SVIP, cubs) === T.GRAVEDAD.alta);
check('por cubicador', T.colorDe(foto[0], 'cubicador', [], cubs) === cubs.hmondaca);
T.DPA.corrida = { cambios: null }; T.DPA.familia = '';
T.DPA.color = 'cubicador';
const fCub = T.ficha(foto[0], {}, cubs);
T.DPA.color = 'estado';
const fEst = T.ficha(foto[0], {}, cubs);
check('por cubicador la ficha va teñida al 25 % (fuerte); por estado, al 13 % como antes',
      fCub.includes(';background:' + cubs.hmondaca + '40"') && fEst.includes(';background:' + T.ESTADO.Shipped + '22"'));
T.DPA.color = 'estado'; T.DPA.familia = 'D2'; T.DPA.corrida = { cambios: null };
check('con una familia elegida, el CC sin ella se apaga y el que la tiene no',
      T.ficha(foto[2], pc, cubs).includes('apagada') && !T.ficha(foto[1], pc, cubs).includes('apagada'));
T.DPA.familia = '';
check('la ficha: código, descripción, kilos y la marca de hallazgos', T.ficha(foto[1], pc, cubs).includes('SVIP')
      && T.ficha(foto[1], pc, cubs).includes('14.706') && T.ficha(foto[1], pc, cubs).includes('⚠ 2'));

console.log('La ventana del CC');
check('un hallazgo pendiente: Confirmar y Descartar', T.filaHallazgo(hs[0]).includes('data-val="confirmado"')
      && T.filaHallazgo(hs[0]).includes('data-val="descartado"'));
const revisado = Object.assign({}, hs[1], { revisado_nombre: 'Ana' });
check('uno revisado: Reabrir y quién lo revisó', T.filaHallazgo(revisado).includes('data-val="pendiente"')
      && T.filaHallazgo(revisado).includes('Ana'));
const fb = T.filaBarra({ marca: '10mmA11', notas: 'TL', diam: '10mm', figura: 'T12', dims: { A: 120, B: 1060 }, largo: 1300,
                         cant: 30, kg: 24, eje_id: '29-G', marca_estado: 'fuera', ubicacion: 'ELEV P1 - 29-G' },
                       { '29-G': 'CB antes que TC' });
check('la barra marcada: marca fuera del modelo y su elemento fuera de orden', fb.attrs.includes('dpa-obs')
      && fb.propias[0].includes('Fuera del modelo') && fb.propias[0].includes('Elemento fuera de orden: CB antes que TC')
      && fb.barra.lados.B === 106 && fb.elemento === '29-G');

console.log('Fuera de la grilla, en lista y por tipo');
const fuera = [{ cc: 'SVN9', descr: 'REP CB', tipo: 'reproceso', estado: 'Shipped', kg: 90, fecha: '2026-11-09' },
               { cc: 'SVXV', descr: 'REPOSICION K(8-13)', tipo: 'reproceso', estado: 'Open', kg: 374, fecha: '2026-11-24' },
               { cc: 'SUZP', descr: 'ADICIONAL PATAS DE LOSA', tipo: 'reproceso', estado: 'Shipped', kg: 2148, fecha: '2026-10-08' },
               { cc: 'SVAT', descr: 'BARRAS STOCK', tipo: 'aparte', estado: 'Shipped', kg: 1513, fecha: '2026-10-22' },
               { cc: 'SUX3', descr: 'Estanque de Agua', tipo: 'normal', estado: 'Shipped', kg: 2824, fecha: '2026-10-06' }];
check('cada uno en su grupo', fuera.map(T.grupoFuera).join() === 'rep,rep,adi,stock,otro');
const lf = T.listaFuera(fuera, {});
check('una tabla por grupo, con su cantidad y sus kilos, en el orden del diseño',
      lf.indexOf('Reposiciones · 2 · 464 kg') >= 0 && lf.indexOf('Reposiciones') < lf.indexOf('Adicionales')
      && lf.indexOf('Adicionales') < lf.indexOf('Barra en punta') && lf.indexOf('Sin piso o ciclo') > 0
      && lf.includes('data-cc="SVN9"'));
check('el despacho de aSa: con remito, la fecha y el remito; sin remito, lo programado',
      T.despacho({ envio: '2026-10-20', remitos: ['REM-021852'] }) === 'despachado 20-10 (REM-021852)'
      && T.despacho({ envio_plan: '2026-12-02' }) === 'despacho programado 02-12' && T.despacho({}) === '');

console.log('La lista de entrada');
const corrida = { id: 1, obra: 'PL - EDIFICIO OPERA', jobs: ['2013218', '2013218B'], creado_el: '2026-11-26T15:47:00+00:00',
                  creado_por: 'eugenio.z@x.cl', creado_nombre: null, ccs: 39, kg: 263425.6, hallazgos: 75, revisados: 0,
                  alta: 2, media: 36, aviso: 37 };
const fl = T.filaLista(corrida);
check('cada auditoría en una fila que la abre: número, obra, CC, kilos, hallazgos y revisados',
      fl.includes('data-corrida="1"') && fl.includes('data-job="2013218"') && fl.includes('DA-1') && fl.includes('PL - EDIFICIO OPERA')
      && fl.includes('263.426') && fl.includes('0/75'));
check('el estado de la revisión', T.estadoRevision(corrida)[1] === 'Por revisar'
      && T.estadoRevision(Object.assign({}, corrida, { revisados: 10 }))[1] === 'En revisión'
      && T.estadoRevision(Object.assign({}, corrida, { revisados: 75 }))[1] === 'Revisada');
check('la barrita de gravedad (alta, media, aviso)', T.barraGravedad(corrida).includes(T.GRAVEDAD.alta)
      && T.barraGravedad(corrida).includes('Alta 2'));

console.log('Qué cambió desde la corrida anterior');
const cambios = { anterior: { id: 7, creado_el: '2026-11-26T15:47:00+00:00' }, nuevos: 1,
                  resueltos: [{ regla: 'E1', gravedad: 'media', cc: 'SUWP', titulo: 'Open hace 40 días sin procesarse' }] };
const hn = Object.assign({}, hs[0], { nuevo: true });
check('el filtro Nuevos deja sólo los nuevos; una familia, su regla', T.coincide(hn, '+nuevos') && !T.coincide(hs[1], '+nuevos')
      && T.coincide(hs[1], 'N1') && T.coincide(hs[1], ''));
check('con Nuevos se apaga el CC sin nada nuevo', T.apagada(foto[2], [hs[2]], '+nuevos', cambios)
      && !T.apagada(foto[1], [hn], '+nuevos', cambios));
check('con Resueltos se ilumina el CC que tuvo algo resuelto', !T.apagada(foto[2], [], '+resueltos', cambios)
      && T.apagada(foto[1], [hn], '+resueltos', cambios));
T.DPA.familia = '';
const pcm = T.pintarCambios(cambios);
check('la cabecera dice contra qué corrida y cuenta nuevos y resueltos', pcm.includes('Desde DA-7 · 26-11')
      && pcm.includes('data-fam="+nuevos"') && pcm.includes('Nuevos<span>1</span>') && pcm.includes('Resueltos<span>1</span>'));
check('la primera corrida de una obra no muestra el bloque', T.pintarCambios(null) === '');
check('en la ventana del CC: la marca de nuevo y lo resuelto de ese CC', T.filaHallazgo(hn).includes('dpa-nuevo')
      && !T.filaHallazgo(hs[0]).includes('dpa-nuevo') && T.resueltosDe('SUWP', cambios).includes('Open hace 40 días')
      && T.resueltosDe('SVIP', cambios) === '');
check('la familia nueva C1 (Cubicación) tiene nombre', T.familias([{ regla: 'C1', estado: 'pendiente' }])[0].nombre === 'Cubicación');

console.log('El estado con palabra, el detalle y reubicar a mano (7-dic)');
T.DPA.corrida = { cambios: null, foto: foto, hallazgos: hs };
T.DPA.mover = false;
const prod = { cc: 'SU6F', descr: 'ELEV Z2 P2', estado: 'Processed', kg: 8034, sector: 'ELEV', piso: 'P2', ciclo: 'Z2', tipo: 'normal',
               cubicador: 'nlopez', job: '2013218', fecha: '2026-10-16', fab: '2026-12-01', envio_plan: '2026-12-09', planta: 'Scheduled' };
const desp = Object.assign({}, prod, { cc: 'SU1S', estado: 'Shipped', envio: '2026-10-20', remitos: ['REM-1', 'REM-2'] });
check('cada ficha dice su estado: Open, En producción, Despachado con su fecha',
      T.estadoTxt(foto[1]) === 'Open' && T.estadoTxt(prod) === 'En producción' && T.estadoTxt(desp) === 'Despachado 20-10'
      && T.ficha(prod, {}, cubs).includes('edo-est--Processed">En producción<') && T.ficha(desp, {}, cubs).includes('Despachado 20-10'));
const tj = T.tarjeta(desp, [hs[0], hs[1]]);
check('el detalle: planta, fabricación, despacho con sus remitos y los hallazgos por revisar',
      tj.includes('Scheduled') && tj.includes('01-12') && tj.includes('20-10 · 2 remito(s): REM-1, REM-2') && tj.includes('2 · 1 por revisar')
      && T.tarjeta(prod, []).includes('Programado 09-12') && T.tarjeta(prod, []).includes('Sin hallazgos'));
check('sin «Reubicar» la ficha es un botón y no se arrastra', T.ficha(prod, {}, cubs).startsWith('<button') && !T.ficha(prod, {}, cubs).includes('draggable'));
T.DPA.mover = true;
check('con «Reubicar» la ficha se arrastra', T.ficha(prod, {}, cubs).includes('draggable="true"') && T.ficha(prod, {}, cubs).endsWith('</div>'));
check('...y de la lista de abajo, sólo lo que no dice piso o ciclo (no las reposiciones)',
      T.filaFuera(fuera[4], {}).includes('draggable') && !T.filaFuera(fuera[0], {}).includes('draggable'));
T.DPA.mover = false;
const d1 = T.destino(prod, 'S1', 'Z2');
check('soltar en otra celda: su piso y su ciclo', d1.piso === 'S1' && d1.ciclo === 'Z2' && d1.job === '2013218');
check('soltar donde ya está no hace nada', T.destino(prod, 'P2', 'Z2') === null);
check('la fila de la fundación viaja como FUND', T.destino(prod, 'Fundación', 'Z2').piso === 'FUND');
const movido = Object.assign({}, prod, { piso: 'S1', reubicado: { sector: 'ELEV', piso: 'P2', ciclo: 'Z2', por: 'eugenio.z@x.cl', nombre: 'Eugenio', el: '2026-12-07T12:00:00+00:00' } });
check('soltarlo donde dice su nombre lo devuelve', T.destino(movido, 'P2', 'Z2').piso === null && T.destino(movido, 'P2', 'Z2').ciclo === null);
check('el reubicado lleva su marca; en su ventana, dónde está, qué dice el nombre, quién, y «Volver a su lugar»',
      T.ficha(movido, {}, cubs).includes('Reubicado') && !T.ficha(prod, {}, cubs).includes('Reubicado')
      && T.lineaReubicado(movido).includes('En S1 · Z2 · el nombre dice P2 · Z2 · Eugenio 07-12')
      && T.lineaReubicado(movido).includes('data-volver="SU6F"') && T.lineaReubicado(prod) === ''
      && T.tarjeta(movido, []).includes('A mano en S1 · Z2 · el nombre dice P2 · Z2'));
check('el edificio lo pinta donde se puso', T.edificio([movido]).pisos.join() === 'S1');
check('un piso o un ciclo escritos a mano: «p02» es P2, «z6» es Z6; un piso no vale de ciclo ni al revés',
      T.normal(' p02', true) === 'P2' && T.normal('s1', true) === 'S1' && T.normal('z6', false) === 'Z6'
      && T.normal('P2', false) === '' && T.normal('Z6', true) === '' && T.normal('piso 2', true) === '');
const ed = T.edificio([prod]);
T.DPA.mover = true;
check('con «Reubicar», una columna y una fila donde soltar en un ciclo o un piso que todavía no están',
      T.filaEdificio('P2', ed, {}, cubs).includes('data-piso="P2" data-ciclo=""') && T.filaMas(ed).includes('data-piso="" data-ciclo="Z2"')
      && T.filaMas(ed).includes('data-piso="" data-ciclo=""'));
T.DPA.mover = false;
check('...y sin «Reubicar» no están', !T.filaEdificio('P2', ed, {}, cubs).includes('edo-mas'));

console.log(fallos ? '\nFALLOS: ' + fallos : '\nTodo OK');
process.exit(fallos ? 1 : 0);
