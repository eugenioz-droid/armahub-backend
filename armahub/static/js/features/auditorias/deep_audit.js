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
//
// EL EDIFICIO ES EL EDIFICIO DE OBRA, EL COMPONENTE COMÚN (shared/edificio_obra.js, global.EdificioObra), el mismo
// del Estado de obra de la caluga Obras. Acá va lo de la auditoría sobre él: «Color por», el filtro que apaga fichas,
// la marca de hallazgos, «Reubicar» y la ventana de cada CC.
(function (global) {
  'use strict';

  var E = global.EdificioObra;
  var esc = E.esc, num = E.num, nom = E.nom, dia = E.dia, FUND = E.FUND, filaPiso = E.filaPiso, lugar = E.lugar,
      lugarNombre = E.lugarNombre;
  var FAMILIAS = [['N1', 'Nombres'], ['N2', 'Marcas'], ['D1', 'Duplicados'], ['D2', 'Doble pedido'],
                  ['E1', 'Open estancados'], ['E2', 'Cambios tras confirmar'], ['E3', 'Borrados de aSa'],
                  ['O1', 'Despacho fuera de secuencia'],
                  ['F1', 'Figuras'], ['K1', 'Peso fuera de rango'], ['R1', 'Reprocesos'], ['Q1', 'Reclamos'],
                  ['C1', 'Cubicación']];
  // «Qué cambió desde la corrida anterior» (§16.3): dos filtros más, al lado de las familias.
  var NUEVOS = '+nuevos', RESUELTOS = '+resueltos';
  var GRAVEDAD = { alta: '#DC2626', media: '#D97706', aviso: '#687582', ninguno: '#D9DDE3' };
  var COLORES = [['estado', 'Estado'], ['cubicador', 'Cubicador'], ['hallazgos', 'Hallazgos']];
  var DPA = { obras: null, cb: null, job: '', obra: '', corridas: [], corrida: null, color: 'estado', familia: '',
              corriendo: false, sondeo: null, modal: null, lista: [], vista: 'lista', mover: false, arrastre: '' };
  var _listo = false;

  function $(id) { return document.getElementById(id); }
  function dos(n) { return ('0' + n).slice(-2); }
  function fecha(iso) {
    var d = new Date(iso || '');
    if (isNaN(d)) return '';
    return dos(d.getDate()) + '-' + dos(d.getMonth() + 1) + ' ' + dos(d.getHours()) + ':' + dos(d.getMinutes());
  }
  function aviso(m) { if (global.showToast) global.showToast(m, 'error'); }
  function ok(m) { if (global.showToast) global.showToast(m, 'success'); }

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

  // El color de una ficha según «Color por» (el de cada cubicador, E.colorCubicador: lo comparte el Estado de obra).
  function colorDe(c, modo, hs, cubs) {
    if (modo === 'cubicador') return cubs[E.cubicadorDe(c)];
    if (modo === 'hallazgos') return GRAVEDAD[peor(hs)];
    return E.colorEstado(c);
  }

  function leyenda(modo, cubs) {
    return E.leyenda(modo === 'cubicador' ? E.paresCubicador(cubs)
      : modo === 'hallazgos' ? [[GRAVEDAD.alta, 'Alta'], [GRAVEDAD.media, 'Media'], [GRAVEDAD.aviso, 'Aviso'], [GRAVEDAD.ninguno, 'Sin hallazgos']]
      : E.paresEstado());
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

  // LO DE LA AUDITORÍA SOBRE EL EDIFICIO DE OBRA (el componente común): el color según «Color por», el filtro que apaga las fichas,
  // la marca de hallazgos, «Reubicar» y la ficha como botón que abre la ventana del CC.
  function marcaHallazgos(lista) {
    return lista.length ? '<span class="dpa-n dpa-' + peor(lista) + '">⚠ ' + lista.length + '</span>' : '';
  }

  function opciones(hs, cubs) {
    return { abre: true, mover: DPA.mover, fuerte: DPA.color === 'cubicador',
             color: function (c) { return colorDe(c, DPA.color, hs[c.cc] || [], cubs); },
             apagada: function (c) { return apagada(c, hs[c.cc] || [], DPA.familia, DPA.corrida.cambios); },
             marca: function (c) { return marcaHallazgos(hs[c.cc] || []); } };
  }

  function ficha(c, hs, cubs) { return E.ficha(c, opciones(hs, cubs)); }
  function filaEdificio(p, e, hs, cubs) { return E.filaEdificio(p, e, opciones(hs, cubs)); }
  function filaFuera(c, hs) { return E.filaFuera(c, opciones(hs, {})); }
  function listaFuera(fuera, hs) { return E.listaFuera(fuera, opciones(hs, {})); }

  function pintarEdificio() {
    var foto = DPA.corrida.foto, e = E.armar(foto), hs = porCc(DPA.corrida.hallazgos), cubs = E.colorCubicador(foto);
    $('dpaMapa').innerHTML = E.mapa(e, opciones(hs, cubs));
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

  // ── EL DETALLE AL PASAR EL MOUSE (7-dic): el del edificio, más los hallazgos ──────
  function ccDe(cc) { return DPA.corrida.foto.filter(function (x) { return x.cc === cc; })[0]; }

  function hallazgosTip(lista) {
    if (!lista.length) return 'Sin hallazgos';
    var pend = lista.filter(function (h) { return h.estado === 'pendiente'; }).length;
    return lista.length + ' · ' + pend + ' por revisar';
  }

  function tarjeta(c, lista) {
    return E.tarjeta(c, { detalle: function () { return [['Hallazgos', hallazgosTip(lista)]]; } });
  }

  // Lo que dice el detalle del CC bajo el mouse; nada mientras se arrastra una ficha.
  function detalleDe(cc) {
    var c = !DPA.arrastre && DPA.corrida && ccDe(cc);
    return c ? tarjeta(c, porCc(DPA.corrida.hallazgos)[c.cc] || []) : '';
  }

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
      E.ocultarTip();
    });
    caja.addEventListener('dragover', function (e) {
      var td = celdaDe(e);
      if (!td) return;
      e.preventDefault();
      td.classList.add('edo-suelta');
    });
    caja.addEventListener('dragleave', function (e) {
      var td = celdaDe(e);
      if (td && !td.contains(e.relatedTarget)) td.classList.remove('edo-suelta');
    });
    caja.addEventListener('drop', function (e) {
      var td = celdaDe(e), cc = DPA.arrastre;
      if (!td) return;
      e.preventDefault();
      td.classList.remove('edo-suelta');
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
    $('dpaModalSub').textContent = [(E.ESTADO_NOMBRE[c.estado] || c.estado) + (c.reciente ? ' (últimas 3 semanas)' : ''),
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
    return '<span class="edo-est edo-est--mov">Reubicado</span> En ' + esc(lugar(filaPiso(c), c.ciclo)) + ' · el nombre dice ' +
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
    E.ocultarTip();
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
    E.detalleAlPasar(caja, detalleDe);
    caja.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' && e.target.matches && e.target.matches('div.edo-ficha')) abrirCc(e.target.dataset.cc);
    });
    var m = $('dpaModal'), desde = null;
    m.addEventListener('mousedown', function (e) { desde = e.target; });
    m.addEventListener('click', function (e) { if (e.target === m && desde === m) cerrarModal(); });
  }

  global.loadDeepAudit = async function () {
    if (!$('audSubDeep')) return;
    if (!_listo) { _listo = true; enganchar(); }
    // Los nombres de los cubicadores (jrodriguez → J Rodriguez); si llegan con la corrida ya pintada, se repinta.
    if (global.cargarNomCub) global.cargarNomCub().then(function () { if (DPA.vista === 'corrida' && DPA.corrida) pintarEdificio(); });
    estadoCarga();
    await cargarObras();
    if (DPA.vista === 'corrida' && DPA.job) cargarCorridas(DPA.corrida && DPA.corrida.id);
    else cargarLista();
  };

  global.__deepAuditTest = { DPA: DPA, filaPiso: filaPiso, enGrilla: E.enGrilla, cmpPiso: E.cmpPiso, cmpCiclo: E.cmpCiclo,
                             edificio: E.armar, porCc: porCc, peor: peor, familias: familias, colorDe: colorDe,
                             colorCubicador: E.colorCubicador, ficha: ficha, filaHallazgo: filaHallazgo, filaBarra: filaBarra,
                             ESTADO: E.ESTADO, GRAVEDAD: GRAVEDAD, cargarCorridas: cargarCorridas, abrirCc: abrirCc,
                             filaLista: filaLista, estadoRevision: estadoRevision, barraGravedad: barraGravedad,
                             grupoFuera: E.grupoFuera, listaFuera: listaFuera, despacho: despacho,
                             coincide: coincide, apagada: apagada, pintarCambios: pintarCambios, resueltosDe: resueltosDe,
                             estadoTxt: E.estadoTxt, tarjeta: tarjeta, destino: destino, lugar: lugar, lineaReubicado: lineaReubicado,
                             filaFuera: filaFuera, normal: normal, filaMas: E.filaMas, filaEdificio: filaEdificio };
})(window);
