/* admin/mailing.js — Administración › Mailing (10-dic, SPECS §7.4). Vino de Calidad › Configuración: las plantillas
 * y el «Envío automático» (que era un aviso vacío) se mudaron acá; «Cierre Reclamos» se quedó en Calidad.
 *
 * Subpestañas:
 *   Automáticos   todos los correos que manda la plataforma (catálogo de armahub/mailing.py): área, pestaña que lo
 *                 origina, disparo, destinatarios, estado, último envío y cuántos. Editar plantilla, Enviar prueba
 *                 (sólo a quien la pide) y Activar/Apagar (sólo los que tienen interruptor).
 *   una por área  las plantillas del área y su editor (asunto, cuerpo, destinatarios, «Envío automático activo»,
 *                 variables, Enviar prueba). «Nueva plantilla» la crea en esa área.
 *   Historial     los últimos envíos de todas las bitácoras.
 *
 *   GET  /admin/mailing                        el catálogo con su estado y lo que dicen las bitácoras
 *   PUT  /admin/mailing/{clave}/activo         {activo}: el interruptor
 *   GET  /admin/mailing/historial              los envíos
 *   GET|POST|PUT|DELETE /admin/correo-templates[/{id}]   las plantillas (admin.py, desde el 5B)
 *   POST /admin/correo-templates/{id}/prueba   la plantilla con datos reales, sólo a quien la pide
 *   POST /admin/correo-prueba                  el correo de prueba de la plataforma
 */
