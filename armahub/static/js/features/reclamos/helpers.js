// ArmaHub Reclamos — Helpers & Normalizers
// Split from index.js (PC.17.2)

// --- Ayudas de pantalla (si el elemento no está, no hacen nada) ---
// Ponen el display de un elemento por su id.
function _recDisplay(id, valor) {
  var el = document.getElementById(id);
  if (el) el.style.display = valor;
}
// Lo muestran ('') u ocultan ('none').
function _recMostrar(id, visible) { _recDisplay(id, visible ? '' : 'none'); }
// Habilitan o deshabilitan un control por su id (deshabilitado = true/false).
function _recDeshabilitar(id, deshabilitado) {
  var el = document.getElementById(id);
  if (el) el.disabled = deshabilitado;
}
function _recDeshabilitarVarios(ids, deshabilitado) {
  ids.forEach(function(id) { _recDeshabilitar(id, deshabilitado); });
}

// ¿Es admin o admin_calidad (Calidad)?
function _recEsAdmin() {
  return currentRole === 'admin' || currentRole === 'admin_calidad';
}

// Texto con su color en un elemento de mensaje.
function _recMsg(el, texto, color) {
  el.textContent = texto;
  el.style.color = color;
}

// Valor de un campo de texto, o null si está vacío.
function _recValorONull(id) {
  return document.getElementById(id).value || null;
}

// Valor de un campo de texto sin espacios en los bordes, o null si queda vacío.
function _recTextoONull(id) {
  return document.getElementById(id).value.trim() || null;
}

// Valor de un campo como entero, o null si no es un número.
function _recEnteroONull(id) {
  return parseInt(document.getElementById(id).value) || null;
}

// Pone el valor de un campo si el campo existe.
function _recValorSiExiste(id, valor) {
  var el = document.getElementById(id);
  if (el) el.value = valor;
}

