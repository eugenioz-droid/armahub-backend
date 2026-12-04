/* armascanner/planos.js — la sección Planos de la ventana de la obra: la lista con su estado, sus KPIs y su
 * pedido; ver PDF, descargar DWG, ver barras, responder un pedido de reemplazo, enviar pedido, eliminar.
 * Desde el 25-nov (mig 183), un plano en revisión trae el estado de cada ciclo y cada ciclo completo se pide
 * solo; uno que cambió después del pedido se reenvía con lo que cambió a la vista.
 */
(function (global) {
  'use strict';
  var A = global.Asc;
  var est = A.est, esc = A.esc, entero = A.entero, quien = A.quien, dec = A.dec, enc = A.enc,
      kpiKg = A.kpiKg, kpiM2 = A.kpiM2, postJson = A.postJson;

  // ── Planos de la obra (sin bloqueo desde el 21-nov) ──
  // Nadie toma un plano: el cubicador lo sube al terminarlo, y hay una sola versión por plano. Otro
  // cubicador que también lo terminó pide el reemplazo; el autor lo acepta o rechaza (o, si no está,
  // el administrador responde por él). [Usuario 22-nov: «así se coordinan y evitamos duplicar data»]
  async function postPlano(ruta, p, extra) {
    return postJson(ruta, Object.assign({ obra: p.obra, plano: p.plano }, extra || {}));
  }

  function porNumero(a, b) {
    return String(a.numero || a.plano).localeCompare(String(b.numero || b.plano), 'es', { numeric: true });
  }

  // Revisiones (programa 4.12): el cubicador indica al cargar si la nueva reemplaza a la anterior o la
  // complementa; la reemplazada queda aparte, como antecedente.
  function planoDe(obra, plano) {
    return est.planos.filter(function (q) { return q.obra === obra && q.plano === plano; })[0];
  }
  function reemplazoDe(p) {
    return est.planos.filter(function (q) { return q.obra === p.obra && q.relacion === 'reemplaza' && q.relacion_de === p.plano; })[0];
  }
  function revDeTexto(q, plano) { return q ? (q.numero || q.plano) + (q.revision ? ' rev. ' + q.revision : '') : plano; }

  // Los pedidos de reemplazo que corren sobre la versión del plano: pendientes y aceptados.
  function pendientesDe(p) {
    return (p.reemplazos || []).filter(function (x) { return x.estado === 'pendiente'; });
  }

  // El estado del plano, en el orden en que se listan.
  var ESTADOS = [['terminado', 'Terminado', 'arm-tag arm-tag--success'],
                 ['en_revision', 'En revisión', 'arm-tag arm-tag--info'],
                 ['cargado', 'Cargado', 'arm-tag'],
                 ['reemplazado', 'Reemplazado', 'arm-tag']];
  function estadoDe(p) {
    if (reemplazoDe(p)) return 'reemplazado';
    if (p.etapa === 'cargado' || p.etapa === 'en_revision') return p.etapa;
    return 'terminado';
  }
  function ordenEstado(p) {
    var e = estadoDe(p);
    return ESTADOS.map(function (x) { return x[0]; }).indexOf(e);
  }

  function planosFiltrados() {
    var q = (est.plBuscar || '').trim().toLowerCase();
    return est.planos.filter(function (p) {
      return (!est.plElemento || (p.elemento || '').split(', ').indexOf(est.plElemento) !== -1)
        && (!q || (p.numero + ' ' + p.plano + ' ' + p.titulo).toLowerCase().indexOf(q) !== -1);
    }).sort(function (a, b) { return ordenEstado(a) - ordenEstado(b) || porNumero(a, b); });
  }

  function celdaEstado(p, r) {
    var e = ESTADOS.filter(function (x) { return x[0] === estadoDe(p); })[0];
    var cons = Number(r.consultas) || 0;
    var tags = (p.reemplazos || []).map(function (x) {
        return x.estado === 'aceptado'
          ? '<span class="arm-tag arm-tag--info">Reemplazo aceptado: espera la versión de ' + esc(x.solicitante) + '</span>'
          : '<span class="arm-tag arm-tag--warning">Reemplazo pedido por ' + esc(x.solicitante) + '</span>';
      }).join('') +
      (cons ? '<span class="arm-tag arm-tag--warning">' + entero(cons) + ' con consulta</span>' : '') +
      (p.relacion ? '<span class="arm-tag arm-tag--info">' + (p.relacion === 'reemplaza' ? 'Reemplaza a ' : 'Complementa a ') +
        esc(revDeTexto(planoDe(p.obra, p.relacion_de), p.relacion_de)) + '</span>' : '') +
      (reemplazoDe(p) ? '<span class="arm-tag">Por ' + esc(revDeTexto(reemplazoDe(p))) + '</span>' : '');
    var version = e[0] === 'en_revision' && p.entrega ? ' (v' + p.entrega.version + ')' : '';
    return '<div class="asc-tags"><span class="' + e[2] + '">' + e[1] + version + '</span></div>' +
      (tags ? '<div class="asc-tags">' + tags + '</div>' : '');
  }

  // El estado de cada ciclo (grupo): enviado, completo (se puede pedir), con cambios después del pedido o en revisión.
  var GRUPOS = { enviado: ['Enviado', 'arm-tag arm-tag--success'], completo: ['Completo', 'arm-tag arm-tag--info'],
                 cambios: ['Cambios sin enviar', 'arm-tag arm-tag--warning'], en_revision: ['En revisión', 'arm-tag'] };
  function tagGrupo(g) {
    var e = GRUPOS[g.estado] || GRUPOS.en_revision, x = g.enviado;
    var titulo = x ? 'Enviado v' + x.version + ' · ' + [x.enviado_el, x.enviado_por].filter(Boolean).join(' · ') : '';
    return '<span class="' + e[1] + '"' + (titulo ? ' title="' + esc(titulo) + '"' : '') + '>' + esc(g.grupo) + ' · ' +
      e[0] + (g.estado === 'enviado' && x ? ' v' + x.version : '') + '</span>';
  }

  function celdaPedido(p) {
    if (p.etapa === 'cargado') return '';
    if ((p.grupos || []).length) return '<div class="asc-tags">' + p.grupos.map(tagGrupo).join('') + '</div>';
    if (p.pedido === 'enviado') {
      return '<span class="arm-tag arm-tag--success" title="' + esc([p.pedido_el, p.pedido_version ? 'v' + p.pedido_version : '',
        p.pedido_por].filter(Boolean).join(' · ')) + '">Enviado</span>';
    }
    return p.pedido === 'cambios' ? '<span class="arm-tag arm-tag--warning">Cambios sin enviar</span>'
      : '<span class="arm-tag">Sin enviar</span>';
  }

  function filaPlano(p) {
    var i = est.planos.indexOf(p), r = p.resumen || {};
    var total = Number(r.barras) || 0;
    return '<tr>' +
      '<td><div class="asc-pl__num">' + esc(p.numero || p.plano) +
        (p.revision ? ' <span class="asc-linea">Rev. ' + esc(p.revision) + '</span>' : '') + '</div>' +
        '<div class="asc-linea asc-pl__tit" title="' + esc(p.titulo || p.plano) + '">' + esc(p.titulo || p.plano) + '</div></td>' +
      '<td>' + (p.elemento ? '<span class="arm-tag">' + esc(p.elemento) + '</span>' : '') + '</td>' +
      '<td>' + celdaEstado(p, r) + '</td>' +
      celdasKpi(p.kpis) +
      '<td>' + esc(quien(p.guardado_por)) + '<div class="asc-linea">' + esc(p.guardado_el) + '</div></td>' +
      '<td>' + celdaPedido(p) + '</td>' +
      '<td class="asc-acciones"><div>' + accionesPlano(p, i, total) + '</div></td></tr>';
  }

  // Los KPIs del plano (sin KPIs, un plano sólo cargado): ítems, kg, PPI, m².
  function celdasKpi(k) {
    return '<td class="num">' + (k ? entero(k.items) : '—') + '</td>' +
      '<td class="num">' + (k ? kpiKg(k) : '—') + '</td>' +
      '<td class="num">' + (k ? dec(k.ppi, 1) : '—') + '</td>' +
      '<td class="num">' + (k ? kpiM2(k) : '—') + '</td>';
  }

  function accionesPlano(p, i, total) {
    var pendiente = pendientesDe(p)[0];
    // Con un reemplazo pedido, lo que destaca es responderlo (el autor o el administrador). Con uno
    // aceptado el plano está por cambiar: el pedido espera la versión nueva (puede_enviar viene en false).
    // «Ver PDF» siempre a la vista: sin PDF va apagado (nace al «Terminar» en ArmaScanner)
    return (p.pdf ? '<button type="button" class="arm-button" onclick="ascVerPlanoDe(' + i + ')">Ver PDF</button>'
      : '<button type="button" class="arm-button" disabled title="Se genera al terminar el plano en ArmaScanner">Ver PDF</button>') +
      '<button type="button" class="arm-button" onclick="ascDescargarDwg(' + i + ', this)">Descargar DWG</button>' +
      (total > 0 ? '<button type="button" class="arm-button" onclick="ascVerBarras(' + i + ')">Ver barras</button>' : '') +
      (pendiente && p.puede_responder
        ? '<button type="button" class="arm-button arm-button--primary" onclick="ascResponderReemplazo(' + i + ', true)">Aceptar reemplazo</button>' +
          '<button type="button" class="arm-button" onclick="ascResponderReemplazo(' + i + ', false)">Rechazar</button>' : '') +
      botonesPedido(p, i, total) +
      (p.puede_eliminar ? '<button type="button" class="arm-button arm-button--danger" onclick="ascEliminarPlano(' + i + ')">Eliminar</button>' : '');
  }

  // El pedido: con ciclos, uno por ciclo completo («Enviar C1») o con cambios después del pedido («Reenviar
  // C1»); sin ciclos (ArmaScanner anteriores), el del plano entero.
  function botonesPedido(p, i, total) {
    if ((p.grupos || []).length) {
      return p.puede_enviar_grupos ? p.grupos.filter(function (g) { return g.estado === 'completo' || g.estado === 'cambios'; })
        .map(function (g) {
          return '<button type="button" class="arm-button arm-button--primary" onclick="ascEnviarGrupo(' + i + ', \'' +
            esc(g.grupo) + '\')">' + (g.estado === 'cambios' ? 'Reenviar ' : 'Enviar ') + esc(g.grupo) + '</button>';
        }).join('') : '';
    }
    return p.puede_enviar && total > 0
      ? '<button type="button" class="arm-button arm-button--primary" onclick="ascEnviarPedido(' + i + ')">Enviar pedido</button>' : '';
  }

  function pintarPlanos() {
    var filas = planosFiltrados();
    document.getElementById('ascPlanos').innerHTML = filas.map(filaPlano).join('');
    var vacio = document.getElementById('ascPlanosVacio');
    vacio.style.display = filas.length ? 'none' : '';
    vacio.textContent = est.cargandoObra ? 'Cargando…' : est.plSinRespuesta ? 'No se pudieron leer los planos. Recarga la página.'
      : est.planos.length ? 'Sin planos con este filtro.' : 'Sin planos en esta obra.';
    var cuenta = { '': 0 };
    est.planos.forEach(function (p) {
      cuenta[''] += 1;
      (p.elemento || '').split(', ').forEach(function (el) { cuenta[el] = (cuenta[el] || 0) + 1; });
    });
    document.querySelectorAll('#ascPlElemento .arm-button').forEach(function (b) {
      var el = b.getAttribute('data-el') || '';
      b.textContent = (el || 'Todos') + ' ' + (cuenta[el] || 0);
    });
    var tab = document.querySelector('#ascObraTabs .arm-tab[data-sec="planos"]');
    if (tab) tab.textContent = 'Planos ' + entero(est.planos.length);
  }

  // Ver barras: ventana con la lista del plano; abre en «Con consulta» si hay alguna (se manda
  // por correo como pantallazo: título y tabla sin controles). Las barras van en la hoja de barras de la
  // plataforma (hoja_barras.js), dibujadas como en Bar Manager y Auditorías [Usuario 4-dic: «que te muestre
  // bien los renders y parámetros de cada barra»]. ArmaScanner manda lados, ángulos y R desde la 2026-12-04;
  // de un plano subido antes sólo se reconoce la forma (el dibujo va sin cotas).
  var REV = {
    aprobada: { txt: 'Aprobada', tag: 'arm-tag arm-tag--success' },
    duda: { txt: 'Con consulta', tag: 'arm-tag arm-tag--warning' },
    pendiente: { txt: 'Por aprobar', tag: 'arm-tag' }
  };
  var FILTROS_REV = [['', 'Todas'], ['duda', 'Con consulta'], ['pendiente', 'Por aprobar'], ['aprobada', 'Aprobadas']];
  var TAMANOS = [['s', 'S'], ['m', 'M'], ['l', 'L']];

  function revDe(b) { return REV[b.rev] ? b.rev : 'pendiente'; }

  // El dibujo de la barra, con el mismo motor que Auditorías y Bar Manager (las medidas llegan en cm).
  function dibujoBarra(b) {
    if (!b.figura || !global.audCeldaFigura || !global.audBarraNormalizada) return '';
    var lados = b.lados || {};
    var svg = global.audCeldaFigura(global.audBarraNormalizada(
      { figura: b.figura, diam: b.diam, dims: lados, angulos: b.angulos || [], radio: b.radio, largo: b.largo },
      'armahub'), true);
    return Object.keys(lados).length ? svg : '<span class="asc-sin-cotas">' + svg + '</span>';
  }

  function filaHoja(b) {
    var r = REV[revDe(b)];
    return {
      barra: { marca: b.id, notas: b.marca, diam: b.diam, figura: b.figura, render: dibujoBarra(b),
               lados: b.lados || {}, angulos: b.angulos || [], radio: b.radio, largo: b.largo, cant: b.cant, peso: b.kg },
      propias: [esc(b.ciclo), esc(b.eje), '<span class="' + r.tag + '">' + r.txt + '</span>'],
      texto: esc(b.motivo)
    };
  }

  function pintarTamanos() {
    var t = global.audFigTam ? global.audFigTam() : 's';
    document.getElementById('ascBarrasTam').innerHTML = TAMANOS.map(function (x) {
      return '<button type="button" class="arm-button' + (x[0] === t ? ' is-on' : '') + '" data-tam="' + x[0] + '">' +
        x[1] + '</button>';
    }).join('');
  }

  function pintarBarras() {
    var v = est.verBarras;
    if (!v) return;
    var cuenta = { '': v.barras.length, aprobada: 0, duda: 0, pendiente: 0 };
    v.barras.forEach(function (b) { cuenta[revDe(b)] += 1; });
    document.getElementById('ascBarrasFiltro').innerHTML = FILTROS_REV.map(function (f) {
      return '<button type="button" class="arm-button' + (f[0] === v.filtro ? ' is-on' : '') + '" data-rev="' + f[0] + '">' +
        f[1] + ' ' + entero(cuenta[f[0]]) + '</button>';
    }).join('');
    pintarTamanos();
    var filas = v.barras.filter(function (b) { return !v.filtro || revDe(b) === v.filtro; });
    var nombreFiltro = FILTROS_REV.filter(function (f) { return f[0] === v.filtro; })[0][1];
    document.getElementById('ascBarrasTitulo').textContent =
      (v.plano.numero || v.plano.plano) + ' — ' + (v.plano.obra_nombre || v.plano.obra) +
      (v.version ? ' · v' + v.version : '') + ' · ' + nombreFiltro;
    document.getElementById('ascBarras').innerHTML = filas.length ? global.HojaBarras.tabla({
      nombres: { marca: 'ID', notas: 'Marca' },
      propias: [{ titulo: 'Ciclo', ancho: 52 }, { titulo: 'Eje', ancho: 64 }, { titulo: 'Revisión', ancho: 110 }],
      texto: { titulo: 'Motivo' },
      filas: filas.map(filaHoja)
    }) : '';
    var vacio = document.getElementById('ascBarrasVacio');
    vacio.style.display = filas.length ? 'none' : '';
    vacio.textContent = v.barras.length ? 'Sin barras con este filtro.' : 'Sin barras en esta versión.';
  }

  function cerrarBarras() {
    est.verBarras = null;
    global.hideModal('ascBarrasModal');
  }

  global.ascVerBarras = async function (i) {
    var p = est.planos[i];
    if (!p) return;
    // Las figuras del catálogo (para dibujar) se piden a la vez que las barras; la carga es una por sesión.
    var geos = global._bmCargarGeometrias ? global._bmCargarGeometrias() : null;
    var d = await global.apiGet('/armascanner/planos-linea/barras?obra=' + enc(p.obra) + '&plano=' + enc(p.plano));
    if (!d) { global.showToast('No se pudieron leer las barras del plano.', 'error'); return; }
    if (geos) await geos;
    var barras = d.barras || [];
    est.verBarras = { plano: p, version: d.version, barras: barras,
                      filtro: barras.some(function (b) { return b.rev === 'duda'; }) ? 'duda' : '' };
    pintarBarras();
    global.showModal('ascBarrasModal');
  };

  // Ver PDF: el PDF que ArmaScanner subió con el plano. La ventana es de visor.js (ascVerPlano).
  global.ascVerPlanoDe = function (i) {
    var p = est.planos[i];
    if (!p || !global.ascVerPlano) return;
    global.ascVerPlano(p.obra, p.plano, (p.numero || p.plano) + ' — ' + (p.obra_nombre || p.obra));
  };

  // Descargar DWG: ArmaHub lo saca del paquete del plano (la copia de trabajo o el del calculista).
  function nombreDescarga(cd) {
    var m = /filename\*=UTF-8''([^;]+)/i.exec(cd || '');
    if (m) { try { return decodeURIComponent(m[1]); } catch (_) { /* va el simple */ } }
    m = /filename="([^"]+)"/i.exec(cd || '');
    return m ? m[1] : '';
  }

  global.ascDescargarDwg = async function (i, boton) {
    var p = est.planos[i];
    if (!p) return;
    var texto = boton ? boton.textContent : '';
    if (boton) { boton.disabled = true; boton.textContent = 'Descargando…'; }
    try {
      var res = await fetch(global.apiUrl('/armascanner/planos-linea/dwg?obra=' + enc(p.obra) + '&plano=' + enc(p.plano)),
                            { headers: global.authHeaders() });
      if (res.status === 401) { global.logout(); return; }
      if (!res.ok) { await avisarErrorDwg(res); return; }
      await guardarDwg(res, p);
    } catch (e) {
      global.showToast('No se pudo descargar el DWG.', 'error');
    } finally {
      if (boton) { boton.disabled = false; boton.textContent = texto; }
    }
  };

  async function avisarErrorDwg(res) {
    var d = await res.json().catch(function () { return {}; });
    global.showToast((typeof d.detail === 'string' && d.detail) || 'No se pudo descargar el DWG.', 'error');
  }

  async function guardarDwg(res, p) {
    var url = URL.createObjectURL(await res.blob());
    var a = document.createElement('a');
    a.href = url;
    a.download = nombreDescarga(res.headers.get('Content-Disposition')) || (p.plano + '.dwg');
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 2000);
  }

  // Aceptar o rechazar el reemplazo pedido (el más antiguo, si hay más de uno): el autor de la
  // versión o, en su lugar, el administrador. Aceptar no borra nada: la versión sigue hasta que el
  // solicitante suba la suya. ArmaHub le avisa la respuesta.
  global.ascResponderReemplazo = async function (i, acepta) {
    var p = est.planos[i];
    var x = p && pendientesDe(p)[0];
    if (!x) return;
    var autor = p.entrega ? p.entrega.autor : p.guardado_por;
    var texto = acepta
      ? '¿Aceptar que ' + x.solicitante + ' reemplace la versión de ' + autor + ' de ' + (p.numero || p.plano) + '?\n\n' +
        'La versión actual sigue hasta que ' + x.solicitante + ' suba la suya.'
      : '¿Rechazar el reemplazo de ' + (p.numero || p.plano) + ' que pidió ' + x.solicitante + '?';
    if (!confirm(texto)) return;
    if (!await postPlano('/armascanner/planos-linea/reemplazo/responder', p,
                         { solicitante: x.solicitante_email, acepta: !!acepta })) return;
    global.showToast(acepta ? 'Reemplazo aceptado.' : 'Reemplazo rechazado.', 'success');
    await A.recargarObra(true);
  };

  global.ascEnviarPedido = async function (i) {
    var p = est.planos[i];
    if (!p) return;
    var r = p.resumen || {};
    var sin = (Number(r.pendientes) || 0) + (Number(r.consultas) || 0);
    var texto = '¿Enviar pedido de ' + (p.numero || p.plano) + '?\n\nSus barras pasan a los despieces de la obra. ' +
      'Reemplazan las de este plano.' +
      (sin > 0 ? '\n\n' + entero(sin) + ' barras sin aprobar: esas combinaciones no se exportan.' : '');
    if (!confirm(texto)) return;
    var data = await postPlano('/armascanner/planos-linea/pedido', p);
    if (!data) return;
    global.showToast('Pedido enviado: ' + entero(data.barras) + ' barras · ' + entero(data.kilos) + ' kg', 'success');
    await A.recargarObra(true);
  };

  // Lo que cambió en un ciclo desde su último pedido, en pocas líneas (las barras, hasta 8 por tipo).
  function lista(ids) { return ids.slice(0, 8).join(', ') + (ids.length > 8 ? '…' : ''); }
  function corregida(b) {
    return b.id + ' (' + b.campos.map(function (k) { return k[0] + ' ' + k[1] + ' → ' + k[2]; }).join(', ') + ')';
  }
  function linea(cuantas, rotulo, texto) { return cuantas ? entero(cuantas) + ' ' + rotulo + ': ' + texto : ''; }
  function textoDiferencias(d) {
    var x = d.diferencias || {}, n = x.nuevas || [], c = x.corregidas || [], e = x.eliminadas || [];
    var lineas = [linea(n.length, 'nuevas', lista(n)),
                  linea(c.length, 'corregidas', c.slice(0, 8).map(corregida).join('; ') + (c.length > 8 ? '…' : '')),
                  linea(e.length, 'eliminadas', lista(e))].filter(Boolean);
    return lineas.length ? lineas.join('\n') : 'Sin diferencias con lo enviado.';
  }

  global.ascEnviarGrupo = async function (i, grupo) {
    var p = est.planos[i];
    if (!p) return;
    var g = (p.grupos || []).filter(function (x) { return x.grupo === grupo; })[0];
    if (!g) return;
    var plano = p.numero || p.plano, texto;
    if (g.estado === 'cambios') {
      var d = await global.apiGet('/armascanner/planos-linea/grupo?obra=' + enc(p.obra) + '&plano=' + enc(p.plano) +
                                  '&grupo=' + enc(grupo));
      if (!d) { global.showToast('No se pudo leer lo que cambió en ' + grupo + '.', 'error'); return; }
      texto = '¿Reenviar ' + grupo + ' de ' + plano + ' (v' + d.version + ')?\n\nDesde lo enviado (v' +
        (d.enviado ? d.enviado.version : '?') + '):\n' + textoDiferencias(d) +
        '\n\nReemplaza las barras de ' + grupo + ' de este plano en los despieces de la obra.';
    } else {
      texto = '¿Enviar pedido de ' + grupo + ' de ' + plano + '?\n\nSus ' + entero(g.barras) + ' barras pasan a los ' +
        'despieces de la obra. Reemplazan las de ' + grupo + ' de este plano.';
    }
    if (!confirm(texto)) return;
    var data = await postPlano('/armascanner/planos-linea/pedido', p, { grupo: grupo });
    if (!data) return;
    global.showToast(grupo + ' enviado: ' + entero(data.barras) + ' barras · ' + entero(data.kilos) + ' kg', 'success');
    await A.recargarObra(true);
  };

  global.ascEliminarPlano = async function (i) {
    var p = est.planos[i];
    if (!p) return;
    var texto = '¿Eliminar ' + (p.numero || p.plano) + ' de ArmaHub?\n\nSe eliminan su registro y sus archivos' +
      (p.entrega ? ', con la versión terminada de ' + p.entrega.autor : '') + '.';
    if (!confirm(texto)) return;
    var conBarras = p.pedido !== 'sin_enviar' && confirm('Este plano envió un pedido. ¿Eliminar también sus barras de los ' +
      'despieces de la obra?\n\nAceptar: se eliminan. Cancelar: las barras se conservan.');
    // (con cuerpo JSON: la ruta no lee la consulta; antes se avisaba «eliminado» sin que se eliminara)
    var data = await postPlano('/armascanner/planos-linea/eliminar', p, { con_barras: conBarras });
    if (!data) return;
    global.showToast('Plano eliminado' + (data.barras_eliminadas ? ' · ' + entero(data.barras_eliminadas) + ' barras' : '') + '.', 'success');
    await A.recargarObra(true);
  };

  // Los filtros con botones (pocas opciones, skill armacero-ui), uno encendido: el elemento de los
  // planos de la obra y la revisión de la ventana de barras; y el tamaño del dibujo de las barras (el mismo
  // S/M/L de Auditorías, que el navegador recuerda).
  function boton(ev, selector) { return ev.target.closest ? ev.target.closest(selector + ' .arm-button') : null; }

  function elegirElemento(b) {
    est.plElemento = b.getAttribute('data-el') || '';
    document.querySelectorAll('#ascPlElemento .arm-button').forEach(function (x) { x.classList.toggle('is-on', x === b); });
    pintarPlanos();
  }

  function elegirEnBarras(f, t) {
    if (!est.verBarras) return;
    if (f) est.verBarras.filtro = f.getAttribute('data-rev') || '';
    if (t && global.audFigTam) global.audFigTam(t.getAttribute('data-tam'));
    pintarBarras();
  }

  document.addEventListener('click', function (ev) {
    var b = boton(ev, '#ascPlElemento');
    if (b) return elegirElemento(b);
    var f = boton(ev, '#ascBarrasFiltro'), t = boton(ev, '#ascBarrasTam');
    if (f || t) elegirEnBarras(f, t);
  });

  A.porNumero = porNumero;
  A.planoDe = planoDe;
  A.reemplazoDe = reemplazoDe;
  A.pintarPlanos = pintarPlanos;
  A.cerrarBarras = cerrarBarras;
})(window);
