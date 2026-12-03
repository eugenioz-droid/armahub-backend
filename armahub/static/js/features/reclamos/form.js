// ArmaHub Reclamos — Form & Modal
// Split from index.js (PC.17.6)

// ---- Modal helpers (PC.8) ----
var _recModalTarget = null; // current element elevated to modal

function openReclamoModal(cardEl) {
  if (_recModalTarget) closeReclamoModal();
  var backdrop = document.getElementById('recModalBackdrop');
  if (backdrop) backdrop.classList.add('active');
  cardEl.classList.add('rec-modal-open');
  cardEl.style.display = '';
  var closeBtn = cardEl.querySelector('.rec-modal-close');
  if (closeBtn) closeBtn.style.display = '';
  _recModalTarget = cardEl;
  document.body.style.overflow = 'hidden';
  // Escape key to close
  document.addEventListener('keydown', _recModalEscHandler);
}

function closeReclamoModal() {
  if (!_recModalTarget) return;
  var backdrop = document.getElementById('recModalBackdrop');
  if (backdrop) backdrop.classList.remove('active');
  _recModalTarget.classList.remove('rec-modal-open');
  var closeBtn = _recModalTarget.querySelector('.rec-modal-close');
  if (closeBtn) closeBtn.style.display = 'none';
  // For detail card: hide it completely; for create form: hide the form
  if (_recModalTarget.id === 'reclamoDetailCard') {
    _recModalTarget.style.display = 'none';
  } else if (_recModalTarget.id === 'crearReclamoCard') {
    document.getElementById('nuevoReclamoForm').style.display = 'none';
    _recModalTarget.style.display = '';
    _recModalTarget.style.position = '';
  } else if (_recModalTarget.id === 'crearReclamoInternoCard') {
    var intForm = document.getElementById('nuevoReclamoInternoForm');
    if (intForm) intForm.style.display = 'none';
    _recModalTarget.style.display = '';
    _recModalTarget.style.position = '';
  }
  _recModalTarget = null;
  document.body.style.overflow = '';
  document.removeEventListener('keydown', _recModalEscHandler);
}

function _recModalEscHandler(e) {
  // Don't close if Ishikawa or image viewer is open
  var ish = document.getElementById('ishikawaModal');
  if (ish && ish.style.display !== 'none') return;
  var iv = document.getElementById('imageModalViewer');
  if (iv && iv.style.display !== 'none') return;
  if (e.key === 'Escape') closeReclamoModal();
}

// Deuda acordada el 03-12-2026: el análisis de reclamos se amplía en 2027 (SPECS §3.8, fila 5.18).
// Desde el 01-01-2027 se le recuerda al admin al registrar un reclamo. Borrar al implementarla.
function _mostrarDeuda2027() {
  var aviso = document.getElementById('recAvisoDeuda2027');
  if (aviso) aviso.style.display = (window.currentRole === 'admin' && new Date().getFullYear() >= 2027) ? '' : 'none';
}

function toggleNuevoReclamo() {
  var card = document.getElementById('crearReclamoCard');
  var form = document.getElementById('nuevoReclamoForm');
  if (_recModalTarget === card) {
    closeReclamoModal();
    return;
  }
  form.style.display = '';
  openReclamoModal(card);
  _mostrarDeuda2027();
  // Auto-suggest año y numero calidad
  var anioField = document.getElementById('recAnioCalidad');
  if (anioField && !anioField.value) {
    var yr = new Date().getFullYear();
    anioField.value = yr;
    // anio_calidad: solo admin puede cambiar
    anioField.disabled = !(currentRole === 'admin' || currentRole === 'admin_calidad');
    _sugerirNumeroCalidad(yr, 'recNumeroCalidad', 'externo');
  }
  // Prellenar fecha de detección con hoy si está vacía
  var fechaExt = document.getElementById('recFechaDeteccion');
  if (fechaExt && !fechaExt.value) {
    fechaExt.value = new Date().toISOString().substring(0, 10);
  }
}

