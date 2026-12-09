// DETALLE DE ARMADURA (componente común; SPECS §5.3) — un detalle de hormigón armado dibujado: el hormigón y sus
// barras, y la figura de cada barra elegida. Nació para el Protocolo de cubicación (9-dic, en lugar de los croquis
// «Tipo 1-4» de Muros) y sirve en cualquier pantalla, como shared/edificio_obra.js.
//
// EL HORMIGÓN SON PIEZAS: rectángulos que se juntan (un muro, el muro que llega en L o en T, la losa, la fundación).
// Un caso nuevo hecho de rectángulos no pide programar: es un dato.
//
// CADA BARRA es una figura del Catálogo Armacero y dónde va: su `caja` (el rectángulo donde se acomoda), su `rumbo`
// (h: corre en x; v: corre en y), la cara (`lado` +1 / -1: la de arriba o la derecha / la de abajo o la izquierda) y
// `remate` ('ini' / 'fin': el extremo donde está el encuentro; ahí van los dobleces principales de la figura, sea cual
// sea: la pata de una 102A, el retorno de una 104B). La figura se ajusta a la caja con el MOTOR DEL MODELADOR
// (ModeladorReglas.expandirComponente, el mismo del Modelador 3D): el lado largo a lo largo, los lados que cruzan al
// ancho útil, los ganchos con su largo normativo, todo con el recubrimiento. La caja puede ser más ancha que el muro:
// así una barra que remata en la losa o nace en la fundación cruza el espesor y sigue con su pata.
// Una figura que no se puede acomodar (o que sale del hormigón) se dibuja igual y se marca «No calza».
//
// LA LÁMINA, como los croquis del Excel: el detalle armado a la izquierda y las barras aparte a la derecha, cada una
// con su color y su número, dibujadas con el render de ArmaHub (barmanager.js: _bmFiguraSvg), con sus lados y medidas.
//
// LA ELECCIÓN: los sugeridos de la base («2 × 104B») y «Especial», que deja elegir la figura de cada barra del
// catálogo (con buscador). Se guarda {modo: 'sugerido', sugerido: id} o {modo: 'especial', figuras: {barra: código}}.
//
//   DetalleArmadura.preparar()                          el motor y las figuras del catálogo, una vez (promesa)
//   DetalleArmadura.montar(nodo, {detalle, valor, editable, tam, alCambiar(valor)})
//   DetalleArmadura.lamina(detalle, figuras, ajustes)   el modelo: hormigón + barras ajustadas (sin DOM)
//   DetalleArmadura.svg(modelo, {px})                   el detalle armado en SVG (también para el PDF)
//   DetalleArmadura.figurasDe(detalle, valor)           {barra: código} de una respuesta (null si no hay)
//   DetalleArmadura.respondido(detalle, valor)          la respuesta elige una figura para cada barra
//   DetalleArmadura.figuraFila(código, columnas, fila)  la figura de una fila de tabla con sus medidas (trabas, soportes)
//   DetalleArmadura.paraPdf(detalle, valor)             [detalle armado, barra 1, barra 2…] en SVG sueltos, para el PDF
//   DetalleArmadura.filasParaPdf(código, columnas, filas)   la figura de cada fila, en SVG sueltos
//
// Estilos: static/css/detalle_armadura.css (.dar-*). Eventos propios (data-dar-*): no choca con la pantalla que lo use.
(function (global) {
  'use strict';

  var COLORES = ['#104F9E', '#7EBA27', '#FF8A00', '#8344AD', '#278E86', '#687582'];
  var TOL = 0.3;        // cm: un punto de la barra puede rozar el borde del hormigón
  var EPS = 0.01;
  var PHI = 10;         // mm, el diámetro nominal del dibujo (los espesores reales vienen después)
  var REC = 2.5;        // cm
  var HORMIGON = '#E7E9ED', BORDE = '#475467';

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function r1(v) { return Math.round(v * 10) / 10; }

  function motor() { return global.ModeladorReglas; }
  function catalogo() { return global.ModeladorCatalogoFiguras; }
  function puntosFig() { return global.ModeladorFiguraPuntos; }

  // ══════ La respuesta ══════
  function sugeridoDe(det, id) {
    return (det.sugeridos || []).filter(function (s) { return s.id === id; })[0] || null;
  }

  function figurasDe(det, valor) {
    if (!valor || !det) return null;
    if (valor.modo === 'sugerido') {
      var s = sugeridoDe(det, valor.sugerido);
      return s ? s.figuras : null;
    }
    return valor.modo === 'especial' ? (valor.figuras || {}) : null;
  }

  // Un sugerido puede acomodar alguna barra de otra forma (la pata que sigue por el otro muro, la que cierra dentro del
  // espesor): `ajustes` {barra: {caja, lado}}. «Especial» usa las barras de la base.
  function ajustesDe(det, valor) {
    var s = valor && valor.modo === 'sugerido' ? sugeridoDe(det, valor.sugerido) : null;
    return (s && s.ajustes) || {};
  }

  function respondido(det, valor) {
    var f = figurasDe(det, valor);
    return !!f && (det.barras || []).every(function (b) { return !!f[b.id]; });
  }

  // La respuesta en una línea: «2 × 104B» o «Especial: 1 104B · 2 105B».
  function enTexto(det, valor) {
    if (!valor) return '';
    if (valor.modo === 'sugerido') return (sugeridoDe(det, valor.sugerido) || {}).texto || '';
    var f = valor.figuras || {};
    return 'Especial: ' + (det.barras || []).map(function (b, i) { return (i + 1) + ' ' + (f[b.id] || '—'); }).join(' · ');
  }

  // ══════ Geometría ══════
  function dentro(p, piezas, tol) {
    return piezas.some(function (r) {
      return p.x >= r[0] - tol && p.x <= r[2] + tol && p.y >= r[1] - tol && p.y <= r[3] + tol;
    });
  }

  function hostDe(caja, rumbo, rec) {
    var w = caja[2] - caja[0], h = caja[3] - caja[1];
    return { largo: rumbo === 'v' ? h : w, ancho: rumbo === 'v' ? w : h, alto: 100,
             recub_sup: rec, recub_inf: rec, recub_lat: rec };
  }

  // El cuerpo de la barra (el lado que corre a lo largo del hormigón) es el lado más largo del dibujo del catálogo: en
  // la 105B es C (B y D cruzan el muro), no B, que es lo que el motor supone si nadie le dice otra cosa. Con un empate
  // (102B, marcos) decide el motor; él mismo descarta un lado que no puede ser cuerpo (un gancho, una diagonal).
  function cuerpoDibujado(codigo) {
    var l0 = largosDibujados(codigo) || {}, letras = Object.keys(l0).sort(function (a, b) { return l0[b] - l0[a]; });
    return letras.length > 1 && l0[letras[0]] - l0[letras[1]] > 1 ? letras[0] : null;
  }

  function componente(codigo, barra, phi, espejo) {
    var dims = {}, cuerpo = cuerpoDibujado(codigo);
    catalogo().get(codigo).parciales.forEach(function (L) { dims[L] = { modo: 'auto' }; });
    return { tipologia: 'MH', figura: codigo, diam: phi, dims: dims, lado_dominante: cuerpo,
             pose: { cara: 'lateral', lado: barra.lado === -1 ? -1 : 1, rumbo: 'x', espejo: espejo },
             distribucion: { modo: 'linear', rango: { eje: 'y', from: 0, to: 0, sep: 20 } } };
  }

  // El extremo con más doblez (lo que la barra recorre de través, en x < 0 o en x > 0 del motor): 'ini', 'fin' o ''.
  function extremoDoblado(puntos) {
    var peso = { ini: 0, fin: 0 };
    for (var i = 1; i < puntos.length; i++) {
      var p = puntos[i - 1], q = puntos[i];
      peso[(p.x + q.x) / 2 < 0 ? 'ini' : 'fin'] += Math.abs(q.z - p.z);
    }
    if (Math.abs(peso.ini - peso.fin) < 1) return '';
    return peso.ini > peso.fin ? 'ini' : 'fin';
  }

  // La figura en su caja, con los dobleces en el extremo del encuentro (`remate`).
  function ajustar(codigo, barra, det) {
    var host = hostDe(barra.caja, barra.rumbo, det.rec || REC), phi = det.phi || PHI;
    var pl = motor().expandirComponente(componente(codigo, barra, phi, false), host)[0];
    var doblado = pl ? extremoDoblado(pl.puntos) : '';
    if (barra.remate && doblado && doblado !== barra.remate) pl = motor().expandirComponente(componente(codigo, barra, phi, true), host)[0];
    return pl;
  }

  // Del sistema del motor (x a lo largo, z al ancho, centrado en la caja) al del dibujo (cm, y hacia arriba).
  function aDibujo(p, caja, rumbo) {
    var cx = (caja[0] + caja[2]) / 2, cy = (caja[1] + caja[3]) / 2;
    return rumbo === 'v' ? { x: r1(cx + p.z), y: r1(cy + p.x) } : { x: r1(cx + p.x), y: r1(cy + p.z) };
  }

  function largoA(puntos, rumbo) {
    var vals = puntos.map(function (p) { return rumbo === 'v' ? p.y : p.x; });
    return Math.max.apply(null, vals) - Math.min.apply(null, vals);
  }

  function dimsRedondas(dims) {
    var out = {};
    Object.keys(dims || {}).forEach(function (L) { if (dims[L] > 0) out[L] = Math.round(dims[L]); });
    return out;
  }

  // Lo que se ve de una barra: la ventana y, si la barra trae `ver`, sólo ese trozo (el otro extremo de una barra que
  // empalma queda fuera del detalle).
  function vistaDe(det, barra) {
    var v = det.ventana, r = barra.ver;
    return r ? [Math.max(v[0], r[0]), Math.max(v[1], r[1]), Math.min(v[2], r[2]), Math.min(v[3], r[3])] : v;
  }

  // La barra ajustada a su caja: {puntos, dims, vista, aviso}. aviso: '' | 'No calza' | 'Sin dibujo'. Sólo cuenta lo
  // que se ve: más allá del corte la barra sigue y no es parte del detalle.
  function colocar(det, barra, codigo) {
    var vista = vistaDe(det, barra), vacia = { puntos: [], dims: {}, vista: vista };
    if (!catalogo().get(codigo) || !puntosFig().dibujabilidad(codigo).dibujable) return Object.assign(vacia, { aviso: 'Sin dibujo' });
    var pl = ajustar(codigo, barra, det);
    if (!pl) return Object.assign(vacia, { aviso: 'No calza' });
    var puntos = pl.puntos.map(function (p) { return aDibujo(p, barra.caja, barra.rumbo); });
    var sale = puntos.some(function (p) { return dentro(p, [vista], 0) && !dentro(p, det.piezas, TOL); });
    return { puntos: puntos, dims: dimsRedondas(pl.dims), vista: vista,
             aviso: sale || largoA(puntos, barra.rumbo) < 1 ? 'No calza' : '' };
  }

  // El modelo de la lámina: el hormigón, la ventana y cada barra con su figura, su color y cómo quedó.
  function lamina(det, figuras, ajustes) {
    figuras = figuras || {};
    ajustes = ajustes || {};
    return {
      vista: det.vista, ventana: det.ventana, piezas: det.piezas, phi: det.phi || PHI,
      barras: (det.barras || []).map(function (b, i) {
        var barra = Object.assign({}, b, ajustes[b.id]), codigo = figuras[b.id] || '';
        var base = { id: b.id, n: i + 1, nombre: b.nombre || '', codigo: codigo, color: COLORES[i % COLORES.length], caja: barra.caja };
        var ajuste = codigo ? colocar(det, barra, codigo) : { puntos: [], dims: {}, vista: vistaDe(det, b), aviso: '' };
        return Object.assign(base, ajuste);
      })
    };
  }

  // ══════ El dibujo (SVG) ══════
  function coordenadas(piezas, k) {
    var out = [];
    piezas.forEach(function (r) { [r[k], r[k + 2]].forEach(function (v) { if (out.indexOf(v) === -1) out.push(v); }); });
    return out.sort(function (a, b) { return a - b; });
  }

  // Los tramos [a, b] de un borde que va de `desde` a `hasta`, partido en cada coordenada de las piezas.
  function tramos(desde, hasta, cortes) {
    var marcas = [desde].concat(cortes.filter(function (v) { return v > desde && v < hasta; }), [hasta]);
    return marcas.slice(1).map(function (b, i) { return [marcas[i], b]; });
  }

  // Los bordes de una pieza: [eje fijo, valor, desde, hasta, normal hacia afuera].
  function bordesDe(r) {
    return [['y', r[1], r[0], r[2], -1], ['y', r[3], r[0], r[2], 1], ['x', r[0], r[1], r[3], -1], ['x', r[2], r[1], r[3], 1]];
  }

  function segmento(eje, fijo, a, b) {
    return eje === 'y' ? [a, fijo, b, fijo] : [fijo, a, fijo, b];
  }

  // El contorno del hormigón: los tramos de borde que no tienen hormigón del otro lado.
  function contorno(piezas) {
    var xs = coordenadas(piezas, 0), ys = coordenadas(piezas, 1), out = [];
    piezas.forEach(function (r) {
      bordesDe(r).forEach(function (bd) {
        tramos(bd[2], bd[3], bd[0] === 'y' ? xs : ys).forEach(function (t) {
          var m = (t[0] + t[1]) / 2, afuera = bd[0] === 'y' ? { x: m, y: bd[1] + bd[4] * EPS } : { x: bd[1] + bd[4] * EPS, y: m };
          if (!dentro(afuera, piezas, 0)) out.push(segmento(bd[0], bd[1], t[0], t[1]));
        });
      });
    });
    return out;
  }

  // Donde la ventana corta el hormigón (el muro sigue más allá): una línea de corte.
  function cortesDeVentana(v, piezas) {
    var xs = coordenadas(piezas, 0), ys = coordenadas(piezas, 1), out = [];
    bordesDe(v).forEach(function (bd) {
      tramos(bd[2], bd[3], bd[0] === 'y' ? xs : ys).forEach(function (t) {
        var m = (t[0] + t[1]) / 2, p = bd[0] === 'y' ? { x: m, y: bd[1] } : { x: bd[1], y: m };
        if (dentro(p, piezas.map(function (r) { return [r[0] + EPS, r[1] + EPS, r[2] - EPS, r[3] - EPS]; }), 0)) {
          out.push(segmento(bd[0], bd[1], t[0], t[1]));
        }
      });
    });
    return out;
  }

  // El trozo visible (dentro de la ventana) de un segmento: [t0, t1] o null (Liang-Barsky).
  function visible(p, q, v) {
    var t0 = 0, t1 = 1, d = { x: q.x - p.x, y: q.y - p.y };
    var lados = [[-d.x, p.x - v[0]], [d.x, v[2] - p.x], [-d.y, p.y - v[1]], [d.y, v[3] - p.y]];
    for (var i = 0; i < 4; i++) {
      var a = lados[i][0], b = lados[i][1];
      if (a === 0) { if (b < 0) return null; continue; }
      var t = b / a;
      if (a < 0) t0 = Math.max(t0, t); else t1 = Math.min(t1, t);
    }
    return t1 - t0 > EPS ? [t0, t1] : null;
  }

  // Dónde va el número de la barra: junto al tramo visible más largo, del lado sin hormigón (si los dos lados tienen,
  // o ninguno, hacia afuera de su caja).
  function lugarDelNumero(b, v, r, piezas) {
    var mejor = null;
    for (var i = 1; i < b.puntos.length; i++) {
      var p = b.puntos[i - 1], q = b.puntos[i], tt = visible(p, q, v);
      var largo = tt ? Math.hypot(q.x - p.x, q.y - p.y) * (tt[1] - tt[0]) : 0;
      if (largo > (mejor ? mejor.largo : 0)) mejor = { p: p, q: q, t: (tt[0] + tt[1]) / 2, largo: largo };
    }
    return mejor && afueraDe(mejor, b.caja, r, piezas);
  }

  function afueraDe(m, caja, r, piezas) {
    var x = m.p.x + (m.q.x - m.p.x) * m.t, y = m.p.y + (m.q.y - m.p.y) * m.t;
    var l = Math.hypot(m.q.x - m.p.x, m.q.y - m.p.y) || 1, nx = -(m.q.y - m.p.y) / l * r * 1.9, ny = (m.q.x - m.p.x) / l * r * 1.9;
    var mas = { x: x + nx, y: y + ny }, menos = { x: x - nx, y: y - ny };
    var libreMas = !dentro(mas, piezas, 0), libreMenos = !dentro(menos, piezas, 0);
    if (libreMas !== libreMenos) return libreMas ? mas : menos;
    var cx = (caja[0] + caja[2]) / 2, cy = (caja[1] + caja[3]) / 2;
    return (nx * (x - cx) + ny * (y - cy)) >= 0 ? mas : menos;
  }

  function svgDe(modelo, px) {
    var v = modelo.ventana, W = v[2] - v[0], H = v[3] - v[1], k = px / Math.max(W, H);
    var X = function (x) { return r1(x - v[0]); }, Y = function (y) { return r1(v[3] - y); };
    return { v: v, W: W, H: H, X: X, Y: Y, ancho: Math.round(W * k), alto: Math.round(H * k), u: Math.max(W, H) / 100 };
  }

  function lineas(segs, g, atr) {
    return segs.map(function (s) {
      return '<line x1="' + g.X(s[0]) + '" y1="' + g.Y(s[1]) + '" x2="' + g.X(s[2]) + '" y2="' + g.Y(s[3]) + '"' + atr + '/>';
    }).join('');
  }

  // EL RECORTE SE HACE EN EL DIBUJO, no con clipPath: el PDF (fpdf2) no recorta grupos y la lámina debe verse igual
  // en pantalla y en papel. Lo que se ve de un segmento dentro de r: el trozo (y si sigue fuera), o null.
  function trozo(p, q, r) {
    var tt = visible(p, q, r);
    if (!tt) return null;
    var en = function (t) { return { x: p.x + (q.x - p.x) * t, y: p.y + (q.y - p.y) * t }; };
    return { a: en(tt[0]), b: en(tt[1]), corta: tt[1] < 1 };
  }
  function segmentosEn(segs, r) {
    return segs.map(function (s) { return trozo({ x: s[0], y: s[1] }, { x: s[2], y: s[3] }, r); })
      .filter(Boolean).map(function (t) { return [t.a.x, t.a.y, t.b.x, t.b.y]; });
  }
  function piezasEn(piezas, v) {
    return piezas.map(function (r) { return [Math.max(r[0], v[0]), Math.max(r[1], v[1]), Math.min(r[2], v[2]), Math.min(r[3], v[3])]; })
      .filter(function (r) { return r[2] - r[0] > EPS && r[3] - r[1] > EPS; });
  }
  // Los tramos que se ven de una barra: una polilínea por cada trozo continuo dentro de su vista.
  function tramosVisibles(puntos, r) {
    var out = [], actual = null;
    for (var i = 1; i < puntos.length; i++) {
      var t = trozo(puntos[i - 1], puntos[i], r);
      if (!t) { actual = null; continue; }
      if (!actual) { actual = [t.a]; out.push(actual); }
      actual.push(t.b);
      if (t.corta) actual = null;
    }
    return out;
  }

  function trazoBarra(b, g, phi) {
    var ancho = r1(Math.max(phi / 10, g.u * 0.9));
    return tramosVisibles(b.puntos, b.vista).map(function (tramo) {
      return '<polyline points="' + tramo.map(function (p) { return g.X(p.x) + ',' + g.Y(p.y); }).join(' ') +
        '" fill="none" stroke="' + b.color + '" stroke-width="' + ancho + '" stroke-linejoin="round" stroke-linecap="round"' +
        (b.aviso ? ' stroke-dasharray="' + r1(g.u * 3) + ' ' + r1(g.u * 2) + '"' : '') + '/>';
    }).join('');
  }

  function numeroBarra(b, g, piezas) {
    var r = r1(g.u * 3.2), lugar = b.puntos.length ? lugarDelNumero(b, b.vista, r, piezas) : null;
    if (!lugar) return '';
    var x = g.X(lugar.x), y = g.Y(lugar.y);
    return '<circle cx="' + x + '" cy="' + y + '" r="' + r + '" fill="' + b.color + '"/>' +
      '<text x="' + x + '" y="' + r1(y + r * 0.42) + '" text-anchor="middle" font-family="Arial, Helvetica, sans-serif" ' +
      'font-weight="700" font-size="' + r1(r * 1.25) + '" fill="#FFFFFF">' + b.n + '</text>';
  }

  // El detalle armado: el hormigón (relleno + contorno + cortes de la ventana) y las barras, recortado a la ventana.
  function svg(modelo, opts) {
    var g = svgDe(modelo, (opts && opts.px) || 420), u = g.u, v = g.v;
    var piezas = piezasEn(modelo.piezas, v).map(function (r) {
      return '<rect x="' + g.X(r[0]) + '" y="' + g.Y(r[3]) + '" width="' + r1(r[2] - r[0]) + '" height="' + r1(r[3] - r[1]) + '"/>';
    }).join('');
    return '<svg xmlns="http://www.w3.org/2000/svg" class="dar-svg" viewBox="0 0 ' + r1(g.W) + ' ' + r1(g.H) + '" width="' +
      g.ancho + '" height="' + g.alto + '" role="img"><g fill="' + HORMIGON + '">' + piezas + '</g>' +
      lineas(segmentosEn(contorno(modelo.piezas), v), g, ' stroke="' + BORDE + '" stroke-width="' + r1(u * 0.45) + '"') +
      lineas(cortesDeVentana(v, modelo.piezas), g, ' stroke="' + BORDE + '" stroke-width="' + r1(u * 0.35) +
        '" stroke-dasharray="' + r1(u * 2.4) + ' ' + r1(u * 1.4) + '"') +
      modelo.barras.map(function (b) { return trazoBarra(b, g, modelo.phi); }).join('') +
      modelo.barras.map(function (b) { return numeroBarra(b, g, modelo.piezas); }).join('') + '</svg>';
  }

  // ══════ Las barras aparte (render de ArmaHub, el de Bar Manager) ══════
  // El lado largo sigue al hormigón: lleva sólo su letra y se dibuja más corto; los demás, letra y medida.
  function paraDibujar(b, phi) {
    var letras = Object.keys(b.dims), mayor = letras.reduce(function (m, L) { return b.dims[L] > (b.dims[m] || 0) ? L : m; }, '');
    var resto = letras.filter(function (L) { return L !== mayor; }).map(function (L) { return b.dims[L]; });
    var barra = { figura: b.codigo, diam: phi, tinta: b.color, rotulos: {} };
    letras.forEach(function (L) {
      var corto = L === mayor && resto.length ? Math.min(b.dims[L], Math.max(40, 3 * Math.max.apply(null, resto))) : b.dims[L];
      barra['dim_' + L.toLowerCase()] = corto;
      barra.rotulos[L] = L === mayor ? L : L + ' ' + b.dims[L];
    });
    return barra;
  }

  function figuraAparte(b, phi, tam) {
    if (!b.codigo || !b.puntos.length) return '';
    return typeof global._bmFiguraSvg === 'function' ? global._bmFiguraSvg(paraDibujar(b, phi), tam || 'm') : '';
  }

  function chip(b) {
    return '<span class="dar-chip" style="background:' + b.color + '">' + b.n + '</span>';
  }

  function aparte(modelo, tam) {
    return modelo.barras.map(function (b) {
      return '<div class="dar-pieza"><div class="dar-pieza__cab">' + chip(b) + '<b>' + esc(b.codigo || '—') + '</b>' +
        (b.nombre ? '<span class="dar-linea">' + esc(b.nombre) + '</span>' : '') +
        (b.aviso ? '<span class="arm-tag arm-tag--warning">' + esc(b.aviso) + '</span>' : '') + '</div>' +
        figuraAparte(b, modelo.phi, tam) + '</div>';
    }).join('');
  }

  // ══════ Una fila de tabla dibujada (trabas, soportes) ══════
  // Cada columna de la tabla puede decir qué lados de la figura mide (`lados` en la base: «b» → B; «a» → A y E). La
  // figura se dibuja con las medidas de la fila; un lado sin medida conserva la proporción con que la figura está
  // dibujada en el catálogo y lleva sólo su letra (no se inventa un largo).
  function largosDibujados(codigo) {
    var f = catalogo().get(codigo), geo = f && f.geometria, out = {};
    if (!geo || !geo.tramos || !geo.puntos || geo.puntos.length < 2) return null;
    geo.tramos.forEach(function (t, i) {
      var p = geo.puntos[i], q = geo.puntos[i + 1];
      if (p && q && t.lado) out[t.lado] = Math.sqrt((q.x - p.x) * (q.x - p.x) + (q.y - p.y) * (q.y - p.y));
    });
    return out;
  }
  function medida(v) {
    var n = parseFloat(String(v == null ? '' : v).replace(',', '.'));
    return isFinite(n) && n > 0 ? n : null;
  }
  function medidasDeFila(columnas, fila, l0) {
    var m = {};
    (columnas || []).forEach(function (k) {
      var v = medida(fila[k.id]);
      (k.lados || []).forEach(function (L) { if (v && l0[L]) m[L] = v; });
    });
    return m;
  }
  function conLados(columnas) { return (columnas || []).some(function (k) { return (k.lados || []).length; }); }
  function figuraFila(codigo, columnas, fila, tam) {
    var l0 = codigo && largosDibujados(codigo), m = l0 ? medidasDeFila(columnas, fila || {}, l0) : {}, letras = Object.keys(m);
    if (!letras.length || typeof global._bmFiguraSvg !== 'function') return '';
    var k = letras.reduce(function (s, L) { return s + m[L] / l0[L]; }, 0) / letras.length;
    var barra = { figura: codigo, diam: PHI, rotulos: {} };
    Object.keys(l0).forEach(function (L) {
      barra['dim_' + L.toLowerCase()] = m[L] || r1(l0[L] * k);
      barra.rotulos[L] = m[L] ? L + ' ' + m[L] : L;
    });
    return global._bmFiguraSvg(barra, tam || 's');
  }

  // ══════ Para el PDF: SVG sueltos (con su espacio de nombres), los mismos de la pantalla ══════
  function suelto(html) {
    var m = /<svg[\s\S]*<\/svg>/.exec(html || '');
    if (!m) return '';
    return /^<svg[^>]*xmlns=/.test(m[0]) ? m[0] : m[0].replace('<svg', '<svg xmlns="http://www.w3.org/2000/svg"');
  }
  // El detalle armado y cada barra aparte (vacío la que no tiene dibujo), en el orden de las barras.
  function paraPdf(det, valor) {
    var m = lamina(det, figurasDe(det, valor) || {}, ajustesDe(det, valor));
    return [svg(m, { px: 440 })].concat(m.barras.map(function (b) { return suelto(figuraAparte(b, m.phi, 'l')); }));
  }
  function filasParaPdf(codigo, columnas, filas) {
    return (filas || []).map(function (f) { return suelto(figuraFila(codigo, columnas, f, 'm')); });
  }

  function laminaHtml(det, valor, tam) {
    var m = lamina(det, figurasDe(det, valor) || {}, ajustesDe(det, valor));
    return '<div class="dar-lamina"><div class="dar-armado">' + svg(m, { px: tam === 'xl' ? 560 : 440 }) + '</div>' +
      '<div class="dar-aparte">' + aparte(m, tam) + '</div></div>';
  }

  // ══════ El control: sugeridos, Especial y la lámina ══════
  function botonesEleccion(det, valor, ed) {
    var dis = ed ? '' : ' disabled';
    var boton = function (atr, on, texto) {
      return '<button type="button" class="arm-button' + (on ? ' is-on' : '') + '" ' + atr + ' aria-pressed="' + on + '"' + dis + '>' +
        esc(texto) + '</button>';
    };
    return '<div class="dar-seg">' + (det.sugeridos || []).map(function (s) {
      return boton('data-dar-sug="' + esc(s.id) + '"', !!valor && valor.modo === 'sugerido' && valor.sugerido === s.id, s.texto);
    }).join('') + boton('data-dar-especial="1"', !!valor && valor.modo === 'especial', 'Especial') + '</div>';
  }

  function filasEspecial(det, valor, ed) {
    var f = valor.figuras || {};
    return '<div class="dar-especial">' + (det.barras || []).map(function (b, i) {
      return '<label class="dar-elige">' + chip({ n: i + 1, color: COLORES[i % COLORES.length] }) +
        '<span class="dar-linea">' + esc(b.nombre || 'Barra ' + (i + 1)) + '</span>' +
        '<input type="text" class="arm-input dar-cod" data-dar-barra="' + esc(b.id) + '" value="' + esc(f[b.id] || '') +
        '" placeholder="Figura" aria-label="Figura de la barra ' + (i + 1) + '"' + (ed ? '' : ' disabled') + '></label>';
    }).join('') + '</div>';
  }

  // Los códigos que se ofrecen en «Especial»: los que el motor sabe dibujar.
  function codigosElegibles() {
    return catalogo().dibujables().map(function (c) {
      var f = catalogo().get(c) || {};
      return { id: c, label: c, sub: f.descripcion || '' };
    });
  }

  // Al pasar a «Especial», parte de lo que estaba elegido (o del primer sugerido).
  function inicioEspecial(det, valor) {
    var base = figurasDe(det, valor) || ((det.sugeridos || [])[0] || {}).figuras || {};
    return { modo: 'especial', figuras: Object.assign({}, base) };
  }

  function montar(nodo, opts) {
    var est = { det: opts.detalle, valor: opts.valor || null, ed: !!opts.editable, tam: opts.tam || 'm' };

    function pintar() {
      var esp = est.valor && est.valor.modo === 'especial';
      nodo.innerHTML = '<div class="dar">' + (est.ed || est.valor ? botonesEleccion(est.det, est.valor, est.ed) : '') +
        (esp ? filasEspecial(est.det, est.valor, est.ed) : '') +
        laminaHtml(est.det, est.valor, est.tam) + '</div>';
      if (esp && est.ed) buscadores();
    }

    function buscadores() {
      nodo.querySelectorAll('[data-dar-barra]').forEach(function (input) {
        global.Combobox.crear(input, {
          items: codigosElegibles, placeholder: 'Figura',
          onSelect: function (it) { if (it) elegirFigura(input.getAttribute('data-dar-barra'), it.id); }
        });
      });
    }

    function cambiar(nuevo) {
      est.valor = nuevo;
      pintar();
      if (opts.alCambiar) opts.alCambiar(nuevo);
    }

    function elegirFigura(barra, codigo) {
      var figuras = Object.assign({}, est.valor.figuras);
      figuras[barra] = codigo;
      cambiar({ modo: 'especial', figuras: figuras });
    }

    nodo.addEventListener('click', function (ev) {
      var b = ev.target.closest && ev.target.closest('[data-dar-sug],[data-dar-especial]');
      if (!b || b.disabled || !est.ed) return;
      var id = b.getAttribute('data-dar-sug');
      if (id) cambiar(est.valor && est.valor.sugerido === id ? null : { modo: 'sugerido', sugerido: id });
      else if (!(est.valor && est.valor.modo === 'especial')) cambiar(inicioEspecial(est.det, est.valor));
    });
    pintar();
    return { valor: function () { return est.valor; } };
  }

  // El motor (lo carga bootstrap.js) y las figuras del catálogo (barmanager.js), una vez.
  var listo = null;
  function preparar() {
    listo = listo || Promise.resolve(global.__armahubFeatureScriptsPromise).then(function () {
      return Promise.all([global.apiGet('/figuras-catalogo'), global._bmCargarGeometrias()]);
    }).then(function (r) {
      if (r[0]) catalogo().actualizar(r[0]);
    }, function (e) { listo = null; throw e; });
    return listo;
  }

  global.DetalleArmadura = {
    preparar: preparar, montar: montar, lamina: lamina, svg: svg, aparte: aparte, laminaHtml: laminaHtml,
    figurasDe: figurasDe, ajustesDe: ajustesDe, respondido: respondido, enTexto: enTexto, COLORES: COLORES,
    figuraFila: figuraFila, conLados: conLados, paraPdf: paraPdf, filasParaPdf: filasParaPdf
  };
})(typeof window !== 'undefined' ? window : globalThis);
