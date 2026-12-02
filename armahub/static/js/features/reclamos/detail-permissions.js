// ArmaHub Reclamos — Detail View: Permisos / visibilidad (Fase 2 del refactor)
// Decide qué secciones, botones y campos del modal de ficha se muestran o
// quedan read-only, según rol, estado del reclamo y contexto (listado vs
// sub-tab Validaciones). Genérico: una sola fuente de verdad de permisos.
//
// Reglas clave:
//  - El formulario de datos/análisis solo es editable en abierto/en_analisis.
//    Fuera de esa etapa, read-only para TODOS (admin incluido); hay que Reabrir.
//  - Las secciones de flujo ámbar/verde solo aparecen estando en el sub-tab
//    Validaciones (se deriva del DOM: recSubValidaciones visible), nunca en el
//    listado oficial.
//
// Dependencias (file-scope global): currentRole, currentUserEmail.

// Quién es el usuario frente a este reclamo: admin, creador, responsable o respondedor.
function _quienEsEnReclamo(data) {
  var esRolCub = ['externo','miembro','jefe_servicio'].includes(currentRole);
  var esPropioCub = data.cubicador_asignado === currentUserEmail || data.respuesta_por === currentUserEmail;
  return {
    puedeAdmin: (currentRole === 'admin' || currentRole === 'admin_calidad'),
    esCreador: data.creado_por && data.creado_por === currentUserEmail,
    esPropioCub: esPropioCub,
    esAsignado: (esRolCub && esPropioCub)
  };
}

// En qué etapa del flujo está el reclamo.
// El formulario de datos (análisis/respuesta) solo es editable mientras el
// reclamo está EN ANÁLISIS (abierto/en_analisis). Una vez enviado a revisión
// o validación, queda READ-ONLY PARA TODOS los roles, admin incluido: está en
// otra etapa. Para volver a editar hay que Reabrir (vuelve a en_analisis).
function _etapaDelReclamo(data) {
  return {
    estadoEnTrabajo: (data.estado === 'abierto' || data.estado === 'en_analisis'),
    estadoEnRevision: (data.estado === 'en_revision'),
    estadoEnValidacion: (data.estado === 'validacion'),
    estaCerrado: (data.estado === 'cerrado' || data.estado === 'rechazado')
  };
}

// Qué puede editar: los datos (sólo en análisis), responder/registrar acciones y eliminar.
function _permisosDeEdicion(q, e, data) {
  return {
    // Edición de datos del reclamo (sección 1: título, proyecto, etc.) solo en
    // análisis. Fuera de esa etapa, read-only para todos (hay que Reabrir).
    puedeEditarSec1: (q.puedeAdmin || (currentRole === 'usc' && q.esCreador && data.estado === 'abierto')) && e.estadoEnTrabajo,
    // Responder, cambiar «aplica» y registrar acciones comparten criterio.
    puedeTrabajar: (q.puedeAdmin || q.esAsignado) && e.estadoEnTrabajo,
    puedeEliminar: q.puedeAdmin || (currentRole === 'usc' && q.esCreador)
  };
}

// Lo que el rol y el estado permiten sobre un reclamo: todo el modal se decide con esto.
function _permisosDetalle(data) {
  var q = _quienEsEnReclamo(data);
  var e = _etapaDelReclamo(data);
  return Object.assign({}, q, e, _permisosDeEdicion(q, e, data), {
    puedeReabrir: e.estaCerrado && q.puedeAdmin,
    puedeEnviarARevision: q.esAsignado && e.estadoEnTrabajo
  });
}

// Botones Editar / Eliminar y el selector «aplica», que dependen sólo de quién es quién.
function _permisosEdicionBasica(p) {
  _recMostrar('btnEditarReclamo', p.puedeEditarSec1);
  _recDeshabilitar('recDetailAplica', !p.puedeTrabajar);
  _recMostrar('btnEliminarReclamo', p.puedeEliminar);
}

// Botón «Enviar a revisión / validación»: el admin manda directo a validación.
function _permisoBotonEnviarFlujo(p) {
  var btnCerrar = document.getElementById('btnCerrarReclamo');
  if (!btnCerrar) return;
  if (p.puedeAdmin && p.estadoEnTrabajo) {
    btnCerrar.style.display = '';
    btnCerrar.textContent = '📤 Enviar a validación';
  } else if (p.puedeEnviarARevision) {
    btnCerrar.style.display = '';
    btnCerrar.textContent = '📤 Enviar a revisión';
  } else {
    btnCerrar.style.display = 'none';
  }
}

// Botones de flujo en el modal: enviar, cerrar y reabrir.
function _permisosBotonesFlujo(p) {
  _recMostrar('recCerrarContainer', p.puedeEnviarARevision || (p.puedeAdmin && p.estadoEnTrabajo) || p.puedeReabrir);
  _permisoBotonEnviarFlujo(p);
  _recMostrar('btnReabrirReclamo', p.puedeReabrir);
}

