// TEST DE LA PESTAÑA PROTOCOLOS (7-dic, SPECS §5.3) — ejecuta los archivos de verdad (comun.js, figura.js, protocolo.js,
// protocolos.js) con una página mínima: cada id es un elemento que guarda lo que se le pinta.
//
// Lo que se prueba: el formato Cursos (índice + una sección a la vez, con «Datos de la obra» primero), la figura con
// el render de ArmaHub, la tarjeta «Elegida», que un protocolo sin figuras (los que ya existen) se lea igual, y que
// «Llenar protocolo» abra la obra creando su protocolo; la lista sólo con obras con protocolo y «Agregar protocolo»
// sólo con las que no lo tienen; el modo reunión, el PDF y «Enviar» con su registro de envíos (envio.js). El Detalle de
// armadura (9-dic): su lugar en la hoja, la marca «Obligatorio», lo que falta en el índice y «Marcar revisado» apagado
// mientras falte; en la base, los casos mínimos sin «Quitar». El componente se prueba en test_detalle_armadura.js.
//
// Correr con: node tests/test_protocolo.js
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

let fallos = 0;
function check(nombre, cond, detalle) {
  console.log((cond ? '  OK  ' : '  XX  ') + nombre + (cond || detalle === undefined ? '' : '  -- ' + String(detalle).slice(0, 300)));
  if (!cond) fallos++;
}

// ── La página mínima ──
const elementos = {};
function elemento(id) {
  const clases = new Set();
  return {
    id, innerHTML: '', textContent: '', value: '', style: {}, children: [], oyentes: {},
    classList: { add: (c) => clases.add(c), remove: (c) => clases.delete(c), contains: (c) => clases.has(c),
                 toggle: (c, on) => (on === undefined ? !clases.has(c) : on) ? clases.add(c) : clases.delete(c) },
    addEventListener(t, f) { (this.oyentes[t] = this.oyentes[t] || []).push(f); },
    querySelector: () => null, querySelectorAll: () => [], getBoundingClientRect: () => ({ top: 0 }), focus() {}
  };
}
const oyentesDoc = {};
const document = {
  getElementById: (id) => elementos[id] || (elementos[id] = elemento(id)),
  addEventListener: (t, f) => { (oyentesDoc[t] = oyentesDoc[t] || []).push(f); },
  createElement: () => elemento(''), activeElement: null, documentElement: elemento('html')
};
const pedidos = [], enviados = [], modales = [], avisos = [], abiertos = [], bajados = [], montados = [];
let respuestas = {};
const sandbox = {
  console, document, setTimeout, Promise, Object, JSON, Math, String, Number, Array, encodeURIComponent,
  currentRole: 'admin', confirm: () => true, showToast: (t, tipo) => avisos.push([t, tipo]),
  showModal: (id) => modales.push(['abre', id]), hideModal: (id) => modales.push(['cierra', id]), isModalOpen: () => false,
  fetch: async (url, op) => { bajados.push([url, op]); return { ok: true, status: 200, blob: async () => 'PDF' }; },
  URL: { createObjectURL: (b) => 'blob:' + b }, open: (u, donde) => abiertos.push([u, donde]), logout() {},
  addEventListener() {}, scrollBy() {},
  switchTab(t) { sandbox.tabActiva = t; elementos['tab-' + t] = elementos['tab-' + t] || elemento('tab-' + t);
                 elementos['tab-' + t].classList.add('active'); },
  apiGet: async (ruta) => { pedidos.push(ruta); const r = respuestas[ruta]; return typeof r === 'function' ? r() : (r === undefined ? null : r); },
  apiUrl: (r) => r, authHeaders: () => ({}),
  _bmCargarGeometrias: async () => {},
  DetalleArmadura: { preparar: async () => { sandbox.motorListo = true; }, montar: (nodo, o) => montados.push(o),
                     COLORES: ['#104F9E', '#7EBA27'], respondido: (d, v) => !!(v && v.figuras),
                     conLados: (cols) => (cols || []).some((k) => (k.lados || []).length),
                     figuraFila: (cod, cols, f) => (f.b ? '<svg data-fila="' + cod + ' b=' + f.b + '"></svg>' : ''),
                     paraPdf: (d, v) => ['<svg armado/>'].concat(d.barras.map((b) => '<svg ' + v.figuras[b.id] + '/>')),
                     filasParaPdf: (cod, cols, filas) => filas.map((f) => '<svg ' + cod + ' b=' + f.b + '/>') },
  _bmFiguraSvg: (b) => (b.figura === 'SINDIBUJO' ? '' : '<svg data-fig="' + b.figura + '"></svg>')
};
sandbox.window = sandbox;
vm.createContext(sandbox);
const JS = path.join(__dirname, '..', 'armahub', 'static', 'js', 'features');
for (const f of ['armascanner/comun.js', 'obras_registro/comun.js', 'obras_registro/lista.js', 'obras_registro/figura.js', 'obras_registro/formulario.js', 'obras_registro/envio.js', 'obras_registro/protocolo.js', 'obras_registro/plantilla.js',
                 'obras_registro/protocolos.js']) {
  vm.runInContext(fs.readFileSync(path.join(JS, f), 'utf8'), sandbox, { filename: f });
}
const A = sandbox.Obr;
// POST de la pantalla (A.enviar): se anota y contesta lo preparado.
A.enviar = async (ruta, cuerpo) => { enviados.push([ruta, cuerpo]); const r = respuestas['POST ' + ruta]; return typeof r === 'function' ? r(cuerpo) : r || null; };
const html = (id) => document.getElementById(id).innerHTML;
const clic = async (contenedor, atributos) => {
  const boton = { disabled: false, getAttribute: (k) => atributos[k], closest: (sel) => (sel === '[data-accion]' ? boton : null) };
  for (const f of document.getElementById(contenedor).oyentes.click || []) await f({ target: boton });
  await new Promise((r) => setTimeout(r, 0));
};

