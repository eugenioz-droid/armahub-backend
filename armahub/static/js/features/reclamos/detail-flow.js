// ArmaHub Reclamos — Detail View: Flujo y navegación (Fase 3 del refactor)
// Navegación del modal (abrir reclamo, prev/next) y acciones de flujo de estado
// (enviar a revisión/validación, aprobar/devolver en revisión y validación,
// reabrir). Genérico: el flujo es el mismo para cualquier listado.
//
// Dependencias (file-scope global): _reclamoActual, _reclamosListaIds (constants.js);
// _captureReclamoAnalysisDraft/_restoreReclamoAnalysisDraft/_renderReclamoDetail
// (detail-render.js); _normalizeReclamoDetail (helpers.js); loadReclamos
// (list.js); loadRecLanding/loadRecValidaciones/closeReclamoModal (dashboards.js);
// currentRole (global).

// ---- Navegación del modal ----

async function verReclamo(id, options) {
  options = options || {};
  // Preservar el borrador de análisis SIEMPRE que recarguemos el mismo reclamo
  // que ya está abierto (cambio de estado, agregar acción, cambiar aplica, etc.).
  // Así no se pierde lo que el usuario está escribiendo. Solo se descarta al
  // navegar a OTRO reclamo (id distinto) o si se pide explícitamente lo contrario.
  var esMismoReclamo = _reclamoActual && String(_reclamoActual.id) === String(id);
  var preservar = options.preserveAnalysisDraft !== false && (options.preserveAnalysisDraft === true || esMismoReclamo);
  var analysisDraft = preservar ? _captureReclamoAnalysisDraft() : null;
  var data = await apiGet('/reclamos/' + id);
  if (!data) return;
  data = _normalizeReclamoDetail(data);
  _reclamoActual = data;
  // Contexto de apertura del modal (p.ej. 'cierre' desde Mailing → Cierre Reclamos),
  // para que detail-permissions muestre el botón de enviar informe solo ahí.
  window._recDetalleOrigen = options.origen || null;
  // Reset del estado "área sin matriz Ishikawa" y del cache de la matriz: lo
  // recalcula el render del reclamo actual (no arrastrar el del reclamo
  // abierto previamente, ni una matriz vieja si se editó entre aperturas).
  window._areaSinMatrizIshikawa = false;
  _ishikawaData = null;
  _renderReclamoDetail(data);
  if (analysisDraft) _restoreReclamoAnalysisDraft(analysisDraft);
  _updateRecNavButtons();
}

function _updateRecNavButtons() {
  var btnPrev = document.getElementById('recNavPrev');
  var btnNext = document.getElementById('recNavNext');
  var label = document.getElementById('recNavLabel');
  if (!btnPrev || !btnNext) return;
  var id = _reclamoActual ? _reclamoActual.id : null;
  var idx = _reclamosListaIds.indexOf(id);
  btnPrev.disabled = (idx < 0 || idx >= _reclamosListaIds.length - 1);
  btnNext.disabled = (idx <= 0);
  if (label) label.textContent = (idx >= 0) ? (_reclamosListaIds.length - idx) + '/' + _reclamosListaIds.length : '';
}

function recNavPrevReclamo() {
  if (!_reclamoActual) return;
  var idx = _reclamosListaIds.indexOf(_reclamoActual.id);
  if (idx >= 0 && idx < _reclamosListaIds.length - 1) verReclamo(_reclamosListaIds[idx + 1]);
}

function recNavNextReclamo() {
  if (!_reclamoActual) return;
  var idx = _reclamosListaIds.indexOf(_reclamoActual.id);
  if (idx > 0) verReclamo(_reclamosListaIds[idx - 1]);
}

// ---- Acciones de flujo de estado ----

// Antes de enviar adelante: «aplica» elegido y explicación escrita. Devuelve null (con aviso) si falta algo.
function _datosParaEnviarAdelante() {
  var aplicaSelect = document.getElementById('recDetailAplica');
  var aplicaValue = aplicaSelect ? aplicaSelect.value : _reclamoActual.aplica;
  if (!aplicaValue || aplicaValue === 'pendiente') {
    alert('Primero debe seleccionar "Sí aplica" o "No aplica".');
    return null;
  }
  var justificacion = (document.getElementById('recDetailRespuestaTexto').value || '').trim();
  if (!justificacion) {
    alert('Debe ingresar la explicación/justificación del análisis.');
    document.getElementById('recDetailRespuestaTexto').focus();
    return null;
  }
  return { aplica: aplicaValue, justificacion: justificacion };
}

