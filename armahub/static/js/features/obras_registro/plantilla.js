/* obras_registro/plantilla.js — la base del Protocolo de cubicación (3-dic, programa fila 8.1): «Protocolo de cubicación
 * (base)», en la pestaña Protocolos de la caluga Obras (7-dic; antes la pestaña «Plantilla»: usuario 7-dic, «No debe
 * llamarse plantilla»). Rescatada de la rama `protocolo` del 22-nov. Las rutas conservan el nombre «plantilla».
 *
 * Sólo administración. Como el protocolo, en el formato de Cursos: el índice de secciones a la izquierda y una
 * sección a la vez. Secciones → criterios → opciones con su croquis y su figura (código del Catálogo Armacero,
 * opcional; figura.js la dibuja al escribirla): agregar, editar, quitar y reordenar. Se trabaja sobre una copia en
 * la pantalla; «Guardar» la deja como borrador (las obras no la ven) y «Publicar» la deja vigente. Sin base, «Cargar
 * base inicial» sube el Excel «Protocolo 2025» (datos, no código).
 *
 * «Datos de la obra» se llena como un formulario compacto, el acta del Excel (8-dic, formulario.js): en esa sección,
 * arriba de los criterios, la vista previa de cómo queda.
 *
 * Un criterio de tipo «Detalle de armadura» (9-dic, SPECS §5.3) se edita con su dibujo a la vista: la forma (copiada de
 * otro caso de la base), el nombre de cada barra y las soluciones sugeridas (una figura por barra); los croquis del
 * Excel quedan como referencia. Cualquier criterio puede ser obligatorio; los casos mínimos de Muros lo son siempre y
 * no se quitan (`minimos`, lo dice el servidor).
 *
 *   GET  /protocolo/plantilla             el borrador si hay uno; si no, la vigente
 *   POST /protocolo/plantilla             guarda el borrador {contenido, revision}
 *   POST /protocolo/plantilla/publicar    el borrador pasa a vigente
 *   POST /protocolo/plantilla/descartar   borra el borrador
 *   POST /protocolo/plantilla/inicial     carga inicial (sólo si no hay ninguna plantilla)
 *   POST /protocolo/plantilla/croquis     sube un croquis (multipart: archivo)
 */
