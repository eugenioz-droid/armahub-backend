// ArmaHub Reclamos — Reclamos Internos (área → área)
// Recicla el diseño y mecánica de Reclamos Clientes: la card de creación se ELEVA
// a modal con openReclamoModal (igual que externos), mismo form/colores/botones.
// Diferencias funcionales: se elige ÁREA DESTINO (no usuario, responsable = Jefe
// de Servicio de esa área); cliente/proyecto opcional; listado filtrado a internos.

var _intAbiertoFilter = '';
var _intAplicaFilter = '';
// Igual que la lista de clientes: se arranca viendo TODO. Lo pidió el usuario el
// 14-oct, y el backend nunca restringió el listado — `scope=mine` es un filtro que
// manda el cliente, no una barrera.
var _intScopeAll = true;
var _intFormInit = false;

var _INT_APLICA_CYCLE = ['', 'pendiente', 'si', 'no'];
var _INT_APLICA_LABELS = { '': 'Aplica: Todos', 'pendiente': 'Pendiente', 'si': 'Sí Aplica', 'no': 'No Aplica' };
var _INT_APLICA_COLORS = { '': '#7b1fa2', 'pendiente': '#f57c00', 'si': '#388e3c', 'no': '#e53935' };
var _intCreateStagedFiles = [];

// Visibilidad del formulario de creación según la config (reclamo_crear_config).
async function _aplicarPermisoCrearInterno() {
  var card = document.getElementById('crearReclamoInternoCard');
  if (!card) return;
  try {
    var perm = await Promise.resolve(apiGet('/reclamos/puedo-crear?tipo=interno'));
    card.style.display = (perm && perm.puede) ? '' : 'none';
  } catch (e) { /* si falla, dejar visible y que el backend valide */ }
}

// Selector de área destino con las áreas activas; conserva la elegida.
function _llenarSelectAreaInterno(areas) {
  var selArea = document.getElementById('recIntAreaDestino');
  if (!(selArea && Array.isArray(areas))) return;
  var prev = selArea.value;
  selArea.innerHTML = '<option value="">— Seleccionar —</option>' +
    areas.filter(function(a) { return a.activo; })
      .map(function(a) { return '<option value="' + a.id + '">' + a.nombre + '</option>'; })
      .join('');
  selArea.value = prev;
}

// Datalist del combobox de área y mapa nombre→id.
function _llenarListaAreasInterno(areas) {
  window._intAreaMap = {};
  var dlArea = document.getElementById('recIntAreaList');
  if (!(dlArea && Array.isArray(areas))) return;
  dlArea.innerHTML = '';
  areas.filter(function(a) { return a.activo; }).forEach(function(a) {
    window._intAreaMap[a.nombre] = a.id;
    var o = document.createElement('option');
    o.value = a.nombre;
    dlArea.appendChild(o);
  });
}

// Cliente/proyecto: pobla el datalist del combobox con los proyectos del form externo
// y guarda el mapa nombre→id para resolver la selección del combobox.
function _llenarListaProyectosInterno() {
  var dl = document.getElementById('recIntProyectoList');
  var srcProy = document.getElementById('recProyecto');
  if (dl && srcProy) {
    dl.innerHTML = '';
    Array.from(srcProy.options).forEach(function(opt) {
      if (opt.value) {
        var o = document.createElement('option');
        o.value = opt.textContent.trim();
        o.dataset.id = opt.value;
        dl.appendChild(o);
      }
    });
  }
  window._intProyectoMap = {};
  if (srcProy) {
    Array.from(srcProy.options).forEach(function(opt) {
      if (opt.value) window._intProyectoMap[opt.textContent.trim()] = opt.value;
    });
  }
}

// Inicializa el form: visibilidad por config + poblar dropdowns de área y cliente.
async function initInternosForm() {
  await _aplicarPermisoCrearInterno();
  // Áreas destino para el selector. Usa el endpoint ligero accesible a cualquier
  // usuario (/reclamos/areas), NO /admin/areas (admin-only → daba 403 a miembros
  // y mostraba "Solo admin o admin_calidad" al entrar a sub-tabs de reclamos).
  var areas = await apiGet('/reclamos/areas');
  _llenarSelectAreaInterno(areas);
  _llenarListaAreasInterno(areas);
  _llenarListaProyectosInterno();
  if (!_intFormInit) {
    _intFormInit = true;
    _initInternoDropZone();
  }
}

