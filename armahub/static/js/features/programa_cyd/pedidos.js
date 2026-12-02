// PROGRAMA C&D › PEDIDOS (2-dic, SPECS §18.4) — darle fecha a un pedido nuevo y el registro.
// «Buscar fecha» propone los primeros días donde el pedido cabe entero; Planificación elige uno y
// queda registrado. Reemplaza la hoja «+ 10 días»: los días hábiles se calculan solos.
(function (global) {
  'use strict';

  var C = global.PCyd;
  var EST = { filtro: '', busqueda: null };

  function kilosPedidos() {
    var kg = {};
    document.querySelectorAll('#pcydPanelPedidos [data-kg]').forEach(function (i) {
      kg[i.dataset.kg] = Number(i.value) || 0;
    });
    return kg;
  }

  function error(m) { C.$('pcydPedError').textContent = m || ''; }

  function filaCandidato(d, limite) {
    var sobre = d.habiles > limite ? ' ' + C.tag('Más de ' + limite + ' días hábiles', 'warning') : '';
    return '<tr><td>' + C.esc(C.fechaCorta(d.fecha)) + '</td><td class="num">' + d.habiles + sobre + '</td>' +
      C.GRUPOS.map(function (g) { return '<td class="num">' + C.num(d.libre[g]) + '</td>'; }).join('') +
      '<td class="pcyd-acc"><button type="button" class="arm-button arm-button--primary" data-registrar="' + C.esc(d.fecha) +
      '">Registrar</button></td></tr>';
  }

  function pintarCandidatos(r) {
    if (!r.candidatos.length) {
      C.$('pcydPedCandidatos').innerHTML = '<div class="pcyd-vacio">No cabe entero en los próximos dos meses.</div>';
      return;
    }
    C.$('pcydPedCandidatos').innerHTML = '<table class="arm-table"><thead><tr><th>Fecha</th><th class="num">Días hábiles</th>' +
      C.GRUPOS.map(function (g) { return '<th class="num">Libre ' + C.NOMBRE[g] + '</th>'; }).join('') +
      '<th></th></tr></thead><tbody>' + r.candidatos.map(function (d) { return filaCandidato(d, r.limite); }).join('') +
      '</tbody></table>';
  }

  async function buscar() {
    error('');
    var r = await global.apiPostJson('/programa-cyd/buscar', { kg: kilosPedidos(),
      fecha_solicitada: C.$('pcydPedSolicitada').value || null, fecha_correo: C.$('pcydPedCorreo').value || null });
    if (!r || r.detail) { error((r && r.detail) || 'No se pudo buscar.'); return; }
    EST.busqueda = r;
    pintarCandidatos(r);
  }

  function limpiar() {
    ['pcydPedCliente', 'pcydPedSolicitada', 'pcydPedComentario'].forEach(function (id) { C.$(id).value = ''; });
    document.querySelectorAll('#pcydPanelPedidos [data-kg]').forEach(function (i) { i.value = ''; });
    C.$('pcydPedCandidatos').innerHTML = '';
  }

  async function registrar(fecha) {
    error('');
    var r = await global.apiPostJson('/programa-cyd/pedidos', { cliente: C.$('pcydPedCliente').value, kg: kilosPedidos(),
      fecha_correo: C.$('pcydPedCorreo').value || null, fecha_solicitada: C.$('pcydPedSolicitada').value || null,
      fecha_programada: fecha, comentario: C.$('pcydPedComentario').value });
    if (!r || !r.ok) { error((r && r.detail) || 'No se pudo registrar.'); return; }
    C.ok('Pedido registrado para el ' + C.fechaCorta(fecha) + '.');
    limpiar();
    cargarLista();
  }

  // ── EL REGISTRO ───────────────────────────────────────────────────────────────
  function filaPedido(p) {
    var dias = p.sobre_limite ? C.tag(p.habiles + ' días', 'warning') : p.habiles;
    var quitar = p.origen === 'armahub' ? '<button type="button" class="arm-button" data-quitar="' + p.id + '">Quitar</button>' : '';
    return '<tr><td>' + C.esc(C.fechaCorta(p.fecha_correo)) + '</td><td>' + C.esc(p.cliente) + '</td>' +
      '<td class="num">' + C.num(p.kg) + '</td><td>' + C.esc(p.diametros) + '</td><td>' + C.esc(C.fechaCorta(p.fecha_solicitada)) +
      '</td><td>' + C.esc(C.fechaCorta(p.fecha_programada)) + '</td><td class="num">' + dias + '</td>' +
      '<td>' + C.esc(p.comentario) + '</td><td class="pcyd-acc">' + quitar + '</td></tr>';
  }

  async function cargarLista() {
    C.seg('pcydPedFiltro', [['', 'Todos'], ['1', 'Más de 10 días hábiles']], EST.filtro,
          function (v) { EST.filtro = v; cargarLista(); });
    var d = await global.apiGet('/programa-cyd/pedidos' + (EST.filtro ? '?sobre_limite=true' : ''));
    if (!d) { C.$('pcydPedTabla').innerHTML = '<div class="pcyd-vacio">No se pudo cargar el registro.</div>'; return; }
    C.$('pcydPedN').textContent = d.pedidos.length;
    C.$('pcydPedTabla').innerHTML = d.pedidos.length ? '<table class="arm-table"><thead><tr><th>Correo</th><th>Cliente</th>' +
      '<th class="num">Kg</th><th>Diámetros</th><th>Solicitada</th><th>Programada</th><th class="num">Días hábiles</th>' +
      '<th>Comentario</th><th></th></tr></thead><tbody>' + d.pedidos.map(filaPedido).join('') + '</tbody></table>'
      : '<div class="pcyd-vacio">Sin pedidos registrados.</div>';
  }

  async function quitar(id) {
    var r = await global.apiDelete('/programa-cyd/pedidos/' + id);
    if (!r || !r.ok) { C.aviso((r && r.detail) || 'No se pudo quitar.'); return; }
    cargarLista();
  }

  function cargar() {
    if (!C.$('pcydPedCorreo').value) C.$('pcydPedCorreo').value = C.hoyIso();
    return cargarLista();
  }

  function enganchar() {
    C.$('pcydPedBuscar').addEventListener('click', buscar);
    C.$('pcydPedCandidatos').addEventListener('click', function (e) {
      var b = e.target.closest('[data-registrar]');
      if (b) registrar(b.dataset.registrar);
    });
    C.$('pcydPedTabla').addEventListener('click', function (e) {
      var b = e.target.closest('[data-quitar]');
      if (b) quitar(b.dataset.quitar);
    });
  }

  C.paneles.pedidos = { cargar: cargar, enganchar: enganchar };
  global.__programaCydPedidosTest = { filaCandidato: filaCandidato, filaPedido: filaPedido };
})(window);
