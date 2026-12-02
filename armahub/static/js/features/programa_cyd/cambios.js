// PROGRAMA C&D › CAMBIOS (2-dic, SPECS §18.3) — lo que se movió en un código ya programado.
// En cada carga de aSa el servidor compara la foto con la anterior; acá Planificación acepta cada
// cambio o lo marca para revisar con una nota. El programa se arma solo, pero nada cambia sin que
// lo vea.
(function (global) {
  'use strict';

  var C = global.PCyd;
  var EST = { estado: 'pendiente', tipo: '', filas: [], sel: {}, revisar: [] };
  var TIPOS = { nuevo: ['Nuevo', 'info'], fecha: ['Fecha', 'review'], kilos: ['Kilos', 'warning'],
                fecha_kilos: ['Fecha y kilos', 'warning'], fuera: ['Fuera del programa', 'danger'] };
  var ESTADOS = { pendiente: ['Por revisar', 'warning'], aceptado: ['Aceptado', 'success'], revisar: ['Revisar', 'danger'] };

  function kilos(kg) { return kg ? C.num(C.total(kg)) + ' kg' : ''; }

  // Lo de antes y lo de después dicen sólo lo que cambió: la fecha, los kilos o los dos.
  function lado(c, cual) {
    var f = c['fecha_' + cual], kg = c['kg_' + cual];
    if (!f && !kg) return '<span class="pcyd-linea">—</span>';
    var partes = [];
    if (c.tipo !== 'kilos') partes.push(C.esc(C.fechaCorta(f)));
    if (c.tipo !== 'fecha') partes.push(kilos(kg));
    return partes.join(' · ');
  }

  function acciones(c) {
    if (c.estado === 'aceptado') return '';
    return '<span class="pcyd-acc"><button type="button" class="arm-button" data-aceptar="' + c.id + '">Aceptar</button>' +
      (c.estado === 'pendiente' ? ' <button type="button" class="arm-button" data-revisar="' + c.id + '">Revisar</button>' : '') +
      '</span>';
  }

  function estadoDe(c) {
    var e = ESTADOS[c.estado] || [c.estado, ''];
    var nota = c.nota ? '<span class="pcyd-sub">' + C.esc(c.nota) + '</span>' : '';
    return C.tag(e[0], e[1]) + nota;
  }

  function fila(c) {
    var t = TIPOS[c.tipo] || [c.tipo, ''];
    var sobre = c.nivel_dia === 'lleno' ? ' ' + C.tag('Día sobre capacidad', 'danger') : '';
    var marca = c.estado === 'aceptado' ? '' :
      '<input type="checkbox" data-sel="' + c.id + '"' + (EST.sel[c.id] ? ' checked' : '') + ' aria-label="Elegir">';
    return '<tr><td>' + marca + '</td><td>' + C.esc(C.fechaHora(c.detectado_el)) + '</td><td>' + C.esc(c.cc) + '</td>' +
      '<td>' + C.esc(c.obra) + '<span class="pcyd-sub">' + C.esc(c.descr) + '</span></td><td>' + C.esc(c.cubicador) + '</td>' +
      '<td>' + C.tag(t[0], t[1]) + '</td><td>' + lado(c, 'antes') + '</td><td>' + lado(c, 'despues') + sobre + '</td>' +
      '<td>' + estadoDe(c) + '</td><td>' + acciones(c) + '</td></tr>';
  }

  function pintar() {
    C.$('pcydCamN').textContent = EST.filas.length;
    actualizarBoton();
    if (!EST.filas.length) { C.$('pcydCamTabla').innerHTML = '<div class="pcyd-vacio">Sin cambios.</div>'; return; }
    C.$('pcydCamTabla').innerHTML = '<table class="arm-table"><thead><tr><th></th><th>Detectado</th><th>CC</th><th>Obra</th>' +
      '<th>Cubicador</th><th>Cambio</th><th>Antes</th><th>Después</th><th>Estado</th><th></th></tr></thead><tbody>' +
      EST.filas.map(fila).join('') + '</tbody></table>';
  }

  function elegidos() { return Object.keys(EST.sel).filter(function (k) { return EST.sel[k]; }); }
  function actualizarBoton() { C.$('pcydCamAceptar').disabled = !elegidos().length; }

  async function cargar() {
    pintarFiltros();
    var d = await global.apiGet('/programa-cyd/cambios?estado=' + EST.estado + '&tipo=' + EST.tipo);
    if (!d) { C.$('pcydCamTabla').innerHTML = '<div class="pcyd-vacio">No se pudieron cargar los cambios.</div>'; return; }
    EST.filas = d.cambios || [];
    EST.sel = {};
    pintar();
  }

  async function marcar(ids, estado, nota) {
    var r = await global.apiPostJson('/programa-cyd/cambios/marcar', { ids: ids, estado: estado, nota: nota || null });
    if (!r || !r.ok) { C.aviso((r && r.detail) || 'No se pudo guardar.'); return false; }
    C.ok(r.n === 1 ? 'Cambio guardado.' : r.n + ' cambios guardados.');
    await cargar();
    C.recargarPrograma();
    return true;
  }

  // ── LA NOTA DE «REVISAR» ──────────────────────────────────────────────────────
  function abrirNota(ids) {
    EST.revisar = ids;
    C.$('pcydModalNota').value = '';
    C.$('pcydModalError').textContent = '';
    C.$('pcydModal').style.display = '';
    C.$('pcydModalNota').focus();
  }
  function cerrarNota() { C.$('pcydModal').style.display = 'none'; }
  async function guardarNota() {
    var nota = C.$('pcydModalNota').value.trim();
    if (!nota) { C.$('pcydModalError').textContent = 'Escribe qué hay que revisar.'; return; }
    if (await marcar(EST.revisar, 'revisar', nota)) cerrarNota();
  }

  // ── FILTROS Y EVENTOS ─────────────────────────────────────────────────────────
  function pintarFiltros() {
    C.seg('pcydCamEstado', [['pendiente', 'Por revisar'], ['revisar', 'Revisar'], ['aceptado', 'Aceptados'], ['', 'Todos']],
          EST.estado, function (v) { EST.estado = v; cargar(); });
    C.seg('pcydCamTipo', [['', 'Todo cambio'], ['kilos', 'Kilos'], ['fecha', 'Fecha'], ['nuevo', 'Nuevos'], ['fuera', 'Fuera']],
          EST.tipo, function (v) { EST.tipo = v; cargar(); });
  }

  function clic(e) {
    var a = e.target.closest('[data-aceptar]'), r = e.target.closest('[data-revisar]');
    if (a) marcar([a.dataset.aceptar], 'aceptado');
    else if (r) abrirNota([r.dataset.revisar]);
  }

  function enganchar() {
    C.$('pcydCamTabla').addEventListener('click', clic);
    C.$('pcydCamTabla').addEventListener('change', function (e) {
      if (!e.target.matches('[data-sel]')) return;
      EST.sel[e.target.dataset.sel] = e.target.checked;
      actualizarBoton();
    });
    C.$('pcydCamAceptar').addEventListener('click', function () { marcar(elegidos(), 'aceptado'); });
    C.$('pcydModalCancelar').addEventListener('click', cerrarNota);
    C.$('pcydModalGuardar').addEventListener('click', guardarNota);
  }

  C.paneles.cambios = { cargar: cargar, enganchar: enganchar };
  global.__programaCydCambiosTest = { lado: lado, fila: fila, EST: EST };
})(window);