// Abre la card de creación como modal (mismo mecanismo que toggleNuevoReclamo).
async function toggleNuevoInterno() {
  var card = document.getElementById('crearReclamoInternoCard');
  var form = document.getElementById('nuevoReclamoInternoForm');
  if (typeof _recModalTarget !== 'undefined' && _recModalTarget === card) {
    closeReclamoModal();
    return;
  }
  // Garantizar que los dropdowns estén poblados antes de abrir el modal.
  await initInternosForm();
  form.style.display = '';
  openReclamoModal(card);
  // Auto-sugerir año y número de calidad, igual que externos.
  var anioField = document.getElementById('recIntAnioCalidad');
  if (anioField && !anioField.value) {
    var yr = new Date().getFullYear();
    anioField.value = yr;
    anioField.disabled = !(currentRole === 'admin' || currentRole === 'admin_calidad');
    if (typeof _sugerirNumeroCalidad === 'function') _sugerirNumeroCalidad(yr, 'recIntNumeroCalidad', 'interno');
  }
  // Prellenar fecha de detección con hoy si está vacía
  var fechaField = document.getElementById('recIntFechaDeteccion');
  if (fechaField && !fechaField.value) {
    fechaField.value = new Date().toISOString().substring(0, 10);
  }
}

// Drop zone de imágenes (reusa el inicializador genérico si existe).
function _initInternoDropZone() {
  if (typeof _initDropZone === 'function') {
    _initDropZone('recIntCreateDropZone', 'recIntCreateFileInput', function(files) {
      _intCreateStagedFiles = _intCreateStagedFiles.concat(Array.prototype.slice.call(files));
      if (typeof _addInternoPreview === 'function') _addInternoPreview(files);
    });
  }
}

function _addInternoPreview(files) {
  var prev = document.getElementById('recIntCreatePreview');
  var msg = document.getElementById('recIntCreateDropMsg');
  if (msg) msg.style.display = 'none';
  Array.prototype.slice.call(files).forEach(function(f) {
    var img = document.createElement('img');
    img.src = URL.createObjectURL(f);
    img.style.cssText = 'width:60px; height:60px; object-fit:cover; border-radius:4px; border:1px solid #ccc;';
    if (prev) prev.appendChild(img);
  });
}

// Cuerpo del POST de un reclamo interno nuevo, con sólo lo que se llenó.
function _cuerpoCrearInterno(titulo, areaId) {
  var body = { titulo: titulo, tipo_origen: 'interno', area_id: parseInt(areaId) };
  var respEmail = document.getElementById('recIntResponsable') ? document.getElementById('recIntResponsable').value : '';
  _ponerSiHay(body, 'cubicador_asignado', respEmail);
  // Cliente/Obra: si no se elige obra específica, queda sin id_proyecto (se muestra "Armacero" en listado)
  _ponerSiHay(body, 'id_proyecto', document.getElementById('recIntProyecto').value);
  _ponerSiHay(body, 'tipo_reclamo', document.getElementById('recIntTipoReclamo').value);
  _ponerSiHay(body, 'fecha_deteccion', document.getElementById('recIntFechaDeteccion').value);
  // detectado_por se infiere del creado_por en backend
  _ponerSiHay(body, 'descripcion', document.getElementById('recIntDescripcion').value.trim());
  _ponerSiHay(body, 'anio_calidad', parseInt(document.getElementById('recIntAnioCalidad').value));
  _ponerSiHay(body, 'numero_calidad', parseInt(document.getElementById('recIntNumeroCalidad').value));
  return body;
}

// Subir imágenes staged (igual que externos).
async function _subirImagenesInterno(data, label, msg) {
  var files = _intCreateStagedFiles.filter(function(f) { return f !== null; });
  if (files.length === 0) return;
  msg.textContent = label + ' creado. Subiendo ' + files.length + ' imagen(es)...';
  for (var i = 0; i < files.length; i++) {
    var fd = new FormData();
    fd.append('file', files[i]); fd.append('tipo', 'antecedente');
    await fetch(apiUrl('/reclamos/' + data.id + '/imagenes'), { method: 'POST', headers: authHeaders(), body: fd });
  }
}

// Deja vacío el formulario de reclamo interno nuevo (y sus comboboxes).
function _limpiarFormularioInterno() {
  ['recIntTitulo','recIntDescripcion','recIntAreaDestino','recIntFechaDeteccion','recIntAnioCalidad','recIntNumeroCalidad'].forEach(function(id) {
    var el = document.getElementById(id); if (el) el.value = '';
  });
  // Reset comboboxes
  _recValorSiExiste('recIntProyectoSearch', '');
  _recValorSiExiste('recIntProyecto', '');
  _recValorSiExiste('recIntAreaSearch', '');
  _recValorSiExiste('recIntResponsable', '');
  var prev = document.getElementById('recIntCreatePreview'); if (prev) prev.innerHTML = '';
  var dmsg = document.getElementById('recIntCreateDropMsg'); if (dmsg) dmsg.style.display = '';
}

