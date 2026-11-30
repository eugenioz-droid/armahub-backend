// ArmaHub Reclamos — Detail View: Edición / interacción (Fase 4 del refactor)
// Edición de datos del reclamo, respuesta/análisis, aplica, acciones (medidas),
// uploads de imágenes, seguimientos, ishikawa, eliminar y PDF. Es la parte de
// ESCRITURA del modal (el render vive en detail-render.js, el flujo en
// detail-flow.js, los permisos en detail-permissions.js).
//
// Genérico: reutilizable por cualquier listado (Clientes, Internos).

function descargarPdfReclamo() {
  if (!_reclamoActual) return;
  var url = apiUrl('/reclamos/' + _reclamoActual.id + '/pdf');
  fetch(url, { headers: authHeaders() })
    .then(function(res) {
      if (!res.ok) throw new Error('Error al generar PDF');
      return res.blob();
    })
    .then(function(blob) {
      var blobUrl = URL.createObjectURL(blob);
      window.open(blobUrl, '_blank');
    })
    .catch(function(err) {
      showToast(err.message || 'Error al generar PDF', 'error');
    });
}

// ===== Envío de informe por correo (5B) =====
// Se invoca desde el tab Mailing → Cierre Reclamos: abrirEnviarInformeModal(id, yaEnviado).
var _enviarInformeReclamoId = null;

// Botón "Enviar informe" del modal de detalle (contexto Cierre Reclamos):
// detecta si ya hubo envíos para activar el anti-reenvío.
async function enviarInformeDesdeDetalle() {
  if (!_reclamoActual) return;
  var yaEnviado = false;
  try {
    var data = await apiGet('/reclamos/' + _reclamoActual.id + '/envios');
    yaEnviado = !!(data && data.data && data.data.some(function(e) { return e.estado === 'enviado'; }));
  } catch (e) { /* si falla, asumir no enviado */ }
  abrirEnviarInformeModal(_reclamoActual.id, yaEnviado);
}

var _enviarInformeReparented = false;
async function abrirEnviarInformeModal(reclamoId, yaEnviado) {
  var id = reclamoId || (_reclamoActual && _reclamoActual.id);
  if (!id) return;
  _enviarInformeReclamoId = id;
  // El modal vive dentro de tab-reclamos; al abrirse desde el tab Mailing ese
  // contenedor está oculto. Lo movemos a body una vez para que flote globalmente.
  if (!_enviarInformeReparented) {
    var m = document.getElementById('enviarInformeModal');
    if (m) { document.body.appendChild(m); _enviarInformeReparented = true; }
  }
  var msg = document.getElementById('enviarInformeMsg');
  msg.textContent = '';
  document.getElementById('enviarInformeManual').value = '';

  // Anti-reenvío: si ya se envió, exigir confirmación escrita antes de reenviar.
  var confWrap = document.getElementById('enviarInformeConfirmWrap');
  var confInput = document.getElementById('enviarInformeConfirm');
  if (confInput) confInput.value = '';
  if (confWrap) confWrap.style.display = yaEnviado ? '' : 'none';
  window._enviarInformeYaEnviado = !!yaEnviado;

  // Pre-cargar asunto/cuerpo desde la plantilla 'informe_validado' (si existe).
  var asuntoDefault = 'Informe de Reclamo';
  var cuerpoDefault = 'Estimado/a,\n\nAdjuntamos el informe del reclamo correspondiente.\n\nSaludos,\nEquipo de Calidad — Armacero';
  try {
    var tpls = await apiGet('/admin/correo-templates');
    var tpl = (tpls || []).filter(function(t) { return t.clave === 'informe_validado'; })[0];
    if (tpl) { asuntoDefault = tpl.asunto || asuntoDefault; cuerpoDefault = tpl.cuerpo || cuerpoDefault; }
  } catch (e) { /* si falla, usa los defaults */ }
  document.getElementById('enviarInformeAsunto').value = asuntoDefault;
  document.getElementById('enviarInformeCuerpo').value = cuerpoDefault;

  // Cargar involucrados del proyecto (todos tildados por defecto).
  var cont = document.getElementById('enviarInformeInvolucrados');
  cont.innerHTML = '<div class="muted" style="font-size:12px;">Cargando…</div>';
  document.getElementById('enviarInformeModal').style.display = 'block';
  try {
    var data = await apiGet('/reclamos/' + id + '/involucrados');
    var lista = (data && data.data) || [];
    if (lista.length === 0) {
      cont.innerHTML = '<div class="muted" style="font-size:12px;">El proyecto no tiene involucrados cargados. Usa el campo de correos manuales.</div>';
    } else {
      cont.innerHTML = lista.map(function(u) {
        return '<label style="display:block; font-size:12px; padding:2px 0; cursor:pointer;">'
          + '<input type="checkbox" class="enviar-informe-dest" value="' + u.email + '" checked style="margin-right:6px;" />'
          + u.display + ' <span class="muted">(' + u.email + (u.rol ? ' · ' + u.rol : '') + ')</span></label>';
      }).join('');
    }
  } catch (e) {
    cont.innerHTML = '<div class="muted" style="font-size:12px; color:#b42318;">No se pudieron cargar los involucrados.</div>';
  }
}

function cerrarEnviarInformeModal() {
  document.getElementById('enviarInformeModal').style.display = 'none';
}

async function confirmarEnviarInforme() {
  var id = _enviarInformeReclamoId;
  if (!id) return;
  var msg = document.getElementById('enviarInformeMsg');

  // Anti-reenvío: si ya fue enviado, exigir que escriban "CONFIRMAR".
  if (window._enviarInformeYaEnviado) {
    var conf = (document.getElementById('enviarInformeConfirm').value || '').trim().toUpperCase();
    if (conf !== 'CONFIRMAR') {
      msg.textContent = 'Este informe ya fue enviado. Escribe CONFIRMAR para reenviar.'; msg.style.color = '#b42318';
      return;
    }
  }

  var dests = [];
  document.querySelectorAll('.enviar-informe-dest:checked').forEach(function(cb) { dests.push(cb.value); });
  var manual = document.getElementById('enviarInformeManual').value.split(',');
  manual.forEach(function(m) { var e = m.trim(); if (e) dests.push(e); });
  dests = dests.filter(function(v, i) { return dests.indexOf(v) === i; });
  if (dests.length === 0) { msg.textContent = 'Selecciona o agrega al menos un destinatario'; msg.style.color = '#b42318'; return; }

  msg.textContent = 'Enviando...'; msg.style.color = '#666';
  var body = {
    destinatarios: dests,
    asunto: document.getElementById('enviarInformeAsunto').value,
    cuerpo: document.getElementById('enviarInformeCuerpo').value.replace(/\n/g, '<br>'),
    template_clave: 'informe_validado'
  };
  var res = await fetch(apiUrl('/reclamos/' + id + '/enviar-informe'), {
    method: 'POST',
    headers: Object.assign({}, authHeaders(), { 'Content-Type': 'application/json' }),
    body: JSON.stringify(body)
  });
  if (res.status === 401) { logout(); return; }
  var data = await res.json();
  if (res.ok && data.ok) {
    msg.textContent = '✓ Enviado a ' + data.destinatarios.length + ' destinatario(s)'; msg.style.color = '#2e7d32';
    setTimeout(function() {
      cerrarEnviarInformeModal();
      // Refrescar la lista de Cierre Reclamos para reflejar el nuevo estado.
      if (typeof loadRecCierreReclamos === 'function') loadRecCierreReclamos();
    }, 1200);
  } else {
    msg.textContent = 'Error: ' + (data.detail || 'no se pudo enviar'); msg.style.color = '#b42318';
  }
}