// ¿Tiene el reclamo al menos una acción registrada? (se lee del servidor; si no, avisa)
async function _tieneAccionesParaEnviar() {
  var detail = await apiGet('/reclamos/' + _reclamoActual.id + '?include_images=false');
  if (!detail) return false;
  if ((detail.acciones || []).length === 0) {
    alert('Debe registrar al menos una acción antes de continuar.');
    return false;
  }
  return true;
}

// Enviar el análisis del formulario JUNTO con el cambio de estado, para que el
// backend valide y persista lo que el usuario ve en pantalla (sin exigir un
// "Guardar análisis" previo). PATCH no destructivo: solo campos con valor.
//
// FASE C: el destino (en_revision vs validacion) lo decide el BACKEND según el
// flag tiene_revision del área del reclamo. El front solo pide "enviar adelante"
// mandando estado='validacion'; si el área tiene revisión, el backend lo
// reescribe a 'en_revision'. Sin heurística de texto en el cliente.
function _cuerpoEnviarAdelante(datos) {
  var body = { estado: 'validacion' };
  _agregarSiHayValor(body, 'aplica', datos.aplica);
  _agregarSiHayValor(body, 'respuesta_texto', datos.justificacion);
  _agregarSiHayValor(body, 'categoria_ishikawa', document.getElementById('recDetailCategoria').value);
  _agregarSiHayValor(body, 'sub_causa', document.getElementById('recDetailSubCausa').value);
  _agregarSiHayValor(body, 'cod_causa', document.getElementById('recDetailCodCausa').value);
  // area_aplica ya no se envía: el área real vive en area_id (inferida del responsable).
  // fecha_fin_analisis NO se envía: la pone el backend con este mismo cambio de estado.
  _agregarFechaKilosTiempo(body);
  // Incluir método RCA y datos para no perder el análisis al cambiar estado
  var metodoRca = _metodoRcaElegido();
  body.metodo_rca = metodoRca;
  if (metodoRca === 'ishikawa') _agregarCausaIshikawa(body);
  else _agregarCincoPorQue(body, typeof _get5PQData === 'function' ? _get5PQData() : []);
  return body;
}

async function cerrarReclamo() {
  if (!_reclamoActual) return;
  var datos = _datosParaEnviarAdelante();
  if (!datos) return;
  if (!(await _tieneAccionesParaEnviar())) return;

  // El área del reclamo puede tener etapa de revisión; el backend lo resuelve.
  if (!confirm('¿Enviar este reclamo para su validación?\n\nSi el área tiene etapa de revisión, primero pasará por el Jefe de Servicio.')) return;

  var data = await _recPatch(_reclamoActual.id, _cuerpoEnviarAdelante(datos));
  if (data === undefined) return;
  if (!data.ok) { alert('Error: ' + (data.detail || 'desconocido')); return; }
  var esInterno = _reclamoActual.tipo_origen === 'interno';
  await verReclamo(_reclamoActual.id);
  await _recargarListaReclamos(esInterno);
  await loadRecLanding();
}

// Refresca el contexto tras una acción de flujo desde el modal.
// Si venimos del sub-tab Validaciones, cierra el modal y refresca la cola;
// si no, recarga el detalle.
async function _refrescarTrasAccionFlujo() {
  var esInterno = _reclamoActual && _reclamoActual.tipo_origen === 'interno';
  var enSubValidaciones = document.getElementById('recSubValidaciones') &&
                          document.getElementById('recSubValidaciones').style.display !== 'none';
  if (enSubValidaciones) {
    if (typeof closeReclamoModal === 'function') closeReclamoModal();
    if (typeof loadRecValidaciones === 'function') await loadRecValidaciones();
  } else {
    await verReclamo(_reclamoActual.id);
  }
  if (esInterno) {
    if (typeof loadReclamosInternos === 'function') await loadReclamosInternos();
  } else {
    await loadReclamos();
  }
  await loadRecLanding();
}

// Comentario obligatorio de una acción de flujo: devuelve el campo y su texto, o null (con aviso) si está vacío.
function _pedirComentarioFlujo(comentId, aviso) {
  var comentEl = document.getElementById(comentId);
  var texto = comentEl ? (comentEl.value || '').trim() : '';
  if (!texto) { alert(aviso); if (comentEl) comentEl.focus(); return null; }
  return { el: comentEl, texto: texto };
}

