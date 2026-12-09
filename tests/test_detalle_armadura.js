// TEST DEL DETALLE DE ARMADURA (9-dic, SPECS §5.3) — el componente común static/js/shared/detalle_armadura.js con el
// motor de verdad del Modelador (catalogo_figuras, figura_puntos, motor_geom, reglas) y los casos mínimos de la base
// (armahub/data/protocolo_detalles.json).
//
// Lo que se prueba: la geometría (cada barra en su cara, los dobleces en el extremo del encuentro, el hormigón como
// unión de piezas, los cortes de la ventana, «No calza» y «Sin dibujo»), cada sugerido de los 6 casos se dibuja
// entero, los ajustes de un sugerido, la elección (sugerido, otro clic lo quita, «Especial» parte de lo elegido) y
// las barras aparte con el render de ArmaHub (color, rótulos).
//
// Correr con: node tests/test_detalle_armadura.js
'use strict';
const fs = require('fs');
const path = require('path');

let fallos = 0;
function check(nombre, cond, detalle) {
  console.log((cond ? '  OK  ' : '  XX  ') + nombre + (cond || detalle === undefined ? '' : '  -- ' + String(detalle).slice(0, 400)));
  if (!cond) fallos++;
}

const RAIZ = path.join(__dirname, '..', 'armahub');
const MOD = path.join(RAIZ, 'static', 'js', 'features', 'modelador');
global.window = global;
global.ModeladorCatalogoFiguras = require(path.join(MOD, 'catalogo_figuras.js'));
global.ModeladorFiguraPuntos = require(path.join(MOD, 'figura_puntos.js'));
require(path.join(MOD, 'motor_geom.js'));
global.ModeladorReglas = require(path.join(MOD, 'reglas.js'));
const dibujadas = [];
global._bmFiguraSvg = (b, tam) => { dibujadas.push([b, tam]); return '<svg data-fig="' + b.figura + '"></svg>'; };
require(path.join(RAIZ, 'static', 'js', 'shared', 'detalle_armadura.js'));
const D = global.DetalleArmadura;
const CASOS = JSON.parse(fs.readFileSync(path.join(RAIZ, 'data', 'protocolo_detalles.json'), 'utf8')).casos;
const caso = (clave) => CASOS.find((c) => c.clave === clave).detalle;
const sug = (det, id) => D.lamina(det, D.figurasDe(det, { modo: 'sugerido', sugerido: id }), D.ajustesDe(det, { modo: 'sugerido', sugerido: id }));
const rango = (pts, k) => [Math.min(...pts.map((p) => p[k])), Math.max(...pts.map((p) => p[k]))];

console.log('Los casos mínimos, dibujados');
for (const c of CASOS) {
  for (const s of c.detalle.sugeridos) {
    const m = sug(c.detalle, s.id);
    check(c.texto + ' · ' + s.texto + ': cada barra con su figura, entera y dentro del hormigón',
          m.barras.every((b) => b.codigo && b.puntos.length >= 2 && !b.aviso && Object.keys(b.dims).length),
          JSON.stringify(m.barras.map((b) => [b.id, b.codigo, b.aviso, b.puntos.length])));
  }
}

console.log('\nLa barra en su cara y los dobleces en el encuentro');
let m = sug(caso('figuras_mh'), 's1');
let [a, b] = m.barras;
const largo = (bar) => { const pts = bar.puntos; let mejor = null;
  for (let i = 1; i < pts.length; i++) { const l = Math.hypot(pts[i].x - pts[i - 1].x, pts[i].y - pts[i - 1].y); if (!mejor || l > mejor.l) mejor = { l, p: pts[i - 1], q: pts[i] }; }
  return mejor; };
check('MH 2 × 104B: la barra 1 corre por la cara de arriba y la 2 por la de abajo (su eje: recubrimiento + φ/2)',
      largo(a).p.y === 17 && largo(a).q.y === 17 && largo(b).p.y === 3 && largo(b).q.y === 3, JSON.stringify([largo(a), largo(b)]));
