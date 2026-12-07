// TEST DE LA PESTAÑA PROTOCOLOS (7-dic, SPECS §5.3) — ejecuta los archivos de verdad (comun.js, figura.js, protocolo.js,
// protocolos.js) con una página mínima: cada id es un elemento que guarda lo que se le pinta.
//
// Lo que se prueba: el formato Cursos (índice + una sección a la vez, con «Datos de la obra» primero), la figura con
// el render de ArmaHub, la tarjeta «Elegida», que un protocolo sin figuras (los que ya existen) se lea igual, y que
// «Llenar protocolo» abra la obra creando su protocolo; la lista sólo con obras con protocolo y «Agregar protocolo»
// sólo con las que no lo tienen.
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
  createElement: () => elemento(''), activeElement: null
};
const pedidos = [], enviados = [];
let respuestas = {};
const sandbox = {
  console, document, setTimeout, Promise, Object, JSON, Math, String, Number, Array, encodeURIComponent,
  currentRole: 'admin', confirm: () => true, showToast() {}, showModal() {}, hideModal() {}, isModalOpen: () => false,
  addEventListener() {}, scrollBy() {},
  switchTab(t) { sandbox.tabActiva = t; elementos['tab-' + t] = elementos['tab-' + t] || elemento('tab-' + t);
                 elementos['tab-' + t].classList.add('active'); },
  apiGet: async (ruta) => { pedidos.push(ruta); const r = respuestas[ruta]; return typeof r === 'function' ? r() : (r === undefined ? null : r); },
  apiUrl: (r) => r, authHeaders: () => ({}),
  _bmCargarGeometrias: async () => {},
  _bmFiguraSvg: (b) => (b.figura === 'SINDIBUJO' ? '' : '<svg data-fig="' + b.figura + '"></svg>')
};
sandbox.window = sandbox;
vm.createContext(sandbox);
const JS = path.join(__dirname, '..', 'armahub', 'static', 'js', 'features');
for (const f of ['armascanner/comun.js', 'obras_registro/comun.js', 'obras_registro/lista.js', 'obras_registro/figura.js', 'obras_registro/protocolo.js', 'obras_registro/plantilla.js',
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
        /Sección 1 de 2/.test(hoja) && /<span>Código aSa<\/span><b>2013160<\/b>/.test(hoja) && /<span>Ciclos<\/span><b>C1 \(12-01-2027\)<\/b>/.test(hoja)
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

  console.log(fallos ? '\nFALLOS: ' + fallos : '\nTODO OK');
  process.exit(fallos ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