// PATCH de un cambio de flujo: si sale bien, vacía el comentario y refresca; si no, avisa.
async function _enviarCambioDeFlujo(body, comentEl) {
  var data = await _recPatch(_reclamoActual.id, body);
  if (data === undefined) return;
  if (data.ok) { if (comentEl) comentEl.value = ''; await _refrescarTrasAccionFlujo(); }
  else { alert('Error: ' + (data.detail || 'desconocido')); }
}

// Sección ÁMBAR (revisión, Jefe de Servicio). Un solo campo de explicación en
// pantalla (recRevisionComentario), obligatorio tanto al aprobar como al devolver.
// Sin prompt(): el motivo es el comentario que ya está a la vista.
async function aprobarParaValidacion() {
  if (!_reclamoActual) return;
  var c = _pedirComentarioFlujo('recRevisionComentario', 'Indica la explicación de la aprobación en el campo de comentario.');
  if (!c) return;
  if (!confirm('¿Aprobar este reclamo para validación de Calidad?')) return;
  await _enviarCambioDeFlujo({ estado: 'validacion', revision_observaciones: c.texto }, c.el);
}

async function devolverRevisionDesdeModal() {
  if (!_reclamoActual) return;
  var c = _pedirComentarioFlujo('recRevisionComentario', 'Indica el motivo de la devolución en el campo de comentario.');
  if (!c) return;
  if (!confirm('¿Devolver el reclamo? Vuelve a "En análisis" para corregir.')) return;
  await _enviarCambioDeFlujo({ estado: 'en_analisis', revision_observaciones: c.texto }, c.el);
}

// Sección VERDE (validación, Calidad). Mismo patrón que la ámbar: explicación
// obligatoria en recValidacionComentario para aprobar o devolver.
async function aprobarValidacionDesdeModal() {
  if (!_reclamoActual) return;
  var msg = document.getElementById('recValidacionMsg');
  var c = _pedirComentarioFlujo('recValidacionComentario', 'Indica la explicación de la aprobación en el campo de comentario.');
  if (!c) return;
  if (!confirm('¿Aprobar la validación? El reclamo quedará cerrado.')) return;
  if (msg) _recMsg(msg, 'Guardando...', '#666');
  // validacion_resultado 'aprobado' dispara el cierre automático en el backend.
  var data = await _recPatch(_reclamoActual.id, { validacion_resultado: 'aprobado', validacion_observaciones: c.texto });
  if (data === undefined) return;
  if (data.ok) {
    if (c.el) c.el.value = '';
    await _refrescarTrasAccionFlujo();
  } else if (msg) {
    _recMsg(msg, 'Error: ' + (data.detail || 'desconocido'), '#b42318');
  }
}

// A dónde vuelve un reclamo devuelto desde validación: usa el flag del tipo correcto
// (externos → tiene_revision, internos → tiene_revision_interno).
function _destinoDevolucionValidacion() {
  var tieneRevision = _reclamoActual.tipo_origen === 'interno'
    ? _reclamoActual.area_tiene_revision_interno
    : _reclamoActual.area_tiene_revision;
  return {
    estado: tieneRevision ? 'en_revision' : 'en_analisis',
    confirmMsg: tieneRevision
      ? '¿Devolver el reclamo? Vuelve a "En revisión" del Jefe de Servicio.'
      : '¿Devolver el reclamo? Vuelve a "En análisis" (el área no tiene etapa de revisión).'
  };
}

async function devolverValidacionDesdeModal() {
  if (!_reclamoActual) return;
  var c = _pedirComentarioFlujo('recValidacionComentario', 'Indica el motivo de la devolución en el campo de comentario.');
  if (!c) return;
  var destino = _destinoDevolucionValidacion();
  if (!confirm(destino.confirmMsg)) return;
  await _enviarCambioDeFlujo({ estado: destino.estado, revision_observaciones: c.texto }, c.el);
}

async function reabrirReclamo() {
  if (!_reclamoActual) return;
  if (!confirm('¿Reabrir este reclamo?\n\nEl estado volverá a "En análisis" y se limpiará la validación.')) return;
  var res = await fetch(apiUrl('/reclamos/' + _reclamoActual.id), {
    method: 'PATCH',
    headers: { ...authHeaders(), 'Content-Type': 'application/json' },
    body: JSON.stringify({ estado: 'en_analisis', validacion_resultado: '', validacion_observaciones: '' })
  });
  if (res.status === 401) { logout(); return; }
  var data = await res.json();
  if (data.ok) {
    await verReclamo(_reclamoActual.id);
    await loadReclamos();
    await loadRecLanding();
  } else {
    alert('Error: ' + (data.detail || 'desconocido'));
  }
}