async function crearReclamoInterno() {
  var titulo = document.getElementById('recIntTitulo').value.trim();
  var msg = document.getElementById('crearReclamoInternoMsg');
  var areaId = document.getElementById('recIntAreaDestino').value;
  if (!titulo) { _recMsg(msg, 'El título es requerido', '#b42318'); return; }
  if (!areaId) { _recMsg(msg, 'Selecciona el área responsable', '#b42318'); return; }
  _recMsg(msg, 'Registrando...', '#666');

  var data = await _recFetchJson(apiUrl('/reclamos'), 'POST', _cuerpoCrearInterno(titulo, areaId));
  if (data === undefined) return;
  if (!data.ok) { _recMsg(msg, 'Error: ' + (data.detail || 'desconocido'), '#b42318'); return; }
  var label = data.correlativo || ('#' + data.id);
  await _subirImagenesInterno(data, label, msg);
  _intCreateStagedFiles = [];
  _recMsg(msg, label + ' registrado correctamente', '#4E7F16');
  _limpiarFormularioInterno();
  closeReclamoModal();
  await loadReclamosInternos();
  if (typeof loadRecLanding === 'function') await loadRecLanding();
}

// Toggle Mis Reclamos / Todos
function toggleIntScope() {
  _intScopeAll = !_intScopeAll;
  var btn = document.getElementById('recIntFiltroScope');
  if (btn) {
    if (_intScopeAll) {
      btn.textContent = 'Mis Reclamos';
      btn.style.borderColor = '#7b1fa2'; btn.style.color = '#7b1fa2'; btn.style.background = '#fff';
    } else {
      btn.textContent = 'Todos';
      btn.style.borderColor = '#7b1fa2'; btn.style.color = '#fff'; btn.style.background = '#7b1fa2';
    }
  }
  loadReclamosInternos();
}

// Toggle Aplica
function toggleIntAplica() {
  var idx = _INT_APLICA_CYCLE.indexOf(_intAplicaFilter);
  _intAplicaFilter = _INT_APLICA_CYCLE[(idx + 1) % _INT_APLICA_CYCLE.length];
  var btn = document.getElementById('recIntFiltroAplicaBtn');
  if (btn) {
    btn.textContent = _INT_APLICA_LABELS[_intAplicaFilter];
    btn.style.borderColor = _INT_APLICA_COLORS[_intAplicaFilter];
    btn.style.color = _INT_APLICA_COLORS[_intAplicaFilter];
    btn.style.background = _intAplicaFilter ? _INT_APLICA_COLORS[_intAplicaFilter] + '15' : '#fff';
  }
  loadReclamosInternos();
}

// Toggle Abiertos/Cerrados
function toggleIntAbierto() {
  var cycle = ['', 'abiertos', 'cerrados'];
  var labels = { '': 'Abiertos/Cerrados', 'abiertos': 'Solo Abiertos', 'cerrados': 'Solo Cerrados' };
  var colors = { '': '#1769C2', 'abiertos': '#D97706', 'cerrados': '#248447' };
  var idx = cycle.indexOf(_intAbiertoFilter);
  _intAbiertoFilter = cycle[(idx + 1) % cycle.length];
  var btn = document.getElementById('recIntFiltroAbiertoBtn');
  if (btn) {
    btn.textContent = labels[_intAbiertoFilter];
    btn.style.borderColor = colors[_intAbiertoFilter];
    btn.style.color = colors[_intAbiertoFilter];
    btn.style.background = _intAbiertoFilter ? colors[_intAbiertoFilter] + '15' : '#fff';
  }
  loadReclamosInternos();
}

function limpiarFiltrosInternos() {
  var b = document.getElementById('recIntFiltroBusqueda');
  if (b) b.value = '';
  _intAbiertoFilter = ''; _intAplicaFilter = ''; _intScopeAll = true;
  var btnA = document.getElementById('recIntFiltroAbiertoBtn');
  if (btnA) { btnA.textContent = 'Abiertos/Cerrados'; btnA.style.borderColor = '#7b1fa2'; btnA.style.color = '#7b1fa2'; btnA.style.background = '#fff'; }
  var btnAp = document.getElementById('recIntFiltroAplicaBtn');
  if (btnAp) { btnAp.textContent = 'Aplica: Todos'; btnAp.style.borderColor = '#7b1fa2'; btnAp.style.color = '#7b1fa2'; btnAp.style.background = '#fff'; }
  var btnSc = document.getElementById('recIntFiltroScope');
  if (btnSc) { btnSc.textContent = 'Mis Reclamos'; btnSc.style.borderColor = '#7b1fa2'; btnSc.style.color = '#7b1fa2'; btnSc.style.background = '#fff'; }
  loadReclamosInternos();
}