// Editar reclamo — enruta al form correcto según tipo_origen. Internos y
// externos tienen formularios SEPARADOS (5I.19.2): no comparten campos ni lógica.
function toggleEditarReclamo() {
  if (_reclamoActual && _reclamoActual.tipo_origen === 'interno') {
    return toggleEditarReclamoInterno();
  }
  return _toggleEditarReclamoExterno();
}

// --- EDITAR EXTERNO ---
function _toggleEditarReclamoExterno() {
  var form = document.getElementById('recEditForm');
  var info = document.getElementById('recDetailInfo');
  if (form.style.display === 'none') {
    var d = _reclamoActual;
    if (!d) return;
    document.getElementById('recEditTitulo').value = d.titulo || '';
    document.getElementById('recEditTipo').value = d.tipo_reclamo || 'error';
    document.getElementById('recEditFechaDeteccion').value = d.fecha_deteccion || '';
    document.getElementById('recEditAnioCalidad').value = d.anio_calidad || '';
    document.getElementById('recEditNumeroCalidad').value = d.numero_calidad || '';
    // anio_calidad: only admin can edit
    document.getElementById('recEditAnioCalidad').disabled = !(currentRole === 'admin' || currentRole === 'admin_calidad');
    document.getElementById('recEditDetectadoPor').value = d.detectado_por || '';
    document.getElementById('recEditDescripcion').value = d.descripcion || '';
    // Proyecto dropdown desde recProyecto (ya cargado)
    var proySel = document.getElementById('recEditProyecto');
    var srcProySel = document.getElementById('recProyecto');
    if (proySel && srcProySel) {
      proySel.innerHTML = '<option value="">— Sin proyecto —</option>';
      Array.from(srcProySel.options).forEach(function(opt) {
        if (opt.value) proySel.innerHTML += '<option value="' + opt.value + '">' + opt.textContent + '</option>';
      });
      proySel.value = d.id_proyecto || '';
    }
    // Responsable: CUALQUIER usuario (sin filtro de rol; ver inventario 5I.19.1).
    var sel = document.getElementById('recEditResponsable');
    sel.innerHTML = '<option value="">— Sin asignar —</option>';
    _recUsersCache.forEach(function(u) {
      sel.innerHTML += '<option value="' + u.email + '" data-display="' + u.display + '">' + u.display + '</option>';
    });
    sel.value = d.cubicador_asignado || '';
    // USC Responsable: reasignable solo por admin/admin_calidad.
    var puedeReasignar = (currentRole === 'admin' || currentRole === 'admin_calidad');
    var uscWrap = document.getElementById('recEditAsignadoAWrap');
    var uscSel = document.getElementById('recEditAsignadoA');
    if (uscWrap && uscSel) {
      if (puedeReasignar) {
        uscWrap.style.display = '';
        uscSel.innerHTML = '<option value="">— Sin asignar —</option>';
        _recUsersCache.filter(function(u) { return u.role === 'usc'; }).forEach(function(u) {
          uscSel.innerHTML += '<option value="' + u.email + '">' + u.display + '</option>';
        });
        uscSel.value = d.asignado_a || '';
      } else {
        uscWrap.style.display = 'none';
      }
    }
    document.getElementById('recEditMsg').textContent = '';
    form.style.display = '';
    info.style.display = 'none';
    document.getElementById('btnEditarReclamo').textContent = '✕ Cancelar';
  } else {
    form.style.display = 'none';
    info.style.display = '';
    document.getElementById('btnEditarReclamo').textContent = '✏️ Editar';
  }
}

// --- EDITAR INTERNO (form separado: sin Detectado por / Responsable usuario / USC) ---
function toggleEditarReclamoInterno() {
  var form = document.getElementById('recEditFormInterno');
  var info = document.getElementById('recDetailInfo');
  if (form.style.display === 'none') {
    var d = _reclamoActual;
    if (!d) return;
    document.getElementById('recEditIntTitulo').value = d.titulo || '';
    document.getElementById('recEditIntTipo').value = d.tipo_reclamo || 'error';
    document.getElementById('recEditIntFechaDeteccion').value = d.fecha_deteccion || '';
    document.getElementById('recEditIntAnioCalidad').value = d.anio_calidad || '';
    document.getElementById('recEditIntAnioCalidad').disabled = !(currentRole === 'admin' || currentRole === 'admin_calidad');
    document.getElementById('recEditIntNumeroCalidad').value = d.numero_calidad || '';
    document.getElementById('recEditIntDescripcion').value = d.descripcion || '';
    // Cliente/Obra dropdown desde recProyecto (ya cargado)
    var proySel = document.getElementById('recEditIntProyecto');
    var srcProySel = document.getElementById('recProyecto');
    if (proySel && srcProySel) {
      proySel.innerHTML = '<option value="">— Sin proyecto —</option>';
      Array.from(srcProySel.options).forEach(function(opt) {
        if (opt.value) proySel.innerHTML += '<option value="' + opt.value + '">' + opt.textContent + '</option>';
      });
      proySel.value = d.id_proyecto || '';
    }
    // Área responsable: reasignable solo por admin/admin_calidad. Reusa los
    // <option> del select de área del form de creación de internos.
    var puedeReasignar = (currentRole === 'admin' || currentRole === 'admin_calidad');
    var areaWrap = document.getElementById('recEditIntAreaWrap');
    var areaSel = document.getElementById('recEditIntArea');
    if (areaWrap && areaSel) {
      if (puedeReasignar) {
        areaWrap.style.display = '';
        var srcArea = document.getElementById('recIntAreaDestino');
        areaSel.innerHTML = (srcArea && srcArea.innerHTML)
          ? srcArea.innerHTML
          : '<option value="">— Seleccionar —</option>';
        areaSel.value = d.area_id || '';
      } else {
        areaWrap.style.display = 'none';
      }
    }
    document.getElementById('recEditIntMsg').textContent = '';
    form.style.display = '';
    info.style.display = 'none';
    document.getElementById('btnEditarReclamo').textContent = '✕ Cancelar';
  } else {
    form.style.display = 'none';
    info.style.display = '';
    document.getElementById('btnEditarReclamo').textContent = '✏️ Editar';
  }
}

