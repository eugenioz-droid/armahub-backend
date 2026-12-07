/* obras_registro/ficha.js — la ventana de una obra de la caluga Obras (SPECS §5). Su primera pestaña es el ESTADO DE
 * OBRA (7-dic; antes «Resumen»): 4 tarjetas (Obra, Cubicación, Producción en aSa y Gestión, 4-dic) y debajo el
 * Edificio de obra (componente común, shared/edificio_obra.js), de aSa en vivo y sin hallazgos. Después, lo que
 * se va habilitando (hoy el Protocolo de cubicación, protocolo.js; después control documental).
 *
 *   GET  /obras/registro/{asa}            estado global, aSa por estado (también el gemelo «- BARRAS»), obras de
 *                                         ArmaHub, próxima entrega y último despacho
 *   GET  /obras/registro/{asa}/edificio   los CC de la obra y de su «- BARRAS», cada uno en su piso y ciclo
 *   POST /obras/registro/quitar           {asa} (administración): sale de Obras; no borra nada más
 */
(function (global) {
  'use strict';
  var A = global.Obr;
  var est = A.est, esc = A.esc, entero = A.entero, poner = A.poner, ton = A.ton;

  var FUENTES = [['armascanner', 'ArmaScanner'], ['armadetailer', 'A Detailer'], ['despieces', 'Despieces'],
                 ['despieces_3d', 'Despieces 3D']];
  // Los estados de un pedido en aSa, tal cual (usuario 4-dic), con su color (DESIGN_RULES: estado = etiqueta).
  var ESTADO_ASA = {
    Open: 'arm-tag', Processed: 'arm-tag arm-tag--warning', Shipped: 'arm-tag arm-tag--success',
    Incomplete: 'arm-tag arm-tag--danger'
  };

  function pct(kg, total) { return total > 0 ? Math.round(100 * kg / total) + ' %' : ''; }

  function filaKg(nombre, kg, total, clase) {
    return '<tr' + (clase ? ' class="' + clase + '"' : '') + '><td>' + esc(nombre) + '</td>' +
      '<td class="num">' + ton(kg) + '</td><td class="num obr-linea">' + pct(kg, total) + '</td></tr>';
  }

  // Por herramienta: lo de ArmaHub, lo que se ingresó directo en aSa y el total en aSa.
  function tablaFuentes(r) {
    var filas = FUENTES.map(function (f) { return filaKg(f[1], r.fuentes[f[0]], r.asa); });
    if (r.fuentes.otros > 0) filas.push(filaKg('Otros', r.fuentes.otros, r.asa));
    filas.push(filaKg('Total ArmaHub', r.armahub, r.asa, 'obr-subtotal'));
    filas.push(filaKg('Solo aSa', r.solo_asa, r.asa));
    filas.push(filaKg('Total en aSa', r.asa, r.asa, 'obr-subtotal'));
    if (r.por_pasar > 0) filas.push(filaKg('Por pasar a aSa', r.por_pasar, r.asa, 'obr-aviso'));
    A.el('obrFuentes').innerHTML = filas.join('');
  }

  // En aSa por estado: la obra y su gemelo «- BARRAS», lado a lado.
  function tablaAsa(o) {
    var obra = {}, barras = {};
    o.asa_por_estado.forEach(function (e) { obra[e.estado] = e; });
    o.barras_por_estado.forEach(function (e) { barras[e.estado] = e; });
    var filas = Object.keys(ESTADO_ASA).filter(function (k) { return obra[k] || barras[k]; }).map(function (k) {
      var a = obra[k] || { kg: 0, pedidos: 0 }, b = barras[k] || { kg: 0, pedidos: 0 };
      return '<tr><td><span class="' + ESTADO_ASA[k] + '">' + k + '</span></td>' +
        '<td class="num">' + entero(a.pedidos) + '</td><td class="num">' + ton(a.kg) + '</td>' +
        '<td class="num">' + entero(b.pedidos) + '</td><td class="num">' + ton(b.kg) + '</td></tr>';
    });
    A.el('obrAsaEstados').innerHTML = filas.join('');
    A.el('obrAsaEstadosVacio').style.display = filas.length ? 'none' : '';
    var e = o.entregas || {};
    poner('obrFiProxima', A.fecha(e.proxima) || '—');
    poner('obrFiUltimo', A.fecha(e.ultimo_despacho) || '—');
  }

  // La tarjeta Obra: el estado de la obra en aSa (tal cual), quién la agregó, su gemelo «- BARRAS» y las obras de ArmaHub
  // que suman en este trabajo de aSa (San Pablo son tres).
  function tarjetaResumen(o) {
    poner('obrFiEstado', o.estado_asa || '—');
    poner('obrFiAgregada', [A.quien(o.agregada_por), A.fecha(o.agregada_el)].filter(Boolean).join(' · ') || '—');
    poner('obrAsaBarrasCod', 'aSa ' + o.gemelo_barras);
    A.el('obrObrasAhLista').innerHTML = o.obras_armahub.length ? o.obras_armahub.map(function (x) {
      return '<tr><td>' + esc(x.nombre) + '</td><td class="num">' + ton(x.kg) + '</td></tr>';
    }).join('') : '<tr><td class="obr-linea" colspan="2">Sin obras de ArmaHub.</td></tr>';
  }

  // Gestión: el protocolo, igual que en la lista (lo mantiene al día protocolo.js).
  function tarjetaGestion() {
    if (est.ficha) A.el('obrFiProtocolo').innerHTML = A.celdaProtocolo(est.protocolos[est.ficha.id]);
  }

  // ── EL EDIFICIO (7-dic) ── [Usuario: «una matriz con tejas y con sus estados… como se ven en la auditoría… acá no
  // queremos ver hallazgos ni errores, pero sí el desglose de los CC, sus estados»] El Edificio de obra, como en Deep
  // Audit pero sin sus opciones: color por estado, sin hallazgos, sin «Reubicar» y sin ventana del CC; el detalle al pasar el mouse.
  // «Color: Estado · Cubicador» (usuario: «reflejar de alguna forma qué cubicador cubicó qué cosa»); por omisión, Estado.
  var AVISO_EDIFICIO = { cargando: 'Leyendo aSa…', error: 'No se pudo leer aSa.', sin_respuesta: 'aSa no responde.' };
  // EL TIEMPO MÁXIMO (7-dic, cuarta tanda): la primera vez después de un despliegue quedó más de 9 minutos en
  // «Leyendo aSa…». A los 60 s se deja de esperar: «aSa no responde.» y «Reintentar». El servidor corta a los 90 s
  // (edificio_obra.LIMITE_EDIFICIO); si lo leído llega entre medio, queda guardado y «Reintentar» lo trae al tiro.
  var ESPERA_EDIFICIO_MS = 60000;

  // El color de las fichas y su leyenda, según «Color»: el de cada cubicador sale del componente, como en Deep Audit.
  function colorEdificio(foto) {
    var E = global.EdificioObra;
    if (est.colorEdificio !== 'cubicador') return { op: {}, pares: E.paresEstado() };
    var cubs = E.colorCubicador(foto);
    return { op: { color: function (c) { return cubs[E.cubicadorDe(c)]; }, fuerte: true }, pares: E.paresCubicador(cubs),
             cubs: cubs };
  }

  function pintarBarraEdificio(foto, pares, cortado) {
    A.el('obrEdificioLeyenda').innerHTML = foto.length ? global.EdificioObra.leyenda(pares) : '';
    A.el('obrEdificioColor').style.display = foto.length ? '' : 'none';
    A.el('obrEdificioColor').querySelectorAll('[data-color]').forEach(function (b) {
      b.classList.toggle('is-on', b.dataset.color === est.colorEdificio);
    });
    A.el('obrEdificioCortado').style.display = cortado ? '' : 'none';
  }

  function pintarEdificio() {
    var E = global.EdificioObra, d = est.edificio || {}, foto = d.foto || [], e = E.armar(foto), color = colorEdificio(foto);
    var aviso = AVISO_EDIFICIO[est.edificioLeido] || (foto.length ? '' : 'Sin pedidos en aSa.');
    A.el('obrEdificio').innerHTML = e.pisos.length ? E.mapa(e, color.op) : '';
    A.el('obrEdificioCubicadores').innerHTML = E.listaCubicadores(d.cubicadores || [], color.cubs);
    A.el('obrEdificioFuera').innerHTML = E.listaFuera(e.fuera, {});
    pintarBarraEdificio(foto, color.pares, d.cortado);
    poner('obrEdificioAviso', aviso);
    A.el('obrEdificioVacio').style.display = aviso ? '' : 'none';
    var fallo = est.edificioLeido === 'error' || est.edificioLeido === 'sin_respuesta';
    A.el('obrEdificioReintentar').style.display = fallo ? '' : 'none';
  }

  // Los nombres de los cubicadores, los de toda ArmaHub (shared/cubicadores.js: jrodriguez → J Rodriguez); si llegan
  // después que el edificio, se vuelve a pintar.
  function cargarNombres(asa) {
    if (!global.cargarNomCub) return;
    global.cargarNomCub().then(function () { if (est.obra === asa && est.edificioLeido === 'listo') pintarEdificio(); });
  }

  // Cada lectura lleva su número: lo que llega de una lectura anterior (o de otra obra) no pisa a la última.
  var lecturaEdificio = 0;

  async function cargarEdificio(asa) {
    var esta = ++lecturaEdificio;
    est.edificio = null;
    est.edificioLeido = 'cargando';
    pintarEdificio();
    cargarNombres(asa);
    var reloj = setTimeout(function () {
      if (esta !== lecturaEdificio || est.edificioLeido !== 'cargando') return;
      est.edificioLeido = 'sin_respuesta';
      pintarEdificio();
    }, ESPERA_EDIFICIO_MS);
    var d = await global.apiGet('/obras/registro/' + encodeURIComponent(asa) + '/edificio')
      .catch(function () { return null; });
    clearTimeout(reloj);
    if (est.obra !== asa || esta !== lecturaEdificio) return;
    if (!d && est.edificioLeido === 'sin_respuesta') return;   // ya dice «aSa no responde.»
    est.edificio = d;
    est.edificioLeido = d ? 'listo' : 'error';
    pintarEdificio();
  }

  function detalleCc(cc) {
    var c = ((est.edificio && est.edificio.foto) || []).filter(function (x) { return x.cc === cc; })[0];
    return c ? global.EdificioObra.tarjeta(c, {}) : '';
  }

  function pintarFicha() {
    var o = est.ficha, r = o.resumen;
    poner('obrObraTitulo', o.nombre);
    poner('obrObraDatos', [o.cliente, 'aSa ' + o.asa].filter(Boolean).join(' · '));
    poner('obrFiAsa', ton(r.asa));
    poner('obrFiSolo', ton(r.solo_asa));
    poner('obrFiPct', r.pct_armahub == null ? '—' : entero(r.pct_armahub) + ' %');
    poner('obrFiBarras', ton(r.barras));
    A.el('obrObraQuitar').style.display = est.admin ? '' : 'none';
    tarjetaResumen(o);
    tablaFuentes(r);
    tablaAsa(o);
    tarjetaGestion();
  }

  function elegirSeccion(sec) {
    est.sec = sec;
    A.el('obrObraTabs').querySelectorAll('.arm-tab').forEach(function (b) {
      b.classList.toggle('is-active', b.getAttribute('data-sec') === sec);
    });
    A.el('obrObraModal').querySelectorAll('.obr-sec').forEach(function (s) {
      s.style.display = s.getAttribute('data-sec') === sec ? '' : 'none';
    });
    // El protocolo se lee al abrir su pestaña (cuelga de la obra de ArmaHub: est.ficha.id).
    if (sec === 'protocolo' && est.ficha && A.protocolo.obra() !== est.ficha.id) A.protocolo.cargar(est.ficha.id);
    if (sec === 'estado') tarjetaGestion();
  }

  // Los resúmenes salen de la base y el edificio de aSa en vivo (tarda más): se piden a la vez.
  async function abrirObra(asa) {
    est.obra = asa;
    est.ficha = null;
    A.protocolo.olvidar();
    poner('obrObraTitulo', 'Cargando…');
    poner('obrObraDatos', '');
    elegirSeccion('estado');
    global.showModal('obrObraModal');
    cargarEdificio(asa);
    var d = await global.apiGet('/obras/registro/' + encodeURIComponent(asa));
    if (est.obra !== asa) return;
    if (!d) { cerrarObra(); return; }
    est.ficha = d;
    pintarFicha();
  }

  // Con respuestas del protocolo sin guardar, se pregunta antes de cerrar.
  function cerrarObra() {
    if (!A.protocolo.salir()) return;
    global.hideModal('obrObraModal');
    global.EdificioObra.ocultarTip();
    est.obra = null;
    est.ficha = null;
    A.pintarObras();   // la columna Protocolo, al día
  }

  async function quitarObra() {
    var o = est.ficha;
    if (!o || !global.confirm('¿Quitar «' + o.nombre + '» de Obras?\n\nNo se borra nada: su protocolo y sus barras ' +
                              'quedan, y vuelve con todo si se agrega de nuevo.')) return;
    if (!(await A.enviar('/obras/registro/quitar', { asa: o.asa }))) return;
    global.showToast('Obra quitada de Obras.', 'success');
    A.protocolo.olvidar();
    global.hideModal('obrObraModal');
    est.obra = null;
    est.ficha = null;
    A.olvidarAsa();   // vuelve a «Agregar»
    await A.cargarObras();
  }

  function prepararFicha() {
    A.el('obrObraCerrar').addEventListener('click', cerrarObra);
    A.el('obrObraQuitar').addEventListener('click', quitarObra);
    A.el('obrFiVerProtocolo').addEventListener('click', function () { elegirSeccion('protocolo'); });
    A.el('obrEdificioReintentar').addEventListener('click', function () { if (est.obra) cargarEdificio(est.obra); });
    A.el('obrEdificioColor').addEventListener('click', function (ev) {
      var b = ev.target.closest('[data-color]');
      if (b) { est.colorEdificio = b.dataset.color; pintarEdificio(); }
    });
    global.EdificioObra.detalleAlPasar(A.el('obrEdificioCaja'), detalleCc);
    A.el('obrObraModal').addEventListener('click', function (ev) { if (ev.target === this) cerrarObra(); });
    A.el('obrObraTabs').addEventListener('click', function (ev) {
      var b = ev.target.closest('.arm-tab');
      if (b) elegirSeccion(b.getAttribute('data-sec'));
    });
  }

  A.abrirObra = abrirObra;
  A.cerrarObra = cerrarObra;
  A.prepararFicha = prepararFicha;
})(window);