// Texto (sin espacios en los bordes) de un campo que puede no estar; '' si no está.
function _textoDeCampoOpcional(id) {
  var el = document.getElementById(id);
  return el ? el.value.trim() : '';
}

// Entero de un campo que puede no estar; null si no está.
function _enteroDeCampoOpcional(id) {
  var el = document.getElementById(id);
  return el ? parseInt(el.value) : null;
}

// LA OBRA VIENE DEL ESPEJO DE aSa. Si ya está en ArmaHub el valor es su id; si no, es
// «asa:<job>» y el backend la adopta al guardar.
function _agregarObraACuerpo(body, proyecto) {
  if (!proyecto) return;
  if (proyecto.indexOf('asa:') === 0) body.asa_job_id = proyecto.slice(4);
  else body.id_proyecto = proyecto;
}

// Responsable elegido: su correo y el nombre que se ve (o el correo, si no hay nombre).
function _agregarResponsableACuerpo(body) {
  var respSel = document.getElementById('recResponsable');
  var respEmail = respSel.value;
  var respDisplay = respSel.options[respSel.selectedIndex] ? respSel.options[respSel.selectedIndex].getAttribute('data-display') : '';
  if (respEmail) { body.cubicador_asignado = respEmail; body.responsable = respDisplay || respEmail; }
}

// Cuerpo del POST de un reclamo nuevo, con sólo lo que se llenó en el formulario.
function _cuerpoCrearReclamo(titulo) {
  var body = { titulo: titulo };
  _agregarObraACuerpo(body, document.getElementById('recProyecto').value);
  _ponerSiHay(body, 'tipo_reclamo', document.getElementById('recTipoReclamo').value);
  _agregarResponsableACuerpo(body);
  _ponerSiHay(body, 'asignado_a', document.getElementById('recAsignadoA').value);
  _ponerSiHay(body, 'descripcion', document.getElementById('recDescripcion').value.trim());
  _ponerSiHay(body, 'detectado_por', document.getElementById('recDetectadoPor').value);
  _ponerSiHay(body, 'fecha_deteccion', document.getElementById('recFechaDeteccion').value);
  _ponerSiHay(body, 'id_calidad', _textoDeCampoOpcional('recIdCalidad'));
  _ponerSiHay(body, 'anio_calidad', _enteroDeCampoOpcional('recAnioCalidad'));
  _ponerSiHay(body, 'numero_calidad', _enteroDeCampoOpcional('recNumeroCalidad'));
  return body;
}

// Sube las imágenes que se dejaron en espera mientras se llenaba el formulario.
async function _subirImagenesDeCreacion(data, label, msg) {
  // Upload staged images (filter nulls from removed previews)
  var filesToUpload = _recCreateStagedFiles.filter(function(f) { return f !== null; });
  if (filesToUpload.length === 0) return;
  _recMsg(msg, label + ' creado. Subiendo ' + filesToUpload.length + ' imagen(es)...', '#666');
  for (var i = 0; i < filesToUpload.length; i++) {
    var formData = new FormData();
    formData.append('file', filesToUpload[i]);
    formData.append('tipo', 'antecedente');
    await fetch(apiUrl('/reclamos/' + data.id + '/imagenes'), { method: 'POST', headers: authHeaders(), body: formData });
  }
}

// Deja vacío el formulario de reclamo nuevo.
function _limpiarFormularioCrearReclamo() {
  ['recTitulo','recDescripcion','recResponsable','recAsignadoA','recDetectadoPor','recFechaDeteccion','recIdCalidad','recAnioCalidad','recNumeroCalidad'].forEach(function(id) {
    var el = document.getElementById(id); if (el) el.value = '';
  });
  _recValorSiExiste('recProyectoSearch', '');
  _recValorSiExiste('recResponsableSearch', '');
  _recValorSiExiste('recResponsableArea', '');
  document.getElementById('recProyecto').value = '';
  document.getElementById('recCreatePreview').innerHTML = '';
  document.getElementById('recCreateDropMsg').style.display = '';
}