async function guardarEdicionReclamo() {
  if (!_reclamoActual) return;
  var esCreador = _reclamoActual.creado_por && _reclamoActual.creado_por === currentUserEmail;
  var puedeEditar = (currentRole === 'admin' || currentRole === 'admin_calidad') || (currentRole === 'usc' && esCreador);
  if (_reclamoActual.validacion_resultado && currentRole !== 'admin') puedeEditar = false;
  if (!puedeEditar) { alert('No tienes permiso para editar este reclamo.'); return; }
  var msg = document.getElementById('recEditMsg');
  var titulo = document.getElementById('recEditTitulo').value.trim();
  if (!titulo) { msg.textContent = 'El título es obligatorio'; msg.style.color = '#b42318'; return; }
  msg.textContent = 'Guardando...'; msg.style.color = '#666';
  var editRespSel = document.getElementById('recEditResponsable');
  var editRespEmail = editRespSel.value || null;
  var editRespDisplay = editRespSel.options[editRespSel.selectedIndex] ? editRespSel.options[editRespSel.selectedIndex].getAttribute('data-display') : null;
  var editProySel = document.getElementById('recEditProyecto');
  var editProyVal = editProySel ? editProySel.value : null;
  var body = {
    titulo: titulo,
    descripcion: document.getElementById('recEditDescripcion').value.trim() || null,
    tipo_reclamo: document.getElementById('recEditTipo').value,
    fecha_deteccion: document.getElementById('recEditFechaDeteccion').value || null,
    detectado_por: document.getElementById('recEditDetectadoPor').value || null,
    responsable: editRespDisplay || editRespEmail,
    cubicador_asignado: editRespEmail || '',
    id_calidad: null,
    anio_calidad: parseInt(document.getElementById('recEditAnioCalidad').value) || null,
    numero_calidad: parseInt(document.getElementById('recEditNumeroCalidad').value) || null,
    id_proyecto: (editProyVal && editProyVal.indexOf('asa:') !== 0) ? editProyVal : null,
    asa_job_id: (editProyVal && editProyVal.indexOf('asa:') === 0) ? editProyVal.slice(4) : null,
  };
  // USC Responsable — reasignable solo por admin/admin_calidad (externos).
  if (currentRole === 'admin' || currentRole === 'admin_calidad') {
    var editUscSel = document.getElementById('recEditAsignadoA');
    if (editUscSel) body.asignado_a = editUscSel.value || null;
  }
  var res = await fetch(apiUrl('/reclamos/' + _reclamoActual.id), {
    method: 'PATCH',
    headers: { ...authHeaders(), 'Content-Type': 'application/json' },
    body: JSON.stringify(body)
  });
  if (res.status === 401) { logout(); return; }
  var data = await res.json();
  if (data.ok) {
    msg.textContent = 'Guardado'; msg.style.color = '#4E7F16';
    // 5L.4: avisar si al cambiar el responsable cambió el área y se reinició la causa raíz
    if (data.ishikawa_limpiado_por_area && typeof showToast === 'function') {
      showToast('Cambió el área del reclamo: se reinició la causa raíz (Ishikawa). Vuelve a definirla si corresponde.', 'warning');
    }
    // Close edit form and refresh
    document.getElementById('recEditForm').style.display = 'none';
    document.getElementById('recDetailInfo').style.display = '';
    document.getElementById('btnEditarReclamo').textContent = '✏️ Editar';
    await verReclamo(_reclamoActual.id);
    await loadReclamos();
  } else {
    msg.textContent = 'Error: ' + (data.detail || 'desconocido'); msg.style.color = '#b42318';
  }
}

// --- GUARDAR EDICIÓN INTERNO (form separado) ---
async function guardarEdicionReclamoInterno() {
  if (!_reclamoActual) return;
  var esCreador = _reclamoActual.creado_por && _reclamoActual.creado_por === currentUserEmail;
  var puedeEditar = (currentRole === 'admin' || currentRole === 'admin_calidad') || (currentRole === 'usc' && esCreador);
  if (_reclamoActual.validacion_resultado && currentRole !== 'admin') puedeEditar = false;
  if (!puedeEditar) { alert('No tienes permiso para editar este reclamo.'); return; }
  var msg = document.getElementById('recEditIntMsg');
  var titulo = document.getElementById('recEditIntTitulo').value.trim();
  if (!titulo) { msg.textContent = 'El título es obligatorio'; msg.style.color = '#b42318'; return; }
  msg.textContent = 'Guardando...'; msg.style.color = '#666';
  var editProySel = document.getElementById('recEditIntProyecto');
  var body = {
    titulo: titulo,
    descripcion: document.getElementById('recEditIntDescripcion').value.trim() || null,
    tipo_reclamo: document.getElementById('recEditIntTipo').value,
    fecha_deteccion: document.getElementById('recEditIntFechaDeteccion').value || null,
    anio_calidad: parseInt(document.getElementById('recEditIntAnioCalidad').value) || null,
    numero_calidad: parseInt(document.getElementById('recEditIntNumeroCalidad').value) || null,
    id_proyecto: (editProySel ? editProySel.value : '') || null,
  };
  // Reasignar ÁREA — solo admin/admin_calidad. El backend recalcula el Jefe de
  // Servicio responsable. No se asigna usuario en internos.
  if (currentRole === 'admin' || currentRole === 'admin_calidad') {
    var editAreaSel = document.getElementById('recEditIntArea');
    if (editAreaSel && editAreaSel.value) body.area_id = parseInt(editAreaSel.value) || null;
  }
  var res = await fetch(apiUrl('/reclamos/' + _reclamoActual.id), {
    method: 'PATCH',
    headers: { ...authHeaders(), 'Content-Type': 'application/json' },
    body: JSON.stringify(body)
  });
  if (res.status === 401) { logout(); return; }
  var data = await res.json();
  if (data.ok) {
    msg.textContent = 'Guardado'; msg.style.color = '#4E7F16';
    // 5L.4: avisar si al reasignar el área se reinició la causa raíz
    if (data.ishikawa_limpiado_por_area && typeof showToast === 'function') {
      showToast('Cambió el área del reclamo: se reinició la causa raíz (Ishikawa). Vuelve a definirla si corresponde.', 'warning');
    }
    document.getElementById('recEditFormInterno').style.display = 'none';
    document.getElementById('recDetailInfo').style.display = '';
    document.getElementById('btnEditarReclamo').textContent = '✏️ Editar';
    await verReclamo(_reclamoActual.id);
    if (typeof loadReclamosInternos === 'function') await loadReclamosInternos();
  } else {
    msg.textContent = 'Error: ' + (data.detail || 'desconocido'); msg.style.color = '#b42318';
  }
}

async function guardarAnioNumeroCalidad() {
  if (!_reclamoActual) return;
  var anio = parseInt(document.getElementById('recDetailAnioCalidad').value) || null;
  var num = parseInt(document.getElementById('recDetailNumeroCalidad').value) || null;
  if (anio === (_reclamoActual.anio_calidad || null) && num === (_reclamoActual.numero_calidad || null)) return;
  var body = {};
  body.anio_calidad = anio;
  body.numero_calidad = num;
  var res = await fetch(apiUrl('/reclamos/' + _reclamoActual.id), {
    method: 'PATCH',
    headers: { ...authHeaders(), 'Content-Type': 'application/json' },
    body: JSON.stringify(body)
  });
  if (res.status === 401) { logout(); return; }
  var data = await res.json();
  if (data.ok) { await verReclamo(_reclamoActual.id); await loadReclamos(); }
  else { alert('Error: ' + (data.detail || 'desconocido')); }
}

async function cambiarProyectoReclamo() {
  if (!_reclamoActual) return;
  var val = document.getElementById('recDetailProyecto').value;
  if (val === (_reclamoActual.id_proyecto || '')) return;
  var res = await fetch(apiUrl('/reclamos/' + _reclamoActual.id), {
    method: 'PATCH',
    headers: { ...authHeaders(), 'Content-Type': 'application/json' },
    body: JSON.stringify({ id_proyecto: val || '' })
  });
  if (res.status === 401) { logout(); return; }
  var data = await res.json();
  if (data.ok) { await verReclamo(_reclamoActual.id); await loadReclamos(); }
  else { alert('Error: ' + (data.detail || 'desconocido')); }
}

var reasignarUscReclamo = async function() { return cambiarAsignadoAReclamo(); };

async function cambiarAsignadoAReclamo() {
  if (!_reclamoActual) return;
  var val = document.getElementById('recDetailAsignadoA').value;
  if (val === (_reclamoActual.asignado_a || '')) return;
  var res = await fetch(apiUrl('/reclamos/' + _reclamoActual.id), {
    method: 'PATCH',
    headers: { ...authHeaders(), 'Content-Type': 'application/json' },
    body: JSON.stringify({ asignado_a: val || '' })
  });
  if (res.status === 401) { logout(); return; }
  var data = await res.json();
  if (data.ok) { await verReclamo(_reclamoActual.id); await loadReclamos(); }
  else { alert('Error: ' + (data.detail || 'desconocido')); }
}

