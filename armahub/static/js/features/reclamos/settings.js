// ArmaHub Reclamos — Cierre Reclamos (tab Calidad › Cierre Reclamos, id interno rec_settings)
// Se llamó «Configuración» y luego «Mailing». El 10-dic las plantillas de correo, el correo de prueba y el
// envío automático se mudaron a Administración › Mailing (features/admin/mailing.js); acá queda el envío del
// informe PDF de los reclamos cerrados, que es trabajo operativo de Calidad.
// File-scope global (window), sin IIFE, igual que el resto de features de reclamos.

// ===== Cierre Reclamos: lista de cerrados + envío de informe =====
var _recCierreData = [];

async function initRecCierre() {
  // Cargar todos los cerrados una vez, poblar el filtro de años y mostrar.
  var data = await apiGet('/reclamos/cerrados-envio');
  _recCierreData = Array.isArray(data) ? data : [];
  var anios = {};
  _recCierreData.forEach(function(r) { if (r.anio) anios[r.anio] = true; });
  var sel = document.getElementById('recCierreAnio');
  var aniosOrden = Object.keys(anios).map(Number).sort(function(a, b) { return b - a; });
  sel.innerHTML = '<option value="">Todos</option>' + aniosOrden.map(function(a) {
    return '<option value="' + a + '">' + a + '</option>';
  }).join('');
  // Default "Todos": así se ven todos los cerrados de entrada (incluidos legacy
  // sin año). El admin filtra por año si la lista crece mucho.
  sel.value = '';
  renderRecCierreLista();
}

// Recarga desde backend (botón ↻) — reusa initRecCierre conservando el año si existe.
async function loadRecCierreReclamos() {
  var prev = document.getElementById('recCierreAnio').value;
  await initRecCierre();
  var sel = document.getElementById('recCierreAnio');
  if (prev && Array.prototype.some.call(sel.options, function(o) { return o.value === prev; })) {
    sel.value = prev;
  }
  renderRecCierreLista();
}

function renderRecCierreLista() {
  var cont = document.getElementById('recCierreLista');
  if (!cont) return;
  var anio = document.getElementById('recCierreAnio').value;
  var lista = _recCierreData.filter(function(r) { return !anio || String(r.anio) === anio; });
  if (lista.length === 0) {
    cont.innerHTML = '<div class="muted" style="font-size:12px;">No hay reclamos cerrados' + (anio ? ' en ' + anio : '') + '.</div>';
    return;
  }
  var html = '<table style="width:100%; font-size:12px; border-collapse:collapse;">'
    + '<thead><tr style="text-align:left; color:#888; border-bottom:1px solid #eee;">'
    + '<th style="padding:6px 8px;">Reclamo</th><th style="padding:6px 8px;">Obra</th>'
    + '<th style="padding:6px 8px;">Envío</th><th style="padding:6px 8px; text-align:right;"></th></tr></thead><tbody>';
  lista.forEach(function(r) {
    var enviado = r.envios_ok > 0;
    var estado = enviado
      ? '<span style="color:#2e7d32; font-weight:600;">✓ Enviado</span> <span class="muted">(' + (r.ultimo_envio || '').substring(0, 10) + ')</span>'
      : '<span style="color:#e65100; font-weight:600;">Pendiente</span>';
    // Clic en la fila → abre el modal de DETALLE (revisar). Botón al final →
    // abre directo el modal de ENVÍO (sin pasar por el detalle). stopPropagation
    // para que el botón no dispare también la apertura del detalle.
    var btn = '<button style="font-size:11px; padding:3px 12px; background:#2e7d32; color:#fff; border:none; border-radius:4px; cursor:pointer;" '
      + 'onclick="event.stopPropagation(); abrirEnviarInformeModal(' + r.id + ', ' + (enviado ? 'true' : 'false') + ')">'
      + (enviado ? 'Reenviar' : 'Enviar') + '</button>';
    html += '<tr style="border-bottom:1px solid #f5f5f5; cursor:pointer;" onclick="_abrirReclamoDesdeCierre(' + r.id + ')" title="Ver ficha del reclamo">'
      + '<td style="padding:6px 8px;"><strong>' + _recSetEsc(r.correlativo) + '</strong> ' + _recSetEsc((r.titulo || '').substring(0, 40)) + '</td>'
      + '<td style="padding:6px 8px;">' + _recSetEsc(r.proyecto || '—') + '</td>'
      + '<td style="padding:6px 8px;">' + estado + '</td>'
      + '<td style="padding:6px 8px; text-align:right;">' + btn + '</td>'
      + '</tr>';
  });
  html += '</tbody></table>';
  cont.innerHTML = html;
}

// Abre el modal de detalle del reclamo desde Cierre Reclamos (contexto 'cierre'),
// reciclando el mismo modal de Validaciones. El botón "Enviar informe" aparece
// dentro del modal en este contexto.
function _abrirReclamoDesdeCierre(id) {
  if (typeof _ensureModalFueraDeSubpaneles === 'function') _ensureModalFueraDeSubpaneles();
  if (typeof verReclamo === 'function') verReclamo(id, { origen: 'cierre' });
}

// Entry point del tab (shell.js → tabLoaders.rec_settings).
async function loadRecSettings() {
  await initRecCierre();
}

function _recSetEsc(s) { return (s || '').replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;'); }