// Llamada a la API con cuerpo JSON (o sin cuerpo en un DELETE). Devuelve la respuesta ya leída,
// o `undefined` si la sesión venció (ya se llamó logout()).
async function _recFetchJson(url, metodo, body) {
  var opciones = (body === undefined)
    ? { method: metodo, headers: authHeaders() }
    : { method: metodo, headers: { ...authHeaders(), 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
  var res = await fetch(url, opciones);
  if (res.status === 401) { logout(); return undefined; }
  return await res.json();
}

// PATCH /reclamos/{id}: el cuerpo lleva sólo los campos a tocar.
async function _recPatch(id, body) {
  return await _recFetchJson(apiUrl('/reclamos/' + id), 'PATCH', body);
}

// Recarga la lista que corresponde al reclamo: la de internos o la de clientes.
async function _recargarListaReclamos(esInterno) {
  if (esInterno) {
    if (typeof loadReclamosInternos === 'function') await loadReclamosInternos();
  } else {
    await loadReclamos();
  }
}

// Agrega al cuerpo del PATCH el campo sólo si trae un valor real (PATCH no destructivo).
function _agregarSiHayValor(body, key, val) {
  if (val !== '' && val != null && !(typeof val === 'number' && isNaN(val))) body[key] = val;
}

function _calcDiasReclamo(r) {
  if (!r.fecha_creacion) return null;
  var creacion = r.fecha_creacion.substring(0, 10);
  // Reclamos anteriores al corte: contar desde fecha operativa
  var inicio = creacion < _FECHA_OPERATIVA ? new Date(_FECHA_OPERATIVA) : new Date(creacion);
  var fin = r.fecha_cierre ? new Date(r.fecha_cierre.substring(0, 10)) : new Date();
  // Truncar fin a medianoche para evitar redondeo por hora actual
  fin.setHours(0, 0, 0, 0);
  var dias = Math.floor((fin - inicio) / 86400000);
  return dias < 0 ? 0 : dias;
}

function _diasHeatColor(dias) {
  if (dias === null) return '';
  if (dias <= 3) return '#4CAF50';
  if (dias <= 7) return '#7EBA27';
  if (dias <= 14) return '#FFC107';
  if (dias <= 21) return '#FF9800';
  if (dias <= 30) return '#FF5722';
  return '#B71C1C';
}

function _diasBadgeHtml(r) {
  var dias = _calcDiasReclamo(r);
  if (dias === null) return '<span style="color:#ccc; font-size:10px;">—</span>';
  var color = _diasHeatColor(dias);
  return '<span title="' + dias + ' día(s) desde creación" style="display:inline-block; min-width:28px; text-align:center; padding:1px 5px; border-radius:3px; font-size:10px; font-weight:700; color:#fff; background:' + color + ';">' + dias + 'd</span>';
}

// Días que TOMÓ resolver el reclamo (creación → cierre). Solo disponible cuando el
// reclamo está cerrado; antes no hay dato (retorna null). 5L.8.
function _calcDiasResolucion(r) {
  if (r.estado !== 'cerrado' || !r.fecha_creacion || !r.fecha_cierre) return null;
  var creacion = r.fecha_creacion.substring(0, 10);
  var inicio = creacion < _FECHA_OPERATIVA ? new Date(_FECHA_OPERATIVA) : new Date(creacion);
  var fin = new Date(r.fecha_cierre.substring(0, 10));
  fin.setHours(0, 0, 0, 0);
  var dias = Math.floor((fin - inicio) / 86400000);
  return dias < 0 ? 0 : dias;
}

function _diasResolucionBadgeHtml(r) {
  var dias = _calcDiasResolucion(r);
  if (dias === null) return '<span style="color:#ccc; font-size:10px;">—</span>';
  var color = _diasHeatColor(dias);
  return '<span title="Resuelto en ' + dias + ' día(s)" style="display:inline-block; min-width:28px; text-align:center; padding:1px 5px; border-radius:3px; font-size:10px; font-weight:700; color:#fff; background:' + color + ';">' + dias + 'd</span>';
}

function _normalizeReclamoDateInputValue(value) {
  return formatDateInput(value);
}

function _formatCorrelativoCalidad(r) {
  if (r.anio_calidad && r.numero_calidad) return r.anio_calidad + '-' + String(r.numero_calidad).padStart(3, '0');
  if (r.numero_calidad) return String(r.numero_calidad).padStart(3, '0');
  return r.id_calidad || '';
}

async function _sugerirNumeroCalidad(anio, targetId, tipoOrigen) {
  if (!anio) return;
  try {
    var tipo = tipoOrigen || 'externo';
    var res = await fetch(apiUrl('/reclamos/siguiente-numero-calidad?anio=' + anio + '&tipo_origen=' + tipo), { headers: authHeaders() });
    if (res.ok) {
      var data = await res.json();
      var field = document.getElementById(targetId);
      if (field && !field.value) field.value = data.siguiente;
    }
  } catch(e) {}
}

// Causa con el método 5 Por Qué: la cadena de respuestas, o «sin datos».
function _textoCausaCincoPorQue(detail) {
  var items = detail.cinco_por_que || [];
  if (items.length === 0) return '5 Por Qué (sin datos)';
  return '5 Por Qué: ' + items.map(function(p) { return p.n + '. ' + p.texto; }).join(' → ');
}

// Causa con el método Ishikawa: código y sub-causa, o sólo la categoría, o nada.
function _textoCausaIshikawa(detail) {
  if (detail.cod_causa && detail.sub_causa) {
    return '[' + detail.cod_causa + '] ' + (_recIshikawaLabels[detail.categoria_ishikawa] || '') + ' > ' + detail.sub_causa;
  }
  if (detail.categoria_ishikawa) return _recIshikawaLabels[detail.categoria_ishikawa] || detail.categoria_ishikawa;
  return '';
}

function _buildReclamoCausaDisplay(detail) {
  if (detail.metodo_rca === '5_por_que') return _textoCausaCincoPorQue(detail);
  var causaDisplay = _textoCausaIshikawa(detail);
  if (causaDisplay && detail.explicacion_causa) {
    causaDisplay += ' — ' + detail.explicacion_causa;
  } else if (!causaDisplay && detail.explicacion_causa) {
    causaDisplay = detail.explicacion_causa;
  }
  return causaDisplay;
}

// Una acción de las fichas viejas (acción correctiva/preventiva escrita en la ficha, sin tabla de acciones).
function _accionDeFichaLegacy(id, tipo, descripcion, detail) {
  return {
    id: id,
    tipo: tipo,
    descripcion: descripcion,
    responsable: detail.responsable || detail.cubicador_asignado || null,
    fecha_prevista: detail.fecha_analisis || null,
    estado: 'completada'
  };
}

function _adaptLegacyReclamoActionRows(detail) {
  if (detail.acciones && detail.acciones.length > 0) return detail.acciones;
  var legacyAcciones = [];
  if (detail.accion_correctiva) {
    legacyAcciones.push(_accionDeFichaLegacy('legacy-correctiva', 'correctiva', detail.accion_correctiva, detail));
  }
  if (detail.accion_preventiva) {
    legacyAcciones.push(_accionDeFichaLegacy('legacy-preventiva', 'preventiva', detail.accion_preventiva, detail));
  }
  return legacyAcciones;
}

function _adaptLegacyReclamoImageType(tipo) {
  if (tipo === 'antecedente' || !tipo) return 'ImagenesRegistro';
  if (tipo === 'respuesta') return 'ImagenesAnalisis';
  return tipo;
}

function _adaptLegacyReclamoImages(imagenes) {
  var source = Array.isArray(imagenes) ? imagenes : [];
  return source.map(function(img) {
    var normalizedImage = Object.assign({}, img || {});
    normalizedImage.tipo = _adaptLegacyReclamoImageType(normalizedImage.tipo);
    return normalizedImage;
  });
}

function _splitCanonicalReclamoImages(imagenes) {
  var source = Array.isArray(imagenes) ? imagenes : [];
  return {
    antecedentes: source.filter(function(img) {
      return img.tipo === 'ImagenesRegistro';
    }),
    respuesta: source.filter(function(img) {
      return img.tipo === 'ImagenesAnalisis';
    })
  };
}

function _adaptLegacyReclamoDetail(detail) {
  var adapted = Object.assign({}, detail || {});
  adapted.imagenes = _adaptLegacyReclamoImages(adapted.imagenes || []);
  adapted.acciones = _adaptLegacyReclamoActionRows(adapted);
  adapted.respuesta_texto_display = adapted.respuesta_texto || adapted.explicacion_causa || '';
  return adapted;
}

function _adaptLegacyPresentacionRecord(listItem, detail) {
  var adapted = Object.assign({}, listItem || {}, detail || {});
  adapted.correlativo = adapted.correlativo || (adapted.id ? '#' + adapted.id : '');
  adapted.nombre_proyecto = adapted.nombre_proyecto || '';
  adapted.cubicador_nombre = adapted.cubicador_nombre || '—';
  adapted.aplica = adapted.aplica || 'pendiente';
  adapted.fecha_deteccion_input = adapted.fecha_deteccion_input || _normalizeReclamoDateInputValue(adapted.fecha_deteccion);
  return adapted;
}

function _normalizeReclamoListItem(reclamo) {
  var normalized = Object.assign({}, reclamo || {});
  normalized.tipo_reclamo = normalized.tipo_reclamo || 'error';
  normalized.aplica = normalized.aplica || 'pendiente';
  normalized.fecha_deteccion = normalized.fecha_deteccion || '';
  normalized.nombre_proyecto = normalized.nombre_proyecto || '';
  normalized.correlativo = normalized.correlativo || (normalized.id ? '#' + normalized.id : '');
  return normalized;
}

function _normalizeReclamoDetail(detail) {
  var normalized = _adaptLegacyReclamoDetail(detail);
  normalized.causa_display = _buildReclamoCausaDisplay(normalized);
  normalized.fecha_deteccion_input = _normalizeReclamoDateInputValue(normalized.fecha_deteccion);
  normalized.fecha_analisis_input = _normalizeReclamoDateInputValue(normalized.fecha_analisis);
  normalized.acciones_normalized = normalized.acciones || [];
  var splitImages = _splitCanonicalReclamoImages(normalized.imagenes || []);
  normalized.imagenes_antecedentes = splitImages.antecedentes;
  normalized.imagenes_respuesta = splitImages.respuesta;
  return normalized;
}

// Pone el campo en el cuerpo sólo si trae algo.
function _ponerSiHay(body, key, valor) {
  if (valor) body[key] = valor;
}

// Texto, o «-» si no hay.
function _recGuion(valor) { return valor || '-'; }

// --- Celdas de las tablas de reclamos (Clientes e Internos las comparten) ---
// Año y número de calidad.
function _celdaAnioNumero(r) {
  var anioCol = r.anio_calidad || '';
  var numCol = r.numero_calidad ? String(r.numero_calidad).padStart(3, '0') : '';
  return '<td style="padding:4px 6px; font-size:11px;">' + anioCol + '</td>' +
    '<td style="padding:4px 6px; font-size:11px; font-weight:600;">' + numCol + '</td>';
}

function _celdaEstadoReclamo(r) {
  var eColor = _recEstadoColors[r.estado] || '#666';
  var eLabel = _recEstadoLabels[r.estado] || r.estado;
  return '<td style="padding:4px 6px;"><span style="background:' + eColor + '; color:#fff; padding:1px 6px; border-radius:3px; font-size:10px;">' + eLabel + '</span></td>';
}

function _celdaAplicaReclamo(r) {
  var aplLabel = _recAplicaLabels[r.aplica] || 'Pendiente';
  var aplColor = _recAplicaColors[r.aplica] || '#ff9800';
  return '<td style="padding:4px 6px;"><span style="color:' + aplColor + '; font-weight:600; font-size:10px;">' + aplLabel + '</span></td>';
}

// Fecha de detección (o, si no hay, la de creación).
function _celdaFechaReclamo(r) {
  var fecha = r.fecha_deteccion || (r.fecha_creacion ? formatDateShort(r.fecha_creacion) : '');
  return '<td style="padding:4px 6px; font-size:11px;" class="muted">' + fecha + '</td>';
}

// El usuario sin el dominio del correo, o «-».
function _recUsuarioCorto(email) {
  return email ? email.split('@')[0] : '-';
}