async function crearReclamo() {
  var titulo = document.getElementById('recTitulo').value.trim();
  var msg = document.getElementById('crearReclamoMsg');
  if (!titulo) { _recMsg(msg, 'El título es requerido', '#b42318'); return; }
  _recMsg(msg, 'Registrando...', '#666');

  var data = await _recFetchJson(apiUrl('/reclamos'), 'POST', _cuerpoCrearReclamo(titulo));
  if (data === undefined) return;
  if (!data.ok) { _recMsg(msg, 'Error: ' + (data.detail || 'desconocido'), '#b42318'); return; }
  var label = data.correlativo || ('#' + data.id);
  await _subirImagenesDeCreacion(data, label, msg);
  _recCreateStagedFiles = [];
  _recMsg(msg, label + ' registrado correctamente', '#4E7F16');
  _limpiarFormularioCrearReclamo();
  closeReclamoModal();
  await loadReclamos();
  await loadRecLanding();
}

function toggleNuevoProyectoRec() {
  var form = document.getElementById('nuevoProyectoRecForm');
  if (form) {
    var wasHidden = form.style.display === 'none';
    form.style.display = wasHidden ? '' : 'none';
    // Populate dropdowns when opening
    if (wasHidden) {
      var calcSel = document.getElementById('recNuevoProjCalculista');
      if (calcSel) {
        var calcVal = calcSel.value;
        calcSel.innerHTML = '<option value="">— Sin calculista —</option>' +
          _calculistasCache.map(function(c) { return '<option value="' + c.id + '">' + c.nombre + '</option>'; }).join('');
        if (calcVal) calcSel.value = calcVal;
      }
      var constSel = document.getElementById('recNuevoProjConstructora');
      if (constSel) {
        var constVal = constSel.value;
        constSel.innerHTML = '<option value="">— Sin constructora —</option>' +
          _clientesCache.map(function(c) { return '<option value="' + c.id + '">' + c.nombre + '</option>'; }).join('');
        if (constVal) constSel.value = constVal;
      }
    }
  }
}


function toggleRecNewCalc() {
  var f = document.getElementById('recNewCalcForm');
  f.style.display = f.style.display === 'none' ? '' : 'none';
}

async function crearCalcDesdeRecForm() {
  var nombre = document.getElementById('recNewCalcNombre').value.trim();
  var msg = document.getElementById('recNewCalcMsg');
  if (!nombre) { msg.textContent = 'Ingresa un nombre'; msg.style.color = '#b42318'; return; }
  msg.textContent = 'Creando...'; msg.style.color = '#666';
  var res = await fetch(apiUrl('/calculistas'), {
    method: 'POST',
    headers: { ...authHeaders(), 'Content-Type': 'application/json' },
    body: JSON.stringify({ nombre: nombre })
  });
  if (res.status === 401) { logout(); return; }
  var data = await res.json();
  if (data.ok) {
    msg.textContent = 'Creado'; msg.style.color = '#4E7F16';
    document.getElementById('recNewCalcNombre').value = '';
    await loadCalculistas();
    document.getElementById('recNuevoProjCalculista').value = data.id;
    document.getElementById('recNewCalcForm').style.display = 'none';
  } else {
    msg.textContent = 'Error: ' + (data.detail || 'desconocido'); msg.style.color = '#b42318';
  }
}

function toggleRecNewConst() {
  var f = document.getElementById('recNewConstForm');
  f.style.display = f.style.display === 'none' ? '' : 'none';
}

async function crearConstDesdeRecForm() {
  var nombre = document.getElementById('recNewConstNombre').value.trim();
  var msg = document.getElementById('recNewConstMsg');
  if (!nombre) { msg.textContent = 'Ingresa un nombre'; msg.style.color = '#b42318'; return; }
  msg.textContent = 'Creando...'; msg.style.color = '#666';
  var res = await fetch(apiUrl('/constructoras'), {
    method: 'POST',
    headers: { ...authHeaders(), 'Content-Type': 'application/json' },
    body: JSON.stringify({ nombre: nombre })
  });
  if (res.status === 401) { logout(); return; }
  var data = await res.json();
  if (data.ok) {
    msg.textContent = 'Creada'; msg.style.color = '#4E7F16';
    document.getElementById('recNewConstNombre').value = '';
    await loadClientes();
    document.getElementById('recNuevoProjConstructora').value = data.id;
    document.getElementById('recNewConstForm').style.display = 'none';
  } else {
    msg.textContent = 'Error: ' + (data.detail || 'desconocido'); msg.style.color = '#b42318';
  }
}