(function (global) {
  'use strict';
  var est = { correos: [], plantillas: [], envios: [], leido: false, histLeido: false,
              sub: 'automaticos', area: '', filtroArea: '', filtroHist: 'todos', ordenAreas: [] };
  var ESTADOS = {
    activo: ['Activo', 'arm-tag arm-tag--success'],
    apagado: ['Apagado', 'arm-tag mlg-gris'],
    siempre: ['Siempre', 'arm-tag arm-tag--info'],
    sin_disparo: ['Sin disparo', 'arm-tag arm-tag--warning'],
    sin_plantilla: ['Sin plantilla', 'arm-tag arm-tag--danger'],
    enviado: ['Enviado', 'arm-tag arm-tag--success'],
    error: ['Error', 'arm-tag arm-tag--danger'],
    prueba: ['Prueba', 'arm-tag mlg-gris']
  };
  var FILTROS_HIST = { todos: 'Todos', error: 'Con error', prueba: 'Pruebas' };

  function el(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }
  function pad(n) { return ('0' + n).slice(-2); }
  function fecha(iso) {
    var d = iso ? new Date(iso) : null;
    if (!d || isNaN(d.getTime())) return '—';
    return pad(d.getDate()) + '-' + pad(d.getMonth() + 1) + '-' + d.getFullYear() + ' ' + pad(d.getHours()) + ':' +
      pad(d.getMinutes());
  }
  function tag(estado) {
    var e = ESTADOS[estado] || [estado, 'arm-tag mlg-gris'];
    return '<span class="' + e[1] + '">' + esc(e[0]) + '</span>';
  }
  function boton(texto, acc, valor) {
    return '<button type="button" class="arm-button" data-acc="' + acc + '" data-v="' + esc(valor) + '">' + texto + '</button>';
  }
  function slug(area) {
    return 'a-' + String(area).normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-');
  }
  function vacio(id, hay, texto) {
    el(id).style.display = hay ? 'none' : '';
    el(id).textContent = texto;
  }
  function ordenArea(a) { var i = est.ordenAreas.indexOf(a); return i === -1 ? 99 : i; }
  function porArea(a, b) { return ordenArea(a) - ordenArea(b) || String(a).localeCompare(String(b), 'es'); }
  function correoDe(clave) { return est.correos.filter(function (c) { return c.clave === clave; })[0] || null; }
  function plantillaDe(id) { return est.plantillas.filter(function (t) { return t.id === Number(id); })[0] || null; }
  function aviso(r, bien) {
    if (r && r.ok) global.showToast(bien(r.data || {}), 'success');
    else global.showToast('No se pudo: ' + ((r && r.data && r.data.detail) || 'error del servidor'), 'error');
  }

  async function enviarJson(metodo, ruta, cuerpo) {
    var cab = Object.assign({}, global.authHeaders(), { 'Content-Type': 'application/json' });
    var res = await fetch(global.apiUrl(ruta), { method: metodo, headers: cab,
                                                 body: cuerpo ? JSON.stringify(cuerpo) : undefined });
    if (res.status === 401) { global.logout(); return null; }
    var data = await res.json().catch(function () { return {}; });
    return { ok: res.ok, data: data };
  }

  // ── Botones segmentados (filtros con pocas opciones) ──
  function pintarSeg(id, opciones, activa, nombre, acc) {
    el(id).innerHTML = opciones.map(function (o) {
      return '<button type="button" class="arm-button' + (o === activa ? ' is-on' : '') + '" data-acc="' + acc +
        '" data-v="' + esc(o) + '">' + esc(nombre(o)) + '</button>';
    }).join('');
  }

  // ── Subpestañas ──
  function areasConPlantillas() {
    var vistas = {};
    est.plantillas.forEach(function (t) { vistas[t.area || 'Otras'] = true; });
    return Object.keys(vistas).sort(porArea);
  }

  function pintarNavAreas() {
    el('mlgNavAreas').innerHTML = areasConPlantillas().map(function (a) {
      return '<button class="subtab" data-sub="' + slug(a) + '" data-area="' + esc(a) + '" onclick="mlgSub(\'' +
        slug(a) + '\')">' + esc(a) + '</button>';
    }).join('');
  }

  function areaDeSub(sub) {
    var b = document.querySelector('#mlgNavAreas [data-sub="' + sub + '"]');
    return b ? b.getAttribute('data-area') : '';
  }

  function mostrarPaneles(sub, area) {
    document.querySelectorAll('#mlgNav .subtab').forEach(function (b) {
      b.classList.toggle('activa', b.getAttribute('data-sub') === sub);
    });
    el('mlgPanelAutomaticos').style.display = sub === 'automaticos' ? '' : 'none';
    el('mlgPanelArea').style.display = area ? '' : 'none';
    el('mlgPanelHistorial').style.display = sub === 'historial' ? '' : 'none';
    if (global.__armahubUpdateNavHash) {
      global.__armahubUpdateNavHash('admin', 'adm_mailing', sub === 'automaticos' ? null : sub);
    }
  }

  function mlgSub(sub) {
    var area = areaDeSub(sub);
    if (sub !== 'historial' && !area) sub = 'automaticos';
    est.sub = sub;
    mostrarPaneles(sub, area);
    if (area && area !== est.area) mlgCerrarEditor();
    est.area = area;
    if (area) pintarArea();
    if (sub === 'historial') cargarHistorial();
  }

  // ── Automáticos ──
  async function cargarAutomaticos() {
    var d = await global.apiGet('/admin/mailing');
    est.leido = !!d;
    est.correos = (d && d.correos) || [];
    est.ordenAreas = (d && d.areas) || [];
  }

  function accionesCorreo(c) {
    var b = [];
    if (c.plantilla_id) b.push(boton('Editar plantilla', 'editar', c.clave));
    if (c.prueba === 'general' || (c.prueba && c.plantilla_id)) b.push(boton('Enviar prueba', 'probar', c.clave));
    if (c.interruptor && c.plantilla_id) b.push(boton(c.estado === 'activo' ? 'Apagar' : 'Activar', 'activo', c.clave));
    return b.join('');
  }

  function filaCorreo(c) {
    var origen = c.plantilla ? 'Plantilla ' + esc(c.plantilla) : 'Cuerpo fijo en código';
    var errores = c.errores ? '<div class="mlg-err">' + c.errores + ' con error</div>' : '';
    return '<tr><td><div class="mlg-nom">' + esc(c.nombre) + '</div><div class="mlg-linea">' + origen + '</div></td>' +
      '<td>' + esc(c.area) + '</td><td class="mlg-linea">' + esc(c.pestana) + '</td>' +
      '<td class="mlg-linea">' + esc(c.disparo) + '</td><td class="mlg-dest">' + esc(c.destinatarios) +
      (c.copia ? '<div class="mlg-linea">' + esc(c.copia) + '</div>' : '') + '</td>' +
      '<td>' + tag(c.estado) + '</td><td class="mlg-linea">' + fecha(c.ultimo) + errores + '</td>' +
      '<td class="mlg-num">' + (c.cantidad || 0) + '</td>' +
      '<td class="mlg-acciones"><div>' + accionesCorreo(c) + '</div></td></tr>';
  }

  function pintarKpis() {
    var suma = function (k) { return est.correos.reduce(function (s, c) { return s + (c[k] || 0); }, 0); };
    el('mlgKpiCorreos').textContent = est.leido ? est.correos.length : '—';
    el('mlgKpiPlantilla').textContent = est.leido ? est.correos.filter(function (c) { return c.plantilla; }).length : '—';
    el('mlgKpiEnvios').textContent = est.leido ? suma('cantidad').toLocaleString('es-CL') : '—';
    el('mlgKpiErrores').textContent = est.leido ? suma('errores').toLocaleString('es-CL') : '—';
  }

  function pintarAutomaticos() {
    var areas = est.correos.map(function (c) { return c.area; })
      .filter(function (a, i, l) { return l.indexOf(a) === i; }).sort(porArea);
    pintarSeg('mlgFiltroArea', [''].concat(areas), est.filtroArea, function (a) { return a || 'Todas'; }, 'area');
    var filas = est.correos.filter(function (c) { return !est.filtroArea || c.area === est.filtroArea; });
    el('mlgFilas').innerHTML = filas.map(filaCorreo).join('');
    el('mlgN').textContent = est.leido ? filas.length : '—';
    vacio('mlgVacio', filas.length, est.leido ? 'Sin correos en esta área.' : 'No se pudo leer Mailing. Recarga la página.');
    pintarKpis();
  }

  async function probarCorreo(c) {
    if (c.prueba === 'general') {
      aviso(await global.apiPost('/admin/correo-prueba'), function (d) { return 'Prueba enviada a ' + d.destino; });
      return;
    }
    aviso(await global.apiPost('/admin/correo-templates/' + c.plantilla_id + '/prueba'), function (d) {
      return 'Prueba enviada a ' + d.destino + ' (' + d.cantidad + ' código(s) del ' + d.fecha + ')';
    });
  }

  async function alternarActivo(c) {
    var activar = c.estado !== 'activo';
    var pregunta = activar ? '¿Activar «' + c.nombre + '»?\n\nSe enviará solo a: ' + c.destinatarios
                           : '¿Apagar «' + c.nombre + '»? Dejará de enviarse.';
    if (!confirm(pregunta)) return;
    var r = await enviarJson('PUT', '/admin/mailing/' + encodeURIComponent(c.clave) + '/activo', { activo: activar });
    aviso(r, function () { return activar ? 'Envío activado' : 'Envío apagado'; });
    await recargar();
  }

  async function accionAutomaticos(ev) {
    var b = ev.target.closest('button[data-acc]');
    if (!b) return;
    var acc = b.getAttribute('data-acc'), v = b.getAttribute('data-v');
    if (acc === 'area') { est.filtroArea = v; pintarAutomaticos(); return; }
    var c = correoDe(v);
    if (!c) return;
    if (acc === 'editar') { editarPlantilla(c.plantilla_id); return; }
    b.disabled = true;
    try {
      if (acc === 'probar') await probarCorreo(c);
      else if (acc === 'activo') await alternarActivo(c);
    } finally { b.disabled = false; }
  }

  // ── Un área: sus plantillas ──
  async function cargarPlantillas() {
    var d = await global.apiGet('/admin/correo-templates');
    est.plantillas = Array.isArray(d) ? d : [];
  }

  function envioDePlantilla(t) {
    var c = t.correo ? correoDe(t.correo) : null;
    if (!c) return '<span class="mlg-linea">Sin envío</span>';
    return tag(c.estado) + '<div class="mlg-linea">' + esc(c.disparo) + '</div>';
  }

  function filaPlantilla(t) {
    var acciones = boton('Editar', 'editar', t.id) + (t.prueba ? boton('Enviar prueba', 'probar', t.id) : '') +
      '<button type="button" class="arm-button arm-button--danger" data-acc="eliminar" data-v="' + t.id + '">Eliminar</button>';
    return '<tr><td><div class="mlg-nom">' + esc(t.nombre || t.clave) + '</div><div class="mlg-linea">' + esc(t.clave) +
      '</div></td><td>' + esc(t.asunto) + '</td><td>' + envioDePlantilla(t) + '</td>' +
      '<td class="mlg-acciones"><div>' + acciones + '</div></td></tr>';
  }

  function pintarArea() {
    var lista = est.plantillas.filter(function (t) { return (t.area || 'Otras') === est.area; });
    el('mlgAreaNombre').textContent = est.area;
    el('mlgAreaN').textContent = lista.length;
    el('mlgPlantillas').innerHTML = lista.map(filaPlantilla).join('');
    el('mlgPlantillasVacio').style.display = lista.length ? 'none' : '';
  }

  async function eliminarPlantilla(t) {
    if (!confirm('¿Eliminar la plantilla «' + (t.nombre || t.clave) + '»?')) return;
    var r = await enviarJson('DELETE', '/admin/correo-templates/' + t.id);
    aviso(r, function () { return 'Plantilla eliminada'; });
    await recargar();
  }

  async function accionArea(ev) {
    var b = ev.target.closest('button[data-acc]');
    var t = b ? plantillaDe(b.getAttribute('data-v')) : null;
    if (!t) return;
    var acc = b.getAttribute('data-acc');
    if (acc === 'editar') { editarPlantilla(t.id); return; }
    b.disabled = true;
    try {
      if (acc === 'probar') await probarCorreo({ plantilla_id: t.id });
      else if (acc === 'eliminar') await eliminarPlantilla(t);
    } finally { b.disabled = false; }
  }

  // ── El editor ──
  var NUEVA = { id: '', clave: '', nombre: '', asunto: '', cuerpo: '', destinatarios: '', activo: false,
                automatica: false, prueba: false, variables: [] };

  function llenarEditor(plantilla) {
    var t = plantilla || NUEVA;
    ['Id:id', 'Clave:clave', 'Nombre:nombre', 'Asunto:asunto', 'Cuerpo:cuerpo', 'Dest:destinatarios'].forEach(function (p) {
      var k = p.split(':');
      el('mlgEd' + k[0]).value = t[k[1]] || '';
    });
    el('mlgEdActivo').checked = !!t.activo;
    el('mlgEdAuto').style.display = t.automatica ? '' : 'none';
    el('mlgEdProbar').style.display = t.prueba ? '' : 'none';
    var vars = t.variables || [];
    el('mlgEdVars').innerHTML = vars.length ? 'Variables: ' + vars.map(function (v) {
      return '<code>{{' + esc(v) + '}}</code>';
    }).join('') : '';
    el('mlgEdTitulo').textContent = plantilla ? (t.nombre || t.clave) : 'Nueva plantilla';
    el('mlgEdMsg').textContent = '';
    el('mlgEditor').style.display = '';
  }

  function editarPlantilla(id) {
    var t = plantillaDe(id);
    if (!t) return;
    var sub = slug(t.area || 'Otras');
    if (est.sub !== sub) mlgSub(sub);
    llenarEditor(t);
    el('mlgEditor').scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  function mlgNueva() { llenarEditor(null); el('mlgEdClave').focus(); }

  function mlgCerrarEditor() { el('mlgEditor').style.display = 'none'; }

  function mensaje(texto, error) {
    el('mlgEdMsg').textContent = texto;
    el('mlgEdMsg').style.color = error ? '#B42318' : '';
  }

  // Lo que se guarda: las de envío automático guardan su «activo» y sus destinatarios; las demás conservan su estado.
  function cuerpoEditor(actual) {
    var body = { clave: el('mlgEdClave').value.trim(), nombre: el('mlgEdNombre').value.trim(),
                 asunto: el('mlgEdAsunto').value.trim(), cuerpo: el('mlgEdCuerpo').value,
                 activo: actual ? actual.activo !== false : true };
    if (actual && actual.automatica) {
      body.activo = el('mlgEdActivo').checked;
      body.destinatarios = el('mlgEdDest').value.trim();
    }
    if (!actual) body.area = est.area;
    return body;
  }

  async function mlgGuardar() {
    var actual = plantillaDe(el('mlgEdId').value);
    var body = cuerpoEditor(actual);
    if (!body.clave) { mensaje('La clave es obligatoria', true); return; }
    mensaje('Guardando…');
    var r = actual ? await enviarJson('PUT', '/admin/correo-templates/' + actual.id, body)
                   : await enviarJson('POST', '/admin/correo-templates', body);
    if (!r || !r.ok) { mensaje('Error: ' + ((r && r.data && r.data.detail) || 'no se pudo guardar'), true); return; }
    global.showToast('Plantilla guardada', 'success');
    mlgCerrarEditor();
    await recargar();
  }

  async function mlgProbarEditor() {
    var t = plantillaDe(el('mlgEdId').value);
    if (!t) return;
    mensaje('Enviando prueba de lo guardado…');
    await probarCorreo({ plantilla_id: t.id });
    mensaje('');
  }

  // ── Historial ──
  async function cargarHistorial() {
    var d = await global.apiGet('/admin/mailing/historial');
    est.histLeido = !!d;
    est.envios = (d && d.envios) || [];
    mlgPintarHistorial();
  }

  function estadoEnvio(e) { return e.prueba ? 'prueba' : e.estado; }

  function filaEnvio(e) {
    var err = e.error ? '<div class="mlg-err">' + esc(e.error.slice(0, 160)) + '</div>' : '';
    return '<tr><td class="mlg-linea" style="white-space:nowrap;">' + fecha(e.fecha) + '</td>' +
      '<td><div class="mlg-nom">' + esc(e.nombre) + '</div><div class="mlg-linea">' + esc(e.area) + '</div></td>' +
      '<td class="mlg-linea">' + esc(e.referencia) + '</td><td class="mlg-dest">' + esc(e.destinatarios) + '</td>' +
      '<td class="mlg-linea">' + esc(e.asunto) + '</td><td>' + tag(estadoEnvio(e)) + err + '</td></tr>';
  }

  function pasaFiltro(e, q) {
    if (est.filtroHist !== 'todos' && estadoEnvio(e) !== est.filtroHist) return false;
    return !q || [e.nombre, e.area, e.referencia, e.destinatarios, e.asunto, e.por].join(' ').toLowerCase().indexOf(q) !== -1;
  }

  function mlgPintarHistorial() {
    pintarSeg('mlgHistFiltro', Object.keys(FILTROS_HIST), est.filtroHist, function (k) { return FILTROS_HIST[k]; }, 'hist');
    var q = el('mlgHistBuscar').value.trim().toLowerCase();
    var filas = est.envios.filter(function (e) { return pasaFiltro(e, q); });
    el('mlgHistFilas').innerHTML = filas.map(filaEnvio).join('');
    el('mlgHistN').textContent = est.histLeido ? filas.length : '—';
    vacio('mlgHistVacio', filas.length, est.histLeido ? 'Sin envíos.' : 'No se pudo leer el historial. Recarga la página.');
  }

  function accionHistorial(ev) {
    var b = ev.target.closest('button[data-acc="hist"]');
    if (!b) return;
    est.filtroHist = b.getAttribute('data-v');
    mlgPintarHistorial();
  }

  // ── Entrada ──
  function preparar() {
    if (est.listo) return;
    est.listo = true;
    el('mlgPanelAutomaticos').addEventListener('click', accionAutomaticos);
    el('mlgPlantillas').addEventListener('click', accionArea);
    el('mlgHistFiltro').addEventListener('click', accionHistorial);
  }

  async function recargar() {
    await Promise.all([cargarAutomaticos(), cargarPlantillas()]);
    pintarNavAreas();
    pintarAutomaticos();
    var sub = est.sub;
    mlgSub(sub);
  }

  // El loader del tab (shell.js). La subpestaña sale del hash (#…&sub=…) al recargar la página.
  async function loadMailing() {
    preparar();
    var pendiente = global.currentModule === 'admin' ? global.__armahubRecSubTabPendiente : null;
    if (pendiente) { global.__armahubRecSubTabPendiente = null; est.sub = pendiente; }
    await recargar();
  }

  global.loadMailing = loadMailing;
  global.mlgSub = mlgSub;
  global.mlgNueva = mlgNueva;
  global.mlgGuardar = mlgGuardar;
  global.mlgCerrarEditor = mlgCerrarEditor;
  global.mlgProbarEditor = mlgProbarEditor;
  global.mlgPintarHistorial = mlgPintarHistorial;
})(window);