async function loadUsuariosUsc() {
  var res = await fetch(apiUrl('/reclamos/usuarios-usc'), { headers: authHeaders() });
  if (res.status === 401) { logout(); return; }
  var data = await res.json();
  var usuarios = data.data || data.usuarios || [];
  
  // Update creation form dropdown
  var createSelect = document.getElementById('recAsignadoA');
  if (createSelect) {
    createSelect.innerHTML = '<option value="">— Auto-asignar —</option>';
    usuarios.forEach(function(u) {
      var opt = document.createElement('option');
      opt.value = u.email;
      opt.textContent = u.display;
      createSelect.appendChild(opt);
    });
  }
  
  // Update detail form dropdown
  var detailSelect = document.getElementById('recDetailAsignadoA');
  if (detailSelect) {
    detailSelect.innerHTML = '<option value="">— Sin asignar —</option>';
    usuarios.forEach(function(u) {
      var opt = document.createElement('option');
      opt.value = u.email;
      opt.textContent = u.display;
      detailSelect.appendChild(opt);
    });
  }
}

function _updateAplicaBadge() {
  var sel = document.getElementById('recDetailAplica');
  if (!sel) return;
  var v = sel.value;
  if (v === 'si') {
    sel.style.background = '#e8f5e9'; sel.style.borderColor = '#4caf50'; sel.style.color = '#2e7d32';
  } else if (v === 'no') {
    sel.style.background = '#ffebee'; sel.style.borderColor = '#e53935'; sel.style.color = '#b42318';
  } else {
    sel.style.background = '#fff8e1'; sel.style.borderColor = '#ffa000'; sel.style.color = '#e65100';
  }
}

function _clearReclamoCausaFields() {
  document.getElementById('recDetailCausaDisplay').value = '';
  document.getElementById('recDetailCategoria').value = '';
  document.getElementById('recDetailSubCausa').value = '';
  document.getElementById('recDetailCodCausa').value = '';
}

function clearReclamoCausa() {
  _clearReclamoCausaFields();
}

async function cambiarAplicaReclamo() {
  if (!_reclamoActual) return;
  var val = document.getElementById('recDetailAplica').value;
  if (val === (_reclamoActual.aplica || 'pendiente')) return;
  var res = await fetch(apiUrl('/reclamos/' + _reclamoActual.id), {
    method: 'PATCH',
    headers: { ...authHeaders(), 'Content-Type': 'application/json' },
    body: JSON.stringify({ aplica: val })
  });
  if (res.status === 401) { logout(); return; }
  var data = await res.json();
  if (data.ok) {
    // Actualizar estado en memoria sin recargar el modal (evita pisar el formulario en edición).
    _reclamoActual.aplica = val;
    if (val === 'no') _clearReclamoCausaFields();
    _updateAplicaBadge();
    if (typeof _applyReclamoDetailPermissions === 'function') _applyReclamoDetailPermissions(_reclamoActual);
    var esInterno = _reclamoActual.tipo_origen === 'interno';
    if (esInterno) {
      if (typeof loadReclamosInternos === 'function') await loadReclamosInternos();
    } else {
      await loadReclamos();
    }
    await loadRecLanding();
  }
  else { alert('Error: ' + (data.detail || 'desconocido')); }
}

// ---- Análisis Causa Raíz ----
async function guardarRespuesta() {
  if (!_reclamoActual) return;
  var msg = document.getElementById('recRespMsg');
  msg.textContent = 'Guardando...'; msg.style.color = '#666';
  try {
    // PATCH no destructivo: el body incluye SOLO los campos con valor real.
    // Un campo vacío no se envía → el backend no lo toca (no borra datos en BD).
    var body = {};
    var _setIf = function(key, val) { if (val !== '' && val != null && !(typeof val === 'number' && isNaN(val))) body[key] = val; };

    _setIf('respuesta_texto', document.getElementById('recDetailRespuestaTexto').value.trim());
    // Método RCA y datos correspondientes
    var metodoRca = (document.querySelector('input[name="recMetodoRca"]:checked') || {}).value || 'ishikawa';
    body.metodo_rca = metodoRca;
    if (metodoRca === 'ishikawa') {
      _setIf('categoria_ishikawa', document.getElementById('recDetailCategoria').value);
      _setIf('sub_causa', document.getElementById('recDetailSubCausa').value);
      _setIf('cod_causa', document.getElementById('recDetailCodCausa').value);
      body.cinco_por_que = null; // limpiar si cambia de método
    } else {
      var pqs = _get5PQData();
      // NO SE BORRA LA CAUSA SI NO HAY CON QUE REEMPLAZARLA (bug del 51, 22-sep).
      // Al elegir 5 Por Qué esto mandaba categoria/sub/cod en null SIEMPRE, asi que
      // una respuesta posterior -aunque el cubicador no tocara el metodo- borraba la
      // causa que ya estaba clasificada. Medido en la auditoria del reclamo 51: la
      // causa se puso el 23-may y la devolucion del 18-jun la dejo vacia.
      // Ahora solo se limpia cuando el 5 Por Qué trae contenido de verdad, o sea
      // cuando hay un analisis nuevo que efectivamente reemplaza al anterior.
      if (pqs.length > 0) {
        body.cinco_por_que = pqs;
        body.categoria_ishikawa = null;   // el 5 Por Qué reemplaza a la causa Ishikawa
        body.sub_causa = null;
        body.cod_causa = null;
      }
    }
    // area_aplica ya no se envía: el área real vive en area_id (inferida del responsable).
    _setIf('fecha_analisis', document.getElementById('recDetailFechaAnalisis').value);
    // fecha_fin_analisis NO se envía: la pone el backend al enviar a validación y la
    // borra si el reclamo vuelve al analista.
    _setIf('kilos_mal_fabricados', parseFloat(document.getElementById('recDetailKilosMal').value));
    _setIf('tiempo_respuesta', parseInt(document.getElementById('recTiempoRespuestaAnalisis').value));
    // unidad solo si hay un tiempo asociado
    if (body.tiempo_respuesta != null) {
      body.tiempo_respuesta_unidad = document.getElementById('recTiempoRespuestaUnidadAnalisis').value || 'horas';
    }
    // Auto-change state to "en_analisis" if current state is "abierto"
    if (_reclamoActual.estado === 'abierto') {
      body.estado = 'en_analisis';
    }
    var res = await fetch(apiUrl('/reclamos/' + _reclamoActual.id), {
      method: 'PATCH',
      headers: { ...authHeaders(), 'Content-Type': 'application/json' },
      body: JSON.stringify(body)
    });
    if (res.status === 401) { logout(); return; }
    var data = await res.json();
    if (data.ok) {
      msg.textContent = 'Respuesta guardada'; msg.style.color = '#4E7F16';
      setTimeout(function() { msg.textContent = ''; }, 2000);
      var esInterno = _reclamoActual && _reclamoActual.tipo_origen === 'interno';
      await verReclamo(_reclamoActual.id);
      if (esInterno) {
        if (typeof loadReclamosInternos === 'function') await loadReclamosInternos();
      } else {
        await loadReclamos();
      }
      await loadRecLanding();
    } else {
      msg.textContent = 'Error: ' + (data.detail || 'desconocido'); msg.style.color = '#b42318';
    }
  } catch (err) {
    console.error('[guardarRespuesta] Error:', err);
    msg.textContent = 'Error JS: ' + err.message; msg.style.color = '#b42318';
  }
}

// ---- Acciones (medidas correctivas/preventivas) ----
var _accionEnEdicion = null; // id de la acción en edición, o null si es alta

