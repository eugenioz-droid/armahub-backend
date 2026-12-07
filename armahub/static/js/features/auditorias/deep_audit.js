// DEEP AUDIT (26-nov, SPECS §16) — la quinta línea del tab de Auditorías.
//
// La foto de una obra de un golpe de vista: EL EDIFICIO EN CORTE (la torre arriba, los
// subterráneos bajo la línea de terreno, la fundación al fondo; los ciclos en columnas), cada
// CC una ficha con su color. «Color por» cambia lo que dice el color: estado, cubicador o
// hallazgos. A la derecha, los hallazgos por familia: un clic ilumina los CC afectados y apaga
// los demás. Clic en un CC: su ventana, con sus hallazgos (confirmar o descartar, queda quién y
// cuándo) y sus barras (la hoja estándar, con las marcas contra el modelo de A Detailer).
//
// 7-dic (§16.5): cada ficha dice su estado con palabra (Open · En producción · Despachado y su
// fecha); al pasar el mouse, el detalle de aSa (planta, fabricación, despacho, remitos); y
// «Reubicar» deja arrastrar una ficha a su piso y ciclo cuando el nombre los dice mal (con
// confirmación; queda marcada «Reubicado» y se devuelve desde su ventana).
//
// LA PESTAÑA ABRE CON LO QUE YA EXISTE (usuario, 26-nov: «te faltó lo básico»): indicadores y la
// lista de auditorías, como Auditorías. Una fila abre su corrida; «Todas las auditorías» vuelve.
// Cada «Auditar» es una corrida nueva y queda guardada: arriba se elige cuál mirar.
// El servidor: deep_audit.py (reglas) y las rutas /deep-audit en chequeos_api.py.
(function (global) {
  'use strict';

  var FAMILIAS = [['N1', 'Nombres'], ['N2', 'Marcas'], ['D1', 'Duplicados'], ['D2', 'Doble pedido'],
                  ['E1', 'Open estancados'], ['E2', 'Cambios tras confirmar'], ['E3', 'Borrados de aSa'],
                  ['O1', 'Despacho fuera de secuencia'],
                  ['F1', 'Figuras'], ['K1', 'Peso fuera de rango'], ['R1', 'Reprocesos'], ['Q1', 'Reclamos'],
                  ['C1', 'Cubicación']];
  // «Qué cambió desde la corrida anterior» (§16.3): dos filtros más, al lado de las familias.
  var NUEVOS = '+nuevos', RESUELTOS = '+resueltos';
  var ESTADO = { Open: '#9CA3AF', Processed: '#D97706', Shipped: '#7EBA27', reciente: '#2E7D0F' };
  // Los estados de aSa, con palabra (usuario, 7-dic: «una marca clara de cuándo está en producción y cuándo despachada»).
  var ESTADO_NOMBRE = { Open: 'Open', Processed: 'En producción', Shipped: 'Despachado' };
  var ESTADO_TXT = [['Open', 'Open'], ['Processed', 'En producción'], ['Shipped', 'Despachado'], ['reciente', 'Despachado últimas 3 semanas']];
  var FUND = 'Fundación';
  var GRAVEDAD = { alta: '#DC2626', media: '#D97706', aviso: '#687582', ninguno: '#D9DDE3' };
  var SERIES = ['#7EBA27', '#104F9E', '#FF8A00', '#8344AD', '#278E86', '#687582', '#DB3B3B'];
  var COLORES = [['estado', 'Estado'], ['cubicador', 'Cubicador'], ['hallazgos', 'Hallazgos']];
  var DPA = { obras: null, cb: null, job: '', obra: '', corridas: [], corrida: null, color: 'estado', familia: '',
              corriendo: false, sondeo: null, modal: null, lista: [], vista: 'lista', mover: false, arrastre: '' };
  var _listo = false;

  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; });
  }
  function num(n) { return Math.round(Number(n) || 0).toLocaleString('es-CL'); }
  function nom(login) { return global.nomCub ? global.nomCub(login) : (login || ''); }
  function dos(n) { return ('0' + n).slice(-2); }
  function fecha(iso) {
    var d = new Date(iso || '');
    if (isNaN(d)) return '';
    return dos(d.getDate()) + '-' + dos(d.getMonth() + 1) + ' ' + dos(d.getHours()) + ':' + dos(d.getMinutes());
  }
  function dia(iso) { return iso ? String(iso).slice(8, 10) + '-' + String(iso).slice(5, 7) : ''; }
  function aviso(m) { if (global.showToast) global.showToast(m, 'error'); }
  function ok(m) { if (global.showToast) global.showToast(m, 'success'); }

  // ── EL EDIFICIO (puro) ─────────────────────────────────────────────────────────
  function filaPiso(c) { return c.sector === 'FUND' ? FUND : (c.piso || ''); }
  function enGrilla(c) { return c.tipo === 'normal' && !!filaPiso(c) && !!c.ciclo; }

  // La torre arriba, los subterráneos abajo, la fundación al fondo.
  function ordenPiso(p) {
    var m = /^([PS])(\d+)$/.exec(p || '');
    if (!m) return [3, 0];
    return m[1] === 'P' ? [0, -Number(m[2])] : [1, Number(m[2])];
  }
  function cmpPiso(a, b) { var x = ordenPiso(a), y = ordenPiso(b); return x[0] - y[0] || x[1] - y[1]; }
  function cmpCiclo(a, b) { return a[0] === b[0] ? Number(a.slice(1)) - Number(b.slice(1)) : (a < b ? -1 : 1); }

  function edificio(foto) {
    var dentro = foto.filter(enGrilla), pisos = {}, ciclos = {};
    dentro.forEach(function (c) { pisos[filaPiso(c)] = 1; ciclos[c.ciclo] = 1; });
    return { pisos: Object.keys(pisos).sort(cmpPiso), ciclos: Object.keys(ciclos).sort(cmpCiclo), dentro: dentro,
             fuera: foto.filter(function (c) { return !enGrilla(c); }) };
  }

  // ── LOS HALLAZGOS (puro) ───────────────────────────────────────────────────────
  function porCc(hallazgos) {
    var out = {};
    hallazgos.forEach(function (h) { if (h.cc) (out[h.cc] = out[h.cc] || []).push(h); });
    return out;
  }

  function peor(lista) {
    var orden = ['alta', 'media', 'aviso'];
    for (var i = 0; i < orden.length; i++) {
      if ((lista || []).some(function (h) { return h.gravedad === orden[i]; })) return orden[i];
    }
    return 'ninguno';
  }

  function familias(hallazgos) {
    return FAMILIAS.map(function (f) {
      var de = hallazgos.filter(function (h) { return h.regla === f[0]; });
      return { regla: f[0], nombre: f[1], n: de.length,
               pendientes: de.filter(function (h) { return h.estado === 'pendiente'; }).length };
    }).filter(function (f) { return f.n; });
  }

  // Si un hallazgo entra en el filtro de la derecha: todas, una familia o los nuevos.
  function coincide(h, filtro) {
    if (!filtro) return true;
    return filtro === NUEVOS ? !!h.nuevo : h.regla === filtro;
  }

  // Los CC con algo resuelto desde la corrida anterior.
  function ccResueltos(cambios) {
    var out = {};
    ((cambios && cambios.resueltos) || []).forEach(function (h) { if (h.cc) out[h.cc] = 1; });
    return out;
  }

  // Una ficha se apaga si no tiene nada del filtro elegido.
  function apagada(c, lista, filtro, cambios) {
    if (!filtro) return false;
    if (filtro === RESUELTOS) return !ccResueltos(cambios)[c.cc];
    return !lista.some(function (h) { return coincide(h, filtro); });
  }

  function colorCubicador(foto) {
    var nombres = {};
    foto.forEach(function (c) { nombres[c.cubicador || '—'] = 1; });
    var out = {};
    Object.keys(nombres).sort().forEach(function (n, i) { out[n] = SERIES[i % SERIES.length]; });
    return out;
  }

  // El color de una ficha según «Color por».
  function colorDe(c, modo, hs, cubs) {
    if (modo === 'cubicador') return cubs[c.cubicador || '—'];
    if (modo === 'hallazgos') return GRAVEDAD[peor(hs)];
    return c.reciente ? ESTADO.reciente : (ESTADO[c.estado] || '#D9DDE3');
  }

  function leyenda(modo, cubs) {
    var pares = modo === 'cubicador' ? Object.keys(cubs).map(function (n) { return [cubs[n], nom(n)]; })
      : modo === 'hallazgos' ? [[GRAVEDAD.alta, 'Alta'], [GRAVEDAD.media, 'Media'], [GRAVEDAD.aviso, 'Aviso'], [GRAVEDAD.ninguno, 'Sin hallazgos']]
      : ESTADO_TXT.map(function (e) { return [ESTADO[e[0]], e[1]]; });
    return pares.map(function (p) {
      return '<span class="dpa-ley"><i style="background:' + p[0] + '"></i>' + esc(p[1]) + '</span>';
    }).join('');
  }

  // ── PINTAR ─────────────────────────────────────────────────────────────────────
  function kpi(clase, valor, etiqueta, nota) {
    return '<div class="revkpi' + (clase ? ' ' + clase : '') + '"><b>' + valor + '</b><span>' + esc(etiqueta) + '</span>' +
           (nota ? '<em>' + esc(nota) + '</em>' : '') + '</div>';
  }

  function pintarKpis() {
    var k = DPA.corrida.kpis, e = k.kg_por_estado || {}, hs = DPA.corrida.hallazgos;
    var pend = hs.filter(function (h) { return h.estado === 'pendiente'; }).length;
    // De la foto: los CC borrados de aSa tienen hallazgo pero ya no son de la obra.
    var conH = DPA.corrida.foto.filter(function (c) { return (porCc(hs)[c.cc] || []).length; }).length;
    $('dpaKpis').innerHTML =
      kpi('', num(k.kg_total) + ' kg', 'Kilos de la obra', 'Open ' + num(e.Open) + ' · En producción ' + num(e.Processed) +
          ' · Despachado ' + num(e.Shipped)) +
      kpi(conH ? 'ocupa' : 'listo', conH + ' de ' + DPA.corrida.foto.length, 'CC con hallazgos', '') +
      kpi(pend ? 'urge' : 'listo', pend, 'Hallazgos por revisar', hs.length + ' en total') +
      kpi('', num(k.kg_reprocesos) + ' kg', 'Reprocesos y adicionales', k.pct_reprocesos + ' % de la obra');
  }

  // EL ESTADO, CON PALABRA: Open · En producción · Despachado y su fecha.
  function estadoTxt(c) {
    var n = ESTADO_NOMBRE[c.estado] || c.estado || '';
    return c.estado === 'Shipped' && c.envio ? n + ' ' + dia(c.envio) : n;
  }

  function marcaEstado(c) {
    return '<span class="dpa-est dpa-est--' + esc(c.estado) + (c.reciente ? ' dpa-est--reciente' : '') + '">' +
           esc(estadoTxt(c)) + '</span>';
  }

  // Dónde está un CC, en palabras: «S1 · Z2».
  function lugar(piso, ciclo) { return [piso, ciclo].filter(Boolean).join(' · ') || 'sin piso ni ciclo'; }
  function lugarNombre(r) { return lugar(r.sector === 'FUND' ? FUND : r.piso, r.ciclo); }

  // En «Reubicar» la ficha se arrastra: va como caja y no como botón (Firefox no arrastra botones).
  function ficha(c, hs, cubs) {
    var lista = hs[c.cc] || [], apaga = apagada(c, lista, DPA.familia, DPA.corrida.cambios);
    var col = colorDe(c, DPA.color, lista, cubs);
    var tag = DPA.mover ? 'div role="button" tabindex="0" draggable="true"' : 'button type="button"';
    return '<' + tag + ' class="dpa-ficha' + (apaga ? ' apagada' : '') + (DPA.mover ? ' dpa-arrastra' : '') + '" data-cc="' + esc(c.cc) + '"' +
           ' style="border-left-color:' + col + ';background:' + col + '22">' +
           '<b>' + esc(c.cc) + '</b>' + (lista.length ? '<span class="dpa-n dpa-' + peor(lista) + '">⚠ ' + lista.length + '</span>' : '') +
           '<small>' + esc(c.descr) + ' · ' + num(c.kg) + ' kg</small>' + marcaEstado(c) +
           (c.reubicado ? '<span class="dpa-est dpa-est--mov">Reubicado</span>' : '') + '</' + tag.split(' ')[0] + '>';
  }

  function filaEdificio(p, e, hs, cubs) {
    var celdas = e.ciclos.map(function (z) {
      var de = e.dentro.filter(function (c) { return filaPiso(c) === p && c.ciclo === z; });
      return '<td data-piso="' + esc(p) + '" data-ciclo="' + esc(z) + '">' + de.map(function (c) { return ficha(c, hs, cubs); }).join('') + '</td>';
    }).join('') + (DPA.mover ? celdaMas(p, '') : '');
    var kg = e.dentro.filter(function (c) { return filaPiso(c) === p; }).reduce(function (s, c) { return s + c.kg; }, 0);
    return '<tr><th class="dpa-piso">' + esc(p) + '</th>' + celdas + '<td class="dpa-tot">' + num(kg) + '</td></tr>';
  }

  // CON «REUBICAR», UN CICLO Y UN PISO QUE TODAVÍA NO ESTÁN (usuario, 7-dic: «debiera poder soltarlo en
  // cualquier parte… agregar un ciclo adicional o un piso si no existiera»): una columna «+ Ciclo» y
  // una fila «+ Piso» donde soltar; al soltar se pregunta cuál.
  function celdaMas(piso, ciclo) {
    return '<td class="dpa-mas" data-piso="' + esc(piso) + '" data-ciclo="' + esc(ciclo) + '">' +
           (piso ? '' : '+ piso') + (piso || ciclo ? '' : ' y ') + (ciclo ? '' : '+ ciclo') + '</td>';
  }

  function filaMas(e) {
    return '<tr><th class="dpa-piso dpa-mas">+ Piso</th>' + e.ciclos.map(function (z) { return celdaMas('', z); }).join('') +
           celdaMas('', '') + '<td class="dpa-tot"></td></tr>';
  }

  // FUERA DE LA GRILLA, EN LISTA Y POR TIPO (usuario, 26-nov): reposiciones, adicionales, barra en
  // punta y lo que no dice piso o ciclo en el nombre.
  var GRUPOS_FUERA = [['rep', 'Reposiciones'], ['adi', 'Adicionales'], ['stock', 'Barra en punta (stock)'],
                      ['otro', 'Sin piso o ciclo en el nombre']];

  function grupoFuera(c) {
    var d = String(c.descr || '').toUpperCase().trim();
    if (/^(REP\b|REPOSICI)/.test(d)) return 'rep';
    if (/^ADICIONAL/.test(d)) return 'adi';
    return c.tipo === 'aparte' ? 'stock' : 'otro';
  }

  function filaFuera(c, hs) {
    var lista = hs[c.cc] || [];
    var lleva = DPA.mover && c.tipo === 'normal';
    return '<tr class="fila' + (lleva ? ' dpa-arrastra' : '') + '" data-cc="' + esc(c.cc) + '"' + (lleva ? ' draggable="true"' : '') +
      '><td class="cc">' + esc(c.cc) + '</td><td>' + esc(c.descr) + '</td>' +
      '<td><i class="dpa-punto" style="background:' + colorDe(c, 'estado', [], {}) + '"></i>' + esc(ESTADO_NOMBRE[c.estado] || c.estado) + '</td>' +
      '<td>' + dia(c.fecha) + '</td><td>' + (c.envio ? dia(c.envio) : '') + '</td><td class="num">' + num(c.kg) + '</td>' +
      '<td>' + (lista.length ? '<span class="dpa-n dpa-' + peor(lista) + '">⚠ ' + lista.length + '</span>' : '') + '</td></tr>';
  }

  function listaFuera(fuera, hs) {
    if (!fuera.length) return '';
    return GRUPOS_FUERA.map(function (g) {
      var de = fuera.filter(function (c) { return grupoFuera(c) === g[0]; })
        .sort(function (a, b) { return String(a.fecha).localeCompare(String(b.fecha)); });
      if (!de.length) return '';
      var kg = de.reduce(function (s, c) { return s + c.kg; }, 0);
      return '<div class="dpa-sub">' + esc(g[1]) + ' · ' + de.length + ' · ' + num(kg) + ' kg</div>' +
        '<table class="audt dpa-fuera"><thead><tr><th>CC</th><th>Descripción</th><th>Estado</th><th>Creado</th><th>Despacho</th>' +
        '<th class="num">Kg</th><th></th></tr></thead><tbody>' + de.map(function (c) { return filaFuera(c, hs); }).join('') +
        '</tbody></table>';
    }).join('');
  }

  function pintarEdificio() {
    var foto = DPA.corrida.foto, e = edificio(foto), hs = porCc(DPA.corrida.hallazgos), cubs = colorCubicador(foto);
    var ultimoP = e.pisos.filter(function (p) { return p.charAt(0) === 'P'; }).pop();
    var filas = e.pisos.map(function (p) {
      var f = filaEdificio(p, e, hs, cubs);
      return p === ultimoP ? f + '<tr class="dpa-terreno"><td colspan="' + (e.ciclos.length + (DPA.mover ? 3 : 2)) + '">terreno</td></tr>' : f;
    }).join('') + (DPA.mover ? filaMas(e) : '');
    $('dpaMapa').innerHTML = '<table class="dpa-ed"><thead><tr><th></th>' + e.ciclos.map(function (z) {
      return '<th>' + esc(z) + '</th>'; }).join('') + (DPA.mover ? '<th class="dpa-mas">+ Ciclo</th>' : '') +
      '<th class="dpa-tot">kg</th></tr></thead><tbody>' + filas + '</tbody></table>';
    $('dpaFuera').innerHTML = listaFuera(e.fuera, hs);
    $('dpaLeyenda').innerHTML = leyenda(DPA.color, cubs);
    chips('dpaColor', COLORES, DPA.color, function (v) { DPA.color = v; pintarEdificio(); });
    pintarMover();
  }

  function pintarMover() {
    var b = $('dpaMover');
    if (!b) return;
    b.className = 'dpa-bt' + (DPA.mover ? ' on' : '');
    var n = DPA.corrida.reubicados_despues || 0;
    $('dpaMoverTxt').textContent = DPA.mover ? 'Arrastra un CC a su piso y ciclo'
      : (n ? n + ' CC reubicado(s) después de esta auditoría · «Auditar» actualiza los hallazgos' : '');
    $('dpaMoverTxt').className = 'dpa-linea' + (!DPA.mover && n ? ' dpa-vieja' : '');
    $('dpaMapa').className = DPA.mover ? 'dpa-moviendo' : '';
  }

  // ── EL DETALLE AL PASAR EL MOUSE (7-dic) ───────────────────────────────────────
  function ccDe(cc) { return DPA.corrida.foto.filter(function (x) { return x.cc === cc; })[0]; }

  function filaTip(etiqueta, valor) {
    return valor ? '<tr><th>' + esc(etiqueta) + '</th><td>' + esc(valor) + '</td></tr>' : '';
  }

  function despachoTip(c) {
    if (c.envio) return dia(c.envio) + ((c.remitos || []).length ? ' · ' + c.remitos.length + ' remito(s): ' + c.remitos.join(', ') : '');
    return c.envio_plan ? 'Programado ' + dia(c.envio_plan) : (c.estado === 'Open' ? '' : 'Sin fecha en aSa');
  }

  function hallazgosTip(lista) {
    if (!lista.length) return 'Sin hallazgos';
    var pend = lista.filter(function (h) { return h.estado === 'pendiente'; }).length;
    return lista.length + ' · ' + pend + ' por revisar';
  }

  function tarjeta(c, lista) {
    var r = c.reubicado;
    return '<b>' + esc(c.cc) + '</b> ' + esc(c.descr) + '<div>' + marcaEstado(c) +
      (c.reciente ? '<span class="dpa-linea"> últimas 3 semanas</span>' : '') + '</div><table>' +
      filaTip('Planta', c.planta) + filaTip('Cubicador', nom(c.cubicador)) + filaTip('Kilos', num(c.kg) + ' kg') +
      filaTip('Creado', dia(c.fecha)) + filaTip('Fabricación', c.fab ? dia(c.fab) : '') + filaTip('Despacho', despachoTip(c)) +
      filaTip('Hallazgos', hallazgosTip(lista)) +
      filaTip('Ubicación', r ? 'A mano en ' + lugar(filaPiso(c), c.ciclo) + ' · el nombre dice ' + lugarNombre(r) : '') + '</table>';
  }

  function tip() {
    var t = $('dpaTip');
    if (!t) {
      t = document.createElement('div');
      t.id = 'dpaTip';
      t.className = 'dpa-tip';
      document.body.appendChild(t);
    }
    return t;
  }

  function mostrarTip(el) {
    var c = DPA.corrida && ccDe(el.dataset.cc);
    if (!c || DPA.arrastre) return;
    var t = tip(), r = el.getBoundingClientRect();
    t.innerHTML = tarjeta(c, porCc(DPA.corrida.hallazgos)[c.cc] || []);
    t.style.display = 'block';
    var alto = t.offsetHeight, ancho = t.offsetWidth;
    var arriba = r.bottom + 6 + alto > global.innerHeight ? r.top - alto - 6 : r.bottom + 6;
    t.style.top = Math.max(4, arriba) + 'px';
    t.style.left = Math.max(4, Math.min(r.left, global.innerWidth - ancho - 8)) + 'px';
  }

  function ocultarTip() { var t = $('dpaTip'); if (t) t.style.display = 'none'; }

  // ── REUBICAR A MANO (7-dic, §16.5) ─────────────────────────────────────────────
  // El destino de un arrastre: lo que se manda al servidor, o null si la ficha ya está ahí.
  // Soltarla donde dice su nombre la devuelve (sin piso ni ciclo).
  function destino(c, piso, ciclo) {
    if (filaPiso(c) === piso && c.ciclo === ciclo) return null;
    var r = c.reubicado, job = c.job || DPA.job;
    if (r && lugarNombre(r) === lugar(piso, ciclo)) return { job: job, piso: null, ciclo: null };
    return { job: job, piso: piso === FUND ? 'FUND' : piso, ciclo: ciclo };
  }

  async function guardarUbicacion(c, cuerpo, mensaje) {
    var r = await global.apiPostJson('/deep-audit/cc/' + encodeURIComponent(c.cc) + '/ubicacion', cuerpo);
    if (!r || r.detail) { aviso((r && r.detail) || 'No se pudo reubicar.'); return; }
    ok(mensaje);
    await cargarCorrida(DPA.corrida.id);
  }

  // El piso o el ciclo escritos a mano, como los usa la grilla («p02» → «P2»); '' si no vale.
  function normal(texto, esPiso) {
    var m = /^([A-Z])0*(\d{1,2})$/.exec(String(texto || '').trim().toUpperCase());
    if (!m || (m[1] === 'P' || m[1] === 'S') !== esPiso) return '';
    return m[1] + Number(m[2]);
  }

  function pedir(pregunta, esPiso) {
    var t = global.prompt(pregunta);
    if (t == null) return '';
    var v = normal(t, esPiso);
    if (!v) aviso(esPiso ? 'Piso no válido. Ejemplos: P5, S2.' : 'Ciclo no válido. Ejemplos: Z6, C2.');
    return v;
  }

  function soltar(cc, piso, ciclo) {
    piso = piso || pedir('¿En qué piso va ' + cc + '? Ejemplos: P5, S2', true);
    ciclo = piso && (ciclo || pedir('¿En qué ciclo va ' + cc + '? Ejemplos: Z6, C2', false));
    if (!piso || !ciclo) return;
    var c = ccDe(cc), d = c && destino(c, piso, ciclo);
    if (!d) return;
    var hacia = lugar(piso, ciclo);
    if (!global.confirm('¿Mover ' + cc + ' · ' + c.descr + '?\n\nDe ' + lugar(filaPiso(c), c.ciclo) + ' a ' + hacia + '.\n' +
                        (d.piso ? 'El nombre en aSa no cambia. Los hallazgos se actualizan con la próxima auditoría.'
                                : 'Vuelve al lugar que dice su nombre.'))) return;
    guardarUbicacion(c, d, cc + ' en ' + hacia);
  }

  function volverALugar(cc) {
    var c = ccDe(cc);
    if (!c || !c.reubicado) return;
    if (!global.confirm('¿Volver ' + cc + ' a ' + lugarNombre(c.reubicado) + ', el lugar que dice su nombre?')) return;
    cerrarModal();
    guardarUbicacion(c, { job: c.job || DPA.job, piso: null, ciclo: null }, cc + ' en ' + lugarNombre(c.reubicado));
  }

  function celdaDe(e) { return DPA.arrastre && e.target.closest ? e.target.closest('td[data-piso]') : null; }

  function engancharArrastre(caja) {
    caja.addEventListener('dragstart', function (e) {
      var f = e.target.closest ? e.target.closest('[data-cc][draggable]') : null;
      if (!f) return;
      DPA.arrastre = f.dataset.cc;
      e.dataTransfer.effectAllowed = 'move';
      e.dataTransfer.setData('text/plain', DPA.arrastre);
      ocultarTip();
    });
    caja.addEventListener('dragover', function (e) {
      var td = celdaDe(e);
      if (!td) return;
      e.preventDefault();
      td.classList.add('dpa-suelta');
    });
    caja.addEventListener('dragleave', function (e) {
      var td = celdaDe(e);
      if (td && !td.contains(e.relatedTarget)) td.classList.remove('dpa-suelta');
    });
    caja.addEventListener('drop', function (e) {
      var td = celdaDe(e), cc = DPA.arrastre;
      if (!td) return;
      e.preventDefault();
      td.classList.remove('dpa-suelta');
      DPA.arrastre = '';
      soltar(cc, td.dataset.piso, td.dataset.ciclo);
    });
    caja.addEventListener('dragend', function () { DPA.arrastre = ''; });
  }

  function botonFam(valor, nombre, cuenta) {
    return '<button type="button" class="dpa-fam' + (DPA.familia === valor ? ' on' : '') + '" data-fam="' + esc(valor) + '">' +
           esc(nombre) + '<span>' + cuenta + '</span></button>';
  }

  // QUÉ CAMBIÓ DESDE LA CORRIDA ANTERIOR (§16.3): los hallazgos nuevos y los resueltos, como dos
  // filtros más. La primera corrida de una obra no tiene con qué compararse.
  function pintarCambios(cambios) {
    if (!cambios) return '';
    return '<div class="dpa-sub dpa-primero">Desde DA-' + cambios.anterior.id + ' · ' + dia(cambios.anterior.creado_el) +
      '</div>' + botonFam(NUEVOS, 'Nuevos', cambios.nuevos) + botonFam(RESUELTOS, 'Resueltos', cambios.resueltos.length) +
      '<div class="dpa-sub">Por familia</div>';
  }

  function pintarFamilias() {
    var fs = familias(DPA.corrida.hallazgos);
    $('dpaFamilias').innerHTML = pintarCambios(DPA.corrida.cambios) + botonFam('', 'Todas', DPA.corrida.hallazgos.length) +
      fs.map(function (f) {
        return botonFam(f.regla, f.nombre, f.n + (f.pendientes < f.n ? ' · ' + (f.n - f.pendientes) + ' revisados' : ''));
      }).join('');
    pintarSueltos();
  }

  function lineaSuelta(h) {
    return '<div class="dpa-suelto"><span class="dpa-g dpa-' + h.gravedad + '">' + esc(h.gravedad) + '</span> ' +
           (h.cc ? '<b>' + esc(h.cc) + '</b> · ' : '') + esc(h.titulo) + '</div>';
  }

  // Los hallazgos del filtro elegido que no tienen ficha: de la obra entera (peso, reclamos)
  // o de CC que ya no están en aSa. Con «Resueltos», todos los resueltos.
  function pintarSueltos() {
    var enFoto = {}, resueltos = DPA.familia === RESUELTOS;
    DPA.corrida.foto.forEach(function (c) { enFoto[c.cc] = 1; });
    var lista = resueltos ? DPA.corrida.cambios.resueltos : DPA.corrida.hallazgos.filter(function (h) {
      return (!h.cc || !enFoto[h.cc]) && coincide(h, DPA.familia);
    });
    $('dpaSueltos').innerHTML = lista.length
      ? '<div class="dpa-sub">' + (resueltos ? 'Resueltos' : 'De la obra') + '</div>' + lista.map(lineaSuelta).join('') : '';
  }

  // ── LA ENTRADA: INDICADORES Y LA LISTA DE AUDITORÍAS ──────────────────────────────
  function estadoRevision(c) {
    if (!c.hallazgos || c.revisados >= c.hallazgos) return ['cerrada', 'Revisada'];
    return c.revisados ? ['en_curso', 'En revisión'] : ['planificada', 'Por revisar'];
  }

  function barraGravedad(c) {
    if (!c.hallazgos) return '<div class="audres" title="Sin hallazgos"></div>';
    return '<div class="audres" title="Alta ' + c.alta + ' · media ' + c.media + ' · aviso ' + c.aviso + '">' +
      ['alta', 'media', 'aviso'].map(function (g) {
        return c[g] ? '<i style="width:' + (c[g] / c.hallazgos * 100).toFixed(1) + '%; background:' + GRAVEDAD[g] + '"></i>' : '';
      }).join('') + '</div>';
  }

  function filaLista(c) {
    var est = estadoRevision(c);
    return '<tr class="fila" data-corrida="' + c.id + '" data-job="' + esc((c.jobs || [])[0]) + '" data-obra="' + esc(c.obra) + '">' +
      '<td class="cc">DA-' + c.id + '</td><td>' + esc(c.obra) + '</td><td>' + fecha(c.creado_el) + '</td>' +
      '<td>' + esc(c.creado_nombre || String(c.creado_por || '').split('@')[0]) + '</td>' +
      '<td class="num">' + num(c.ccs) + '</td><td class="num">' + num(c.kg) + '</td><td class="num">' + c.hallazgos + '</td>' +
      '<td class="num">' + c.revisados + '/' + c.hallazgos + '</td>' +
      '<td><span class="audest ' + est[0] + '">' + est[1] + '</span></td><td>' + barraGravedad(c) + '</td></tr>';
  }

  function pintarLista() {
    var l = DPA.lista, obras = {}, h = 0, pend = 0;
    l.forEach(function (c) { obras[c.obra] = 1; h += c.hallazgos; pend += c.hallazgos - c.revisados; });
    $('dpaKpis').innerHTML = kpi('', l.length, 'Auditorías', '') + kpi('', Object.keys(obras).length, 'Obras auditadas', '') +
      kpi('', h, 'Hallazgos', '') + kpi(pend ? 'urge' : 'listo', pend, 'Por revisar', '');
    $('dpaListaN').textContent = '· ' + l.length;
    $('dpaLista').innerHTML = l.length
      ? '<thead><tr><th>#</th><th>Obra</th><th>Fecha</th><th>Auditó</th><th class="num">CC</th><th class="num">Kg</th>' +
        '<th class="num">Hallazgos</th><th class="num">Revisados</th><th>Estado</th><th>Gravedad</th></tr></thead><tbody>' +
        l.map(filaLista).join('') + '</tbody>'
      : '<tbody><tr><td class="audvacio">Todavía no hay auditorías. Elige una obra arriba y «Auditar».</td></tr></tbody>';
  }

  // Lo que se ve: la lista de entrada o una corrida.
  function pintarVista() {
    var enLista = DPA.vista === 'lista';
    $('dpaListaCaja').style.display = enLista ? '' : 'none';
    $('dpaVolver').style.display = enLista ? 'none' : '';
    $('dpaCorridasTit').style.display = enLista ? 'none' : '';
    $('dpaCorridas').style.display = enLista ? 'none' : '';
    ['dpaExcel', 'dpaPdf'].forEach(function (id) { $(id).style.display = !enLista && DPA.corrida ? '' : 'none'; });
    if (enLista) {
      $('dpaVacio').style.display = 'none';
      $('dpaCuerpo').style.display = 'none';
      pintarLista();
    } else {
      pintarTodo();
    }
    estadoCarga();
  }

  function pintarCorridas() {
    var ops = DPA.corridas.slice(0, 6).map(function (c) { return [String(c.id), fecha(c.creado_el) + ' · ' + c.hallazgos]; });
    chips('dpaCorridas', ops, DPA.corrida ? String(DPA.corrida.id) : '', function (v) { cargarCorrida(v); });
  }

  function pintarTodo() {
    var hay = !!DPA.corrida;
    $('dpaVacio').style.display = hay ? 'none' : '';
    $('dpaCuerpo').style.display = hay ? '' : 'none';
    pintarCorridas();
    if (!hay) { $('dpaKpis').innerHTML = ''; return; }
    pintarKpis();
    pintarEdificio();
    pintarFamilias();
  }

  function chips(id, opciones, actual, alElegir) {
    var caja = $(id);
    caja.innerHTML = opciones.map(function (o) {
      return '<button type="button" data-v="' + esc(o[0]) + '"' + (String(o[0]) === String(actual) ? ' class="on"' : '') + '>' +
             esc(o[1]) + '</button>';
    }).join('');
    caja.querySelectorAll('button').forEach(function (b) {
      b.addEventListener('click', function () { alElegir(b.dataset.v); });
    });
  }

  function estadoCarga() {
    $('dpaAuditar').disabled = !DPA.job || DPA.corriendo;
    $('dpaAuditar').textContent = DPA.corriendo ? 'Auditando…' : 'Auditar';
    $('dpaCarga').textContent = DPA.corriendo ? 'Leyendo aSa: uno o dos minutos'
      : (DPA.corrida ? 'Corrida ' + DPA.corrida.id + ' · ' + fecha(DPA.corrida.creado_el) + ' · ' + nom(DPA.corrida.creado_nombre || DPA.corrida.creado_por) : '');
    $('dpaVacio').textContent = DPA.corriendo ? 'Auditando la obra…' : 'Esta obra no tiene auditorías. «Auditar» corre la primera.';
  }

  // ── LA VENTANA DEL CC ──────────────────────────────────────────────────────────
  var NOMBRE_REGLA = {};
  FAMILIAS.forEach(function (f) { NOMBRE_REGLA[f[0]] = f[1]; });

  function filaHallazgo(h) {
    var quien = h.estado === 'pendiente' ? '' : ' · ' + esc(h.revisado_nombre || h.revisado_por || '') + ' ' + fecha(h.revisado_el);
    var bts = h.estado === 'pendiente'
      ? '<button type="button" class="dpa-bt" data-val="confirmado" data-h="' + h.id + '">Confirmar</button>' +
        '<button type="button" class="dpa-bt" data-val="descartado" data-h="' + h.id + '">Descartar</button>'
      : '<button type="button" class="dpa-bt" data-val="pendiente" data-h="' + h.id + '">Reabrir</button>';
    return '<div class="dpa-hall"><span class="dpa-g dpa-' + h.gravedad + '">' + esc(h.gravedad) + '</span>' +
           (h.nuevo ? '<span class="dpa-g dpa-nuevo">nuevo</span>' : '') +
           '<div class="dpa-hall__txt"><b>' + esc(NOMBRE_REGLA[h.regla] || h.regla) + '</b> ' + esc(h.titulo) +
           (h.kg ? ' · ' + num(h.kg) + ' kg' : '') +
           '<div class="dpa-quien">' + (h.estado === 'pendiente' ? 'Por revisar' : esc(h.estado)) + quien + '</div></div>' +
           '<div class="dpa-acc">' + bts + '</div></div>';
  }

  function dibujo(b) {
    if (!global.audCeldaFigura || !global.audBarraNormalizada) return '';
    return global.audCeldaFigura(global.audBarraNormalizada({ figura: b.figura, diam: b.diam, dims: b.dims || {}, eje: b.eje,
                                                              angulos: b.angulos || [], largo: b.largo }, 'asa'), true);
  }

  var MARCA = { ok: '', mayusculas: 'Mal escrita', fuera: 'Fuera del modelo', vacia: 'Sin marca' };

  // La barra para la hoja estándar: lados en cm, sin columnas de ángulos (el dibujo ya dice la forma).
  function barraHoja(b) {
    var cm = {};
    Object.keys(b.dims || {}).forEach(function (L) { cm[L] = Number(b.dims[L]) / 10; });
    return { marca: b.marca || '', notas: b.notas || '', diam: parseFloat(b.diam) || null, figura: b.figura || 'Recta',
             render: dibujo(b), lados: cm, angulos: [], largo: (Number(b.largo) || 0) / 10, cant: b.cant, peso: b.kg };
  }

  function filaBarra(b, desorden) {
    var obs = [MARCA[b.marca_estado], desorden[b.eje_id] ? 'Elemento fuera de orden: ' + desorden[b.eje_id] : '']
      .filter(Boolean).join(' · ');
    return { attrs: obs ? ' class="dpa-obs"' : '', elemento: b.eje_id || '', barra: barraHoja(b),
             propias: [esc(obs)], texto: esc(b.ubicacion || '') };
  }

  function pintarBarras(lista, hs) {
    var desorden = {};
    hs.filter(function (h) { return h.regla === 'N2'; }).forEach(function (h) {
      (h.detalle.desorden || []).forEach(function (d) { desorden[d[0]] = d[1]; });
    });
    if (!lista.length) return '<div class="dpa-vacio">Sin barras en aSa.</div>';
    return global.HojaBarras.tabla({ accion: null, propias: [{ titulo: 'Observación', ancho: 200 }],
                                     texto: { titulo: 'Dónde va' }, filas: lista.map(function (b) { return filaBarra(b, desorden); }) });
  }

  function pintarModal() {
    var m = DPA.modal, c = m.c, hs = porCc(DPA.corrida.hallazgos)[c.cc] || [];
    $('dpaModalTit').innerHTML = '<b>' + esc(c.cc) + '</b> · ' + esc(c.descr);
    $('dpaModalSub').textContent = [(ESTADO_NOMBRE[c.estado] || c.estado) + (c.reciente ? ' (últimas 3 semanas)' : ''),
                                    c.planta ? 'planta: ' + c.planta : '', nom(c.cubicador), num(c.kg) + ' kg',
                                    'creado ' + dia(c.fecha), c.fab ? 'fabricación ' + dia(c.fab) : '', despacho(c)].filter(Boolean).join(' · ');
    $('dpaModalMov').innerHTML = lineaReubicado(c);
    chips('dpaModalTabs', [['hall', 'Hallazgos (' + hs.length + ')'], ['barras', 'Barras']], m.tab, function (v) {
      m.tab = v; pintarModal(); if (v === 'barras' && !m.barras) cargarBarras(); });
    if (m.tab === 'hall') {
      $('dpaModalCuerpo').innerHTML = (hs.length ? hs.map(filaHallazgo).join('') : '<div class="dpa-vacio">Sin hallazgos.</div>') +
        resueltosDe(c.cc, DPA.corrida.cambios);
    } else {
      $('dpaModalCuerpo').innerHTML = m.barras ? '<div class="dpa-hoja">' + pintarBarras(m.barras, hs) + '</div>'
        : '<div class="dpa-vacio">Leyendo ' + esc(c.cc) + ' en aSa…</div>';
    }
  }

  // El CC reubicado a mano: dónde está, qué dice su nombre, quién lo movió, y cómo devolverlo.
  function lineaReubicado(c) {
    var r = c.reubicado;
    if (!r) return '';
    return '<span class="dpa-est dpa-est--mov">Reubicado</span> En ' + esc(lugar(filaPiso(c), c.ciclo)) + ' · el nombre dice ' +
      esc(lugarNombre(r)) + ' · ' + esc(r.nombre || String(r.por || '').split('@')[0]) + ' ' + dia(r.el) +
      ' <button type="button" class="dpa-bt" data-volver="' + esc(c.cc) + '">Volver a su lugar</button>';
  }

  // Lo del CC que estaba en la corrida anterior y ya no está.
  function resueltosDe(cc, cambios) {
    var l = ((cambios && cambios.resueltos) || []).filter(function (h) { return h.cc === cc; });
    return l.length ? '<div class="dpa-sub">Resueltos desde DA-' + cambios.anterior.id + '</div>' + l.map(lineaSuelta).join('') : '';
  }

  // Excel e informe de cierre: con fetch y no con un enlace, porque el token va en la cabecera.
  async function descargar(tipo) {
    if (!DPA.corrida) return;
    var res = await fetch(global.apiUrl('/deep-audit/corridas/' + DPA.corrida.id + '/' + tipo), { headers: global.authHeaders() });
    if (!res.ok) { aviso(tipo === 'pdf' ? 'No se pudo generar el informe.' : 'No se pudo generar el Excel.'); return; }
    var url = URL.createObjectURL(await res.blob());
    if (tipo === 'pdf') { global.open(url, '_blank'); return; }
    var a = document.createElement('a'), m = /filename\*=UTF-8''([^;]+)/.exec(res.headers.get('Content-Disposition') || '');
    a.href = url;
    a.download = m ? decodeURIComponent(m[1]) : 'Deep Audit DA-' + DPA.corrida.id + '.xlsx';
    document.body.appendChild(a);
    a.click();
    a.remove();
  }

  // Lo que aSa dice del despacho: con remito, la fecha y los remitos; sin remito, lo programado.
  function despacho(c) {
    if (c.envio) return 'despachado ' + dia(c.envio) + ((c.remitos || []).length ? ' (' + c.remitos.join(', ') + ')' : '');
    return c.envio_plan ? 'despacho programado ' + dia(c.envio_plan) : '';
  }

  function abrirCc(cc) {
    var c = DPA.corrida.foto.filter(function (x) { return x.cc === cc; })[0];
    if (!c) return;
    DPA.modal = { c: c, tab: 'hall', barras: null };
    $('dpaModal').style.display = '';
    pintarModal();
  }

  async function cargarBarras() {
    var cc = DPA.modal.c.cc, d = await global.apiGet('/deep-audit/cc/' + encodeURIComponent(cc) + '/barras');
    if (!DPA.modal || DPA.modal.c.cc !== cc) return;
    DPA.modal.barras = (d && d.barras) || [];
    pintarModal();
  }

  async function validar(id, estado) {
    var r = await global.apiPostJson('/deep-audit/hallazgos/' + id, { estado: estado });
    if (!r || r.detail) { aviso((r && r.detail) || 'No se pudo guardar.'); return; }
    ok(estado === 'pendiente' ? 'Hallazgo reabierto' : 'Hallazgo ' + estado);
    await cargarCorrida(DPA.corrida.id);
    if (DPA.modal) pintarModal();
  }

  // ── DATOS ──────────────────────────────────────────────────────────────────────
  async function cargarObras() {
    if (!DPA.obras) {
      var d = await global.apiGet('/deep-audit/obras');
      DPA.obras = (d && d.obras) || [];
    }
    if (!DPA.cb && global.Combobox) {
      DPA.cb = global.Combobox.crear($('dpaObra'), {
        placeholder: 'Buscar obra',
        items: function () { return DPA.obras.map(function (o) { return { id: o.id, label: o.nombre, sub: o.cliente }; }); },
        onSelect: function (it) { if (it) elegirObra(it); }
      });
    }
  }

  async function cargarLista() {
    var d = await global.apiGet('/deep-audit/corridas');
    DPA.lista = (d && d.corridas) || [];
    DPA.corriendo = !!(d && d.corriendo);
    pintarVista();
    if (DPA.corriendo) sondear();
  }

  function elegirObra(it) {
    DPA.job = it.id;
    DPA.obra = it.label;
    DPA.corrida = null;
    DPA.familia = '';
    DPA.vista = 'corrida';
    cargarCorridas();
  }

  // Una fila de la lista: esa corrida, con su obra puesta en el campo.
  function abrirCorrida(id, job, obra) {
    DPA.job = job;
    DPA.obra = obra || '';
    DPA.familia = '';
    DPA.vista = 'corrida';
    if (DPA.cb) DPA.cb.setValor({ id: job, label: DPA.obra });
    cargarCorridas(Number(id));
  }

  function volver() {
    DPA.vista = 'lista';
    DPA.corrida = null;
    DPA.job = '';
    if (DPA.cb) DPA.cb.limpiar();
    cargarLista();
  }

  // Las corridas de la obra; abre la pedida o, si no, la más nueva.
  async function cargarCorridas(pedida) {
    var d = await global.apiGet('/deep-audit/corridas?job=' + encodeURIComponent(DPA.job));
    DPA.corridas = (d && d.corridas) || [];
    DPA.corriendo = !!(d && d.corriendo);
    var id = pedida || (DPA.corridas[0] && DPA.corridas[0].id);
    if (id && (!DPA.corrida || DPA.corrida.id !== id)) await cargarCorrida(id);
    else pintarVista();
    if (DPA.corriendo) sondear();
  }

  async function cargarCorrida(id) {
    var d = await global.apiGet('/deep-audit/corridas/' + id);
    if (!d) { aviso('No se pudo cargar la corrida.'); return; }
    DPA.corrida = d;
    // Nuevos y Resueltos son de una corrida con anterior: otra corrida sin ella vuelve a Todas.
    if (!d.cambios && DPA.familia.charAt(0) === '+') DPA.familia = '';
    pintarVista();
  }

  // Mientras audita, la lista de corridas se vuelve a pedir hasta que aparece la nueva.
  function sondear() {
    if (DPA.sondeo) return;
    DPA.sondeo = setTimeout(function () {
      DPA.sondeo = null;
      if (DPA.vista === 'lista') cargarLista(); else cargarCorridas();
    }, 10000);
  }

  async function auditar() {
    var r = await global.apiPostJson('/deep-audit/auditar', { job: DPA.job });
    if (!r || r.detail) { aviso((r && r.detail) || 'No se pudo lanzar la auditoría.'); return; }
    if (!r.lanzada) { aviso(r.motivo || 'Ya hay una auditoría corriendo.'); return; }
    DPA.corriendo = true;
    estadoCarga();
    sondear();
  }

  // ── EVENTOS ────────────────────────────────────────────────────────────────────
  function clic(e) {
    var f = e.target.closest('[data-cc],[data-fam],[data-h],[data-corrida],[data-volver]');
    if (!f) return;
    ocultarTip();
    if (f.dataset.volver) { volverALugar(f.dataset.volver); return; }
    if (f.dataset.corrida) { abrirCorrida(f.dataset.corrida, f.dataset.job, f.dataset.obra); return; }
    if (f.dataset.h) { validar(f.dataset.h, f.dataset.val); return; }
    if (f.dataset.fam != null && !f.dataset.cc) { DPA.familia = f.dataset.fam; pintarEdificio(); pintarFamilias(); return; }
    abrirCc(f.dataset.cc);
  }

  function cerrarModal() { $('dpaModal').style.display = 'none'; DPA.modal = null; }

  function enganchar() {
    $('audSubDeep').addEventListener('click', clic);
    $('dpaAuditar').addEventListener('click', auditar);
    $('dpaVolver').addEventListener('click', volver);
    $('dpaExcel').addEventListener('click', function () { descargar('excel'); });
    $('dpaPdf').addEventListener('click', function () { descargar('pdf'); });
    $('dpaCerrar').addEventListener('click', cerrarModal);
    $('dpaMover').addEventListener('click', function () { DPA.mover = !DPA.mover; pintarEdificio(); });
    var caja = $('dpaCuerpo');
    engancharArrastre(caja);
    caja.addEventListener('mouseover', function (e) {
      var f = e.target.closest('.dpa-ficha[data-cc], .dpa-fuera tr[data-cc]');
      if (f) mostrarTip(f); else ocultarTip();
    });
    caja.addEventListener('mouseleave', ocultarTip);
    caja.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' && e.target.matches && e.target.matches('div.dpa-ficha')) abrirCc(e.target.dataset.cc);
    });
    var m = $('dpaModal'), desde = null;
    m.addEventListener('mousedown', function (e) { desde = e.target; });
    m.addEventListener('click', function (e) { if (e.target === m && desde === m) cerrarModal(); });
  }

  global.loadDeepAudit = async function () {
    if (!$('audSubDeep')) return;
    if (!_listo) { _listo = true; enganchar(); }
    estadoCarga();
    await cargarObras();
    if (DPA.vista === 'corrida' && DPA.job) cargarCorridas(DPA.corrida && DPA.corrida.id);
    else cargarLista();
  };

  global.__deepAuditTest = { DPA: DPA, filaPiso: filaPiso, enGrilla: enGrilla, cmpPiso: cmpPiso, cmpCiclo: cmpCiclo,
                             edificio: edificio, porCc: porCc, peor: peor, familias: familias, colorDe: colorDe,
                             colorCubicador: colorCubicador, ficha: ficha, filaHallazgo: filaHallazgo, filaBarra: filaBarra,
                             ESTADO: ESTADO, GRAVEDAD: GRAVEDAD, cargarCorridas: cargarCorridas, abrirCc: abrirCc,
                             filaLista: filaLista, estadoRevision: estadoRevision, barraGravedad: barraGravedad,
                             grupoFuera: grupoFuera, listaFuera: listaFuera, despacho: despacho,
                             coincide: coincide, apagada: apagada, pintarCambios: pintarCambios, resueltosDe: resueltosDe,
                             estadoTxt: estadoTxt, tarjeta: tarjeta, destino: destino, lugar: lugar, lineaReubicado: lineaReubicado,
                             filaFuera: filaFuera, normal: normal, filaMas: filaMas, filaEdificio: filaEdificio };
})(window);
