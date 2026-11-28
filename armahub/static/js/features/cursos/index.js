// CURSOS (28-nov, SPECS §17) — capacitación técnica.
//
// CATÁLOGO: los cursos en su orden, con el avance de quien mira; la fila abre el curso.
// CURSO: «Contenido» (índice de materias y láminas a la izquierda, la lámina a la derecha; Anterior
// / Siguiente o las flechas del teclado; una lámina abierta queda vista) y «Evaluaciones» (de
// práctica: todas las preguntas en una página, en orden al azar; el servidor corrige y devuelve
// la correcta con su explicación; se repite las veces que se quiera).
//
// Las respuestas correctas no llegan acá antes de rendir: las trae la corrección.
(function (global) {
  'use strict';

  var CUR = { lista: [], buscar: '', area: '', curso: null, laminas: [], vistas: {}, intentos: {}, pos: 0,
              abiertas: {}, tab: 'contenido', quiz: null };
  var _listo = false;

  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; });
  }
  function aviso(m) { if (global.showToast) global.showToast(m, 'error'); }
  function mostrar(id, si) { $(id).style.display = si ? '' : 'none'; }

  function seg(id, opciones, actual, alElegir) {
    var caja = $(id);
    caja.innerHTML = opciones.map(function (o) {
      return '<button type="button" class="arm-button' + (String(o[0]) === String(actual) ? ' is-on' : '') + '" data-v="' +
             esc(o[0]) + '">' + esc(o[1]) + '</button>';
    }).join('');
    caja.querySelectorAll('button').forEach(function (b) { b.addEventListener('click', function () { alElegir(b.dataset.v); }); });
  }

  function barra(pct) {
    var p = Math.max(0, Math.min(100, Math.round(pct || 0)));
    return '<div class="cur-bar"><i><b style="width:' + p + '%"></b></i><span>' + p + '%</span></div>';
  }

  // El resultado de una evaluación, con el color de estado del manual.
  function tagResultado(pct) {
    if (pct == null) return '<span class="cur-linea">—</span>';
    var t = pct >= 80 ? 'success' : (pct >= 50 ? 'warning' : 'danger');
    return '<span class="arm-tag arm-tag--' + t + '">' + pct + '%</span>';
  }

  // ── EL CATÁLOGO ───────────────────────────────────────────────────────────────
  function pasa(c) {
    if (CUR.area && c.area !== CUR.area) return false;
    var t = (c.titulo + ' ' + (c.resumen || '') + ' ' + (c.area || '')).toLowerCase();
    return !CUR.buscar || t.indexOf(CUR.buscar) >= 0;
  }

  function kpi(etiqueta, valor) {
    return '<div class="arm-kpi"><div class="arm-kpi__label">' + esc(etiqueta) + '</div><div class="arm-kpi__value">' + valor + '</div></div>';
  }

  function resumenCatalogo(lista) {
    var r = { cursos: lista.length, laminas: 0, vistas: 0, evaluaciones: 0, rendidas: 0, mejores: [] };
    lista.forEach(function (c) {
      r.laminas += c.laminas; r.vistas += c.vistas; r.evaluaciones += c.evaluaciones; r.rendidas += c.rendidas;
      if (c.mejor != null) r.mejores.push(c.mejor);
    });
    r.promedio = r.mejores.length ? Math.round(r.mejores.reduce(function (s, x) { return s + x; }, 0) / r.mejores.length) : null;
    return r;
  }

  function filaCurso(c) {
    return '<tr class="cur-fila" data-curso="' + esc(c.id) + '"><td class="cur-n">' + esc(c.orden) + '</td>' +
      '<td class="cur-nombre"><b>' + esc(c.titulo) + '</b><span>' + esc(c.resumen || '') + '</span></td>' +
      '<td><span class="arm-tag arm-tag--info">' + esc(c.area || '') + '</span></td>' +
      '<td class="num">' + c.materias + '</td><td class="num">' + c.laminas + '</td><td class="num">' + (c.minutos || '') + '</td>' +
      '<td>' + barra(c.avance) + '</td><td>' + tagResultado(c.mejor) + '</td>' +
      '<td><button type="button" class="arm-button arm-button--primary" data-curso="' + esc(c.id) + '">' +
      (c.vistas ? 'Continuar' : 'Entrar') + '</button></td></tr>';
  }

  function pintarCatalogo() {
    var r = resumenCatalogo(CUR.lista);
    $('curKpis').innerHTML = kpi('Cursos', r.cursos) + kpi('Láminas vistas', r.vistas + ' de ' + r.laminas) +
      kpi('Evaluaciones rendidas', r.rendidas + ' de ' + r.evaluaciones) + kpi('Promedio de mejores', r.promedio == null ? '—' : r.promedio + '%');
    var areas = {};
    CUR.lista.forEach(function (c) { if (c.area) areas[c.area] = 1; });
    var ops = Object.keys(areas).sort();
    mostrar('curAreas', ops.length > 1);
    if (ops.length > 1) seg('curAreas', [['', 'Todas']].concat(ops.map(function (a) { return [a, a]; })), CUR.area,
                            function (v) { CUR.area = v; pintarCatalogo(); });
    var lista = CUR.lista.filter(pasa);
    $('curLista').innerHTML = !CUR.lista.length ? '<div class="cur-vacio">Todavía no hay cursos.</div>'
      : !lista.length ? '<div class="cur-vacio">Ningún curso calza con la búsqueda.</div>'
      : '<table class="cur-lista"><thead><tr><th>N.°</th><th>Curso</th><th>Área</th><th class="num">Materias</th>' +
        '<th class="num">Láminas</th><th class="num">Min</th><th>Avance</th><th>Evaluaciones</th><th></th></tr></thead><tbody>' +
        lista.map(filaCurso).join('') + '</tbody></table>';
  }

  async function cargarCatalogo() {
    var d = await global.apiGet('/cursos');
    if (!d) { $('curLista').innerHTML = '<div class="cur-vacio">No se pudo cargar.</div>'; return; }
    CUR.lista = d.cursos || [];
    pintarCatalogo();
  }

  // ── EL CURSO: ÍNDICE Y LÁMINA ─────────────────────────────────────────────────
  // Las láminas en una sola fila, con su materia, para Anterior / Siguiente.
  function aplanar(curso) {
    var out = [];
    curso.materias.forEach(function (m, mi) {
      m.laminas.forEach(function (l, li) { out.push({ l: l, m: m, mi: mi, li: li }); });
    });
    return out;
  }

  function vistasDe(materia) {
    return materia.laminas.filter(function (l) { return CUR.vistas[l.id]; }).length;
  }

  function avanceCurso() {
    var n = CUR.laminas.length;
    return n ? 100 * CUR.laminas.filter(function (x) { return CUR.vistas[x.l.id]; }).length / n : 0;
  }

  function pintarIndice() {
    var actual = CUR.laminas[CUR.pos];
    $('curIndice').innerHTML = CUR.curso.materias.map(function (m, mi) {
      var abierta = CUR.abiertas[m.id];
      return '<button type="button" class="cur-mat" data-mat="' + esc(m.id) + '" aria-expanded="' + !!abierta + '">' +
        (mi + 1) + '. ' + esc(m.titulo) + '<span>' + vistasDe(m) + '/' + m.laminas.length + '</span></button>' +
        (abierta ? '<ul class="cur-lams">' + m.laminas.map(function (l) {
          var on = actual && actual.l.id === l.id;
          return '<li><button type="button" class="cur-lam' + (on ? ' is-on' : '') + '" data-lam="' + esc(l.id) + '"' +
                 (on ? ' aria-current="true"' : '') + '><i>' + (CUR.vistas[l.id] ? '✓' : '') + '</i>' + esc(l.titulo) + '</button></li>';
        }).join('') + '</ul>' : '');
    }).join('');
  }

  // Lo que dice una lámina: términos, tabla, puntos y la clave. Cada parte es opcional.
  function cuerpoLamina(l) {
    var h = l.intro ? '<p class="cur-lam-intro">' + esc(l.intro) + '</p>' : '';
    if (l.items && l.items.length) {
      h += '<dl class="cur-terminos">' + l.items.map(function (it) {
        return '<dt>' + esc(it[0]) + '</dt><dd>' + esc(it[1]) + '</dd>'; }).join('') + '</dl>';
    }
    if (l.tabla) {
      h += '<table class="cur-tabla"><thead><tr>' + l.tabla.columnas.map(function (c) { return '<th>' + esc(c) + '</th>'; }).join('') +
           '</tr></thead><tbody>' + l.tabla.filas.map(function (f) {
             return '<tr>' + f.map(function (c) { return '<td>' + esc(c) + '</td>'; }).join('') + '</tr>'; }).join('') + '</tbody></table>';
    }
    if (l.puntos && l.puntos.length) h += '<ul class="cur-puntos">' + l.puntos.map(function (p) { return '<li>' + esc(p) + '</li>'; }).join('') + '</ul>';
    if (l.clave) h += '<div class="cur-clave"><b>Clave</b>' + esc(l.clave) + '</div>';
    return h;
  }

  function navLamina() {
    var ultima = CUR.pos === CUR.laminas.length - 1;
    return '<div class="cur-nav"><button type="button" class="arm-button" data-nav="-1"' + (CUR.pos ? '' : ' disabled') + '>Anterior</button>' +
      '<span>' + (CUR.pos + 1) + ' / ' + CUR.laminas.length + '</span>' +
      (ultima ? '<button type="button" class="arm-button arm-button--primary" data-ir="evaluaciones">Ir a las evaluaciones</button>'
              : '<button type="button" class="arm-button arm-button--primary" data-nav="1">Siguiente</button>') + '</div>';
  }

  function pintarLamina() {
    var x = CUR.laminas[CUR.pos];
    if (!x) return;
    $('curLamina').innerHTML = '<div class="cur-lam-meta">Materia ' + (x.mi + 1) + ' · ' + esc(x.m.titulo) + ' · lámina ' + (x.li + 1) +
      ' de ' + x.m.laminas.length + '</div><h3 class="cur-lam-tit">' + esc(x.l.titulo) + '</h3>' + cuerpoLamina(x.l) + navLamina();
    marcarVista(x.l.id);
  }

  function pintarCabecera() {
    $('curTitulo').textContent = CUR.curso.titulo;
    $('curSub').textContent = CUR.curso.materias.length + ' materias · ' + CUR.laminas.length + ' láminas' +
      (CUR.curso.minutos ? ' · ' + CUR.curso.minutos + ' min' : '') + (CUR.curso.fuente ? ' · ' + CUR.curso.fuente : '');
    $('curAvance').innerHTML = barra(avanceCurso()).replace('class="cur-bar"', 'class="cur-bar" title="Láminas vistas"');
  }

  function irA(pos) {
    CUR.pos = Math.max(0, Math.min(CUR.laminas.length - 1, pos));
    CUR.abiertas[CUR.laminas[CUR.pos].m.id] = true;
    pintarLamina();
    pintarIndice();
    pintarCabecera();
  }

  async function marcarVista(id) {
    if (CUR.vistas[id]) return;
    CUR.vistas[id] = true;
    var r = await global.apiPostJson('/cursos/' + encodeURIComponent(CUR.curso.id) + '/vistas', { lamina: id });
    if (!r || r.detail) delete CUR.vistas[id];
  }

  // La primera lámina sin ver, para retomar donde se quedó.
  function primeraSinVer() {
    for (var i = 0; i < CUR.laminas.length; i++) if (!CUR.vistas[CUR.laminas[i].l.id]) return i;
    return 0;
  }

  function elegirTab(tab) {
    CUR.tab = tab;
    document.querySelectorAll('#curTabs .arm-tab').forEach(function (b) {
      var on = b.dataset.tab === tab;
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    mostrar('curContenido', tab === 'contenido');
    mostrar('curEvaluaciones', tab === 'evaluaciones');
    if (tab === 'evaluaciones') { CUR.quiz = null; pintarEvaluaciones(); }
  }

  async function abrirCurso(id) {
    var d = await global.apiGet('/cursos/' + encodeURIComponent(id));
    if (!d) { aviso('No se pudo abrir el curso.'); return; }
    CUR.curso = d.curso;
    CUR.laminas = aplanar(d.curso);
    CUR.vistas = {};
    (d.vistas || []).forEach(function (v) { CUR.vistas[v] = true; });
    CUR.intentos = d.intentos || {};
    CUR.abiertas = {};
    mostrar('curCatalogo', false);
    mostrar('curCurso', true);
    elegirTab('contenido');
    irA(primeraSinVer());
  }

  function volver() {
    CUR.curso = null;
    mostrar('curCurso', false);
    mostrar('curCatalogo', true);
    cargarCatalogo();
  }

  // ── EVALUACIONES ──────────────────────────────────────────────────────────────
  function nombreEvaluacion(ev) {
    var mi = CUR.curso.materias.map(function (m) { return m.id; }).indexOf(ev.materia);
    return mi >= 0 ? 'Materia ' + (mi + 1) + ' · ' + ev.titulo : ev.titulo;
  }

  function nPreguntas(ev) { return ev.mezcla || (ev.preguntas || []).length; }

  function filaEvaluacion(ev) {
    var i = CUR.intentos[ev.id];
    return '<tr><td class="cur-nombre"><b>' + esc(nombreEvaluacion(ev)) + '</b>' +
      (ev.mezcla ? '<span>Preguntas al azar de todo el curso, distintas cada vez.</span>' : '') + '</td>' +
      '<td class="num">' + nPreguntas(ev) + '</td><td class="num">' + (i ? i.n : 0) + '</td>' +
      '<td>' + tagResultado(i ? i.ultimo : null) + '</td><td>' + tagResultado(i ? i.mejor : null) + '</td>' +
      '<td><button type="button" class="arm-button arm-button--primary" data-practicar="' + esc(ev.id) + '">' +
      (i ? 'Practicar de nuevo' : 'Practicar') + '</button></td></tr>';
  }

  function pintarEvaluaciones() {
    mostrar('curEvLista', !CUR.quiz);
    mostrar('curQuiz', !!CUR.quiz);
    if (CUR.quiz) { pintarQuiz(); return; }
    var evs = CUR.curso.evaluaciones || [];
    $('curEvLista').innerHTML = '<div class="cur-quiz-cab"><h3>Evaluaciones</h3><span class="cur-linea">Para estudiar: practica las veces ' +
      'que quieras. Se guarda tu último y tu mejor resultado.</span></div>' + (evs.length
      ? '<table class="cur-lista"><thead><tr><th>Evaluación</th><th class="num">Preguntas</th><th class="num">Intentos</th>' +
        '<th>Último</th><th>Mejor</th><th></th></tr></thead><tbody>' + evs.map(filaEvaluacion).join('') + '</tbody></table>'
      : '<div class="cur-vacio">Este curso todavía no tiene evaluaciones.</div>');
  }

  function barajar(lista) {
    var a = lista.slice();
    for (var i = a.length - 1; i > 0; i--) {
      var j = Math.floor(Math.random() * (i + 1)), t = a[i];
      a[i] = a[j]; a[j] = t;
    }
    return a;
  }

  // Las preguntas de un intento: las de la evaluación en otro orden, o en un repaso, n al azar.
  function preguntasDe(ev) {
    if (!ev.mezcla) return barajar(ev.preguntas || []);
    var todas = [];
    (CUR.curso.evaluaciones || []).forEach(function (e) { todas = todas.concat(e.preguntas || []); });
    return barajar(todas).slice(0, ev.mezcla);
  }

  function practicar(evId) {
    var ev = (CUR.curso.evaluaciones || []).filter(function (e) { return e.id === evId; })[0];
    if (!ev) return;
    CUR.quiz = { ev: ev, preguntas: preguntasDe(ev), resp: {}, resultado: null };
    pintarEvaluaciones();
    $('curQuiz').scrollIntoView({ block: 'start' });
  }

  function claseOpcion(r, i) {
    if (!r) return '';
    if (i === r.correcta) return ' es-bien';
    return i === r.elegida ? ' es-mal' : '';
  }

  function marcaOpcion(r, i) {
    if (!r) return '';
    if (i === r.correcta) return '<em>✓</em>';
    return i === r.elegida ? '<em>✗</em>' : '';
  }

  function tarjetaPregunta(p, n, det) {
    var r = det[p.id], elegida = CUR.quiz.resp[p.id];
    return '<div class="cur-preg"><p>' + n + '. ' + esc(p.texto) + '</p>' + p.opciones.map(function (o, i) {
      return '<label class="cur-op' + claseOpcion(r, i) + '"><input type="radio" name="q-' + esc(p.id) + '" value="' + i + '" data-preg="' +
             esc(p.id) + '"' + (elegida === i ? ' checked' : '') + (r ? ' disabled' : '') + '>' + esc(o) + marcaOpcion(r, i) + '</label>';
    }).join('') + (r && r.explicacion ? '<div class="cur-expl">' + esc(r.explicacion) + '</div>' : '') + '</div>';
  }

  function bannerResultado(res) {
    var clase = res.pct >= 80 ? 'bien' : (res.pct >= 50 ? 'medio' : 'mal');
    return '<div class="cur-resultado ' + clase + '">' + res.correctas + ' de ' + res.total + ' correctas · ' + res.pct + '%</div>';
  }

  function pintarQuiz() {
    var q = CUR.quiz, det = {}, respondidas = Object.keys(q.resp).length;
    if (q.resultado) q.resultado.detalle.forEach(function (d) { det[d.id] = d; });
    var pie = q.resultado
      ? '<button type="button" class="arm-button" data-quiz="salir">Volver a evaluaciones</button>' +
        '<button type="button" class="arm-button arm-button--primary" data-quiz="repetir">Repetir</button>'
      : '<span>Respondidas ' + respondidas + ' de ' + q.preguntas.length + '</span>' +
        '<button type="button" class="arm-button" data-quiz="salir">Cancelar</button>' +
        '<button type="button" class="arm-button arm-button--primary" data-quiz="revisar"' +
        (respondidas < q.preguntas.length ? ' disabled' : '') + '>Revisar</button>';
    $('curQuiz').innerHTML = '<div class="cur-quiz-cab"><h3>' + esc(nombreEvaluacion(q.ev)) + '</h3>' +
      '<span class="cur-linea">Para estudiar: practica las veces que quieras.</span></div>' +
      (q.resultado ? bannerResultado(q.resultado) : '') +
      q.preguntas.map(function (p, i) { return tarjetaPregunta(p, i + 1, det); }).join('') + '<div class="cur-pie">' + pie + '</div>';
  }

  async function revisar() {
    var q = CUR.quiz;
    var r = await global.apiPostJson('/cursos/' + encodeURIComponent(CUR.curso.id) + '/evaluaciones/' + encodeURIComponent(q.ev.id),
                                     { respuestas: q.resp });
    if (!r || r.detail) { aviso((r && r.detail) || 'No se pudo revisar.'); return; }
    q.resultado = r;
    var i = CUR.intentos[q.ev.id] || { n: 0, mejor: 0 };
    CUR.intentos[q.ev.id] = { n: i.n + 1, ultimo: r.pct, mejor: Math.max(i.mejor || 0, r.pct) };
    pintarQuiz();
    $('curQuiz').scrollIntoView({ block: 'start' });
  }

  function accionQuiz(a) {
    if (a === 'revisar') { revisar(); return; }
    if (a === 'repetir') { practicar(CUR.quiz.ev.id); return; }
    CUR.quiz = null;
    pintarEvaluaciones();
  }

  // ── EVENTOS ───────────────────────────────────────────────────────────────────
  function clic(e) {
    var b = e.target.closest('[data-curso],[data-mat],[data-lam],[data-nav],[data-ir],[data-practicar],[data-quiz]');
    if (!b || b.disabled) return;
    var d = b.dataset;
    if (d.curso) abrirCurso(d.curso);
    else if (d.mat) { CUR.abiertas[d.mat] = !CUR.abiertas[d.mat]; pintarIndice(); }
    else if (d.lam) irA(CUR.laminas.map(function (x) { return x.l.id; }).indexOf(d.lam));
    else if (d.nav) irA(CUR.pos + Number(d.nav));
    else if (d.ir) elegirTab(d.ir);
    else if (d.practicar) practicar(d.practicar);
    else accionQuiz(d.quiz);
  }

  function cambio(e) {
    var t = e.target;
    if (!t.matches('[data-preg]') || !CUR.quiz || CUR.quiz.resultado) return;
    CUR.quiz.resp[t.dataset.preg] = Number(t.value);
    var n = Object.keys(CUR.quiz.resp).length, bt = $('curQuiz').querySelector('[data-quiz="revisar"]');
    if (bt) bt.disabled = n < CUR.quiz.preguntas.length;
    var sp = $('curQuiz').querySelector('.cur-pie span');
    if (sp) sp.textContent = 'Respondidas ' + n + ' de ' + CUR.quiz.preguntas.length;
  }

  // Las flechas del teclado pasan de lámina, mientras se mira el contenido y no se escribe.
  function tecla(e) {
    var tab = $('tab-cursos');
    if (!CUR.curso || CUR.tab !== 'contenido' || !tab || !tab.classList.contains('active')) return;
    if (/input|textarea|select/i.test((document.activeElement || {}).tagName || '')) return;
    if (e.key === 'ArrowRight') { irA(CUR.pos + 1); e.preventDefault(); }
    else if (e.key === 'ArrowLeft') { irA(CUR.pos - 1); e.preventDefault(); }
  }

  function enganchar() {
    var raiz = $('tab-cursos');
    raiz.addEventListener('click', clic);
    raiz.addEventListener('change', cambio);
    document.addEventListener('keydown', tecla);
    $('curVolver').addEventListener('click', volver);
    $('curBuscar').addEventListener('input', function () { CUR.buscar = this.value.trim().toLowerCase(); pintarCatalogo(); });
    document.querySelectorAll('#curTabs .arm-tab').forEach(function (b) {
      b.addEventListener('click', function () { elegirTab(b.dataset.tab); });
    });
  }

  global.loadCursosModule = function () {};   // la pestaña carga lo suyo (shell.js, tabLoaders)
  global.loadCursos = async function () {
    if (!$('tab-cursos')) return;
    if (!_listo) { _listo = true; enganchar(); }
    if (!CUR.curso) await cargarCatalogo();
  };

  global.__cursosTest = { CUR: CUR, pasa: pasa, resumenCatalogo: resumenCatalogo, filaCurso: filaCurso, aplanar: aplanar,
                          cuerpoLamina: cuerpoLamina, tagResultado: tagResultado, preguntasDe: preguntasDe,
                          tarjetaPregunta: tarjetaPregunta, bannerResultado: bannerResultado, nombreEvaluacion: nombreEvaluacion,
                          primeraSinVer: primeraSinVer, filaEvaluacion: filaEvaluacion, navLamina: navLamina };
})(window);
