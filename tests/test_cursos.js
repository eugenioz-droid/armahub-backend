// TEST DEL FRONT DE CURSOS (28-nov, SPECS §17) — ejecuta el archivo de verdad, con el curso real.
//
// Lo de la pantalla: el catálogo (filtro, indicadores, la fila), la lámina (términos, tabla,
// puntos y clave), la navegación, las evaluaciones (el repaso al azar) y cómo se muestra lo corregido.
//
// Correr con: node tests/test_cursos.js
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

let fallos = 0;
function check(nombre, cond) {
  console.log((cond ? '  OK  ' : '  XX  ') + nombre);
  if (!cond) fallos++;
}

const sandbox = { console, document: { getElementById: () => null, addEventListener: () => {} }, setTimeout, clearTimeout, Math };
sandbox.window = sandbox;
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(path.join(__dirname, '..', 'armahub', 'static', 'js', 'features', 'cursos', 'index.js'), 'utf8'), sandbox);
const T = sandbox.__cursosTest;
check('el archivo carga y expone su API', !!T && typeof sandbox.loadCursos === 'function' && typeof sandbox.loadCursosModule === 'function');

// El curso real, sin respuestas (como lo entrega el servidor).
const curso = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'armahub', 'contenido_cursos', 'puentes_bim.json'), 'utf8'));
curso.evaluaciones.forEach(e => (e.preguntas || []).forEach(p => { delete p.correcta; delete p.explicacion; }));

console.log('El catálogo');
const lista = [
  { id: 'puentes-bim', orden: 1, titulo: 'Puentes y BIM', resumen: 'Las palabras de una reunión', area: 'Técnico', materias: 7,
    laminas: 52, minutos: 70, evaluaciones: 8, vistas: 13, avance: 25, rendidas: 2, mejor: 70 },
  { id: 'seguridad', orden: 2, titulo: 'Seguridad en planta', resumen: 'EPP y riesgos', area: 'Seguridad', materias: 3,
    laminas: 10, minutos: 20, evaluaciones: 3, vistas: 0, avance: 0, rendidas: 0, mejor: null }
];
T.CUR.buscar = 'reunión'; T.CUR.area = '';
check('el buscador mira título y resumen', lista.filter(T.pasa).map(c => c.id).join() === 'puentes-bim');
T.CUR.buscar = ''; T.CUR.area = 'Seguridad';
check('por área', lista.filter(T.pasa).map(c => c.id).join() === 'seguridad');
T.CUR.area = '';
const r = T.resumenCatalogo(lista);
check('indicadores: cursos, láminas vistas, evaluaciones rendidas y el promedio de los mejores',
      r.cursos === 2 && r.vistas === 13 && r.laminas === 62 && r.rendidas === 2 && r.evaluaciones === 11 && r.promedio === 70);
const f = T.filaCurso(lista[0]);
check('la fila: n.°, curso, avance, mejor resultado y «Continuar» si ya empezó', f.includes('data-curso="puentes-bim"')
      && f.includes('Puentes y BIM') && f.includes('width:25%') && f.includes('70%') && f.includes('Continuar'));
check('...y «Entrar» si no', T.filaCurso(lista[1]).includes('>Entrar<'));
check('el resultado con el color de estado', T.tagResultado(85).includes('success') && T.tagResultado(60).includes('warning')
      && T.tagResultado(30).includes('danger') && !T.tagResultado(null).includes('arm-tag'));

console.log('La lámina');
const plano = T.aplanar(curso);
check('todas las láminas en una fila, con su materia', plano.length === 52 && plano[0].l.id === 'm1-l1' && plano[3].mi === 1
      && plano[3].li === 0);
const terminos = T.cuerpoLamina(curso.materias[0].laminas[0]);
check('términos con su definición y la clave', terminos.includes('<dt>Estribo</dt>') && terminos.includes('cur-clave'));
const tabla = T.cuerpoLamina(curso.materias[4].laminas[2]);
check('una lámina con tabla (LOD)', tabla.includes('<table class="cur-tabla">') && tabla.includes('<td>400</td>'));
const puntos = T.cuerpoLamina(curso.materias[6].laminas[2]);
check('una lámina con tabla, puntos y clave', puntos.includes('cur-puntos') && puntos.includes('cur-tabla') && puntos.includes('Clave'));
T.CUR.curso = curso; T.CUR.laminas = plano; T.CUR.vistas = {}; T.CUR.pos = 0;
check('en la primera: Anterior apagado', T.navLamina().includes('data-nav="-1" disabled'));
T.CUR.pos = plano.length - 1;
check('en la última: «Ir a las evaluaciones»', T.navLamina().includes('data-ir="evaluaciones"'));
T.CUR.vistas = { 'm1-l1': true, 'm1-l2': true };
check('retoma en la primera sin ver', T.primeraSinVer() === 2);

console.log('Las evaluaciones');
const e1 = curso.evaluaciones[0], final = curso.evaluaciones.filter(e => e.mezcla)[0];
check('el nombre lleva su materia', T.nombreEvaluacion(e1) === 'Materia 1 · Lo esencial' && T.nombreEvaluacion(final) === 'Repaso del curso');
const ps = T.preguntasDe(e1);
check('una evaluación: sus preguntas, todas, en otro orden', ps.length === e1.preguntas.length
      && ps.map(p => p.id).sort().join() === e1.preguntas.map(p => p.id).sort().join());
const rep = T.preguntasDe(final);
check('el repaso: 15 preguntas distintas de todo el curso', rep.length === 15 && new Set(rep.map(p => p.id)).size === 15
      && new Set(rep.map(p => p.id.split('-')[0])).size > 1);
T.CUR.intentos = { e1: { n: 3, ultimo: 57, mejor: 86 } };
const fe = T.filaEvaluacion(e1);
check('la fila: intentos, último y mejor, «Practicar de nuevo»', fe.includes('>3<') && fe.includes('57%') && fe.includes('86%')
      && fe.includes('Practicar de nuevo'));

console.log('Lo corregido');
const p = e1.preguntas[0];
T.CUR.quiz = { ev: e1, preguntas: [p], resp: { [p.id]: 0 }, resultado: null };
const antes = T.tarjetaPregunta(p, 1, {});
check('antes de revisar: las alternativas para elegir, la elegida marcada', antes.includes('type="radio"') && antes.includes('checked')
      && !antes.includes('disabled'));
const det = { [p.id]: { id: p.id, elegida: 0, correcta: 2, ok: false, explicacion: 'Porque sí.' } };
const despues = T.tarjetaPregunta(p, 1, det);
check('después: la elegida en rojo, la correcta en verde, la explicación y sin poder cambiar',
      despues.includes('es-mal') && despues.includes('es-bien') && despues.includes('Porque sí.') && despues.includes('disabled'));
check('el resultado con su color', T.bannerResultado({ correctas: 6, total: 7, pct: 86 }).includes('bien')
      && T.bannerResultado({ correctas: 2, total: 7, pct: 29 }).includes('mal'));

console.log(fallos ? '\nFALLOS: ' + fallos : '\nTodo OK');
process.exit(fallos ? 1 : 0);