const ladoDelRetorno = (bar) => { const cruzan = bar.puntos.filter((p, i) => i && Math.abs(p.y - bar.puntos[i - 1].y) > 10);
  return cruzan.length ? cruzan[0].x : null; };
check('MH 2 × 104B: el retorno de la 1 en su remate (fin, a la derecha) y el de la 2 en el suyo (inicio, a la izquierda)',
      ladoDelRetorno(a) > 190 && ladoDelRetorno(b) < 10, [ladoDelRetorno(a), ladoDelRetorno(b)]);
check('MH 2 × 104B: las medidas del motor (gancho normativo, retorno al espesor útil)',
      a.dims.A === 13 && a.dims.C === 15 && a.dims.D === 13 && a.dims.B === 195, JSON.stringify(a.dims));
m = sug(caso('figuras_mh_l'), 's1');
check('L 4 × 102A: la exterior del muro 1 dobla y sigue por la cara exterior del muro 2',
      rango(m.barras[0].puntos.filter((p) => p.x > 90), 'y')[1] > 50 && Math.max(...m.barras[0].puntos.map((p) => p.x)) === 97,
      JSON.stringify(m.barras[0].puntos));
check('L 4 × 102A: la interior cruza el espesor en la esquina',
      rango(m.barras[1].puntos, 'y')[0] < 5 && rango(m.barras[1].puntos, 'y')[1] === 17 && rango(m.barras[1].puntos, 'x')[1] > 90,
      JSON.stringify(m.barras[1].puntos));
m = sug(caso('figuras_mh_t'), 's2');
check('T 2 × 104B: el sugerido acomoda la barra en otra caja (ajustes): cierra dentro del muro que llega',
      m.barras[0].caja.join() === '-100,0,100,20' && JSON.stringify(rango(m.barras[0].puntos, 'y')) !== '[17.5,57.5]'
      && rango(m.barras[0].puntos, 'y')[0] >= 2.4, JSON.stringify(rango(m.barras[0].puntos, 'y')));
m = sug(caso('figuras_mv'), 's1');
check('MV 4 × 102A: arriba la pata cruza el espesor; abajo nace en la fundación y sale con su pata',
      rango(m.barras[0].puntos, 'y')[1] === 147 && rango(m.barras[0].puntos.filter((p) => p.y > 140), 'x')[1] > 15
      && rango(m.barras[2].puntos, 'y')[0] < -50 && rango(m.barras[2].puntos, 'x')[0] < -30,
      JSON.stringify([rango(m.barras[0].puntos, 'y'), rango(m.barras[2].puntos, 'y'), rango(m.barras[2].puntos, 'x')]));

console.log('\nNo calza y sin dibujo');
const MURO = { vista: 'planta', ventana: [-10, -20, 110, 80], piezas: [[0, 0, 100, 20]],
               barras: [{ id: 'a', caja: [0, 0, 100, 60], rumbo: 'h', lado: -1, remate: 'fin' }], sugeridos: [] };
check('una pata que sale del hormigón (dentro de lo que se ve): «No calza», y se dibuja igual',
      D.lamina(MURO, { a: '102A' }).barras[0].aviso === 'No calza' && D.lamina(MURO, { a: '102A' }).barras[0].puntos.length > 1);
check('… y si esa parte queda fuera del corte (`ver`), no cuenta',
      D.lamina(Object.assign({}, MURO, { barras: [Object.assign({}, MURO.barras[0], { ver: [-10, -20, 90, 80] })] }), { a: '102A' }).barras[0].aviso === '');
check('un estribo cerrado no cabe en un muro visto en planta: «No calza»', D.lamina(caso('figuras_mh'), { a: '104A', b: '104A' }).barras[0].aviso === 'No calza');
check('un código que no está en el catálogo: «Sin dibujo»', D.lamina(caso('figuras_mh'), { a: 'ZZ9', b: '101A' }).barras[0].aviso === 'Sin dibujo');
check('sin elección: el hormigón solo, sin barras', D.lamina(caso('figuras_mh'), {}).barras.every((x) => !x.codigo && !x.puntos.length));

