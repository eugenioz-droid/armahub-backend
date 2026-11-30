// ArmaHub — Bar Manager: edición de barras (5M.3)
// Modo edición con candado (toggle UI, no persiste). Campos simples editables
// (diam/cant_total/largo_total); tipología/geometría no aquí. Permisos y validación
// en el backend (PATCH /barras/{id}). Guardar-al-cerrar el candado. Panel de
// ediciones recientes de la obra al final.

(function(global) {
  // Estado del modo edición (solo UI). _cambios: id_barra -> {campo: valorNuevo}.
  var _modoEdicion = false;
  var _cambios = {};

  // 5M.11 — Modificación MASIVA en vista plana. Con el modo activo aparecen los
  // checkboxes; al editar una celda de una barra marcada, el cambio se replica
  // en tándem a TODAS las marcadas (misma columna). Sin modo masivo, edición
  // normal celda por celda.
  var _seleccion = {};      // { barraId: true } — barras marcadas
  var _modoMasivo = false;  // ¿modificación masiva activa? (muestra checkboxes + replica)

  global.bmEnModoEdicion = function() { return _modoEdicion; };
  global.bmEnModoMasivo = function() { return _modoEdicion && _modoMasivo; };
  global.bmSeleccionCount = function() { return Object.keys(_seleccion).length; };
  global.bmEstaSeleccionada = function(id) { return !!_seleccion[id]; };

  // Toggle del modo "Modificación masiva". Muestra/oculta los checkboxes.
  global.bmToggleModoMasivo = function() {
    _modoMasivo = !_modoMasivo;
    if (!_modoMasivo) _seleccion = {};   // al apagar, limpiar selección
    _actualizarBotonMasivo();
    if (typeof bmReRenderVistaActual === 'function') bmReRenderVistaActual();
    _actualizarBarraSeleccion();
    if (_modoMasivo) _poblarColsOperar();   // 5M.12: dropdowns de operar columnas
  };

  function _actualizarBotonMasivo() {
    var btn = document.getElementById('btnModMasiva');
    if (!btn) return;
    btn.style.display = _modoEdicion ? '' : 'none';
    if (_modoMasivo) {
      btn.textContent = '🔁 Modificación masiva: ON';
      btn.style.background = '#1565c0'; btn.style.color = '#fff'; btn.style.borderColor = '#1565c0';
    } else {
      btn.textContent = '🔁 Modificación masiva';
      btn.style.background = '#fff'; btn.style.color = '#1565c0'; btn.style.borderColor = '#1565c0';
    }
  }
  global.bmActualizarBotonMasivo = _actualizarBotonMasivo;

  // Alterna la selección de una barra (checkbox por fila).
  global.bmToggleSeleccion = function(id, checked) {
    if (id == null) return;
    id = String(id);
    if (checked) _seleccion[id] = true; else delete _seleccion[id];
    // Resalte azul suave de la fila seleccionada (granular, sin re-render → no pierde foco/edición).
    var tr = document.getElementById('bmrow-' + id);
    if (tr) tr.style.background = checked ? '#e3f2fd' : '';
    _actualizarBarraSeleccion();
  };

  // Selecciona / deselecciona TODAS las barras de la vista plana actual.
  global.bmToggleSeleccionTodas = function(checked) {
    _seleccion = {};
    if (checked && typeof lastBarrasPlano !== 'undefined' && lastBarrasPlano.forEach) {
      lastBarrasPlano.forEach(function(b) { if (b && b.id != null) _seleccion[String(b.id)] = true; });
    }
    // Re-render para reflejar los checkboxes de todas las filas.
    if (typeof bmReRenderVistaActual === 'function') bmReRenderVistaActual();
    _actualizarBarraSeleccion();
  };

  // Limpia la selección (al cambiar de obra, salir de edición, re-buscar).
  global.bmLimpiarSeleccion = function() {
    _seleccion = {};
    _actualizarBarraSeleccion();
  };

  // Actualiza la barra de estado de selección (contador). El panel de acciones
  // masivas se construye en el Paso 2; por ahora solo informa cuántas hay.
  function _textoMarcadas(n) {
    return n + ' barra' + (n === 1 ? '' : 's') + ' marcada' + (n === 1 ? '' : 's');
  }

  function _actualizarBarraSeleccion() {
    var cont = document.getElementById('bmSeleccionBar');
    var lbl = document.getElementById('bmSeleccionCount');
    var n = Object.keys(_seleccion).length;
    if (lbl) lbl.textContent = _textoMarcadas(n);
    // La barra aparece con el modo masivo activo (aunque aún no haya marcadas).
    if (cont) cont.style.display = (_modoEdicion && _modoMasivo) ? 'flex' : 'none';
    // Garantizar que los dropdowns de operar columnas estén poblados al mostrarse.
    if (_modoEdicion && _modoMasivo) {
      var so = document.getElementById('bmColOrigen');
      if (so && so.options.length === 0) _poblarColsOperar();
    }
  }
  global.bmActualizarBarraSeleccion = _actualizarBarraSeleccion;
  global.bmHayCambios = function() { return Object.keys(_cambios).length > 0; };
  // ¿Hay cambios sin guardar en la sesión de edición actual? Lo consulta la
  // navegación (cambio de sección) y el aviso de cerrar navegador (5M.9).
  global.bmHayCambiosSinGuardar = function() {
    return _modoEdicion && Object.keys(_cambios).length > 0;
  };

  // Reset del modo edición (al cambiar de obra). Descarta cambios sin guardar.
  global.bmResetModoEdicion = function() {
    _modoEdicion = false;
    _modoMasivo = false;
    _cambios = {};
    _seleccion = {};
    _actualizarBotonEdicion();
    _actualizarBotonMasivo();
    _actualizarBarraSeleccion();
    if (typeof bmSetFiltrosBloqueados === 'function') bmSetFiltrosBloqueados(false);
  };

  // Catálogo de figuras cargado en memoria (5M.4): código → {parciales, angulos, radio}.
  // Permite validar la geometría AL EDITAR (inmediato), no solo al guardar.
  var _figurasCargadas = false;
  var _catFiguras = {};
  async function _cargarDatalistFiguras() {
    if (_figurasCargadas) return;
    var dl = document.getElementById('bmFigurasDatalist');
    var data = await apiGet('/figuras-catalogo');
    var figs = (data && data.figuras) || [];
    _catFiguras = {};
    figs.forEach(function(f) { _catFiguras[f.codigo] = f; });
    if (dl) {
      dl.innerHTML = figs.map(function(f) {
        return '<option value="' + f.codigo + '">' + f.codigo + ' (' + (f.parciales || []).join('') + ')</option>';
      }).join('');
    }
    _figurasCargadas = true;
  }

  // Un valor cuenta como "presente" solo si es distinto de 0 y no vacío (mismo
  // criterio que el backend: los lados no usados vienen en 0 = no existen).
  function _valReal(v) {
    if (v === null || v === undefined || v === '') return false;
    var n = parseFloat(v);
    return !isNaN(n) && n !== 0;
  }

  // Largo EFECTIVO de una barra si tiene cambios de geometría pendientes: suma los
  // lados que la figura USA, con los valores efectivos (cambio pendiente o memoria).
  // Réplica de largo_desde_lados del backend, para mostrar el largo YA actualizado
  // en pantalla (antes mostraba el viejo hasta guardar → confusión 192 vs 180).
  // Devuelve null si no hay cambios de geometría o la figura es desconocida.
  global.bmLargoEfectivo = function(b) {
    var id = String(b.id);
    var camb = _cambios[id];
    if (!camb) return null;
    var tocaGeom = ['figura','dim_a','dim_b','dim_c','dim_d','dim_e','dim_f','dim_g','dim_h','dim_i']
      .some(function(k) { return k in camb; });
    if (!tocaGeom) return null;
    var figura = ('figura' in camb) ? camb.figura : b.figura;
    var fig = _catFiguras[figura];
    if (!fig) return null;   // figura desconocida → que el backend recalcule al guardar
    var total = 0;
    (fig.parciales || []).forEach(function(l) {
      var col = 'dim_' + String(l).trim().toLowerCase();
      var v = (col in camb) ? camb[col] : b[col];
      var n = parseFloat(v);
      if (!isNaN(n)) total += n;
    });
    return total;
  };

  // Refresca EN VIVO la celda del largo de una barra (id) sin re-render completo
  // (así no se pierde el foco del input). Se llama tras cada cambio de dim/figura.
  // Muestra el largo recalculado (azul) si hay cambios de geometría, o el de memoria.
  function _refrescarLargoFila(id) {
    id = String(id);
    var celda = document.getElementById('bmlargo-' + id);
    if (!celda) return;
    var b = _barraEnMemoria(id);
    if (!b) return;
    var lEf = global.bmLargoEfectivo(b);
    if (lEf != null) {
      celda.textContent = Math.round(lEf);
      celda.style.color = '#1565c0'; celda.style.fontWeight = '600';
      celda.title = 'Largo recalculado de los lados (se guardará así)';
    } else {
      celda.textContent = (b.largo_total != null && !isNaN(b.largo_total)) ? Math.round(b.largo_total) : '';
      celda.style.color = '#888'; celda.style.fontWeight = '';
      celda.title = 'Se calcula de la suma de los lados';
    }
  }
  global.bmRefrescarLargoFila = _refrescarLargoFila;

  // Barra en memoria por id (vista plana). Usado por el refresco del largo.
  function _barraEnMemoria(id) {
    id = String(id);
    if (typeof lastBarrasPlano !== 'undefined' && lastBarrasPlano.forEach) {
      for (var i = 0; i < lastBarrasPlano.length; i++) {
        if (String(lastBarrasPlano[i].id) === id) return lastBarrasPlano[i];
      }
    }
    return null;
  }

  // Valida en el navegador la geometría de una barra contra el catálogo y resalta
  // en ROJO al instante los lados/ángulos/radio que sobran o faltan (5M.4).
  // Lee los valores EFECTIVOS de los inputs de esa fila.
  function _validarFilaLocal(barraId) {
    // Figura efectiva: input de figura o (si no editada) no la tenemos aquí → skip.
    var figInput = document.getElementById('bmcell-' + barraId + '-figura');
    if (!figInput) return;
    var figura = (figInput.value || '').trim();
    // Slots (dim_a..i, ang1..4, radio) a evaluar.
    var slots = ['dim_a','dim_b','dim_c','dim_d','dim_e','dim_f','dim_g','dim_h','dim_i',
                 'ang1','ang2','ang3','ang4','radio'];
    // Limpiar resaltados previos de esta fila. Una celda TOCADA (con cambio
    // pendiente) queda AMARILLA aunque esté vacía (borrar un valor ES un cambio);
    // el resto queda sin fondo. Los rojos se repintan abajo solo si corresponde.
    slots.forEach(function(s) {
      var el = document.getElementById('bmcell-' + barraId + '-' + s);
      if (el) { el.style.border = ''; el.style.background = _cambioTocado(barraId, s) ? '#fff3cd' : ''; el.title = ''; }
    });
    var fig = _catFiguras[figura];
    if (!fig) return;   // figura desconocida → el backend la rechazará al guardar
    var usados = {};
    (fig.parciales || []).forEach(function(l) { usados['dim_' + l.toLowerCase()] = true; });
    var nAng = (fig.angulos || []).length;
    // Dims
    ['a','b','c','d','e','f','g','h','i'].forEach(function(l) {
      var col = 'dim_' + l;
      var el = document.getElementById('bmcell-' + barraId + '-' + col);
      if (!el) return;
      var tiene = _valReal(el.value);
      if (usados[col] && !tiene) _marcarRojo(el, 'falta');
      else if (!usados[col] && tiene) _marcarRojo(el, 'sobra');
    });
    // Ángulos
    [1,2,3,4].forEach(function(i) {
      var el = document.getElementById('bmcell-' + barraId + '-ang' + i);
      if (!el) return;
      var usa = i <= nAng;
      var tiene = _valReal(el.value);
      if (usa && !tiene) _marcarRojo(el, 'falta');
      else if (!usa && tiene) _marcarRojo(el, 'sobra');
    });
    _validarRadio(barraId, fig);
  }

  // Radio: falta si la figura lo usa y la celda no trae valor; sobra al revés.
  function _validarRadio(barraId, fig) {
    var elR = document.getElementById('bmcell-' + barraId + '-radio');
    if (elR) {
      var tieneR = _valReal(elR.value);
      if (fig.radio && !tieneR) _marcarRojo(elR, 'falta');
      else if (!fig.radio && tieneR) _marcarRojo(elR, 'sobra');
    }
  }

  function _marcarRojo(el, tipo) {
    el.style.background = '#ffcdd2';
    el.style.border = '2px solid #c62828';
    el.title = (tipo === 'sobra')
      ? 'SOBRA para esta figura — déjalo vacío o en 0'
      : 'FALTA para esta figura — complétalo';
  }

  function _cambioTocado(barraId, campo) {
    return _cambios[barraId] && (campo in _cambios[barraId]);
  }

  // FUENTE ÚNICA DE VERDAD para lo que se ve en una celda editable: si hay un
  // cambio pendiente para (barra, campo), ese manda; si no, el valor de memoria.
  // Con esto CUALQUIER re-render preserva los cambios sin guardar (antes el render
  // leía solo la memoria e "ignoraba" _cambios → los cambios desaparecían al
  // marcar todas / togglear masivo / paginar, y el estado se desincronizaba).
  // Devuelve { valor, tocado } — tocado=true para pintar la celda de amarillo.
  global.bmValorEfectivoCelda = function(id, campo, valorMemoria) {
    id = String(id);
    if (_cambios[id] && (campo in _cambios[id])) {
      return { valor: _cambios[id][campo], tocado: true };
    }
    return { valor: valorMemoria, tocado: false };
  };

  // Valida TODAS las filas visibles (5M.4): al entrar en modo edición o tras
  // re-render, resalta en rojo las barras que ya vienen incoherentes de origen.
  global.bmValidarTodasLasFilas = function() {
    if (!_modoEdicion) return;
    var inputs = document.querySelectorAll('input[data-campo="figura"]');
    var vistos = {};
    inputs.forEach(function(el) {
      var id = el.getAttribute('data-barra-id');
      if (id && !vistos[id]) { vistos[id] = true; _validarFilaLocal(id); }
    });
  };

  // ---- Botón GUARDAR explícito (5M.4) ----
  global.guardarCambiosBarras = async function() {
    if (Object.keys(_cambios).length === 0) {
      if (typeof showToast === 'function') showToast('No hay cambios que guardar', 'info');
      return;
    }
    await _guardarCambios();
    _actualizarBotonEdicion();
  };

  // ---- Botón DESCARTAR (5M.9) ----
  // Descarta SOLO los cambios de esta sesión de edición (los hechos desde que se
  // abrió el candado). No sale del modo edición. La memoria de las barras nunca
  // se tocó, así que un re-render limpio restituye los valores originales.
  global.descartarCambiosBarras = function() {
    var n = Object.keys(_cambios).length;
    if (n === 0) {
      if (typeof showToast === 'function') showToast('No hay cambios que descartar', 'info');
      return;
    }
    if (!confirm('¿Descartar ' + n + ' cambio(s) sin guardar de esta sesión?\n\nLas barras vuelven a sus valores originales. Esto no se puede deshacer.')) return;
    _cambios = {};
    // Re-render de la vista activa: los inputs recuperan el valor original (la
    // memoria no cambió) y se limpian los resaltados amarillo/rojo.
    if (typeof bmReRenderVistaActual === 'function') bmReRenderVistaActual();
    else if (typeof reRenderDetallesAbiertos === 'function') reRenderDetallesAbiertos();
    _actualizarBotonEdicion();
    if (typeof showToast === 'function') showToast('Cambios descartados', 'success');
  };

  // ---- Toggle candado ----
  global.toggleModoEdicion = async function() {
    if (_modoEdicion) {
      // Cerrando el candado = SALIR del modo edición. Si hay cambios sin guardar,
      // preguntar (guardar / descartar / cancelar).
      if (Object.keys(_cambios).length > 0) {
        var resp = confirm('Tienes cambios sin guardar.\n\nAceptar = GUARDAR y salir.\nCancelar = seguir editando (no sale).');
        if (!resp) return; // seguir en modo edición
        var ok = await _guardarCambios();
        if (!ok) return;   // hubo errores/geometría inválida: seguir para corregir
      }
      _modoEdicion = false;
      _modoMasivo = false;  // salir de edición apaga el modo masivo
      _seleccion = {};      // ...y limpia la selección
    } else {
      // Abriendo: warning explícito.
      if (!confirm('Vas a ACTIVAR el modo edición de barras.\n\nPodrás modificar diámetro, cantidad y la geometría (figura, lados A–I, ángulos, radio). El largo se calcula solo de los lados. La figura se valida contra el catálogo: NO podrás guardar una barra con lados/ángulos que sobran o faltan (quedan en ROJO para corregir).\n\nUsa el botón "💾 Guardar cambios". Los cambios quedan auditados. ¿Continuar?')) return;
      _modoEdicion = true;
      _cambios = {};
      await _cargarDatalistFiguras();   // 5M.4: figuras del catálogo para el input
    }
    _actualizarBotonEdicion();
    _actualizarBotonMasivo();
    // Bloquear/desbloquear los filtros según el modo edición (flujo: entrar a
    // edición congela la navegación; salir la libera).
    if (typeof bmSetFiltrosBloqueados === 'function') bmSetFiltrosBloqueados(_modoEdicion);
    // Re-render de la vista ACTIVA (plana o agrupada) para reflejar inputs /
    // solo-lectura. bmReRenderVistaActual bifurca según _modoVistaPlana (5M.9);
    // así el candado también cambia la grilla plana, no solo los desplegables.
    if (typeof bmReRenderVistaActual === 'function') bmReRenderVistaActual();
    else if (typeof reRenderDetallesAbiertos === 'function') reRenderDetallesAbiertos();
    _actualizarBarraSeleccion();
    // Validar filas visibles (resalta las incoherentes de origen).
    if (_modoEdicion) setTimeout(function() { global.bmValidarTodasLasFilas(); }, 50);
  };

  // El candado: ámbar LLENO con el modo encendido, ámbar suave (resalta entre los botones
  // grises) con el modo bloqueado; y el estado al lado.
  function _pintarBotonEdicion(btn, status, nCambios) {
    btn.style.fontWeight = '600';
    if (_modoEdicion) {
      btn.textContent = '🔓 Salir de edición';
      btn.style.background = '#e65100';
      btn.style.borderColor = '#e65100';
      btn.style.color = '#fff';
      if (status) status.textContent = nCambios > 0 ? (nCambios + ' barra(s) con cambios sin guardar') : 'Modo edición activo — edita las celdas.';
    } else {
      btn.textContent = '🔒 Edición bloqueada';
      btn.style.background = '#fff3e0';
      btn.style.borderColor = '#ffb74d';
      btn.style.color = '#e65100';
      if (status) status.textContent = '';
    }
  }

  function _actualizarBotonEdicion() {
    var btn = document.getElementById('btnEdicionBarras');
    var btnGuardar = document.getElementById('btnGuardarBarras');
    var btnDescartar = document.getElementById('btnDescartarBarras');
    var status = document.getElementById('edicionStatus');
    var nCambios = Object.keys(_cambios).length;
    if (btn) _pintarBotonEdicion(btn, status, nCambios);
    if (btnGuardar) {
      btnGuardar.style.display = (_modoEdicion && nCambios > 0) ? '' : 'none';
      btnGuardar.textContent = '💾 Guardar ' + (nCambios > 0 ? ('(' + nCambios + ')') : 'cambios');
    }
    if (btnDescartar) {
      btnDescartar.style.display = (_modoEdicion && nCambios > 0) ? '' : 'none';
    }
  }

  // Normaliza el valor de una celda según el campo (figura=texto/null; dim/áng
  // vacío=null para borrar; resto=número). Devuelve el valor a guardar.
  // LO QUE DICE LA CELDA, NO UNA LISTA DE NOMBRES (fix 25-ago).
  // Acá había `if (campo === 'figura') …texto… ; else parseFloat(val)`, o sea una lista
  // de excepciones de UN elemento. Cuando se sumaron columnas de TEXTO —el nombre del
  // plano y el sufijo de tipología— nadie la actualizó, así que sus valores pasaban por
  // parseFloat: escribir "Plano-3" daba NaN, viajaba como null en el PATCH y el backend
  // lo interpretaba como "vaciar el campo". O sea que editar el plano en el Bar Manager
  // lo BORRABA en vez de escribirlo (sólo funcionaba si el texto era un número).
  // La celda ya sabe lo que es: los campos numéricos se pintan con <input type="number">
  // y los de texto con type="text". Se le pregunta al input en vez de mantener una
  // lista que la próxima columna de texto vuelva a dejar desactualizada.
  function _normalizarValorCelda(el, val) {
    if ((el && el.type) !== 'number') return (val === '') ? null : val;
    if (val === '') return null;   // vaciar dim/ángulo = borrar ese lado (5M.4)
    return parseFloat(val);
  }

  // Aplica un cambio de (campo→valor) a UNA barra: registra en _cambios, refleja
  // en su input (si está en pantalla), marca amarillo y revalida esa fila.
  function _aplicarCambioBarra(id, campo, valor) {
    id = String(id);
    _cambios[id] = _cambios[id] || {};
    _cambios[id][campo] = valor;
    var cell = document.getElementById('bmcell-' + id + '-' + campo);
    if (cell) {
      // Reflejar el valor en el input (para las réplicas que no fueron tecleadas).
      cell.value = (valor == null) ? '' : valor;
      cell.style.background = '#fff3cd';   // amarillo = modificado
    }
    _validarFilaLocal(id);
    // Si el cambio afecta el largo (un lado o la figura), refrescar la celda del
    // largo EN VIVO (sin re-render, para no perder el foco del input).
    if (campo === 'figura' || /^dim_/.test(campo)) _refrescarLargoFila(id);
  }

  // ---- Registro de un cambio en un input (onchange desde el render) ----
  global.bmRegistrarCambio = function(el) {
    var id = el.getAttribute('data-barra-id');
    var campo = el.getAttribute('data-campo');
    if (!id || !campo) return;
    var valor = _normalizarValorCelda(el, el.value.trim());
    _aplicarCambioBarra(id, campo, valor);

    // 5M.11: modificación MASIVA en tándem. Si el modo masivo está activo y la
    // barra editada está marcada, replicar este mismo cambio a TODAS las marcadas.
    if (_modoEdicion && _modoMasivo && _seleccion[String(id)]) {
      var ids = Object.keys(_seleccion);
      var n = 0;
      ids.forEach(function(otroId) {
        if (otroId === String(id)) return;   // la editada ya se aplicó
        _aplicarCambioBarra(otroId, campo, valor);
        n++;
      });
      if (n > 0 && typeof showToast === 'function') {
        showToast('Aplicado a ' + (n + 1) + ' barras marcadas (' + campo + ')', 'info');
      }
    }
    _actualizarBotonEdicion();
  };

  // ==== 5M.12: OPERAR COLUMNAS (copiar / intercambiar) sobre las marcadas ====
  // Se opera entre columnas del MISMO TIPO: lados parciales A-I, o ángulos α1-α4.
  // No se mezclan (no tiene sentido copiar un lado a un ángulo). R/φ/cant no aplican.
  var _COLS_LADOS = [
    { campo: 'dim_a', label: 'A' }, { campo: 'dim_b', label: 'B' }, { campo: 'dim_c', label: 'C' },
    { campo: 'dim_d', label: 'D' }, { campo: 'dim_e', label: 'E' }, { campo: 'dim_f', label: 'F' },
    { campo: 'dim_g', label: 'G' }, { campo: 'dim_h', label: 'H' }, { campo: 'dim_i', label: 'I' }
  ];
  var _COLS_ANGULOS = [
    { campo: 'ang1', label: 'α1' }, { campo: 'ang2', label: 'α2' }, { campo: 'ang3', label: 'α3' }, { campo: 'ang4', label: 'α4' }
  ];
  var _colTipo = 'lados';

  // Cambia el tipo (lados/ángulos) y repuebla los dropdowns con ese grupo.
  global.bmSetColTipo = function(tipo) {
    _colTipo = (tipo === 'angulos') ? 'angulos' : 'lados';
    _poblarColsOperar();
  };

  // Puebla los dropdowns de columna origen/destino con el grupo del tipo activo.
  function _poblarColsOperar() {
    var so = document.getElementById('bmColOrigen'), sd = document.getElementById('bmColDestino');
    if (!so || !sd) return;
    var cols = (_colTipo === 'angulos') ? _COLS_ANGULOS : _COLS_LADOS;
    var opts = cols.map(function(c) { return '<option value="' + c.campo + '">' + c.label + '</option>'; }).join('');
    so.innerHTML = opts; sd.innerHTML = opts;
    if (sd.options.length > 1) sd.selectedIndex = 1;   // destino distinto por defecto
    // Flecha según la operación.
    var op = document.getElementById('bmColOp'), fl = document.getElementById('bmColFlecha');
    if (op && fl) { op.onchange = function() { fl.textContent = (op.value === 'intercambiar') ? '↔' : '→'; }; }
  }

  // Valor EFECTIVO de una columna en una barra: el cambio pendiente si existe,
  // si no el valor en memoria (lastBarrasPlano).
  function _valorEfectivo(id, campo) {
    id = String(id);
    if (_cambios[id] && (campo in _cambios[id])) return _cambios[id][campo];
    if (typeof lastBarrasPlano !== 'undefined' && lastBarrasPlano.forEach) {
      for (var i = 0; i < lastBarrasPlano.length; i++) {
        if (String(lastBarrasPlano[i].id) === id) return lastBarrasPlano[i][campo];
      }
    }
    return null;
  }

  // Aplica copiar/intercambiar entre 2 columnas a TODAS las barras marcadas.
  // Aviso al usuario, si la plataforma tiene toasts.
  function _avisar(msg, tipo) {
    if (typeof showToast === 'function') showToast(msg, tipo);
  }

  // El value de un elemento por id (undefined si no está).
  function _valorDeId(id) {
    return (document.getElementById(id) || {}).value;
  }

  global.bmOperarColumnas = function() {
    if (!_modoEdicion || !_modoMasivo) return;
    var ids = Object.keys(_seleccion);
    if (ids.length === 0) { _avisar('Marca al menos una barra', 'info'); return; }
    var op = _valorDeId('bmColOp') || 'copiar';
    var origen = _valorDeId('bmColOrigen');
    var destino = _valorDeId('bmColDestino');
    if (!origen || !destino) return;
    if (origen === destino) { alert('La columna de origen y destino deben ser distintas.'); return; }
    ids.forEach(function(id) {
      var vOrig = _valorEfectivo(id, origen);
      if (op === 'intercambiar') {
        var vDest = _valorEfectivo(id, destino);
        _aplicarCambioBarra(id, destino, vOrig);
        _aplicarCambioBarra(id, origen, vDest);
      } else {   // copiar: origen → destino (pisa destino; origen queda igual)
        _aplicarCambioBarra(id, destino, vOrig);
      }
    });
    var labOr = _labelCol(origen), labDe = _labelCol(destino);
    var verbo = (op === 'intercambiar') ? ('intercambió ' + labOr + ' ↔ ' + labDe) : ('copió ' + labOr + ' → ' + labDe);
    _avisar('Se ' + verbo + ' en ' + ids.length + ' barra(s) marcada(s)', 'info');
    _actualizarBotonEdicion();
  };

  function _labelCol(campo) {
    var todas = _COLS_LADOS.concat(_COLS_ANGULOS);
    for (var i = 0; i < todas.length; i++) if (todas[i].campo === campo) return todas[i].label;
    return campo;
  }

  // Resalta en ROJO los slots (dim/lados) que sobran o faltan de una barra según
  // el detalle del 409 del backend. El usuario los corrige manualmente (5M.4).
  // OJO: respeta la misma regla que la validación local — un slot que "sobra" pero
  // ya está VACÍO/0 NO se pinta rojo (0 = no usado). Así, si el usuario ya borró el
  // valor, no queda un rojo fantasma que nunca se limpia.
  function _resaltarSlots(barraId, slots, tipo) {
    (slots || []).forEach(function(col) {
      var el = document.getElementById('bmcell-' + barraId + '-' + col);
      if (!el) return;
      // Un "sobra" solo tiene sentido si la celda TIENE valor real. Si ya está
      // vacía/0, no hay nada que sobre → no pintar rojo.
      if (tipo === 'sobra' && !_valReal(el.value)) return;
      el.style.background = '#ffcdd2';         // rojo
      el.style.border = '2px solid #c62828';
      el.title = (tipo === 'sobra') ? 'Este lado SOBRA para la figura elegida — bórralo (deja vacío)' : 'Este lado FALTA para la figura elegida — complétalo';
    });
  }

  // ---- Guardar todos los cambios (PATCH por barra) ----
  // Regla 5M.4: NO se guarda una barra con geometría incoherente. Las buenas se
  // guardan; las malas quedan resaltadas y con sus cambios intactos para corregir.
  // PATCH de UNA barra. Aísla el resultado (ok/fallida/401) para que el llamador
  // decida qué hacer sin que una excepción de esta barra tumbe a las demás.
  async function _guardarUnaBarra(id) {
    try {
      var res = await fetch(apiUrl('/barras/' + encodeURIComponent(id)), {
        method: 'PATCH',
        headers: { ...authHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify(_cambios[id])
      });
      if (res.status === 401) return { id: id, auth401: true };
      // El backend SIEMPRE responde JSON (incluso sus errores 500), pero nos
      // blindamos igual: si por lo que sea la respuesta no es JSON parseable, esta
      // barra queda "fallida" sin afectar a las demás.
      var data = null;
      try { data = await res.json(); } catch (parseErr) { data = null; }
      return _resultadoPatch(id, res, data);
    } catch (netErr) {
      return { id: id, ok: false, error: 'Error de conexión: ' + (netErr && netErr.message ? netErr.message : netErr) };
    }
  }

  // Resultado del PATCH de una barra: guardada, geometría inválida (409 con detalle) u
  // otro error (el detalle del backend, o el código HTTP).
  function _resultadoPatch(id, res, data) {
    if (res.ok && data && data.ok) return { id: id, ok: true, data: data };
    if (res.status === 409 && data && data.detail && data.detail.geometria_invalida) {
      return { id: id, ok: false, geomInvalida: true, detail: data.detail };
    }
    return { id: id, ok: false, error: _errorDePatch(res, data) };
  }

  function _errorDePatch(res, data) {
    if (!(data && data.detail)) return 'HTTP ' + res.status;
    return typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail);
  }

  // Guarda TODAS las barras con cambios EN PARALELO (por lotes, no una por una).
  // Antes era un PATCH secuencial por barra (await dentro de un for) → con N
  // barras, N round-trips en SERIE (lento, sobre todo con cold start de Render).
  // Ahora se procesan lotes de _BM_LOTE en paralelo — mismo resultado, mucho más
  // rápido, sin saturar el backend con cientos de requests simultáneas.
  var _BM_LOTE = 6;
  // Una barra guardada: se quita de pendientes y (optimistic update, 5M.9) se actualiza
  // en memoria con lo que devolvió el backend (peso/largo recalculados), sin re-pedir la lista.
  function _anotarGuardada(r, acc) {
    acc.okCount++;
    delete _cambios[r.id];   // guardada: quitar de pendientes
    if (r.data.barra && typeof bmActualizarBarraEnMemoria === 'function') {
      bmActualizarBarraEnMemoria(r.data.barra);
    }
  }

  // Geometría inválida: los lados en ROJO y el mensaje EXPLÍCITO del backend (ej. "Sobra(n):
  // lado E — déjalo vacío."), con una referencia legible de la barra.
  function _anotarGeomInvalida(r, acc) {
    acc.fallidas.push(r.id);
    acc.nGeom++;
    _resaltarSlots(r.id, r.detail.slots_sobran, 'sobra');
    _resaltarSlots(r.id, r.detail.slots_faltan, 'falta');
    if (r.detail.mensaje) {
      var bref = _barraEnMemoria(r.id);
      var ref = bref ? ((bref.marca || bref.id_unico || ('#' + r.id))) : ('#' + r.id);
      acc.detallesGeom.push(ref + ': ' + r.detail.mensaje);
    }
  }

  function _anotarErrorServidor(r, acc) {
    acc.fallidas.push(r.id);
    acc.nServidor++;
    if (!acc.otroError) acc.otroError = r.error;
  }

  function _anotarResultado(r, acc) {
    if (r.ok) _anotarGuardada(r, acc);
    else if (r.geomInvalida) _anotarGeomInvalida(r, acc);
    else _anotarErrorServidor(r, acc);
  }

  // Detalle exacto de las barras con geometría inválida (hasta 3; si hay más, resumir).
  function _mensajeGeom(acc) {
    if (!acc.detallesGeom.length) {
      return acc.nGeom + ' con lados que sobran o faltan para su figura: corrige lo marcado en ROJO.';
    }
    var muestra = acc.detallesGeom.slice(0, 3).join('  •  ');
    return (acc.nGeom === 1 ? 'No se guardó 1 barra: ' : ('No se guardaron ' + acc.nGeom + ' barras. ')) +
           muestra + (acc.detallesGeom.length > 3 ? ('  (+' + (acc.detallesGeom.length - 3) + ' más)') : '') +
           '  → corrige los lados en ROJO.';
  }

  // Hay barras con problemas: NO re-renderizar (perdería el resaltado rojo). Solo actualizar
  // el panel de ediciones si algo se guardó. Mensaje diferenciado y EXPLÍCITO: geometría
  // (dice qué lado sobra/falta y en qué barra) vs error del servidor. Deja el modo edición
  // abierto para corregir.
  function _avisarFallidas(acc) {
    if (acc.okCount > 0 && typeof cargarEdicionesRecientes === 'function') cargarEdicionesRecientes();
    var msg = (acc.okCount > 0 ? (acc.okCount + ' guardada(s). ') : '');
    if (acc.nGeom > 0) msg += _mensajeGeom(acc);
    if (acc.nServidor > 0) msg += ' ' + acc.nServidor + ' falló por error del servidor (tus cambios se conservan, reintenta).' + (acc.otroError ? (' Detalle: ' + acc.otroError) : '');
    _avisar(msg, 'error');
    _actualizarBotonEdicion();
    return false;
  }

  // Todo OK: optimistic update — re-render local (sin re-pedir la lista), el panel de
  // ediciones y el botón. La memoria ya se actualizó con la barra del backend.
  function _cerrarGuardadoOk(okCount) {
    if (okCount > 0) {
      if (typeof bmReRenderVistaActual === 'function') bmReRenderVistaActual();
      if (typeof cargarEdicionesRecientes === 'function') cargarEdicionesRecientes();
    }
    _avisar(okCount + ' barra(s) actualizada(s)', 'success');
    _actualizarBotonEdicion();
    return true;
  }

  async function _guardarCambios() {
    var ids = Object.keys(_cambios);
    if (ids.length === 0) return true;
    var acc = {
      okCount: 0,
      fallidas: [],       // ids que no pasaron validación (quedan pendientes)
      otroError: '',
      nGeom: 0, nServidor: 0,   // desglose de fallidas: geometría vs error server
      detallesGeom: []    // mensajes EXPLÍCITOS de qué sobra/falta por barra
    };
    for (var i = 0; i < ids.length; i += _BM_LOTE) {
      var lote = ids.slice(i, i + _BM_LOTE);
      var resultados = await Promise.all(lote.map(_guardarUnaBarra));
      for (var j = 0; j < resultados.length; j++) {
        var r = resultados[j];
        if (r.auth401) { logout(); return false; }
        _anotarResultado(r, acc);
      }
    }
    if (acc.fallidas.length > 0) return _avisarFallidas(acc);
    return _cerrarGuardadoOk(acc.okCount);
  }

  // ---- Panel de ediciones recientes (obra actual) ----
  global.cargarEdicionesRecientes = async function() {
    var card = document.getElementById('bmEdicionesCard');
    var cont = document.getElementById('bmEdicionesLista');
    if (!card || !cont) return;
    var proy = (document.getElementById('proyecto') || {}).value;
    if (!proy) { card.style.display = 'none'; return; }
    var data = await apiGet('/barras/ediciones?proyecto=' + encodeURIComponent(proy) + '&limit=20');
    var eds = (data && data.ediciones) || [];
    if (eds.length === 0) { card.style.display = 'none'; return; }
    card.style.display = '';
    function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];}); }
    cont.innerHTML = '<table style="width:100%; font-size:11px; border-collapse:collapse;">' +
      '<tr style="background:#f5f5f5; text-align:left;"><th style="padding:3px 6px;">Fecha</th><th style="padding:3px 6px;">Usuario</th><th style="padding:3px 6px;">Barra</th><th style="padding:3px 6px;">Cambios</th></tr>' +
      eds.map(function(e) {
        var fecha = (typeof formatDateTime === 'function') ? formatDateTime(e.fecha) : (e.fecha || '');
        var ubic = [e.sector, e.piso, e.eje].filter(Boolean).join('/');
        return '<tr style="border-bottom:1px solid #eee;">' +
          '<td style="padding:3px 6px; white-space:nowrap;">' + esc(fecha) + '</td>' +
          '<td style="padding:3px 6px;">' + esc((e.usuario || '').split('@')[0]) + '</td>' +
          '<td style="padding:3px 6px; font-family:monospace;" title="' + esc(e.id_unico || '') + '">' + esc(ubic || (e.id_unico || '')) + '</td>' +
          '<td style="padding:3px 6px; color:#555;">' + esc(e.detalle || '') + '</td>' +
          '</tr>';
      }).join('') + '</table>';
  };

  // ---- Panel de BARRAS ELIMINADAS (registro histórico, solo lectura) -----------------
  var _bmEliminadasAbierto = false;
  global.bmToggleEliminadas = function() {
    _bmEliminadasAbierto = !_bmEliminadasAbierto;
    var body = document.getElementById('bmEliminadasBody');
    var caret = document.getElementById('bmEliminadasCaret');
    if (body) body.style.display = _bmEliminadasAbierto ? '' : 'none';
    if (caret) caret.textContent = _bmEliminadasAbierto ? '▾' : '▸';
    if (_bmEliminadasAbierto) bmCargarEliminadas();   // cargar al expandir
  };
  // Carga el registro de eliminadas de la obra. Muestra el card solo si hay alguna. Refresca el
  // contador siempre; el detalle solo si el panel está abierto (evita pedir data innecesaria).
  global.bmCargarEliminadas = async function() {
    var card = document.getElementById('bmEliminadasCard');
    var body = document.getElementById('bmEliminadasBody');
    var cnt = document.getElementById('bmEliminadasCount');
    if (!card) return;
    var proy = _valorDeId('proyecto');
    if (!proy) { card.style.display = 'none'; return; }
    var data = await apiGet('/barras/eliminadas?proyecto=' + encodeURIComponent(proy) + '&limit=500');
    var arr = (data && data.data) || [];
    if (cnt) cnt.textContent = _totalEliminadas(data, arr);
    if (!arr.length) { card.style.display = 'none'; return; }
    card.style.display = '';
    if (!_bmEliminadasAbierto || !body) return;   // solo pintar la tabla si está expandido
    body.innerHTML = _tablaEliminadas(arr);
  };

  function _totalEliminadas(data, arr) {
    return (data && data.total) || arr.length;
  }

  // La tabla del registro de eliminadas (solo lectura).
  function _tablaEliminadas(arr) {
    function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];}); }
    function n(v, d) { if (v == null || v === '' || isNaN(v)) return ''; return d ? Number(v).toFixed(d) : Math.round(Number(v)); }
    return '<table style="width:100%; font-size:11px; border-collapse:collapse; min-width:900px;">' +
      '<thead><tr style="background:#fbeaea; color:#8d3a3a; text-align:left;">' +
      '<th style="padding:3px 6px;">Eliminada</th><th style="padding:3px 6px;">Por</th>' +
      '<th style="padding:3px 6px;">Sector·Piso·Ciclo·Eje</th><th style="padding:3px 6px;">Tipología</th>' +
      '<th style="padding:3px 6px;">Figura</th><th style="padding:3px 6px; text-align:right;">φ</th>' +
      '<th style="padding:3px 6px; text-align:right;">Cant</th><th style="padding:3px 6px; text-align:right;">Kg</th>' +
      '<th style="padding:3px 6px;">Origen</th><th style="padding:3px 6px; font-family:monospace;">ID único</th>' +
      '</tr></thead><tbody>' +
      arr.map(function(b) {
        var fecha = (typeof formatDateTime === 'function') ? formatDateTime(b.eliminada_fecha) : (b.eliminada_fecha || '').slice(0, 16).replace('T', ' ');
        var ubic = [b.sector, b.piso, b.ciclo, b.eje].filter(Boolean).join(' · ');
        return '<tr style="border-bottom:1px solid #f0e0e0; color:#555;">' +
          '<td style="padding:3px 6px; white-space:nowrap;">' + esc(fecha) + '</td>' +
          '<td style="padding:3px 6px;">' + esc((b.eliminada_por || '').split('@')[0]) + '</td>' +
          '<td style="padding:3px 6px;">' + esc(ubic || '—') + '</td>' +
          '<td style="padding:3px 6px; font-weight:600;">' + esc(b.marca || '—') + '</td>' +
          '<td style="padding:3px 6px;">' + esc(b.figura || '—') + '</td>' +
          '<td style="padding:3px 6px; text-align:right;">' + esc(n(b.diam)) + '</td>' +
          '<td style="padding:3px 6px; text-align:right;">' + esc(n(b.cant_total)) + '</td>' +
          '<td style="padding:3px 6px; text-align:right;">' + esc(n(b.peso_total, 1)) + '</td>' +
          '<td style="padding:3px 6px;">' + esc(b.origen || '—') + '</td>' +
          '<td style="padding:3px 6px; font-family:monospace; font-size:10px;" title="' + esc(b.id_unico || '') + '">' + esc((b.id_unico || '').split('-').slice(-1)[0]) + '</td>' +
          '</tr>';
      }).join('') + '</tbody></table>';
  }

  // ---- ELIMINAR barras (con registro histórico) ----------------------------------
  // El borrado NO es un deshacer: la barra se elimina de verdad (sale de todas las vistas y cálculos)
  // y queda solo en el registro de "Barras eliminadas". Backend: POST /barras/eliminar {ids:[...]}.
  // Copia la barra a barras_eliminadas y la borra de barras. Individual (1 id) y masivo (varios).
  async function _bmEliminar(ids, msgConfirm) {
    if (!ids.length) { alert('No hay barras para eliminar.'); return; }
    if (!confirm(msgConfirm)) return;
    await _bmEliminarConfirmado(ids);
  }

  // Borrado INDIVIDUAL (🗑 por fila). Mensaje sencillo y claro: se elimina y solo queda historial.
  global.bmEliminarBarra = function(id) {
    _bmEliminar([Number(id)],
      'Se eliminará esta barra.\n\nNo se puede deshacer: la barra sale del Bar Manager y solo queda un registro en el historial de eliminadas.\n\n¿Eliminar?');
  };

  // Borrado MASIVO (barras marcadas). Al ser varias e irreversible, pide escribir ELIMINAR.
  global.bmEliminarSeleccionadas = function() {
    var ids = Object.keys(_seleccion).map(Number);
    if (!ids.length) { alert('Marca al menos una barra para eliminar.'); return; }
    var txt = prompt('Se eliminarán ' + ids.length + ' barra(s).\n\nNo se puede deshacer: salen del Bar Manager y solo quedan en el historial de eliminadas.\n\nEscribe ELIMINAR para confirmar:');
    if (txt === null) return;
    if (txt.trim().toUpperCase() !== 'ELIMINAR') { alert('No se eliminó: debes escribir ELIMINAR.'); return; }
    // Ya confirmó por escrito; _bmEliminar no vuelve a pedir confirm (pasamos un mensaje ya aceptado).
    _bmEliminarConfirmado(ids);
  };
  // POST /barras/eliminar ya confirmado; limpia la selección, recarga la lista sin las
  // eliminadas y refresca el panel de historial.
  async function _bmEliminarConfirmado(ids) {
    try {
      var r = await apiPostJson('/barras/eliminar', { ids: ids });
      if (!r || r.ok !== true) { alert('No se pudieron eliminar las barras' + (r && r.detail ? ': ' + r.detail : '') + '.'); return; }
      _seleccion = {};   // limpiar selección tras borrar
      if (typeof showToast === 'function') showToast((r.eliminadas || ids.length) + ' barra(s) eliminada(s). Quedan en el historial.', 'ok');
      _actualizarBarraSeleccion();
      if (typeof buscar === 'function') buscar();          // recargar la lista sin las eliminadas
      if (typeof bmCargarEliminadas === 'function') bmCargarEliminadas();   // refrescar el panel de historial
    } catch (e) { alert('Error de red al eliminar las barras. Reintenta.'); }
  }

  // ---- Aviso al cerrar/recargar el navegador con cambios sin guardar (5M.9) ----
  // El navegador solo permite su diálogo genérico ("¿salir del sitio?"), no texto
  // propio; con eso basta para evitar perder cambios por accidente.
  window.addEventListener('beforeunload', function(e) {
    if (global.bmHayCambiosSinGuardar && global.bmHayCambiosSinGuardar()) {
      e.preventDefault();
      e.returnValue = '';   // requerido por los navegadores para disparar el aviso
      return '';
    }
  });
})(window);