// Combobox helpers for the externo crear form
window._extProyectoMap = {};
function _syncExtProyectoDatalist() {
  var sel = document.getElementById('recProyecto');
  var dl = document.getElementById('recProyectoList');
  if (!sel || !dl) return;
  dl.innerHTML = '';
  window._extProyectoMap = {};
  Array.from(sel.options).forEach(function(opt) {
    if (!opt.value) return;
    var name = opt.textContent.trim();
    window._extProyectoMap[name] = opt.value;
    var o = document.createElement('option');
    o.value = name;
    dl.appendChild(o);
  });
}
// EL SELECTOR DE OBRA SE LLENA DEL ESPEJO DE aSa (13-oct): cualquier obra válida, esté o no
// en ArmaHub. Antes salía de /proyectos —las 37 creadas a mano— y para reclamar sobre una
// obra nueva había que «crearla». Las adoptadas usan su id; las demás, «asa:<job>».
async function loadObrasReclamo() {
  var sel = document.getElementById('recProyecto');
  if (!sel) return;
  var d; try { d = await apiGet('/programacion/asa/espejo'); } catch (e) { d = null; }
  var obras = (d && d.obras) || [];
  if (!obras.length) return;
  var prev = sel.value;
  sel.innerHTML = '<option value="">— Sin obra —</option>' + obras.map(function (o) {
    var val = o.id_proyecto || ('asa:' + o.asa_job_id);
    var txt = (o.nombre || o.asa_job_id) + ' · ' + o.asa_job_id +
              (o.estado && o.estado !== 'Open' ? ' (' + o.estado + ')' : '');
    return '<option value="' + val + '">' + txt + '</option>';
  }).join('');
  if (prev) sel.value = prev;
  if (typeof _syncExtProyectoDatalist === 'function') _syncExtProyectoDatalist();
  if (typeof populateRecFilterProyecto === 'function') populateRecFilterProyecto();
}
window.loadObrasReclamo = loadObrasReclamo;

function _onExtProyectoInput(texto) {
  var sel = document.getElementById('recProyecto');
  if (!sel) return;
  var id = (window._extProyectoMap || {})[texto.trim()] || '';
  sel.value = id;
}

window._extResponsableMap = {};
function _syncExtResponsableDatalist() {
  var sel = document.getElementById('recResponsable');
  var dl = document.getElementById('recResponsableList');
  if (!sel || !dl) return;
  dl.innerHTML = '';
  window._extResponsableMap = {};
  Array.from(sel.options).forEach(function(opt) {
    if (!opt.value) return;
    var display = opt.getAttribute('data-display') || opt.textContent.trim();
    window._extResponsableMap[display] = opt.value;
    var o = document.createElement('option');
    o.value = display;
    dl.appendChild(o);
  });
}
function _onExtResponsableInput(texto) {
  var sel = document.getElementById('recResponsable');
  if (!sel) return;
  var email = (window._extResponsableMap || {})[texto.trim()] || '';
  sel.value = email;
  _actualizarAreaResponsableExt(email);
}

// 5L.10: muestra el área del responsable seleccionado (el backend infiere el área
// del reclamo externo a partir de este usuario). Read-only, solo informativo.
function _actualizarAreaResponsableExt(email) {
  var areaEl = document.getElementById('recResponsableArea');
  if (!areaEl) return;
  if (!email) { areaEl.value = ''; return; }
  var users = (typeof _recUsersCache !== 'undefined') ? _recUsersCache : [];
  var u = users.filter(function(x) { return x.email === email; })[0];
  areaEl.value = (u && u.area_nombre) ? u.area_nombre : '— Sin área —';
}