// Router del botón: crea (POST) o actualiza (PATCH) según el modo.
async function agregarAccion() {
  if (_accionEnEdicion !== null) return _guardarEdicionAccion();
  if (!_reclamoActual) return;
  var desc = document.getElementById('recNuevaAccionDesc').value.trim();
  var responsable = document.getElementById('recNuevaAccionResp').value;

  // Validaciones requeridas
  if (!desc) {
    alert('⚠️ La descripción es requerida');
    document.getElementById('recNuevaAccionDesc').focus();
    return;
  }

  if (!responsable || responsable.trim() === '') {
    alert('⚠️ Debes asignar un responsable para la acción');
    var respField = document.getElementById('recNuevaAccionRespSearch') || document.getElementById('recNuevaAccionResp');
    respField.style.borderColor = '#f44336';
    respField.style.backgroundColor = '#ffebee';
    respField.focus();
    setTimeout(function() {
      respField.style.borderColor = '#e0e0e0';
      respField.style.backgroundColor = '';
    }, 2000);
    return;
  }

  // Guardar estado actual del formulario para preservar datos
  var formState = {
    tipo: document.getElementById('recNuevaAccionTipo').value,
    responsable: responsable,
    responsable_email: (document.getElementById('recNuevaAccionRespEmail') || {}).value || null,
    fecha_prevista: document.getElementById('recNuevaAccionFecha').value
  };

  var body = {
    tipo: formState.tipo,
    descripcion: desc,
    responsable: formState.responsable,
    responsable_email: formState.responsable_email,
    fecha_prevista: formState.fecha_prevista || null,
  };

  var res = await fetch(apiUrl('/reclamos/' + _reclamoActual.id + '/acciones'), {
    method: 'POST',
    headers: { ...authHeaders(), 'Content-Type': 'application/json' },
    body: JSON.stringify(body)
  });
  if (res.status === 401) { logout(); return; }
  var data = await res.json();
  if (data.ok) {
    // Solo limpiar la descripción, preservar el resto del formulario
    document.getElementById('recNuevaAccionDesc').value = '';

    // Mostrar feedback temporal con responsable
    var descField = document.getElementById('recNuevaAccionDesc');
    var originalPlaceholder = descField.placeholder;
    var responsableName = formState.responsable;
    descField.placeholder = '✅ Acción asignada a ' + responsableName + '. Ingresa otra descripción...';
    descField.style.background = '#e8f5e9';

    // Restaurar estado normal después de 2 segundos
    setTimeout(function() {
      descField.placeholder = originalPlaceholder;
      descField.style.background = '';
    }, 2000);

    // Recargar solo la lista de acciones, no todo el reclamo
    await refreshAccionesList();

    // Poner foco en la descripción para facilitar agregar otra acción
    descField.focus();

  } else {
    alert('Error: ' + (data.detail || 'desconocido'));
  }
}

// 5L.3: entra en modo edición cargando los valores de la acción en el formulario.
function editarAccion(accionId) {
  var acciones = window._recAccionesCache || [];
  var a = acciones.filter(function(x) { return x.id === accionId; })[0];
  if (!a) return;
  _accionEnEdicion = accionId;
  document.getElementById('recNuevaAccionTipo').value = a.tipo || 'inmediata';
  document.getElementById('recNuevaAccionDesc').value = a.descripcion || '';
  document.getElementById('recNuevaAccionResp').value = a.responsable || '';
  var emailHidden = document.getElementById('recNuevaAccionRespEmail');
  // Preferir el email guardado; si es legacy (sin email) resolverlo desde el nombre.
  if (emailHidden) emailHidden.value = a.responsable_email || (window._recAccionRespEmailMap || {})[a.responsable] || '';
  var searchField = document.getElementById('recNuevaAccionRespSearch');
  if (searchField) searchField.value = a.responsable || '';
  document.getElementById('recNuevaAccionFecha').value = a.fecha_prevista || '';
  var estadoSel = document.getElementById('recNuevaAccionEstado');
  if (estadoSel) estadoSel.value = a.estado || 'pendiente';
  // Mostrar campo estado + botones de edición
  document.getElementById('recAccionEstadoWrap').style.display = '';
  document.getElementById('btnAccionCancelEdit').style.display = '';
  var submitBtn = document.getElementById('btnAccionSubmit');
  submitBtn.textContent = '💾 Actualizar';
  document.getElementById('recNuevaAccionDesc').focus();
}

function cancelarEdicionAccion() {
  _accionEnEdicion = null;
  document.getElementById('recAccionEstadoWrap').style.display = 'none';
  document.getElementById('btnAccionCancelEdit').style.display = 'none';
  document.getElementById('btnAccionSubmit').textContent = '+ Agregar';
  limpiarFormularioAcciones();
}

async function _guardarEdicionAccion() {
  if (!_reclamoActual || _accionEnEdicion === null) return;
  var desc = document.getElementById('recNuevaAccionDesc').value.trim();
  var responsable = document.getElementById('recNuevaAccionResp').value;
  if (!desc) { alert('⚠️ La descripción es requerida'); return; }
  if (!responsable || responsable.trim() === '') { alert('⚠️ Debes asignar un responsable'); return; }
  var body = {
    tipo: document.getElementById('recNuevaAccionTipo').value,
    descripcion: desc,
    responsable: responsable,
    responsable_email: (document.getElementById('recNuevaAccionRespEmail') || {}).value || null,
    fecha_prevista: document.getElementById('recNuevaAccionFecha').value || null,
    estado: document.getElementById('recNuevaAccionEstado').value,
  };
  var res = await fetch(apiUrl('/reclamos/' + _reclamoActual.id + '/acciones/' + _accionEnEdicion), {
    method: 'PATCH',
    headers: { ...authHeaders(), 'Content-Type': 'application/json' },
    body: JSON.stringify(body)
  });
  if (res.status === 401) { logout(); return; }
  var data = await res.json();
  if (data.ok) {
    cancelarEdicionAccion();
    await refreshAccionesList();
  } else {
    alert('Error: ' + (data.detail || 'desconocido'));
  }
}

// Función optimizada para recargar solo las acciones sin perder datos del formulario
async function refreshAccionesList() {
  if (!_reclamoActual) return;
  
  try {
    var detail = await apiGet('/reclamos/' + _reclamoActual.id);
    if (detail) {
      renderAcciones(_normalizeReclamoDetail(detail).acciones_normalized);
    }
  } catch (error) {
    console.error('Error al recargar acciones:', error);
    // Fallback: recargar todo el reclamo si falla la carga parcial
    await verReclamo(_reclamoActual.id);
  }
}

async function eliminarAccion(accionId) {
  if (!_reclamoActual) return;
  if (!confirm('¿Eliminar esta acción?')) return;
  var res = await fetch(apiUrl('/reclamos/' + _reclamoActual.id + '/acciones/' + accionId), {
    method: 'DELETE', headers: authHeaders()
  });
  if (res.status === 401) { logout(); return; }
  var data = await res.json();
  if (data.ok) { 
    // Recargar solo la lista de acciones, no todo el reclamo
    await refreshAccionesList();
  }
  else { alert('Error: ' + (data.detail || 'desconocido')); }
}

// Combobox de responsable en acciones: sincroniza texto→hidden (display) y
// resuelve el email estable desde el mapa (5L.13-A).
function _onAccionRespInput(texto) {
  var t = texto.trim();
  var hidden = document.getElementById('recNuevaAccionResp');
  if (hidden) hidden.value = t;
  var hiddenEmail = document.getElementById('recNuevaAccionRespEmail');
  if (hiddenEmail) hiddenEmail.value = (window._recAccionRespEmailMap || {})[t] || '';
}

// Función para limpiar el formulario de acciones manualmente
function limpiarFormularioAcciones() {
  document.getElementById('recNuevaAccionDesc').value = '';
  document.getElementById('recNuevaAccionResp').value = '';
  var emailHidden = document.getElementById('recNuevaAccionRespEmail');
  if (emailHidden) emailHidden.value = '';
  var searchField = document.getElementById('recNuevaAccionRespSearch');
  if (searchField) searchField.value = '';
  document.getElementById('recNuevaAccionFecha').value = '';
  document.getElementById('recNuevaAccionTipo').value = 'inmediata';
  
  // Mostrar feedback
  var descField = document.getElementById('recNuevaAccionDesc');
  var originalPlaceholder = descField.placeholder;
  descField.placeholder = 'Formulario limpiado';
  descField.style.background = '#fff3e0';
  
  setTimeout(function() {
    descField.placeholder = originalPlaceholder;
    descField.style.background = '';
  }, 1000);
  
  descField.focus();
}