(function (global) {
  'use strict';
  var A = global.Obr, esc = A.esc, el = A.el, F = A.formulario;
  // cont: la copia en edición. sec: la sección a la vista. abierto: «sección-criterio» del criterio con el editor abierto.
  var est = { datos: null, cont: null, sucio: false, sec: 0, abierto: '', destino: null, listo: false, ocupado: false };

  var TIPOS = [['opcion', 'Una opción'], ['opciones', 'Varias opciones'], ['si_no', 'Sí / No'], ['numero', 'Número'],
               ['texto', 'Texto'], ['fecha', 'Fecha'], ['tabla', 'Tabla'], ['detalle', 'Detalle de armadura']];
  var NUEVO = {
    opciones: function () { return { id: '', texto: '', croquis: '', croquis_url: '', figura: '' }; },
    columnas: function () { return { id: '', titulo: '', unidad: '' }; },
    filas: function () { return ''; }
  };

  function caja() { return el('obrPlantilla'); }
  function copia(x) { return JSON.parse(JSON.stringify(x)); }
  function conOpciones(c) { return c.tipo === 'opcion' || c.tipo === 'opciones'; }
  function plural(n, uno, varios) { return n + ' ' + (n === 1 ? uno : varios); }
  function nombreTipo(c) { var t = TIPOS.filter(function (x) { return x[0] === c.tipo; })[0]; return t ? t[1] : c.tipo; }
  // La sección que se llena como formulario: la primera, si se llama «Datos de la obra» (como en protocolo.js).
  function esFormulario(i) { return i === 0 && F.esDatosDeLaObra(est.cont.secciones[0].titulo); }

  // ── Dibujo ──
  function esMinimo(c) { return ((est.datos && est.datos.minimos) || []).indexOf(c.clave) !== -1; }

  function mover(que, i, n) {
    return '<button type="button" class="arm-button obr-mini" data-accion="subir-' + que + '"' + (i === 0 ? ' disabled' : '') +
      '>↑ Subir</button><button type="button" class="arm-button obr-mini" data-accion="bajar-' + que + '"' +
      (i === n - 1 ? ' disabled' : '') + '>↓ Bajar</button>';
  }
  function quitar(accion, texto) {   // en rojo sólo la sección entera: con una por línea, la pantalla quedaba roja
    return '<button type="button" class="arm-button obr-mini' + (accion === 'quitar-seccion' ? ' arm-button--danger' : '') +
      '" data-accion="' + accion + '">' + texto + '</button>';
  }
  function campo(rotulo, cuerpo) { return '<div class="obr-campo"><span>' + rotulo + '</span>' + cuerpo + '</div>'; }
  function agregar(lista, texto) {
    return '<div><button type="button" class="arm-button obr-mini" data-accion="agregar-item" data-lista="' + lista + '">' +
      texto + '</button></div>';
  }

  function miniatura(item) {
    return item.croquis_url ? '<img class="obr-miniatura" src="' + esc(item.croquis_url) + '" alt="">'
      : '<span class="obr-miniatura obr-miniatura--vacia">' + (item.croquis ? 'Croquis' : 'Sin croquis') + '</span>';
  }
  function botonesCroquis(item) {
    return '<button type="button" class="arm-button obr-mini" data-accion="croquis">' + (item.croquis ? 'Cambiar croquis' : 'Elegir croquis') +
      '</button>' + (item.croquis ? '<button type="button" class="arm-button obr-mini" data-accion="quitar-croquis">Quitar croquis</button>' : '');
  }

  // La figura: el código del Catálogo Armacero (se despliega la lista al escribir) y su dibujo al lado.
  function campoFigura(item, nombre) {
    return '<input type="text" class="arm-input obr-corto obr-figura-in" data-campo="' + nombre + '" list="obrFigurasLista" value="' +
      esc(item.figura || '') + '" placeholder="Figura" aria-label="Figura">' +
      '<span class="obr-fig-prev">' + A.figura.html(item.figura, 's') + '</span>';
  }

  function editorOpciones(c) {
    return campo('Opciones', c.opciones.map(function (o, k) {
      return '<div class="obr-fila" data-lista="opciones" data-o="' + k + '">' + miniatura(o) +
        '<input type="text" class="arm-input" data-campo="item-texto" value="' + esc(o.texto) + '" placeholder="Opción">' +
        botonesCroquis(o) + campoFigura(o, 'item-figura') + mover('item', k, c.opciones.length) + quitar('quitar-item', 'Quitar') +
        '</div>';
    }).join('') + agregar('opciones', 'Agregar opción'));
  }

  // Con figura, cada columna puede medir lados de ella («A E»): la fila se dibuja con esas medidas (trabas, soportes).
  function campoLados(k) {
    return '<input type="text" class="arm-input obr-corto" data-campo="item-lados" value="' + esc((k.lados || []).join(' ')) +
      '" placeholder="Lados" aria-label="Lados de la figura que mide" title="Lados de la figura que mide">';
  }

  function editorTabla(c) {
    return campo('Columnas', c.columnas.map(function (k, n) {
      return '<div class="obr-fila" data-lista="columnas" data-o="' + n + '">' +
        '<input type="text" class="arm-input" data-campo="item-titulo" value="' + esc(k.titulo) + '" placeholder="Columna">' +
        '<input type="text" class="arm-input obr-corto" data-campo="item-unidad" value="' + esc(k.unidad) + '" placeholder="Unidad">' +
        (c.figura ? campoLados(k) : '') + mover('item', n, c.columnas.length) + quitar('quitar-item', 'Quitar') + '</div>';
    }).join('') + agregar('columnas', 'Agregar columna')) +
    campo('Filas fijas', c.filas.map(function (f, n) {
      return '<div class="obr-fila" data-lista="filas" data-o="' + n + '">' +
        '<input type="text" class="arm-input" data-campo="item-fila" value="' + esc(f) + '" placeholder="Fila">' +
        mover('item', n, c.filas.length) + quitar('quitar-item', 'Quitar') + '</div>';
    }).join('') + agregar('filas', 'Agregar fila fija'));
  }

  // ── El Detalle de armadura en la base: su dibujo, su forma, sus barras, sus soluciones y sus referencias ──
  // Las formas: los detalles que ya tiene la base (los casos mínimos), con su nombre corto.
  function formas() {
    var out = [];
    est.cont.secciones.forEach(function (s) {
      s.criterios.forEach(function (c) { if (c.tipo === 'detalle' && c.detalle) out.push(c); });
    });
    return out;
  }
  function nombreForma(c) { return c.texto.replace(/^Figuras para /, '').replace('con cambio de espesor ', '') || 'Sin texto'; }

  function editorForma(c) {
    var lista = formas().filter(function (x) { return x !== c; });
    return lista.length ? campo('Copiar forma de', '<span class="obr-seg">' + lista.map(function (x, k) {
      return '<button type="button" class="arm-button obr-mini" data-accion="forma" data-forma="' + k + '">' + esc(nombreForma(x)) + '</button>';
    }).join('') + '</span>') : '';
  }

  function editorBarras(d) {
    return campo('Barras', '<div class="obr-pl-barras">' + d.barras.map(function (b, k) {
      return '<span class="obr-fila" data-lista="barras" data-o="' + k + '"><span class="dar-chip" style="background:' +
        global.DetalleArmadura.COLORES[k % global.DetalleArmadura.COLORES.length] + '">' + (k + 1) + '</span>' +
        '<input type="text" class="arm-input" data-campo="barra-nombre" value="' + esc(b.nombre) + '" placeholder="Barra ' + (k + 1) + '"></span>';
    }).join('') + '</div>');
  }

  function editorSugeridos(d) {
    return campo('Soluciones sugeridas', d.sugeridos.map(function (sg, k) {
      return '<div class="obr-fila" data-lista="sugeridos" data-o="' + k + '">' +
        '<input type="text" class="arm-input obr-pl-sug" data-campo="sug-texto" value="' + esc(sg.texto) + '" placeholder="2 × 104B">' +
        d.barras.map(function (b, n) {
          return '<input type="text" class="arm-input obr-corto" data-campo="sug-figura" data-barra="' + esc(b.id) + '" list="obrFigurasLista" value="' +
            esc(sg.figuras[b.id] || '') + '" placeholder="Barra ' + (n + 1) + '" aria-label="Figura de la barra ' + (n + 1) + '">';
        }).join('') + (d.sugeridos.length > 1 ? quitar('quitar-sugerido', 'Quitar') : '') + '</div>';
    }).join('') + '<div><button type="button" class="arm-button obr-mini" data-accion="agregar-sugerido">Agregar solución</button></div>');
  }

  function editorReferencias(c) {
    var urls = c.referencias_url || [];
    return (c.referencias || []).length ? campo('Referencias (Excel)', '<div class="obr-pl-refs">' + c.referencias.map(function (k, n) {
      return '<span class="obr-fila" data-lista="referencias" data-o="' + n + '">' +
        (urls[n] ? '<img class="obr-miniatura" src="' + esc(urls[n]) + '" alt="">' : '<span class="obr-miniatura obr-miniatura--vacia">Croquis</span>') +
        quitar('quitar-referencia', 'Quitar') + '</span>';
    }).join('') + '</div>') : '';
  }

  function editorDetalle(c) {
    return campo('Dibujo', '<div class="obr-pl-detalle" data-detalle-prev></div>') + editorForma(c) + editorBarras(c.detalle) +
      editorSugeridos(c.detalle) + editorReferencias(c);
  }

  function editorPorTipo(c) {
    if (c.tipo === 'numero') {
      return campo('Unidad', '<input type="text" class="arm-input" data-campo="unidad" value="' + esc(c.unidad) + '" style="width:140px;">');
    }
    if (conOpciones(c)) return editorOpciones(c);
    if (c.tipo === 'detalle') return editorDetalle(c);
    return c.tipo === 'tabla' ? editorTabla(c) : '';
  }

  function botonObligatorio(c) {
    var on = !!c.obligatorio || esMinimo(c);
    return '<button type="button" class="arm-button obr-mini' + (on ? ' is-on' : '') + '" data-accion="obligatorio" aria-pressed="' + on + '"' +
      (esMinimo(c) ? ' disabled' : '') + '>Obligatorio</button>' + (esMinimo(c) ? '<span class="obr-linea">Caso mínimo</span>' : '');
  }

  // El croquis y la figura del criterio no van en un detalle: el dibujo es el detalle.
  function croquisYFigura(c) {
    return c.tipo === 'detalle' ? '' :
      campo('Croquis del criterio', '<div class="obr-fila" data-lista="criterio">' + miniatura(c) + botonesCroquis(c) + '</div>') +
      campo('Figura del criterio', '<div class="obr-fila">' + campoFigura(c, 'figura') + '</div>');
  }

  function editor(c, j) {
    return '<div class="obr-editor" data-c="' + j + '">' +
      campo('Texto', '<textarea class="arm-input" rows="2" data-campo="texto">' + esc(c.texto) + '</textarea>') +
      campo('Tipo de respuesta', '<span class="obr-seg">' + TIPOS.map(function (t) {
        return '<button type="button" class="arm-button' + (c.tipo === t[0] ? ' is-on' : '') + '" data-accion="tipo" data-tipo="' + t[0] +
          '"' + (esMinimo(c) && t[0] !== 'detalle' ? ' disabled' : '') + '>' + t[1] + '</button>';
      }).join('') + '</span>') + campo('Respuesta', '<div class="obr-fila">' + botonObligatorio(c) + '</div>') + editorPorTipo(c) +
      campo('Ayuda', '<input type="text" class="arm-input" data-campo="ayuda" value="' + esc(c.ayuda) + '" style="max-width:760px;">') +
      croquisYFigura(c) + '</div>';
  }

  function resumen(c) {
    var extra = { opcion: c.opciones.length && plural(c.opciones.length, 'opción', 'opciones'),
                  opciones: c.opciones.length && plural(c.opciones.length, 'opción', 'opciones'),
                  tabla: plural(c.columnas.length, 'columna', 'columnas'), numero: c.unidad,
                  detalle: c.detalle && plural(c.detalle.sugeridos.length, 'solución', 'soluciones') }[c.tipo];
    return nombreTipo(c) + (extra ? ' · ' + extra : '') + (c.figura ? ' · Figura ' + c.figura : '');
  }

  function fila(c, i, j, n) {
    var abierto = est.abierto === i + '-' + j;
    return '<div class="obr-pl-criterio" data-c="' + j + '">' +
      '<span class="obr-n">' + (j + 1) + '</span>' +
      '<span class="obr-pl-criterio__texto' + (c.texto ? '' : ' is-vacio') + '">' + esc(c.texto || 'Sin texto') + '</span>' +
      (c.obligatorio || esMinimo(c) ? '<span class="arm-tag arm-tag--info">Obligatorio</span>' : '') +
      '<span class="arm-tag obr-tag-neutra">' + esc(resumen(c)) + '</span>' +
      '<button type="button" class="arm-button obr-mini' + (abierto ? ' is-on' : '') + '" data-accion="editar">' +
        (abierto ? 'Cerrar' : 'Editar') + '</button>' +
      mover('criterio', j, n) + (esMinimo(c) ? '<button type="button" class="arm-button obr-mini" disabled>Quitar</button>'
                                             : quitar('quitar-criterio', 'Quitar')) + '</div>' + (abierto ? editor(c, j) : '');
  }

  // ── La vista previa de «Datos de la obra»: el formulario como lo verá el protocolo, sin respuestas ──
  function botonesMuestra(textos) {
    return '<span class="obr-seg">' + textos.map(function (t) {
      return '<button type="button" class="arm-button" disabled>' + esc(t) + '</button>';
    }).join('') + '</span>';
  }
  var MUESTRA = {
    si_no: function () { return botonesMuestra(['Sí', 'No']); },
    opcion: function (c) { return botonesMuestra(c.opciones.map(function (o) { return o.texto || 'Opción'; })); },
    numero: function (c) { return '<div class="obr-sufijo"><div class="obr-ro"></div>' + (c.unidad ? '<span>' + esc(c.unidad) + '</span>' : '') + '</div>'; },
    fecha: function () { return '<div class="obr-ro obr-ro--vacio">dd-mm-aaaa</div>'; }
  };
  MUESTRA.opciones = MUESTRA.opcion;

  function muestra(c) {
    if (!F.esCampo(c)) return '<div class="obr-ro obr-ro--vacio">' + esc(nombreTipo(c)) + '</div>';
    return MUESTRA[c.tipo] ? MUESTRA[c.tipo](c) : '<div class="obr-ro"></div>';
  }

  function previa(s) {
    if (!s.criterios.length) return '';
    return '<span class="obr-rotulo">Vista previa</span>' + F.html(s.criterios, function (x) {
      return '<div class="obr-campo' + (F.esCampo(x.c) ? '' : ' obr-campo--ancho') + '"><span class="obr-campo__rot">' +
        esc(x.etiqueta || 'Sin texto') + '</span><div class="obr-campo__val">' + muestra(x.c) + '</div></div>';
    });
  }

  function pintarPrevia() {
    var caja = el('obrPlPrevia');
    if (caja) caja.innerHTML = previa(est.cont.secciones[0]);
  }

  // La sección a la vista (derecha), como una lámina de Cursos.
  function seccion(s, i) {
    var n = est.cont.secciones.length;
    return '<section class="arm-card obr-hoja" data-s="' + i + '">' +
      '<div class="obr-hoja__meta">Sección ' + (i + 1) + ' de ' + n + '</div>' +
      '<div class="obr-barra">' +
        '<input type="text" class="arm-input obr-pl-titulo" data-campo="titulo" value="' + esc(s.titulo) +
          '" placeholder="Título de la sección" aria-label="Título de la sección">' +
        '<span class="obr-linea">' + plural(s.criterios.length, 'criterio', 'criterios') + '</span>' +
        '<span class="obr-derecha">' + mover('seccion', i, n) + (s.criterios.some(esMinimo)   // con un caso mínimo, no se quita
          ? '<button type="button" class="arm-button obr-mini" disabled>Quitar sección</button>'
          : quitar('quitar-seccion', 'Quitar sección')) + '</span>' +
      '</div>' + (esFormulario(i) ? '<div class="obr-previa" id="obrPlPrevia">' + previa(s) + '</div>' : '') +
      s.criterios.map(function (c, j) { return fila(c, i, j, s.criterios.length); }).join('') +
      '<div class="obr-pie"><button type="button" class="arm-button obr-mini" data-accion="agregar-criterio">Agregar criterio</button></div>' +
      '<div class="obr-nav"><button type="button" class="arm-button" data-accion="paso" data-paso="-1"' + (i ? '' : ' disabled') +
        '>Anterior</button><span>' + (i + 1) + ' / ' + n + '</span><button type="button" class="arm-button" data-accion="paso" ' +
        'data-paso="1"' + (i < n - 1 ? '' : ' disabled') + '>Siguiente</button></div></section>';
  }

  // El índice de secciones (izquierda), con cuántos criterios tiene cada una.
  function indice() {
    return est.cont.secciones.map(function (s, k) {
      return '<button type="button" class="obr-ind' + (k === est.sec ? ' is-on' : '') + '" data-accion="ir-seccion" data-sec="' + k + '"' +
        (k === est.sec ? ' aria-current="true"' : '') + '><i></i><span>' + (k + 1) + '. ' + esc(s.titulo || 'Sin título') +
        '</span><em>' + s.criterios.length + '</em></button>';
    }).join('') +
      '<div class="obr-indice__pie"><button type="button" class="arm-button obr-mini" data-accion="agregar-seccion">Agregar sección</button></div>';
  }

  function cabecera() {
    return '<div class="obr-pcab"><button type="button" class="arm-button" data-accion="volver">← Todos los protocolos</button>' +
      '<div class="obr-ptit"><h2>Protocolo de cubicación (base)</h2></div></div>';
  }

  function botones() {
    var p = est.datos.plantilla, borrador = !!p && p.estado === 'borrador';
    return (est.sucio ? '<span class="arm-tag arm-tag--warning">Sin guardar</span>' : '') +
      (borrador ? '<button type="button" class="arm-button arm-button--danger" data-accion="descartar">Descartar borrador</button>' : '') +
      '<button type="button" class="arm-button' + (est.sucio ? ' arm-button--primary' : '') + '" data-accion="guardar"' +
        (est.sucio ? '' : ' disabled') + '>Guardar</button>' +
      '<button type="button" class="arm-button' + (borrador && !est.sucio ? ' arm-button--primary' : '') + '" data-accion="publicar"' +
        (borrador || est.sucio ? '' : ' disabled') + '>Publicar</button>';
  }

  function lineaEstado(d, p) {
    if (p && p.estado !== 'borrador') return 'Publicada ' + p.publicada;
    return (d.vigente ? 'Vigente: v' + d.vigente : 'Sin publicar') + (p && p.guardada ? ' · Guardada ' + p.guardada : '');
  }

  function barra() {
    var d = est.datos, p = d.plantilla, borrador = !p || p.estado === 'borrador';
    return '<div class="arm-card obr-barra-prot">' +
      '<span class="obr-grupo">' + (borrador ? '<span class="arm-tag arm-tag--warning">Borrador</span>'
                                             : '<span class="arm-tag arm-tag--success">Vigente</span>') +
        (p ? '<strong>v' + esc(p.version) + '</strong>' : '') + '<span class="obr-linea">' + esc(lineaEstado(d, p)) + '</span></span>' +
      '<span class="obr-grupo"><span class="obr-rotulo">Nombre</span><input type="text" class="arm-input" data-campo="nombre" value="' +
        esc(est.cont.nombre || '') + '" aria-label="Nombre de la base" style="width:220px;"></span>' +
      '<span class="obr-derecha" id="obrPlBotones">' + botones() + '</span></div>';
  }

  function pintar() {
    var d = est.datos, c = caja();
    if (!d) { c.innerHTML = cabecera() + '<div class="arm-card obr-vacio">No se pudo leer la base. Recarga la página.</div>'; return; }
    if (!est.cont) {
      c.innerHTML = cabecera() + '<div class="arm-card obr-vacio">Sin base.<div>' +
        (d.hay_inicial ? '<button type="button" class="arm-button arm-button--primary" data-accion="cargar-inicial">Cargar base inicial</button>' : '') +
        '<button type="button" class="arm-button" data-accion="crear-plantilla">Crear base</button></div></div>';
      return;
    }
    var secs = est.cont.secciones;
    if (est.sec >= secs.length) est.sec = Math.max(0, secs.length - 1);
    c.innerHTML = cabecera() + barra() + '<div class="obr-pcont"><nav class="arm-card obr-indice" id="obrPlIndice" ' +
      'aria-label="Secciones de la base">' + indice() + '</nav>' +
      (secs.length ? seccion(secs[est.sec], est.sec) : '<div class="arm-card obr-vacio">Sin secciones.</div>') + '</div>';
    montarPrevia();
  }

  // El dibujo del detalle abierto, con sus soluciones para probarlas (no cambia la base).
  function montarPrevia() {
    var nodo = caja().querySelector('[data-detalle-prev]'), x = nodo && lugarDe(nodo);
    if (!x || !x.c.detalle) return;
    var primero = x.c.detalle.sugeridos[0];
    global.DetalleArmadura.montar(nodo, { detalle: x.c.detalle, editable: true, valor: primero ? { modo: 'sugerido', sugerido: primero.id } : null });
  }

  function marcar() {
    est.sucio = true;
    var b = el('obrPlBotones');
    if (b) b.innerHTML = botones();
  }

  // ── Acciones con el servidor ──
  function recibir(d) {
    est.datos = d;
    est.cont = d && d.plantilla ? copia(d.plantilla.contenido) : null;
    est.sucio = false;
    pintar();
  }

  async function cargar() {
    unaVez();
    if (est.sucio) return;   // volver a la base no pisa lo que se está editando
    est.abierto = '';
    caja().innerHTML = cabecera() + '<div class="arm-card obr-vacio">Cargando…</div>';
    var d = await global.apiGet('/protocolo/plantilla');
    await A.figura.preparar(null, true);   // para dibujar la figura mientras se escribe su código
    listaFiguras();
    recibir(d);
  }

  // La lista que se despliega al escribir una figura: los códigos del catálogo.
  function listaFiguras() {
    var lista = el('obrFigurasLista');
    if (lista.children.length) return;
    A.figura.catalogo().then(function (codigos) {
      lista.innerHTML = codigos.map(function (c) { return '<option value="' + esc(c) + '">'; }).join('');
    });
  }

  async function guardar() {
    if (!est.sucio) return true;
    if (est.ocupado) return false;
    est.ocupado = true;
    var p = est.datos.plantilla;
    var d = await A.enviar('/protocolo/plantilla', { contenido: est.cont, revision: p && p.estado === 'borrador' ? p.revision : null });
    est.ocupado = false;
    if (!d) return false;
    recibir(d);
    global.showToast('Base guardada.', 'success');
    return true;
  }

  async function publicar() {
    if (!(await guardar())) return;
    var p = est.datos.plantilla;
    if (!p || p.estado !== 'borrador') return;
    if (!global.confirm('¿Publicar la base v' + p.version + '?\n\nLos protocolos nuevos nacen con esta versión. Los existentes ' +
                        'conservan la suya.')) return;
    var d = await A.enviar('/protocolo/plantilla/publicar');
    if (!d) return;
    recibir(d);
    global.showToast('Base v' + d.plantilla.version + ' publicada.', 'success');
  }

  async function descartar() {
    var p = est.datos.plantilla;
    if (!global.confirm('¿Descartar el borrador v' + p.version + '?\n\nSe pierden los cambios sin publicar.')) return;
    var d = await A.enviar('/protocolo/plantilla/descartar');
    if (!d) return;
    est.abierto = '';
    recibir(d);
  }

  async function cargarInicial(boton) {
    boton.disabled = true;
    boton.textContent = 'Cargando…';
    var d = await A.enviar('/protocolo/plantilla/inicial');
    if (!d) { boton.disabled = false; boton.textContent = 'Cargar base inicial'; return; }
    recibir(d);
    global.showToast('Base v1 cargada.', 'success');
  }

  async function subirCroquis(archivo) {
    var t = est.destino;
    est.destino = null;
    if (!archivo || !t) return;
    var form = new FormData();
    form.append('archivo', archivo);
    var d = await A.enviar('/protocolo/plantilla/croquis', form, true);
    if (!d) return;
    t.croquis = d.croquis;
    t.croquis_url = d.croquis_url;
    marcar();
    pintar();
  }

  // ── Acciones sobre la copia en edición ──
  function cambiarDeLugar(lista, i, paso) {
    var otro = i + paso;
    if (otro < 0 || otro >= lista.length) return;
    var x = lista[i];
    lista[i] = lista[otro];
    lista[otro] = x;
  }

  // Dónde se hizo clic: la sección, el criterio y el elemento de una lista (opción, columna, fila fija).
  function contexto(b) {
    var ns = b.closest('[data-s]'), nc = b.closest('[data-c]'), nl = b.closest('[data-lista]');
    var x = { i: ns ? Number(ns.getAttribute('data-s')) : -1, j: nc ? Number(nc.getAttribute('data-c')) : -1,
              lista: nl ? nl.getAttribute('data-lista') : '', k: nl ? Number(nl.getAttribute('data-o')) : -1,
              paso: b.getAttribute('data-accion').indexOf('subir-') === 0 ? -1 : 1 };
    x.s = est.cont.secciones[x.i];
    x.c = x.s && x.s.criterios[x.j];
    return x;
  }

  function itemDe(x) { return x.lista === 'criterio' ? x.c : x.c.opciones[x.k]; }

  function quitarSeccion(b, x) {
    if (x.s.criterios.length && !global.confirm('¿Quitar la sección «' + (x.s.titulo || 'sin título') + '» y sus ' +
                                                plural(x.s.criterios.length, 'criterio', 'criterios') + '?')) return false;
    est.cont.secciones.splice(x.i, 1);
    est.sec = Math.max(0, Math.min(est.sec, est.cont.secciones.length - 1));
    est.abierto = '';
    return true;
  }

  function moverSeccion(b, x) {
    var otra = x.i + x.paso;
    if (otra < 0 || otra >= est.cont.secciones.length) return false;
    cambiarDeLugar(est.cont.secciones, x.i, x.paso);
    est.sec = otra;   // la sección sigue a la vista en su nuevo lugar
    est.abierto = '';
    return true;
  }

  function agregarSeccion() {
    est.cont.secciones.push({ titulo: '', criterios: [] });
    est.sec = est.cont.secciones.length - 1;
    est.abierto = '';
    return true;
  }

  function agregarCriterio(b, x) {
    x.s.criterios.push({ clave: '', texto: '', tipo: 'texto', unidad: '', ayuda: '', croquis: '', croquis_url: '', figura: '',
                         opciones: [], columnas: [], filas: [] });
    est.abierto = x.i + '-' + (x.s.criterios.length - 1);
    return true;
  }

  function quitarCriterio(b, x) {
    if (x.c.texto && !global.confirm('¿Quitar el criterio «' + x.c.texto.slice(0, 80) + '»?')) return false;
    x.s.criterios.splice(x.j, 1);
    est.abierto = '';
    return true;
  }

  function moverCriterio(b, x) {
    var eraAbierto = est.abierto === x.i + '-' + x.j;
    cambiarDeLugar(x.s.criterios, x.j, x.paso);
    est.abierto = eraAbierto ? x.i + '-' + (x.j + x.paso) : '';
    return true;
  }

  function cambiarTipo(b, x) {
    var c = x.c;
    c.tipo = b.getAttribute('data-tipo');
    while (conOpciones(c) && c.opciones.length < 2) c.opciones.push(NUEVO.opciones());
    if (c.tipo === 'tabla' && !c.columnas.length) c.columnas.push(NUEVO.columnas());
    if (c.tipo === 'detalle' && !c.detalle) copiarForma(c, formas().filter(function (y) { return y !== c; })[0]);
    return true;
  }

  // Un caso nuevo parte de la forma de otro (sus piezas, barras y soluciones): después se ajusta.
  function copiarForma(c, de) {
    if (!de) return false;
    c.detalle = copia(de.detalle);
    c.referencias = c.referencias || [];
    return true;
  }

  function idNuevo(lista, base) {
    var n = lista.length + 1;
    while (lista.some(function (x) { return x.id === base + n; })) n++;
    return base + n;
  }

  // Una solución nueva parte de la última (mismas figuras): se cambia lo que haga falta.
  function agregarSugerido(b, x) {
    var d = x.c.detalle, ultimo = d.sugeridos[d.sugeridos.length - 1] || { figuras: {} };
    d.sugeridos.push({ id: idNuevo(d.sugeridos, 's'), texto: '', figuras: copia(ultimo.figuras) });
    return true;
  }

  // Cada acción devuelve true si cambió la plantilla (queda «Sin guardar» y se vuelve a dibujar).
  var EDICION = {
    'agregar-seccion': agregarSeccion,
    'quitar-seccion': quitarSeccion,
    'subir-seccion': moverSeccion,
    'agregar-criterio': agregarCriterio,
    'quitar-criterio': quitarCriterio,
    'subir-criterio': moverCriterio,
    'editar': function (b, x) { est.abierto = est.abierto === x.i + '-' + x.j ? '' : x.i + '-' + x.j; pintar(); return false; },
    'tipo': cambiarTipo,
    'agregar-item': function (b, x) { var l = b.getAttribute('data-lista'); x.c[l].push(NUEVO[l]()); return true; },
    'quitar-item': function (b, x) { x.c[x.lista].splice(x.k, 1); return true; },
    'subir-item': function (b, x) { cambiarDeLugar(x.c[x.lista], x.k, x.paso); return true; },
    'croquis': function (b, x) { est.destino = itemDe(x); el('obrCroquisArchivo').click(); return false; },
    'quitar-croquis': function (b, x) { var t = itemDe(x); t.croquis = ''; t.croquis_url = ''; return true; },
    'obligatorio': function (b, x) { x.c.obligatorio = !x.c.obligatorio; return true; },
    'forma': function (b, x) {
      return copiarForma(x.c, formas().filter(function (y) { return y !== x.c; })[Number(b.getAttribute('data-forma'))]);
    },
    'agregar-sugerido': agregarSugerido,
    'quitar-sugerido': function (b, x) { x.c.detalle.sugeridos.splice(x.k, 1); return true; },
    'quitar-referencia': function (b, x) {
      x.c.referencias.splice(x.k, 1);
      if (x.c.referencias_url) x.c.referencias_url.splice(x.k, 1);
      return true;
    }
  };
  EDICION['bajar-seccion'] = EDICION['subir-seccion'];
  EDICION['bajar-criterio'] = EDICION['subir-criterio'];
  EDICION['bajar-item'] = EDICION['subir-item'];

  // Cambiar de sección no cambia la base: sólo lo que se ve.
  function verSeccion(k) {
    if (k < 0 || k >= est.cont.secciones.length) return;
    est.sec = k;
    est.abierto = '';
    pintar();
  }

  var SERVIDOR = {
    'cargar-inicial': cargarInicial,
    'crear-plantilla': function () { est.cont = { nombre: '', secciones: [{ titulo: '', criterios: [] }] }; marcar(); pintar(); },
    'guardar': function () { guardar(); },
    'publicar': function () { publicar(); },
    'descartar': function () { descartar(); },
    'volver': function () { if (salir()) A.protocolos.lista(); },
    'ir-seccion': function (b) { verSeccion(Number(b.getAttribute('data-sec'))); },
    'paso': function (b) { verSeccion(est.sec + Number(b.getAttribute('data-paso'))); }
  };

  function alClic(ev) {
    var b = ev.target.closest('[data-accion]');
    if (!b || b.disabled) return;
    var a = b.getAttribute('data-accion');
    if (SERVIDOR[a]) { SERVIDOR[a](b); return; }
    if (EDICION[a] && EDICION[a](b, contexto(b))) { marcar(); pintar(); }
  }

  var CAMPOS = {
    'titulo': function (x, v) { x.s.titulo = v; },
    'item-texto': function (x, v) { x.c.opciones[x.k].texto = v; },
    'item-titulo': function (x, v) { x.c.columnas[x.k].titulo = v; },
    'item-unidad': function (x, v) { x.c.columnas[x.k].unidad = v; },
    'item-lados': function (x, v) { x.c.columnas[x.k].lados = v.toUpperCase().split(/[^A-I]+/).filter(Boolean); },
    'item-fila': function (x, v) { x.c.filas[x.k] = v; },
    'item-figura': function (x, v) { x.c.opciones[x.k].figura = v; },
    'barra-nombre': function (x, v) { x.c.detalle.barras[x.k].nombre = v; },
    'sug-texto': function (x, v) { x.c.detalle.sugeridos[x.k].texto = v; },
    'sug-figura': function (x, v) { x.c.detalle.sugeridos[x.k].figuras[x.campo.getAttribute('data-barra')] = v; }
  };

  // La línea del criterio sigue a lo que se escribe en su texto.
  function seguirTexto(nodo, v) {
    var linea = nodo.previousElementSibling && nodo.previousElementSibling.querySelector('.obr-pl-criterio__texto');
    if (!linea) return;
    linea.textContent = v || 'Sin texto';
    linea.classList.toggle('is-vacio', !v);
  }

  // Lo que se hace con lo escrito antes de guardarlo en la copia (PREVIO) y lo que sigue en pantalla después (DESPUES).
  var PREVIO = { 'figura': seguirFigura, 'item-figura': seguirFigura,
                 'sug-figura': function (campo, v) { return v.trim().toUpperCase(); } };
  var DESPUES = {
    'texto': function (campo, v) { seguirTexto(campo.closest('[data-c]'), v); },
    'titulo': function () { el('obrPlIndice').innerHTML = indice(); },   // el índice sigue al título de la sección
    'sug-texto': montarPrevia, 'sug-figura': montarPrevia, 'barra-nombre': montarPrevia   // el dibujo sigue a lo escrito
  };

  // La sección, el criterio y el elemento de una lista (opción, columna, fila fija) donde está el campo.
  function lugarDe(campo) {
    var nl = campo.closest('[data-lista]'), nc = campo.closest('[data-c]');
    var x = { s: est.cont.secciones[Number(campo.closest('[data-s]').getAttribute('data-s'))],
              k: nl ? Number(nl.getAttribute('data-o')) : -1, campo: campo };
    x.c = nc ? x.s.criterios[Number(nc.getAttribute('data-c'))] : null;
    return x;
  }

  function alEscribir(ev) {
    var nombre = ev.target.getAttribute && ev.target.getAttribute('data-campo');
    if (!nombre || !est.cont) return;
    var v = PREVIO[nombre] ? PREVIO[nombre](ev.target, ev.target.value) : ev.target.value;
    if (nombre === 'nombre') { est.cont.nombre = v; marcar(); return; }
    var x = lugarDe(ev.target);
    if (CAMPOS[nombre]) CAMPOS[nombre](x, v); else x.c[nombre] = v;   // texto, unidad, ayuda, figura
    if (DESPUES[nombre]) DESPUES[nombre](ev.target, v);
    pintarPrevia();   // la vista previa sigue a lo que se escribe
    marcar();
  }

  // La figura se guarda en mayúsculas y se dibuja al lado mientras se escribe.
  function seguirFigura(campo, v) {
    v = v.trim().toUpperCase();
    var prev = campo.parentNode.querySelector('.obr-fig-prev');
    if (prev) prev.innerHTML = A.figura.html(v, 's');
    return v;
  }

  // Salir de la base con cambios sin guardar: se pregunta; si se sale, la próxima vez se vuelve a leer.
  function salir() {
    if (est.sucio && !global.confirm('Hay cambios sin guardar en la base.\n\n¿Salir sin guardar?')) return false;
    est.sucio = false;
    return true;
  }

  function unaVez() {
    if (est.listo) return;
    est.listo = true;
    caja().addEventListener('click', alClic);
    caja().addEventListener('input', alEscribir);
    el('obrCroquisArchivo').addEventListener('change', function () {
      var archivo = this.files[0];
      this.value = '';
      subirCroquis(archivo);
    });
    global.addEventListener('beforeunload', function (ev) {
      if (est.sucio) { ev.preventDefault(); ev.returnValue = ''; }
    });
  }

  A.plantilla = { cargar: cargar, salir: salir };
})(window);