// ── Un protocolo como lo manda el servidor (GET /protocolo/obra/{id}) ──
function criterio(clave, texto, tipo, extra) {
  return Object.assign({ clave, texto, tipo, unidad: '', ayuda: '', croquis: '', croquis_url: '', opciones: [], columnas: [], filas: [] }, extra);
}
function vista(secciones, respuestas) {
  return {
    obra: { id: 'O1', nombre: 'EDIFICIO LOS LILENES', codigo: '2013160', cliente: 'INGEVEC S.A.', constructora: '',
            pisos: ['P1', 'P2'], ciclos: [{ ciclo: 'C1', despacho: '12-01-2027' }] },
    puede_editar: true, versiones: [{ version: 1, estado: 'borrador' }], plantilla_vigente: 1,
    protocolo: { version: 1, estado: 'borrador', ultima: true, plantilla_version: 1, plantilla_al_dia: true,
                 contenido: { nombre: 'Protocolo 2025', secciones }, respuestas: respuestas || {},
                 avance: { total: 3, respondidos: 1, pendientes: 2, observaciones: 0 },
                 creado: '07-12-2026 10:00 · Eugenio', guardado: '', revisado: '', cerrado: '' }
  };
}
const MH = criterio('mh_muro_simple', 'MH muro simple', 'opcion', { opciones: [
  { id: 'tipo_1', texto: 'Tipo 1', croquis: 'protocolo/croquis/inicial/a.png', croquis_url: 'https://r2/a.png', figura: '104B' },
  { id: 'tipo_2', texto: 'Tipo 2', croquis: 'protocolo/croquis/inicial/b.png', croquis_url: 'https://r2/b.png', figura: '' }] });
const CON_FIGURAS = [
  { titulo: 'Datos de la obra', criterios: [criterio('ubicacion', 'Ubicación', 'texto')] },
  { titulo: 'Muros', criterios: [MH, criterio('trabas_muro', 'Trabas de muro', 'texto', { croquis_url: 'https://r2/t.png', figura: '103B' })] }
];