// Las secciones de acción de flujo (ámbar/verde) SOLO se muestran cuando el modal
// se abrió estando en el sub-tab Validaciones. En Reclamos Clientes (listado
// oficial) NUNCA aparecen, en ningún estado: es solo lectura/registro.
//
// El contexto se deriva del DOM real (¿está visible el sub-tab Validaciones?),
// NO de una variable de estado que se pueda quedar pegada entre aperturas. Si
// recSubValidaciones está oculto, estás en otro sub-tab → sin secciones de flujo.
function _permisosSeccionesFlujo(p) {
  var subVal = document.getElementById('recSubValidaciones');
  var enContextoValidaciones = !!(subVal && subVal.style.display !== 'none');
  // 2) Sección ÁMBAR (revisión): Jefe de Servicio (admin) con reclamo en en_revision
  _recMostrar('recSeccionRevision', enContextoValidaciones && (currentRole === 'admin') && p.estadoEnRevision);
  // 3) Sección VERDE (validación): Calidad (admin/admin_calidad) con reclamo en validacion
  _recMostrar('recSeccionValidacion', enContextoValidaciones && p.puedeAdmin && p.estadoEnValidacion);
}

// Año y número de calidad.
function _permisosNumeroCalidad(p) {
  _recDeshabilitar('recDetailAnioCalidad', !p.puedeAdmin);
  _recDeshabilitar('recDetailNumeroCalidad', !p.puedeEditarSec1);
}

// Header del detalle: la obra siempre en texto plano (nunca desplegable); la
// reasignación (USC en externos, Área en internos) se hace SIEMPRE entrando a
// Editar, no desde el header. En internos se muestra el ÁREA como texto informativo.
function _permisosHeaderDetalle(data) {
  _recDisplay('recDetailProyecto', 'none');
  _recDisplay('recDetailProyectoDisplay', '');
  _recDisplay('recDetailAsignadoAWrap', 'none');
  _recDisplay('recDetailAreaWrapDisplay', data.tipo_origen === 'interno' ? 'flex' : 'none');
}

// Método RCA (Ishikawa / 5 por qué), lupa de Ishikawa y controles de 5 por qué.
// Sólo queda habilitado el método del área: Ishikawa con matriz, 5 Por Qué sin ella
// (lo decide _initRcaMetodoParaReclamo y lo deja en window._areaSinMatrizIshikawa).
function _permisosMetodoRca(puedeResponder) {
  var sinMatrizIsh = (typeof window._areaSinMatrizIshikawa !== 'undefined') ? window._areaSinMatrizIshikawa : false;
  document.querySelectorAll('input[name="recMetodoRca"]').forEach(function(el) {
    var esIsh = el.value === 'ishikawa';
    el.disabled = !puedeResponder || (esIsh === sinMatrizIsh);
  });
  // La lupa queda activa aunque el reclamo ya no se pueda editar: abre la matriz en
  // modo consulta (ver la causa elegida frente a las alternativas), sin confirmar.
  _recDeshabilitar('btnAbrirIshikawa', sinMatrizIsh);
  window._ishikawaSoloLectura = !puedeResponder;
  _recDeshabilitar('rec5PQAgregarBtn', !puedeResponder);
  document.querySelectorAll('#rec5PQItems input, #rec5PQItems textarea').forEach(function(el) { el.disabled = !puedeResponder; });
}

// Formulario de respuesta/análisis y su zona de imágenes.
function _permisosRespuesta(puedeResponder) {
  _recDeshabilitarVarios(['recDetailRespuestaTexto','recDetailCausaDisplay','recDetailAreaAplica','recDetailFechaAnalisis','recDetailKilosMal','recTiempoRespuestaAnalisis','recTiempoRespuestaUnidadAnalisis'], !puedeResponder);
  _permisosMetodoRca(puedeResponder);
  _recMostrar('btnGuardarRespuesta', puedeResponder);
  _recMostrar('recBtnClearCausa', puedeResponder);
  _recMostrar('recRespDropZone', puedeResponder);
  _recDeshabilitar('recRespFileInput', !puedeResponder);
}

// Imágenes de registro (solo admin/admin_calidad/usc) y PDF (esos, y miembro en reclamos propios).
function _permisosImagenesYPdf(p) {
  var puedeImgRegistro = ['admin','admin_calidad','usc'].includes(currentRole);
  _recMostrar('recDetailDropZone', puedeImgRegistro);
  _recDeshabilitar('recDetailFileInput', !puedeImgRegistro);
  _recMostrar('btnPdfReclamo', p.puedeAdmin || (currentRole === 'usc') || (currentRole === 'miembro' && p.esPropioCub));
}

// Enviar informe por correo: el modal se abre desde Mailing → Cierre Reclamos
// (contexto 'cierre'). El botón aparece SOLO en ese contexto, para externos
// cerrados. En el listado oficial / Validaciones no aparece.
function _permisoEnviarInforme(p, data) {
  var btnEnviar = document.getElementById('btnEnviarReclamo');
  if (!btnEnviar) return;
  var enContextoCierre = (window._recDetalleOrigen === 'cierre');
  var puedeEnviarInforme = enContextoCierre
    && p.puedeAdmin
    && data.estado === 'cerrado'
    && data.tipo_origen !== 'interno';
  btnEnviar.style.display = puedeEnviarInforme ? '' : 'none';
}

function _applyReclamoDetailPermissions(data) {
  var p = _permisosDetalle(data);
  _permisosEdicionBasica(p);
  _permisosBotonesFlujo(p);
  _permisosSeccionesFlujo(p);
  _permisosNumeroCalidad(p);
  _permisosHeaderDetalle(data);
  _permisosRespuesta(p.puedeTrabajar);
  // Acciones (medidas correctivas): mismo criterio que el formulario de datos.
  _recDeshabilitarVarios(['recNuevaAccionTipo','recNuevaAccionDesc','recNuevaAccionRespSearch','recNuevaAccionFecha'], !p.puedeTrabajar);
  _permisosImagenesYPdf(p);
  _permisoEnviarInforme(p, data);
}
