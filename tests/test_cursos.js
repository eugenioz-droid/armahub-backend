// TEST DEL FRONT DE CURSOS (28-nov, SPECS §17) — ejecuta el archivo de verdad, con el curso real.
//
// Lo de la pantalla: el catálogo (filtro, indicadores, la fila), el programa, la lámina
// (explicación, esquema, términos, tabla, puntos, ejemplo y clave), la navegación, el glosario,
// las evaluaciones (el repaso al azar, el caso con su situación) y cómo se muestra lo corregido
// (con la lámina que conviene repasar).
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
const curso = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'armahub', 'contenido_cursos', 'bim_hormigon_armado.json'), 'utf8'));
curso.evaluaciones.forEach(e => (e.preguntas || []).forEach(p => { delete p.correcta; delete p.explicacion; }));

console.log('El catálogo');
const lista = [
  { id: 'bim', orden: 1, titulo: 'Fundamentos de BIM', resumen: 'Conceptos y plataformas', area: 'BIM', materias: 7,
    laminas: 24, minutos: 65, evaluaciones: 9, vistas: 6, avance: 26, rendidas: 2, mejor: 70 },
  { id: 'seguridad', orden: 2, titulo: 'Seguridad en planta', resumen: 'EPP y riesgos', area: 'Seguridad', materias: 3,
    laminas: 10, minutos: 20, evaluaciones: 3, vistas: 0, avance: 0, rendidas: 0, mejor: null }
];
T.CUR.buscar = 'plataformas'; T.CUR.area = '';
check('el buscador mira título y resumen', lista.filter(T.pasa).map(c => c.id).join() === 'bim');
T.CUR.buscar = ''; T.CUR.area = 'Seguridad';
check('por área', lista.filter(T.pasa).map(c => c.id).join() === 'seguridad');
T.CUR.area = '';
const r = T.resumenCatalogo(lista);
check('indicadores: cursos, láminas vistas, evaluaciones rendidas y el promedio de los mejores',
      r.cursos === 2 && r.vistas === 6 && r.laminas === 34 && r.rendidas === 2 && r.evaluaciones === 12 && r.promedio === 70);
const f = T.filaCurso(lista[0]);
check('la fila: n.°, curso, avance, mejor resultado y «Continuar» si ya empezó', f.includes('data-curso="bim"')
      && f.includes('Fundamentos de BIM') && f.includes('width:26%') && f.includes('70%') && f.includes('Continuar'));
check('...y «Entrar» si no', T.filaCurso(lista[1]).includes('>Entrar<'));
check('el resultado con el color de estado', T.tagResultado(85).includes('success') && T.tagResultado(60).includes('warning')
      && T.tagResultado(30).includes('danger') && !T.tagResultado(null).includes('arm-tag'));

console.log('El programa');
const plano = T.aplanar(curso);
T.CUR.curso = curso; T.CUR.laminas = plano; T.CUR.vistas = {}; T.CUR.pos = 0;
const prog = T.htmlPrograma();
check('objetivo, a quién va dirigido y la extensión', prog.includes(curso.objetivo) && prog.includes('Dirigido a')
      && prog.includes('9 unidades · 35 láminas'));
check('las unidades con sus objetivos; cada una lleva a su primera lámina', prog.includes('data-lam="m1-l1"')
      && prog.includes('data-lam="m7-l1"') && prog.includes(curso.materias[0].objetivos[0]));
check('la bibliografía y «Comenzar» si no ha visto nada', prog.includes('ISO 19650-1') && prog.includes('>Comenzar<'));
check('la autoría y las citas completas, con su enlace cuando lo hay', prog.includes(curso.autoria)
      && prog.includes('href="https://psu.pb.unizin.org/bimprojectexecutionplanningv2x2/" target="_blank" rel="noopener noreferrer"'));
T.CUR.vistas = { 'm1-l1': true };
check('...«Continuar» si ya empezó', T.htmlPrograma().includes('>Continuar<'));

console.log('La lámina');
check('todas las láminas en una fila, con su unidad', plano.length === 35 && plano[0].l.id === 'm1-l1' && plano[3].mi === 1
      && plano[3].li === 0);
const l1 = T.cuerpoLamina(curso.materias[0].laminas[0]);
check('explicación, esquema con su pie, términos y clave', l1.includes('class="cur-texto"') && l1.includes('<figure class="cur-fig">')
      && l1.includes('/static/images/cursos/bim-hormigon-armado/cad-bim.svg') && l1.includes('<figcaption>')
      && l1.includes('<dt>Modelo BIM</dt>') && l1.includes('cur-clave'));
check('en su orden: explicación → esquema → términos → clave',
      l1.indexOf('cur-texto') < l1.indexOf('cur-fig') && l1.indexOf('cur-fig') < l1.indexOf('cur-terminos')
      && l1.indexOf('cur-terminos') < l1.indexOf('cur-clave'));