(async function () {
  console.log('Un protocolo en formato Cursos');
  respuestas['/protocolo/obra/O1'] = vista(CON_FIGURAS, { ubicacion: { valor: 'Av. Uno 123', obs: '' } });
  await A.protocolo.cargar('O1');
  const indice = html('obrProtIndice');
  check('el índice: «Datos de la obra» primero y después las secciones de la base, sin repetirla',
        /1\. Datos de la obra/.test(indice) && /2\. Muros/.test(indice) && (indice.match(/data-accion="ir-seccion"/g) || []).length === 2, indice);
  check('cada sección con su avance; la completa, con ✓', /<i>✓<\/i><span>1\. Datos de la obra<\/span><em>1\/1<\/em>/.test(indice)
        && /<i><\/i><span>2\. Muros<\/span><em>0\/2<\/em>/.test(indice), indice);
  let hoja = html('obrProtHoja');
  check('la primera sección: lo que ArmaHub y aSa ya saben (no se pide) y los criterios de la base',
        /Sección 1 de 2/.test(hoja) && /<span class="obr-campo__rot">Código aSa<\/span><div class="obr-campo__val"><div class="obr-ro">2013160<\/div>/.test(hoja)
        && /<span class="obr-campo__rot">Ciclos<\/span><div class="obr-campo__val"><div class="obr-ro">C1 \(12-01-2027\)<\/div>/.test(hoja)
        && /data-clave="ubicacion"/.test(hoja) && !/data-clave="mh_muro_simple"/.test(hoja), hoja);
  check('una sección a la vez, con Anterior (apagado) y Siguiente', /data-paso="-1" disabled>Anterior/.test(hoja) && /1 \/ 2/.test(hoja));
  check('la cabecera, como un curso: volver a la lista, la obra y el avance',
        /← Todos los protocolos/.test(html('obrProtocolo')) && /<h2>EDIFICIO LOS LILENES<\/h2>/.test(html('obrProtocolo'))
        && document.getElementById('obrProtAvance').textContent === '1 de 3', document.getElementById('obrProtAvance').textContent);
  check('en pantalla se llama base, no plantilla', /Base v1/.test(html('obrProtocolo')) && !/[Pp]lantilla v/.test(html('obrProtocolo')));

  await clic('obrProtocolo', { 'data-accion': 'paso', 'data-paso': '1' });
  hoja = html('obrProtHoja');
  check('Siguiente: la sección 2, sin los datos de la obra', /Sección 2 de 2/.test(hoja) && /data-clave="mh_muro_simple"/.test(hoja)
        && !/obr-sistema/.test(hoja) && /data-paso="1" disabled>Siguiente/.test(hoja), hoja.slice(0, 200));
  check('las opciones con croquis son tarjetas que se eligen con un clic, con la marca «Elegida» lista',
        /class="obr-opcion" data-accion="opcion" data-op="tipo_1"/.test(hoja) && /<img src="https:\/\/r2\/a.png"/.test(hoja)
        && (hoja.match(/obr-elegida">Elegida<\/span>/g) || []).length === 2);
  check('la figura de la opción, dibujada con el render de ArmaHub y con su código',
        /<svg data-fig="104B"><\/svg><span class="obr-figura__cod">104B<\/span>/.test(hoja));
  check('la figura del criterio, al lado de su croquis', /class="obr-medios"><img class="obr-croquis" src="https:\/\/r2\/t.png"[^>]*><span class="obr-figura"><svg data-fig="103B">/.test(hoja));
  check('las flechas del teclado pasan de sección mientras se mira el protocolo',
        (() => { sandbox.switchTab('obr_protocolos'); oyentesDoc.keydown.forEach((f) => f({ key: 'ArrowLeft', preventDefault() {} }));
                 return /Sección 1 de 2/.test(html('obrProtHoja')); })());

  console.log('\n«Datos de la obra»: un formulario compacto, como el acta del Excel');
  const ACTA = [{ titulo: 'Datos de la obra', criterios: [
    criterio('ubicacion', 'Ubicación', 'texto'), criterio('pisos_torre', 'Pisos torre', 'numero', { unidad: 'un' }),
    criterio('ciclos_torre', 'Ciclos constructivos torre', 'si_no'),
    criterio('ciclos_torre_entrega', 'Ciclos constructivos torre: fecha de entrega', 'fecha')] }, CON_FIGURAS[1]];
  respuestas['/protocolo/obra/O1'] = vista(ACTA, { ubicacion: { valor: 'Av. Uno 123', obs: '' }, pisos_torre: { valor: 18, obs: '' } });
  await A.protocolo.cargar('O1');
  hoja = html('obrProtHoja');
  const cols = hoja.match(/<div class="obr-acta__col">([\s\S]*?)<\/div><div class="obr-acta__col">([\s\S]*?)<div class="obr-acta__par">/) || [];
  check('dos columnas: a la izquierda lo de la obra (el sistema y los textos), a la derecha las cifras y el programa',
        /<div class="obr-acta">/.test(hoja) && /Código aSa/.test(cols[1] || '') && /data-clave="ubicacion"/.test(cols[1] || '')
        && /data-clave="pisos_torre"/.test(cols[2] || '') && /Ciclos/.test(cols[2] || '') && !/data-clave="ubicacion"/.test(cols[2] || ''), hoja);
  check('el número con su unidad como sufijo',
        /<div class="obr-sufijo"><input type="text" inputmode="decimal" class="arm-input obr-num" data-campo="valor" value="18"[^>]*><span>un<\/span><\/div>/.test(hoja));
  check('abajo, el sí / no y su fecha de entrega en la misma fila, con un control de fecha',
        /<div class="obr-acta__par"><div class="obr-campo" data-clave="ciclos_torre"[\s\S]*?<div class="obr-campo" data-clave="ciclos_torre_entrega" data-etiqueta="Fecha de entrega"><span class="obr-campo__rot">Fecha de entrega<\/span>/.test(hoja)
        && /<input type="date" class="arm-input obr-fecha" data-campo="valor"/.test(hoja), hoja);
  check('la observación, un botón pequeño con palabra en cada campo',
        (hoja.match(/class="arm-button obr-mini obr-obs-btn" data-accion="obs">Observación</g) || []).length === 4);
  await clic('obrProtocolo', { 'data-accion': 'paso', 'data-paso': '1' });
  check('las demás secciones siguen como lista de criterios', !/obr-acta/.test(html('obrProtHoja')) && /obr-criterio/.test(html('obrProtHoja')));

  console.log('\nLos protocolos que ya existen se leen igual (sin figura, sin «Datos de la obra» en la base)');
  const VIEJA = [{ titulo: 'Losas', criterios: [criterio('empalme', 'Empalme', 'numero', { unidad: 'cm' })] },
                 { titulo: 'Muros', criterios: [Object.assign({}, MH, { opciones: MH.opciones.map((o) => { const x = Object.assign({}, o); delete x.figura; return x; }) })] }];
  respuestas['/protocolo/obra/O2'] = vista(VIEJA, { mh_muro_simple: { valor: 'tipo_2', obs: '' } });
  await A.protocolo.cargar('O2');
  check('«Datos de la obra» igual va primero, con lo del sistema; después las secciones de la base',
        /1\. Datos de la obra<\/span><em><\/em>/.test(html('obrProtIndice')) && /2\. Losas/.test(html('obrProtIndice')) && /3\. Muros/.test(html('obrProtIndice'))
        && /obr-sistema/.test(html('obrProtHoja')), html('obrProtIndice'));
  await clic('obrProtocolo', { 'data-accion': 'ir-seccion', 'data-sec': '2' });
  hoja = html('obrProtHoja');
  check('sin figura no se dibuja nada; la opción respondida queda elegida',
        !/obr-figura/.test(hoja) && /class="obr-opcion is-on" data-accion="opcion" data-op="tipo_2" aria-pressed="true"/.test(hoja), hoja.slice(0, 300));

  console.log('\nModo reunión, PDF y Enviar (con el registro de envíos)');
  respuestas['/protocolo/obra/O1'] = Object.assign(vista(CON_FIGURAS, { ubicacion: { valor: 'Av. Uno 123', obs: '' } }), {
    envios: [{ cuando: '07-12-2026 11:40', version: 1, estado: 'borrador', para: 'ana@cliente.cl, jose@obra.cl', por: 'Eugenio Zalazar' }] });
  const caja = document.getElementById('obrProtocolo');
  let pantallas = 0;
  document.documentElement.requestFullscreen = () => { pantallas++; return Promise.resolve(); };
  await A.protocolo.cargar('O1');
  check('la barra: Modo reunión, PDF y Enviar', /data-accion="reunion" id="obrProtReunion">Modo reunión</.test(html('obrProtocolo'))
        && /data-accion="pdf">PDF</.test(html('obrProtocolo')) && /data-accion="enviar">Enviar</.test(html('obrProtocolo')));
  await clic('obrProtocolo', { 'data-accion': 'reunion' });
  check('modo reunión: la vista a pantalla completa (la clase y la del navegador) y el botón para salir',
        caja.classList.contains('is-reunion') && pantallas === 1
        && document.getElementById('obrProtReunion').textContent === 'Salir del modo reunión');
  oyentesDoc.keydown.forEach((f) => f({ key: 'ArrowRight', preventDefault() {} }));
  check('en la reunión se pasa de sección con las flechas', /Sección 2 de 2/.test(html('obrProtHoja')) && caja.classList.contains('is-reunion'));
  oyentesDoc.keydown.forEach((f) => f({ key: 'Escape', preventDefault() {} }));
  check('Esc sale del modo reunión', !caja.classList.contains('is-reunion')
        && document.getElementById('obrProtReunion').textContent === 'Modo reunión');
  await clic('obrProtocolo', { 'data-accion': 'reunion' });
  document.fullscreenElement = null;
  oyentesDoc.fullscreenchange.forEach((f) => f({}));
  check('salir de la pantalla completa del navegador también sale del modo reunión', !caja.classList.contains('is-reunion'));

  const nodo = { getAttribute: (k) => (k === 'data-clave' ? 'ubicacion' : null) };
  caja.oyentes.input.forEach((f) => f({ target: { tagName: 'INPUT', value: 'Av. Dos 456', getAttribute: (k) => (k === 'data-campo' ? 'valor' : null),
                                                  closest: () => nodo } }));
  respuestas['POST /protocolo/obra/O1/guardar'] = respuestas['/protocolo/obra/O1'];
  enviados.length = 0;
  await clic('obrProtocolo', { 'data-accion': 'pdf' });
  await new Promise((r) => setTimeout(r, 0));
  check('PDF: primero guarda lo escrito y después pide el PDF de la versión a la vista (con lo dibujado: aquí, nada), con el token, y lo abre',
        enviados.length === 1 && enviados[0][0] === '/protocolo/obra/O1/guardar' && enviados[0][1].respuestas.ubicacion.valor === 'Av. Dos 456'
        && bajados.length === 1 && bajados[0][0] === '/protocolo/obra/O1/pdf' && bajados[0][1].method === 'POST'
        && bajados[0][1].body === JSON.stringify({ version: 1, laminas: {} }) && abiertos[0][0] === 'blob:PDF' && abiertos[0][1] === '_blank',
        JSON.stringify([enviados, bajados]));

  enviados.length = 0;
  await clic('obrProtocolo', { 'data-accion': 'enviar' });
  check('Enviar: la ventana con la versión, «Para» con el último envío y el registro (fecha, versión, a quién, quién)',
        modales[modales.length - 1].join() === 'abre,obrPrEnviarModal' && enviados.length === 0
        && /v1<\/strong>/.test(html('obrPrEnviarQue')) && /PDF adjunto/.test(html('obrPrEnviarQue'))
        && document.getElementById('obrPrEnviarPara').value === 'ana@cliente.cl, jose@obra.cl'
        && /<td>07-12-2026 11:40<\/td><td class="num">v1<\/td><td>ana@cliente.cl, jose@obra.cl<\/td><td>Eugenio Zalazar<\/td>/.test(html('obrPrEnvios'))
        && document.getElementById('obrPrEnviosVacio').style.display === 'none', html('obrPrEnvios'));
  document.getElementById('obrPrEnviarPara').value = '  ';
  await document.getElementById('obrPrEnviarBoton').oyentes.click[0]();
  check('sin destinatario no se manda: se avisa', enviados.length === 0 && avisos[avisos.length - 1][0] === 'Falta a quién enviarlo.');
  document.getElementById('obrPrEnviarPara').value = 'otro@cliente.cl';
  document.getElementById('obrPrEnviarMensaje').value = 'Para revisar el jueves.';
  respuestas['POST /protocolo/obra/O1/enviar'] = (c) => ({ ok: true, envios: [
    { cuando: '07-12-2026 12:00', version: 1, estado: 'borrador', para: c.para, por: 'Eugenio Zalazar' }] });
  await document.getElementById('obrPrEnviarBoton').oyentes.click[0]();
  check('enviar: la versión, a quién y el mensaje; cierra, avisa y el registro queda al día',
        enviados.length === 1 && enviados[0][0] === '/protocolo/obra/O1/enviar'
        && JSON.stringify(enviados[0][1]) === JSON.stringify({ version: 1, para: 'otro@cliente.cl', mensaje: 'Para revisar el jueves.', laminas: {} })
        && modales[modales.length - 1].join() === 'cierra,obrPrEnviarModal'
        && avisos[avisos.length - 1].join() === 'Protocolo v1 enviado a otro@cliente.cl.,success'
        && document.getElementById('obrPrEnviarBoton').textContent === 'Enviar' && !document.getElementById('obrPrEnviarBoton').disabled,
        JSON.stringify(avisos[avisos.length - 1]));
  await clic('obrProtocolo', { 'data-accion': 'enviar' });
  check('al volver a abrirla, el envío nuevo está en el registro', /otro@cliente.cl/.test(html('obrPrEnvios'))
        && document.getElementById('obrPrEnviarPara').value === 'otro@cliente.cl');

  console.log('\nLa pestaña Protocolos');
  respuestas['/protocolo/obras'] = { hay_plantilla: true, obras: {
    O1: { version: 1, estado: 'borrador', respondidos: 1, total: 3, nombre: 'EDIFICIO LOS LILENES', cliente: 'INGEVEC S.A.', codigo: '2013160', actualizado: '07-12-2026 10:00' },
    O3: { version: 2, estado: 'cerrado', respondidos: 48, total: 48, nombre: 'ALTOS DEL VALLE', cliente: 'SOCOVESA', codigo: '2013999', actualizado: '01-12-2026 09:00' } } };
  respuestas['/obras/registro'] = { admin: true, obras: [
    { asa: '2013160', id: 'O1', nombre: 'EDIFICIO LOS LILENES', cliente: 'INGEVEC S.A.' },
    { asa: '2013555', id: 'O5', nombre: 'TORRE NUEVA', cliente: 'ECHEVERRÍA' },
    { asa: '2013999', id: 'O3', nombre: 'ALTOS DEL VALLE', cliente: 'SOCOVESA' }] };
  await A.protocolos.lista();
  const filas = html('obrPrFilas');
  check('la lista: sólo las obras con protocolo, con estado, versión y avance',
        (filas.match(/<tr data-id=/g) || []).length === 2 && /ALTOS DEL VALLE/.test(filas) && !/TORRE NUEVA/.test(filas)
        && /v2/.test(filas) && /48 de 48/.test(filas), filas);
  check('los KPIs: protocolos y por estado', document.getElementById('obrPrKpiTotal').textContent === '2'
        && document.getElementById('obrPrKpiBorrador').textContent === '1' && document.getElementById('obrPrKpiCerrado').textContent === '1');
  check('la base, sólo administración', document.getElementById('obrPrVerBase').style.display === '');
  document.getElementById('obrPrAgregar').oyentes.click[0]();
  await new Promise((r) => setTimeout(r, 0));
  const agregar = html('obrPrAgregarLista');
  check('«Agregar protocolo»: sólo las obras de Obras que no lo tienen', /TORRE NUEVA/.test(agregar) && !/LILENES/.test(agregar)
        && !/ALTOS/.test(agregar) && /data-id="O5">Agregar/.test(agregar), agregar);

  console.log('\n«Llenar protocolo» (Obras): la obra sin protocolo se abre y nace su protocolo');
  respuestas['/protocolo/obra/O5'] = Object.assign(vista(CON_FIGURAS), { protocolo: null });
  respuestas['POST /protocolo/obra/O5/crear'] = vista(CON_FIGURAS);
  sandbox.tabActiva = 'obr_obras';
  A.protocolos.ir('O5');
  await new Promise((r) => setTimeout(r, 10));
  check('pide la obra, crea el protocolo (v1, desde la base vigente) y lo muestra',
        pedidos.indexOf('/protocolo/obra/O5') !== -1 && enviados.some((e) => e[0] === '/protocolo/obra/O5/crear')
        && /data-clave="ubicacion"/.test(html('obrProtHoja')) && document.getElementById('obrProtocolo').style.display === ''
        && document.getElementById('obrPrLista').style.display === 'none' && sandbox.tabActiva === 'obr_protocolos');
  check('la lista de Obras queda al día con el protocolo nuevo', A.est.protocolos.O5 && A.est.protocolos.O5.version === 1
        && A.est.protocolos.O5.nombre === 'EDIFICIO LOS LILENES');
  check('en la lista de Obras, la obra sin protocolo lleva «Llenar protocolo»; la que tiene, su estado',
        /data-llenar="O9">Llenar protocolo<\/button>/.test(A.celdaProtocolo(undefined, 'O9'))
        && /Borrador/.test(A.celdaProtocolo(A.est.protocolos.O1, 'O1')) && !/Llenar/.test(A.celdaProtocolo(A.est.protocolos.O1, 'O1')));

  console.log('\nLa base («Protocolo de cubicación (base)», administración)');
  respuestas['/protocolo/plantilla'] = { vigente: 1, hay_inicial: true, plantilla: { version: 1, estado: 'vigente', revision: 1,
    guardada: '', publicada: '07-12-2026 · Eugenio', contenido: { nombre: 'Protocolo 2025', secciones: CON_FIGURAS } } };
  respuestas['/figuras-catalogo'] = { figuras: [{ codigo: '102A' }, { codigo: '103B' }, { codigo: '104B' }] };
  A.protocolos.base();
  await new Promise((r) => setTimeout(r, 10));
  const base = html('obrPlantilla');
  check('en formato Cursos: índice de secciones (con cuántos criterios) y una sección a la vez',
        /<h2>Protocolo de cubicación \(base\)<\/h2>/.test(base) && /1\. Datos de la obra<\/span><em>1<\/em>/.test(base)
        && /2\. Muros<\/span><em>2<\/em>/.test(base) && /Sección 1 de 2/.test(base) && /Agregar sección/.test(base)
        && document.getElementById('obrPrBase').style.display === '', base.slice(0, 400));
  check('la lista de figuras para elegir: los códigos del catálogo', /<option value="103B">/.test(html('obrFigurasLista')));
  check('«Datos de la obra» con su vista previa: el formulario como lo verá el protocolo',
        /<div class="obr-previa" id="obrPlPrevia"><span class="obr-rotulo">Vista previa<\/span><div class="obr-acta">/.test(base)
        && /<span class="obr-campo__rot">Ubicación<\/span>/.test(base), base);

  console.log('\nDetalle de armadura (9-dic): el caso dibujado y los obligatorios');
  const DET = criterio('figuras_mh', 'Figuras para MH', 'detalle', { obligatorio: true, referencias: [], detalle: {
    vista: 'planta', phi: 10, rec: 2.5, ventana: [0, 0, 10, 10], piezas: [[0, 0, 10, 10]],
    barras: [{ id: 'a', nombre: 'Cara 1' }, { id: 'b', nombre: 'Cara 2' }],
    sugeridos: [{ id: 's1', texto: '2 × 104B', figuras: { a: '104B', b: '104B' } }] } });
  const CON_DETALLE = [{ titulo: 'Datos de la obra', criterios: [criterio('ubicacion', 'Ubicación', 'texto')] },
                       { titulo: 'Muros', criterios: [DET, criterio('mh_gancho_alfa', 'Ángulos de ganchos: α', 'numero')] }];
  sandbox.motorListo = false;
  respuestas['/protocolo/obra/O1'] = vista(CON_DETALLE, {});
  await A.protocolo.cargar('O1');
  check('con detalles, el motor del Detalle de armadura se prepara antes de dibujar', sandbox.motorListo === true);
  check('el índice dice cuántos obligatorios faltan en la sección',
        /2\. Muros <b class="obr-ind__faltan">Faltan 1<\/b><\/span><em>0\/2<\/em>/.test(html('obrProtIndice')), html('obrProtIndice'));
  check('«Marcar revisado» apagado mientras falte un obligatorio, y se dice cuántos',
        /^<span class="arm-tag arm-tag--warning">Faltan 1 obligatorio<\/span><button type="button" class="arm-button" data-accion="estado" data-estado="revisado" disabled>/
          .test(html('obrProtBotones')), html('obrProtBotones'));
  await clic('obrProtocolo', { 'data-accion': 'paso', 'data-paso': '1' });
  const hojaDet = html('obrProtHoja');
  check('el detalle va en su lugar (lo monta el componente), con «Obligatorio» y lo que falta junto al título',
        /Figuras para MH <span class="arm-tag arm-tag--info obr-oblig">Obligatorio<\/span>/.test(hojaDet)
        && /<div class="obr-detalle" data-detalle="figuras_mh"><\/div>/.test(hojaDet)
        && /id="obrProtFaltanSec"><span class="arm-tag arm-tag--warning">Faltan 1 obligatorio<\/span>/.test(hojaDet), hojaDet.slice(0, 600));
  respuestas['/protocolo/obra/O1'] = vista(CON_DETALLE, {
    figuras_mh: { valor: { modo: 'sugerido', sugerido: 's1', figuras: { a: '104B', b: '104B' } }, obs: '' } });
  await A.protocolo.cargar('O1');
  check('respondido el detalle: cuenta como respondido y «Marcar revisado» queda disponible',
        !/Faltan/.test(html('obrProtIndice')) && /2\. Muros<\/span><em>1\/2<\/em>/.test(html('obrProtIndice'))
        && /data-estado="revisado">Marcar revisado/.test(html('obrProtBotones')) && !/Faltan/.test(html('obrProtBotones')),
        html('obrProtIndice') + html('obrProtBotones'));

  // Una tabla con figura cuyas columnas miden lados (trabas): cada fila, dibujada con sus medidas, al final.
  const TRABAS = criterio('trabas_muro', 'Trabas de muro', 'tabla', { figura: '103B', columnas: [
    { id: 'espesor', titulo: 'Espesor', unidad: '' }, { id: 'b', titulo: 'b', unidad: '', lados: ['B'] }] });
  const CON_TABLA = [CON_DETALLE[0], { titulo: 'Muros', criterios: [DET, TRABAS] }];
  respuestas['/protocolo/obra/O1'] = vista(CON_TABLA, {
    figuras_mh: { valor: { modo: 'sugerido', sugerido: 's1', figuras: { a: '104B', b: '104B' } }, obs: '' },
    trabas_muro: { valor: [{ espesor: '20', b: '14' }, { espesor: '25' }], obs: '' } });
  await A.protocolo.cargar('O1');
  await clic('obrProtocolo', { 'data-accion': 'paso', 'data-paso': '1' });
  const hojaTabla = html('obrProtHoja');
  check('la tabla dibujada: columna «Figura», cada fila con su figura y sus medidas; sin medida, una raya',
        /<th>b<\/th><th>Figura<\/th>/.test(hojaTabla)
        && /data-fig-fila="0"><svg data-fila="103B b=14"><\/svg><\/td>/.test(hojaTabla)
        && /data-fig-fila="1"><span class="obr-linea">—<\/span><\/td>/.test(hojaTabla), hojaTabla.slice(hojaTabla.indexOf('<table'), hojaTabla.indexOf('<table') + 900));
  const celdaFig = { innerHTML: '' };
  const celda = { tagName: 'INPUT', value: '18', getAttribute: (k) => ({ 'data-campo': 'celda', 'data-fila': '1', 'data-col': 'b' })[k],
    closest: (sel) => (sel === '[data-clave]' ? { getAttribute: () => 'trabas_muro' } : { querySelector: () => celdaFig }) };
  document.getElementById('obrProtocolo').oyentes.input.forEach((f) => f({ target: celda }));
  check('al escribir una medida, la figura de su fila se vuelve a dibujar', celdaFig.innerHTML === '<svg data-fila="103B b=18"></svg>', celdaFig.innerHTML);
  respuestas['POST /protocolo/obra/O1/guardar'] = (c) => vista(CON_TABLA, Object.assign({
    figuras_mh: { valor: { modo: 'sugerido', sugerido: 's1', figuras: { a: '104B', b: '104B' } }, obs: '' } }, c.respuestas));
  bajados.length = 0;
  await clic('obrProtocolo', { 'data-accion': 'pdf' });
  await new Promise((r) => setTimeout(r, 0));
  const pedido = bajados.length ? JSON.parse(bajados[0][1].body) : {};
  check('el PDF lleva lo dibujado de la versión guardada: el detalle (armado y cada barra) y cada fila de la tabla',
        JSON.stringify(pedido.laminas) === JSON.stringify({ figuras_mh: ['<svg armado/>', '<svg 104B/>', '<svg 104B/>'],
                                                            trabas_muro: ['<svg 103B b=14/>', '<svg 103B b=18/>'] }),
        JSON.stringify(pedido));

  respuestas['/protocolo/plantilla'] = { vigente: 1, hay_inicial: true, minimos: ['figuras_mh'], plantilla: { version: 2,
    estado: 'borrador', revision: 1, guardada: '', publicada: '', contenido: { nombre: 'Protocolo 2025', secciones: CON_DETALLE } } };
  A.protocolos.base();
  await new Promise((r) => setTimeout(r, 10));
  await clic('obrPlantilla', { 'data-accion': 'ir-seccion', 'data-sec': '1' });
  const baseDet = html('obrPlantilla');
  check('en la base, el caso mínimo lleva «Obligatorio» y su resumen; ni él ni su sección se quitan; el resto sí',
        /Figuras para MH<\/span><span class="arm-tag arm-tag--info">Obligatorio<\/span><span class="arm-tag obr-tag-neutra">Detalle de armadura · 1 solución<\/span>/.test(baseDet)
        && /<button type="button" class="arm-button obr-mini" disabled>Quitar<\/button>/.test(baseDet)
        && /<button type="button" class="arm-button obr-mini" disabled>Quitar sección<\/button>/.test(baseDet)
        && (baseDet.match(/data-accion="quitar-criterio"/g) || []).length === 1, baseDet.slice(0, 900));

  console.log(fallos ? '\nFALLOS: ' + fallos : '\nTODO OK');
  process.exit(fallos ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