console.log('\nEl dibujo (SVG)');
let svg = D.svg(sug(caso('figuras_mh_l'), 's1'), { px: 400 });
check('una línea por barra, con su color', (svg.match(/<polyline/g) || []).length === 4 && D.COLORES.slice(0, 4).every((c) => svg.includes('stroke="' + c + '"')));
check('el hormigón es la unión de las piezas: el borde entre los dos muros no se dibuja',
      !/<line x1="90" y1="105" x2="110" y2="105"/.test(svg), svg.slice(0, 300));
check('donde la ventana corta el muro (sigue más allá), línea de corte', (svg.match(/stroke-dasharray/g) || []).length >= 2);
const caja = svg.match(/viewBox="0 0 ([\d.]+) ([\d.]+)"/).slice(1).map(Number);
const puntosSvg = [].concat(...(svg.match(/points="[^"]*"/g) || []).map((x) => x.slice(8, -1).split(' ').map((p) => p.split(',').map(Number))));
const rects = (svg.match(/<rect [^>]*>/g) || []).map((x) => ['x', 'y', 'width', 'height'].map((k) => Number(x.match(new RegExp(' ' + k + '="([-0-9.]+)"'))[1])));
check('cada barra con su número; el recorte va en el dibujo (sin clipPath, el PDF no lo lee): hormigón y barras dentro de la ventana',
      (svg.match(/<circle/g) || []).length === 4 && !/clip/.test(svg) && puntosSvg.length > 8
      && puntosSvg.every(([x, y]) => x >= -0.05 && y >= -0.05 && x <= caja[0] + 0.05 && y <= caja[1] + 0.05)
      && rects.every(([x, y, w, h]) => x >= 0 && y >= 0 && x + w <= caja[0] + 0.05 && y + h <= caja[1] + 0.05), JSON.stringify(rects));
check('mide en px lo pedido (el lado mayor)', /width="\d+" height="400"/.test(svg) || /width="400" height="\d+"/.test(svg));

console.log('\nLas barras aparte (render de ArmaHub)');
dibujadas.length = 0;
const htmlAparte = D.aparte(sug(caso('figuras_mh'), 's1'), 'm');
const [b1] = dibujadas[0];
check('cada barra con el render de Bar Manager, en su color y con el φ del dibujo',
      dibujadas.length === 2 && b1.figura === '104B' && b1.tinta === D.COLORES[0] && b1.diam === 10 && /data-fig="104B"/.test(htmlAparte));
check('rótulos: letra y medida; el lado largo, sólo su letra (sigue al hormigón) y dibujado más corto',
      b1.rotulos.B === 'B' && b1.rotulos.C === 'C 15' && b1.rotulos.A === 'A 13' && b1.dim_b < 195 && b1.dim_c === 15, JSON.stringify(b1));
check('una barra que no calza lo dice en su ficha', /arm-tag--warning">No calza/.test(D.aparte(D.lamina(MURO, { a: '102A' }), 'm')));

console.log('\nLa respuesta');
const MH = caso('figuras_mh');
check('sugerido: las figuras del sugerido; especial: las elegidas; nada: null',
      JSON.stringify(D.figurasDe(MH, { modo: 'sugerido', sugerido: 's2' })) === '{"a":"105B","b":"105B"}'
      && D.figurasDe(MH, { modo: 'especial', figuras: { a: '101A' } }).a === '101A' && D.figurasDe(MH, null) === null);
check('respondido: una figura para cada barra',
      D.respondido(MH, { modo: 'sugerido', sugerido: 's1' }) && !D.respondido(MH, { modo: 'especial', figuras: { a: '101A' } })
      && D.respondido(MH, { modo: 'especial', figuras: { a: '101A', b: '102A' } }) && !D.respondido(MH, null));
check('en texto, como el servidor', D.enTexto(MH, { modo: 'sugerido', sugerido: 's1' }) === '2 × 104B'
      && D.enTexto(MH, { modo: 'especial', figuras: { a: '104B', b: '103A' } }) === 'Especial: 1 104B · 2 103A');

console.log('\nEl control (montar)');
const oyentes = {};
const nodo = { innerHTML: '', addEventListener: (t, f) => { oyentes[t] = f; }, querySelectorAll: () => [] };
const cambios = [];
D.montar(nodo, { detalle: MH, valor: null, editable: true, alCambiar: (v) => cambios.push(v) });
check('sin elección: los sugeridos y «Especial», ninguno marcado, y la lámina',
      /data-dar-sug="s1"[^>]*aria-pressed="false"[^>]*>2 × 104B/.test(nodo.innerHTML) && /data-dar-especial="1"/.test(nodo.innerHTML)
      && /class="dar-lamina"/.test(nodo.innerHTML) && !/is-on/.test(nodo.innerHTML), nodo.innerHTML.slice(0, 400));
const pulsar = (atr) => oyentes.click({ target: { closest: () => ({ disabled: false, getAttribute: (k) => atr[k] || null }) } });
pulsar({ 'data-dar-sug': 's2' });
check('elegir un sugerido: avisa y queda marcado', JSON.stringify(cambios[0]) === '{"modo":"sugerido","sugerido":"s2"}'
      && /class="arm-button is-on" data-dar-sug="s2"/.test(nodo.innerHTML));
pulsar({ 'data-dar-sug': 's2' });
check('otro clic sobre el elegido lo quita', cambios[1] === null);
pulsar({ 'data-dar-sug': 's1' });
pulsar({ 'data-dar-especial': '1' });
check('«Especial» parte de lo elegido y muestra una fila por barra con su figura',
      JSON.stringify(cambios[3]) === '{"modo":"especial","figuras":{"a":"104B","b":"104B"}}'
      && (nodo.innerHTML.match(/data-dar-barra=/g) || []).length === 2 && /value="104B"/.test(nodo.innerHTML));
const quieto = { innerHTML: '', addEventListener: (t, f) => { quieto.clic = f; }, querySelectorAll: () => [] };
D.montar(quieto, { detalle: MH, valor: { modo: 'sugerido', sugerido: 's1' }, editable: false, alCambiar: () => cambios.push('no') });
quieto.clic({ target: { closest: () => ({ disabled: false, getAttribute: (k) => (k === 'data-dar-sug' ? 's2' : null) }) } });
check('sólo lectura: la elección se ve (apagada) y no cambia', /disabled>2 × 104B/.test(quieto.innerHTML) && !cambios.includes('no'));
const vacio = { innerHTML: '', addEventListener() {}, querySelectorAll: () => [] };
D.montar(vacio, { detalle: MH, valor: null, editable: false });
check('sólo lectura y sin respuesta: sólo la lámina', !/dar-seg/.test(vacio.innerHTML) && /dar-lamina/.test(vacio.innerHTML));

console.log('\nPara el PDF: los mismos dibujos, en SVG sueltos');
const pdf = D.paraPdf(MH, { modo: 'sugerido', sugerido: 's1' });
check('el detalle armado y una barra por barra del caso, sin recortes que el PDF no lea',
      pdf.length === 3 && /^<svg xmlns="http:\/\/www.w3.org\/2000\/svg" class="dar-svg"/.test(pdf[0]) && !/clip|id=/.test(pdf[0]));
check('cada barra aparte, sola y con su espacio de nombres', pdf[1] === '<svg xmlns="http://www.w3.org/2000/svg" data-fig="104B"></svg>', pdf[1]);

// Las filas dibujadas leen la figura del catálogo (al final: el catálogo de prueba reemplaza al espejo).
console.log('\nUna fila de tabla dibujada (trabas, soportes)');
global.ModeladorCatalogoFiguras.actualizar({ figuras: [{ codigo: '105A', parciales: ['A', 'B', 'C', 'D', 'E'],
  geometria: { dim: '2D', tramos: ['A', 'B', 'C', 'D', 'E'].map((L) => ({ lado: L })),
               puntos: [{ x: 0, y: 0 }, { x: 10, y: 0 }, { x: 10, y: 20 }, { x: 50, y: 20 }, { x: 50, y: 0 }, { x: 60, y: 0 }] } }] });
const SOPORTE = [{ id: 'piso', titulo: 'Piso' }, { id: 'a', titulo: 'a', lados: ['A', 'E'] }, { id: 'b', titulo: 'b', lados: ['B', 'D'] },
                 { id: 'c', titulo: 'c', lados: ['C'] }];
dibujadas.length = 0;
const fila = D.figuraFila('105A', SOPORTE, { piso: 'P1', a: '12', b: '8,5', c: '30' }, 's');
const silla = dibujadas[0] && dibujadas[0][0];
check('cada columna pone su medida en sus lados (a en A y E; b en B y D, con coma decimal), con su rótulo',
      /data-fig="105A"/.test(fila) && silla.dim_a === 12 && silla.dim_e === 12 && silla.dim_b === 8.5 && silla.dim_d === 8.5
      && silla.dim_c === 30 && silla.rotulos.A === 'A 12' && silla.rotulos.D === 'D 8.5' && dibujadas[0][1] === 's', JSON.stringify(silla));
dibujadas.length = 0;
D.figuraFila('105A', SOPORTE, { b: '40' }, 's');
const parcial = dibujadas[0][0];
check('un lado sin medida conserva la proporción del dibujo del catálogo y lleva sólo su letra (no se inventa un largo)',
      parcial.dim_b === 40 && parcial.dim_c === 80 && parcial.dim_a === 20 && parcial.rotulos.C === 'C' && parcial.rotulos.B === 'B 40',
      JSON.stringify(parcial));
check('sin medidas, o sin el dibujo de la figura: nada', D.figuraFila('105A', SOPORTE, { piso: 'P1' }) === ''
      && D.figuraFila('999Z', SOPORTE, { a: '10' }) === '' && !D.conLados([{ id: 'x' }]) && D.conLados(SOPORTE));
check('para el PDF: una por fila (vacía la que no tiene medidas)',
      JSON.stringify(D.filasParaPdf('105A', SOPORTE, [{ a: '10' }, {}])) ===
      JSON.stringify(['<svg xmlns="http://www.w3.org/2000/svg" data-fig="105A"></svg>', '']));

console.log('\nEl cuerpo de la barra es el lado más largo del dibujo del catálogo');
// La 105B de producción (9-dic): C es el lado largo; B y D cruzan el muro. El motor, sin que se le diga, estira B.
global.ModeladorCatalogoFiguras.actualizar({ figuras: [{ codigo: '105B', parciales: ['A', 'B', 'C', 'D', 'E'], angulos: [45],
  geometria: { dim: '2D', tramos: [['A', 0, null], ['B', 90, 'der'], ['C', 90, 'der'], ['D', 90, 'der'], ['E', 135, 'der']]
                 .map(([L, giro, sentido]) => ({ lado: L, tipo: 'recto', giro, radio: 0, sentido })),
               puntos: [{ x: 0, y: 0 }, { x: -40, y: 0 }, { x: -40, y: 40 }, { x: 120, y: 40 }, { x: 120, y: 0 },
                        { x: 91.7157, y: 28.2843 }] } }] });
m = D.lamina(caso('figuras_mh'), { a: '105B', b: '105B' });
check('MH 2 × 105B: C corre a lo largo de la cara y B y D cruzan el espesor útil',
      m.barras.every((bar) => !bar.aviso && bar.dims.C > 150 && bar.dims.B === 15 && bar.dims.D === 15 && largo(bar).l > 150),
      JSON.stringify(m.barras.map((bar) => [bar.aviso, bar.dims])));

console.log(fallos ? '\nFALLOS: ' + fallos : '\nTODO OK');
process.exit(fallos ? 1 : 0);