// ---- Imágenes: Drop Zone System ----
var _recCreateStagedFiles = [];

// `extra` lleva lo que necesita el pegado con Ctrl+V (shared/uploads.js):
//   scopeId — el trozo de pantalla al que pertenece la zona. Tener el foco ahí adentro
//             la ARMA, así el recorte cae donde el usuario está trabajando.
//   hintId  — el texto de la zona, para poder decir "o pega con Ctrl+V" cuando está armada.
function _initDropZone(zoneId, fileInputId, onFiles, extra) {
  var opts = {
    fileFilter: function(file) {
      return !!(file && file.type && file.type.startsWith('image/'));
    }
  };
  if (extra) for (var k in extra) if (extra.hasOwnProperty(k)) opts[k] = extra[k];
  return bindDropZone(zoneId, fileInputId, onFiles, opts);
}


function _addCreatePreview(files) {
  appendImagePreviewItems(files, _recCreateStagedFiles, {
    previewId: 'recCreatePreview',
    emptyHintId: 'recCreateDropMsg'
  });
}

async function _uploadFilesWithTipo(files, tipo, msgElId) {
  if (!_reclamoActual) return;
  var msg = document.getElementById(msgElId);
  if (msg) { msg.textContent = 'Subiendo ' + files.length + ' imagen(es)...'; msg.style.color = '#666'; }
  try {
    var result = await uploadFilesSequentially(files, {
      buildRequest: function(file) {
        var formData = new FormData();
        formData.append('file', file);
        formData.append('tipo', tipo);
        return {
          url: apiUrl('/reclamos/' + _reclamoActual.id + '/imagenes'),
          fetchOptions: { method: 'POST', headers: authHeaders(), body: formData }
        };
      },
      onUnauthorized: logout
    });
    if (!result.ok) {
      if (msg && !result.unauthorized) {
        msg.textContent = 'Error: ' + (result.detail || 'desconocido');
        msg.style.color = '#b42318';
      }
      return;
    }
    if (msg) { msg.textContent = files.length + ' imagen(es) subida(s)'; msg.style.color = '#4E7F16'; setTimeout(function() { msg.textContent = ''; }, 3000); }
    await verReclamo(_reclamoActual.id, { preserveAnalysisDraft: true });
  } catch (err) {
    console.error('[_uploadFilesWithTipo] Error:', err);
    if (msg) { msg.textContent = 'Error de red al subir imagen'; msg.style.color = '#b42318'; }
  }
}

function initRecImageDropZones() {
  // El formulario de CREAR es la única zona visible mientras ese modal está abierto, así
  // que no necesita scope: el pegado la encuentra por descarte.
  _initDropZone('recCreateDropZone', 'recCreateFileInput', _addCreatePreview,
    { hintId: 'recCreateDropMsg', activeBorderColor: '#7b1fa2' });
  _initDropZone('recDetailDropZone', 'recDetailFileInput',
    function(files) { _uploadFilesWithTipo(files, 'antecedente', 'recImagenMsg'); },
    { scopeId: 'recSeccionAntecedentes', hintId: 'recDetailDropMsg', activeBorderColor: '#c62828' });
  _initDropZone('recRespDropZone', 'recRespFileInput',
    function(files) { _uploadFilesWithTipo(files, 'respuesta', 'recRespImagenMsg'); },
    { scopeId: 'recSeccionAnalisis', hintId: 'recRespDropMsg', activeBorderColor: '#1565c0' });
}

async function eliminarImagen(imgId) {
  if (!_reclamoActual) return;
  if (!confirm('¿Eliminar esta imagen?')) return;
  var res = await fetch(apiUrl('/reclamos/' + _reclamoActual.id + '/imagenes/' + imgId), {
    method: 'DELETE', headers: authHeaders()
  });
  if (res.status === 401) { logout(); return; }
  var data = await res.json();
  if (data.ok) { await verReclamo(_reclamoActual.id, { preserveAnalysisDraft: true }); }
  else { alert('Error: ' + (data.detail || 'desconocido')); }
}

// ---- Seguimientos ----
// El seguimiento MANUAL se eliminó (5L.5): el timeline se alimenta solo de los
// cambios de estado del flujo (auto). No hay función agregarSeguimiento.

async function eliminarReclamo() {
  if (!_reclamoActual) return;
  if (!confirm('¿Eliminar reclamo #' + _reclamoActual.id + ' "' + _reclamoActual.titulo + '"? Esta acción no se puede deshacer.')) return;
  var res = await fetch(apiUrl('/reclamos/' + _reclamoActual.id), {
    method: 'DELETE', headers: authHeaders()
  });
  if (res.status === 401) { logout(); return; }
  var data = await res.json();
  if (data.ok) {
    var esInterno = _reclamoActual && _reclamoActual.tipo_origen === 'interno';
    _reclamoActual = null;
    closeReclamoModal();
    if (esInterno) {
      if (typeof loadReclamosInternos === 'function') await loadReclamosInternos();
    } else {
      await loadReclamos();
    }
    await loadRecLanding();
  } else {
    alert('Error: ' + (data.detail || 'desconocido'));
  }
}

// ---- Selector método RCA (Ishikawa / 5 Por Qué) ----

function _toggle5PQDetalle() {
  var detalle = document.getElementById('rec5PQDetalle');
  var icon = document.getElementById('rec5PQToggleIcon');
  if (!detalle) return;
  var abierto = detalle.style.display !== 'none';
  detalle.style.display = abierto ? 'none' : '';
  if (icon) icon.textContent = abierto ? '▶ mostrar' : '▼ ocultar';
}

function _open5PQDetalle() {
  var detalle = document.getElementById('rec5PQDetalle');
  var icon = document.getElementById('rec5PQToggleIcon');
  if (detalle) detalle.style.display = '';
  if (icon) icon.textContent = '▼ ocultar';
}

function _onRcaMetodoChange() {
  var metodo = document.querySelector('input[name="recMetodoRca"]:checked');
  if (!metodo) return;
  var isIsh = metodo.value === 'ishikawa';
  var bloqueIsh = document.getElementById('recBloqueIshikawa');
  var bloque5PQ = document.getElementById('recBloque5PQ');
  if (bloqueIsh) bloqueIsh.style.display = isIsh ? '' : 'none';
  if (bloque5PQ) bloque5PQ.style.display = isIsh ? 'none' : '';
  if (!isIsh) {
    _open5PQDetalle();
    if (document.getElementById('rec5PQItems').children.length === 0) _agregar5PQ();
  }
}

function _setRcaMetodo(metodo) {
  var isIsh = metodo !== '5_por_que';
  var radioTarget = document.getElementById(isIsh ? 'recRcaRadioIshikawa' : 'recRcaRadio5PQ');
  var radioOther  = document.getElementById(isIsh ? 'recRcaRadio5PQ' : 'recRcaRadioIshikawa');
  if (radioTarget) radioTarget.checked = true;
  if (radioOther)  radioOther.checked  = false;
  // Forzar bloque directamente para evitar problemas cuando el radio está disabled
  var bloqueIsh = document.getElementById('recBloqueIshikawa');
  var bloque5PQ = document.getElementById('recBloque5PQ');
  if (bloqueIsh) bloqueIsh.style.display = isIsh ? '' : 'none';
  if (bloque5PQ) bloque5PQ.style.display = isIsh ? 'none' : '';
  if (!isIsh) {
    _open5PQDetalle();
    if (document.getElementById('rec5PQItems').children.length === 0) _agregar5PQ();
  }
}