const lod = T.cuerpoLamina(curso.materias[2].laminas[0]);
check('una lámina con esquema y tabla (LOD)', lod.includes('lod.svg') && lod.includes('<table class="cur-tabla">') && lod.includes('<td>400</td>'));
check('una lámina con puntos (el BEP)', T.cuerpoLamina(curso.materias[1].laminas[1]).includes('cur-puntos'));
check('al pie, sus fuentes por nombre corto y el esquema como elaboración propia',
      l1.includes('<p class="cur-fuentes">Fuentes: ISO 19650-1:2018 · Planbim (2019) · Armacero (2026). Esquema: elaboración propia.</p>')
      && l1.indexOf('cur-clave') < l1.indexOf('cur-fuentes'));
check('sin esquema, solo las fuentes', T.cuerpoLamina(curso.materias[2].laminas[1]).includes('Fuentes: ISO 7817-1:2024.</p>'));
const cap = T.cuerpoLamina({ id: 'x', texto: ['t'], fuentes: [], figura: { archivo: 'lista.webp', pie: 'La lista.' } });
check('una captura de pantalla: se abre en tamaño completo y se acredita como captura de ArmaHub',
      cap.includes('<figure class="cur-fig cur-fig--captura"><a href="/static/images/cursos/bim-hormigon-armado/lista.webp" target="_blank"')
      && cap.includes('La lista. Clic para ampliar.') && cap.includes('Imagen: captura de pantalla de ArmaHub.')
      && !cap.includes('elaboración propia') && !l1.includes('cur-fig--captura'));
check('una lámina con ejemplo', T.cuerpoLamina(curso.materias[0].laminas[1]).includes('<div class="cur-ejemplo"><b>Ejemplo</b>'));
T.CUR.vistas = {}; T.CUR.pos = 0;
check('en la primera: Anterior apagado', T.navLamina().includes('data-nav="-1" disabled'));
T.CUR.pos = plano.length - 1;
check('en la última: «Ir a las evaluaciones»', T.navLamina().includes('data-ir="evaluaciones"'));
T.CUR.vistas = { 'm1-l1': true, 'm1-l2': true };
check('retoma en la primera sin ver', T.primeraSinVer() === 2);
check('el nombre de una lámina para «Repasar»', T.tituloLamina('m3-l1') === 'Unidad 3 · La escala LOD' && T.tituloLamina('zz') === '');

console.log('El glosario');
const glos = T.glosario();
const nTerminos = plano.reduce((s, x) => s + (x.l.items || []).length, 0);
check('todos los términos del curso, en orden alfabético', glos.length === nTerminos && nTerminos > 50
      && glos.every((g, i) => !i || glos[i - 1].termino.localeCompare(g.termino, 'es', { sensitivity: 'base' }) <= 0));
const tr = T.filtrarGlosario(glos, 'transmittal');
check('el buscador encuentra el término, con la lámina donde se explica', tr.length >= 1 && tr[0].lamina === 'm4-l3'
      && T.htmlGlosario(tr).includes('data-lam="m4-l3"'));
check('sin resultados lo dice', T.htmlGlosario(T.filtrarGlosario(glos, 'zzzz')).includes('Ningún término'));

console.log('Las evaluaciones');
const e1 = curso.evaluaciones[0], final = curso.evaluaciones.filter(e => e.mezcla)[0], caso = curso.evaluaciones.filter(e => e.intro)[0];
check('el nombre lleva su unidad', T.nombreEvaluacion(e1) === 'Unidad 1 · Qué es BIM' && T.nombreEvaluacion(final) === 'Repaso del curso');
check('el caso aplicado muestra su situación', !!caso && T.cabeceraQuiz(caso).includes('cur-caso') && T.cabeceraQuiz(caso).includes(caso.intro)
      && !T.cabeceraQuiz(e1).includes('cur-caso'));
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
const det = { [p.id]: { id: p.id, elegida: 0, correcta: 2, ok: false, explicacion: 'Porque sí.', lamina: 'm1-l1' } };
const despues = T.tarjetaPregunta(p, 1, det);
check('después: la elegida en rojo, la correcta en verde, la explicación y sin poder cambiar',
      despues.includes('es-mal') && despues.includes('es-bien') && despues.includes('Porque sí.') && despues.includes('disabled'));
check('...y «Repasar» lleva a la lámina', despues.includes('data-lam="m1-l1"') && despues.includes('Repasar: Unidad 1 · Del plano al modelo'));
check('el resultado con su color', T.bannerResultado({ correctas: 6, total: 7, pct: 86 }).includes('bien')
      && T.bannerResultado({ correctas: 2, total: 7, pct: 29 }).includes('mal'));

console.log(fallos ? '\nFALLOS: ' + fallos : '\nTodo OK');
process.exit(fallos ? 1 : 0);