// Parámetros de la consulta de Reclamos Internos, según los filtros en pantalla.
function _paramsFiltrosInternos() {
  var busqueda = document.getElementById('recIntFiltroBusqueda');
  var params = ['tipo_origen=interno'];
  if (busqueda && busqueda.value.trim()) params.push('busqueda=' + encodeURIComponent(busqueda.value.trim()));
  if (_intAbiertoFilter) params.push('abierto_cerrado=' + encodeURIComponent(_intAbiertoFilter));
  if (_intAplicaFilter) params.push('aplica=' + encodeURIComponent(_intAplicaFilter));
  if (!_intScopeAll && !['admin','admin_calidad'].includes(currentRole)) params.push('scope=mine');
  return params;
}

// Una fila de la tabla de Reclamos Internos.
function _filaReclamoInterno(r) {
  var cliente = (r.nombre_proyecto && r.nombre_proyecto !== 'Obra eliminada') ? r.nombre_proyecto : 'Armacero';
  return '<tr style="border-bottom:1px solid #eee; cursor:pointer;" onclick="verReclamo(' + r.id + ', {origen:\'internos\'})">' +
    _celdaAnioNumero(r) +
    '<td style="padding:4px 6px; font-weight:500;">' + (r.titulo || '') + '</td>' +
    '<td style="padding:4px 6px;">' + (r.area_nombre || '—') + '</td>' +
    '<td style="padding:4px 6px; color:#666;">' + cliente + '</td>' +
    _celdaEstadoReclamo(r) +
    _celdaAplicaReclamo(r) +
    _celdaFechaReclamo(r) +
    '<td style="padding:4px 4px; text-align:center;">' + (typeof _diasBadgeHtml === 'function' ? _diasBadgeHtml(r) : '') + '</td>' +
    '<td style="padding:4px 4px; text-align:center;">' + (typeof _diasResolucionBadgeHtml === 'function' ? _diasResolucionBadgeHtml(r) : '') + '</td>' +
    '</tr>';
}

// La tabla de Reclamos Internos con todas sus filas.
function _tablaReclamosInternos(items) {
  return '<table style="width:100%; font-size:12px; border-collapse:collapse;">' +
    '<tr style="background:#f5f5f5; text-align:left;">' +
      '<th style="padding:5px 6px;">Año</th><th style="padding:5px 6px;">N°</th>' +
      '<th style="padding:5px 6px;">Título</th><th style="padding:5px 6px;">Área responsable</th>' +
      '<th style="padding:5px 6px;">Cliente</th><th style="padding:5px 6px;">Estado</th>' +
      '<th style="padding:5px 6px;">Aplica</th><th style="padding:5px 6px;">Fecha</th>' +
      '<th style="padding:5px 4px; text-align:center;" title="Días transcurridos (abiertos) o hasta cierre">Días</th>' +
      '<th style="padding:5px 4px; text-align:center;" title="Días que tomó resolver (solo cerrados)">Resuelto</th>' +
    '</tr>' +
    items.map(_filaReclamoInterno).join('') +
    '</table>' +
    '<div class="muted" style="font-size:11px; margin-top:4px;">Mostrando ' + items.length + ' reclamo(s) interno(s)</div>';
}

async function loadReclamosInternos() {
  var cont = document.getElementById('reclamosInternosList');
  if (!cont) return;
  cont.innerHTML = '<div class="muted">Cargando reclamos internos...</div>';
  var params = _paramsFiltrosInternos();

  if (typeof loadUsuariosUsc === 'function' && typeof _recUsersCache !== 'undefined' && _recUsersCache.length === 0) {
    await loadUsuariosUsc();
  }
  var data = await apiGet('/reclamos?' + params.join('&'));
  if (!data) { cont.innerHTML = '<div class="muted">No fue posible cargar.</div>'; return; }
  var items = (data.data || []).map(_normalizeReclamoListItem);
  _reclamosListaIds = items.map(function(r) { return r.id; });

  if (items.length === 0) {
    cont.innerHTML = '<div class="muted">No hay reclamos internos con los filtros seleccionados.</div>';
    return;
  }
  cont.innerHTML = _tablaReclamosInternos(items);
}

// Resuelve el id del proyecto cuando el usuario escribe o selecciona en el combobox.
function _onIntProyectoInput(texto) {
  var mapa = window._intProyectoMap || {};
  var hidden = document.getElementById('recIntProyecto');
  if (!hidden) return;
  hidden.value = mapa[texto.trim()] || '';
}

// Resuelve el id del área cuando el usuario escribe o selecciona en el combobox.
function _onIntAreaInput(texto) {
  var id = (window._intAreaMap || {})[texto.trim()] || '';
  var selArea = document.getElementById('recIntAreaDestino');
  if (selArea) selArea.value = id;
}