// ---- 5 Por Qué ----

var _5PQ_MAX = 5;
var _5PQ_LABELS = ['¿Por qué ocurrió?', '¿Por qué?', '¿Por qué?', '¿Por qué?', '¿Y por qué?'];

function _agregar5PQ() {
  var cont = document.getElementById('rec5PQItems');
  if (!cont) return;
  var n = cont.children.length;
  if (n >= _5PQ_MAX) return;
  var label = (n === 0) ? '¿Por qué ocurrió?' : (n === _5PQ_MAX - 1) ? '¿Y por qué? (causa raíz)' : '¿Por qué?';
  var num = n + 1;
  var row = document.createElement('div');
  row.style.cssText = 'display:flex; align-items:flex-start; gap:6px;';
  row.innerHTML =
    '<div style="min-width:20px; padding-top:7px; font-size:11px; color:#888; font-weight:600;">' + num + '.</div>' +
    '<div style="flex:1;">' +
      '<label style="font-size:10px; color:#888; text-transform:uppercase; letter-spacing:0.4px;">' + label + '</label>' +
      '<textarea id="rec5PQ_' + n + '" rows="2" style="width:100%; font-size:12px; resize:vertical;" placeholder="Respuesta ' + num + '..."></textarea>' +
    '</div>' +
    (n > 0 ? '<button type="button" onclick="_eliminar5PQ(this)" title="Quitar" style="margin-top:18px; background:none; border:none; color:#b42318; font-size:14px; cursor:pointer; padding:0 4px;">✕</button>' : '');
  cont.appendChild(row);
  var btn = document.getElementById('rec5PQAgregarBtn');
  if (btn) btn.style.display = (cont.children.length >= _5PQ_MAX) ? 'none' : '';
}

function _eliminar5PQ(btn) {
  var cont = document.getElementById('rec5PQItems');
  if (!cont) return;
  btn.parentElement.remove();
  // Renumerar
  Array.from(cont.children).forEach(function(row, i) {
    var num = i + 1;
    var numEl = row.querySelector('div');
    if (numEl) numEl.textContent = num + '.';
    var ta = row.querySelector('textarea');
    if (ta) { ta.id = 'rec5PQ_' + i; ta.placeholder = 'Respuesta ' + num + '...'; }
  });
  var btn2 = document.getElementById('rec5PQAgregarBtn');
  if (btn2) btn2.style.display = (cont.children.length >= _5PQ_MAX) ? 'none' : '';
}

function _get5PQData() {
  var cont = document.getElementById('rec5PQItems');
  if (!cont) return [];
  var result = [];
  Array.from(cont.children).forEach(function(row, i) {
    var ta = document.getElementById('rec5PQ_' + i);
    var txt = ta ? ta.value.trim() : '';
    if (txt) result.push({ n: i + 1, texto: txt });
  });
  return result;
}

function _render5PQData(items) {
  var cont = document.getElementById('rec5PQItems');
  if (!cont) return;
  cont.innerHTML = '';
  if (!items || items.length === 0) {
    _open5PQDetalle();
    _agregar5PQ();
    return;
  }
  // Hay datos: arrancar plegado, el usuario abre si quiere editar
  var detalle = document.getElementById('rec5PQDetalle');
  var icon = document.getElementById('rec5PQToggleIcon');
  if (detalle) detalle.style.display = 'none';
  if (icon) icon.textContent = '▶ mostrar';
  items.forEach(function(item) {
    var n = cont.children.length;
    var label = (n === 0) ? '¿Por qué ocurrió?' : (n === _5PQ_MAX - 1) ? '¿Y por qué? (causa raíz)' : '¿Por qué?';
    var row = document.createElement('div');
    row.style.cssText = 'display:flex; align-items:flex-start; gap:6px;';
    row.innerHTML =
      '<div style="min-width:20px; padding-top:7px; font-size:11px; color:#888; font-weight:600;">' + (n + 1) + '.</div>' +
      '<div style="flex:1;">' +
        '<label style="font-size:10px; color:#888; text-transform:uppercase; letter-spacing:0.4px;">' + label + '</label>' +
        '<textarea id="rec5PQ_' + n + '" rows="2" style="width:100%; font-size:12px; resize:vertical;" placeholder="Respuesta ' + (n+1) + '...">' + (item.texto || '') + '</textarea>' +
      '</div>' +
      (n > 0 ? '<button type="button" onclick="_eliminar5PQ(this)" title="Quitar" style="margin-top:18px; background:none; border:none; color:#b42318; font-size:14px; cursor:pointer; padding:0 4px;">✕</button>' : '');
    cont.appendChild(row);
  });
  var btn = document.getElementById('rec5PQAgregarBtn');
  if (btn) btn.style.display = (cont.children.length >= _5PQ_MAX) ? 'none' : '';
}

// ---- Matriz Ishikawa: carga + disponibilidad ----

// Carga la matriz Ishikawa del área en _ishikawaData, con cache por área.
// Fuente única de verdad usada tanto por el modal como por la preselección
// del método RCA. Sin area_id, el backend devuelve la matriz global.
async function _cargarMatrizIshikawa(areaId) {
  var cacheKey = 'ish_' + (areaId || 'global');
  if (!_ishikawaData || _ishikawaData._cacheKey !== cacheKey) {
    var url = '/reclamos/ishikawa' + (areaId ? '?area_id=' + areaId : '');
    _ishikawaData = await apiGet(url);
    if (_ishikawaData) _ishikawaData._cacheKey = cacheKey;
  }
  return _ishikawaData;
}

// True si la matriz cargada es USABLE: tiene al menos una sub-causa (activa).
// No basta con que existan categorías vacías — una matriz con categorías pero
// sin causas se mostraría como Ishikawa con un modal vacío, rompiendo el flujo.
function _ishikawaTieneCategorias() {
  if (!_ishikawaData) return false;
  var cats = _ishikawaData.data || _ishikawaData.categorias;
  if (!cats || !cats.length) return false;
  return cats.some(function(c) {
    var subs = c.subcausas || c.sub_causas || [];
    return subs.length > 0;
  });
}

// Decide el método RCA al abrir un reclamo:
//  - Si el reclamo ya tiene metodo_rca guardado, se respeta.
//  - Si NO tiene método y el área no tiene matriz Ishikawa → 5 Por Qué.
//  - Si el área no tiene matriz, Ishikawa queda deshabilitado (no seleccionable).
async function _initRcaMetodoParaReclamo(data) {
  var areaId = data && data.area_id;
  await _cargarMatrizIshikawa(areaId);
  var hayMatriz = _ishikawaTieneCategorias();

  // Flag global: fuente de verdad para que detail-permissions deshabilite Ishikawa
  // sin depender del orden async/sync entre render y permisos.
  window._areaSinMatrizIshikawa = !hayMatriz;

  // Si el área NO tiene matriz Ishikawa, no se puede usar ese método: forzar
  // 5 Por Qué aunque el reclamo tenga metodo_rca='ishikawa' guardado de antes
  // (p.ej. la matriz se vació o el método quedó mal seteado). Solo se respeta
  // lo guardado cuando efectivamente hay matriz disponible.
  var metodo = data.metodo_rca;
  if (!hayMatriz) {
    metodo = '5_por_que';
  } else if (!metodo) {
    metodo = 'ishikawa';
  }

  // Atenuar visualmente la opción Ishikawa cuando no hay matriz.
  var radioIsh = document.getElementById('recRcaRadioIshikawa');
  var labelIsh = radioIsh ? radioIsh.closest('label') : null;
  if (labelIsh) {
    labelIsh.style.opacity = hayMatriz ? '' : '0.45';
    labelIsh.title = hayMatriz ? '' : 'Esta área no tiene matriz Ishikawa configurada';
    labelIsh.style.cursor = hayMatriz ? 'pointer' : 'not-allowed';
  }

  _setRcaMetodo(metodo);
  if (metodo === '5_por_que') {
    _render5PQData(data.cinco_por_que || []);
  } else {
    var cont = document.getElementById('rec5PQItems');
    if (cont) cont.innerHTML = '';
  }

  // Re-aplicar permisos para que el bloqueo del radio Ishikawa quede consistente
  // (esta función es async; los permisos ya corrieron de forma síncrona antes).
  if (typeof _applyReclamoDetailPermissions === 'function' && _reclamoActual) {
    _applyReclamoDetailPermissions(_reclamoActual);
  }
}

// ---- Ishikawa Modal ----
async function abrirIshikawaModal(target) {
  _ishikawaTarget = target || 'create';
  // Reclamo ya enviado: la matriz se consulta, no se cambia.
  var soloLectura = _ishikawaEsSoloConsulta(_ishikawaTarget);

  // Preserve existing selection if it exists. Las pantallas que NO son el formulario del
  // reclamo —'analisis' (análisis histórico) y 'auditoria' (la causa de una barra
  // auditada)— no tienen esos campos: exponen su selección y su área en una función
  // global, y reciben la elegida por otra. Así el mismo modal con la misma matriz sirve
  // para las tres, que es como se evita tener tres matrices desincronizadas.
  var _desdeLaPantalla = { analisis: window.ahIshikawa, auditoria: window.audIshikawa };
  var _lector = _desdeLaPantalla[_ishikawaTarget];
  var ext = _lector ? _lector() : null;
  var existingCat = ext ? (ext.categoria || '') : document.getElementById('recDetailCategoria').value;
  var existingSub = ext ? (ext.sub_causa || '') : document.getElementById('recDetailSubCausa').value;
  var existingCod = ext ? (ext.cod_causa || '') : document.getElementById('recDetailCodCausa').value;
  
  if (existingCat && existingSub && existingCod) {
    _ishikawaSelection = { categoria: existingCat, sub_causa: existingSub, cod_causa: existingCod };
    var catLabel = _recIshikawaLabels[existingCat] || existingCat;
    document.getElementById('ishikawaSelectedDisplay').textContent = '[' + existingCod + '] ' + catLabel + ' > ' + existingSub;
  } else {
    _ishikawaSelection = { categoria: '', sub_causa: '', cod_causa: '' };
    document.getElementById('ishikawaSelectedDisplay').textContent = 'Ninguna';
  }

  // Cargar matriz del área actual del reclamo (con cache por área)
  var areaId = ext ? ext.area_id : (_reclamoActual && _reclamoActual.area_id);
  await _cargarMatrizIshikawa(areaId);
  // Si el área no tiene matriz Ishikawa, sugerir 5 Por Qué y cerrar
  if (!_ishikawaTieneCategorias()) { _avisarSinMatrizIshikawa(soloLectura); return; }
  _pintarMatrizIshikawa(_ishikawaData.data || _ishikawaData.categorias, soloLectura);
  _modoIshikawaModal(soloLectura);
  showModal('ishikawaModal', '');
}

function _ishikawaEsSoloConsulta(target) {
  return target === 'detail' && !!window._ishikawaSoloLectura;
}

function _avisarSinMatrizIshikawa(soloLectura) {
  if (soloLectura) { alert('Esta área no tiene una matriz Ishikawa configurada.'); return; }
  alert('Esta área no tiene una matriz Ishikawa configurada. Usa el método "5 Por Qué".');
  _setRcaMetodo('5_por_que');
}

// Pinta la matriz del área; la causa elegida queda destacada. En sólo consulta los
// radios no se pueden marcar.
function _pintarMatrizIshikawa(cats, soloLectura) {
  var bloqueo = soloLectura ? ' disabled' : '';
  var cursor = soloLectura ? 'default' : 'pointer';
  document.getElementById('ishikawaGrid').innerHTML = cats.map(function(cat) {
    var color = _ishikawaCatColors[cat.key] || '#666';
    return '<div style="border:2px solid ' + color + '; border-radius:8px; overflow:hidden;">' +
      '<div style="background:' + color + '; color:#fff; padding:6px 10px; font-weight:600; font-size:13px;">' + cat.label + '</div>' +
      '<div style="padding:6px 8px; max-height:220px; overflow-y:auto;">' +
      cat.subcausas.map(function(sc) { return _filaCausaIshikawa(cat.key, sc, bloqueo, cursor); }).join('') +
      '</div></div>';
  }).join('');
}

function _filaCausaIshikawa(catKey, sc, bloqueo, cursor) {
  var value = catKey + '|' + sc.cod + '|' + sc.texto;
  var elegida = _ishikawaSelection.categoria === catKey && _ishikawaSelection.cod_causa === sc.cod;
  var marca = elegida ? ' font-weight:700; background:#EEF6E2;' : '';
  return '<label style="display:block; padding:3px 0; font-size:11px; cursor:' + cursor + '; line-height:1.3;' + marca + '">' +
    '<input type="radio" name="ishikawa_causa" value="' + value + '" ' + (elegida ? 'checked' : '') + bloqueo + ' ' +
    'onchange="seleccionarIshikawa(this)" style="margin-right:4px;" />' +
    '<strong>[' + sc.cod + ']</strong> ' + sc.texto +
    '</label>';
}

// Sólo consulta: sin Confirmar, «Cerrar» en vez de «Cancelar» y el aviso visible.
function _modoIshikawaModal(soloLectura) {
  document.getElementById('ishikawaBtnConfirmar').style.display = soloLectura ? 'none' : '';
  document.getElementById('ishikawaBtnCancelar').textContent = soloLectura ? 'Cerrar' : 'Cancelar';
  document.getElementById('ishikawaSoloLectura').style.display = soloLectura ? '' : 'none';
}

function seleccionarIshikawa(radio) {
  var parts = radio.value.split('|');
  _ishikawaSelection = { categoria: parts[0], cod_causa: parts[1], sub_causa: parts[2] };
  var catLabel = _recIshikawaLabels[parts[0]] || parts[0];
  document.getElementById('ishikawaSelectedDisplay').textContent = '[' + parts[1] + '] ' + catLabel + ' > ' + parts[2];
}

function confirmarIshikawa() {
  if (!_ishikawaSelection.categoria) { alert('Selecciona una causa primero'); return; }
  var _haciaLaPantalla = { analisis: window.ahCausaElegida, auditoria: window.audCausaElegida };
  var _escritor = _haciaLaPantalla[_ishikawaTarget];
  if (_escritor) {
    _escritor(_ishikawaSelection);
    cerrarIshikawaModal();
    return;
  }
  var displayText = '[' + _ishikawaSelection.cod_causa + '] ' + (_recIshikawaLabels[_ishikawaSelection.categoria] || '') + ' > ' + _ishikawaSelection.sub_causa;
  document.getElementById('recDetailCausaDisplay').value = displayText;
  document.getElementById('recDetailCategoria').value = _ishikawaSelection.categoria;
  document.getElementById('recDetailSubCausa').value = _ishikawaSelection.sub_causa;
  document.getElementById('recDetailCodCausa').value = _ishikawaSelection.cod_causa;
  cerrarIshikawaModal();
}

function cerrarIshikawaModal() {
  hideModal('ishikawaModal');
}

// ESC to close Ishikawa modal
document.addEventListener('keydown', function(e) {
  if (e.key === 'Escape') {
    if (isModalOpen('ishikawaModal')) {
      cerrarIshikawaModal();
    }
  }
});
