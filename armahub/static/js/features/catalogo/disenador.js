// ArmaHub — Diseñador de figuras (5M.7/5M.8)
// Motor de geometría 2D + render SVG. Paso 1: solo visualización.
//
// MODELO DE GEOMETRÍA (campo `geometria` de una figura, JSON):
//   { "dim": "2D",
//     "tramos": [
//       { "lado": "A", "giro": 0,   "sentido": null  },   // tramo inicial (recto)
//       { "lado": "B", "giro": 45,  "sentido": "izq" },   // gira 45° a la izq antes de trazar B
//       ...
//     ] }
// - lado:    letra A..I → la longitud sale de la dimensión de la barra (dim_a..dim_i).
// - giro:    grados que gira el "rumbo" ANTES de trazar este lado (0 = seguir recto). Libre.
// - sentido: 'izq' | 'der' | null. Define el signo del giro.
//
// El motor recorre los tramos avanzando cada lado en el rumbo actual y girando
// entre tramos. Devuelve la polilínea de puntos, que el editor y el render
// comparten. (Las figuras 3D se marcarán dim:"3D" y usarán otro render; no en
// este paso.)

(function(global) {

  // Registro de tipos de etiqueta (etiquetas.js). Se resuelve en runtime (la carga
  // de scripts es paralela) para no depender del orden. Todas las decisiones sobre
  // "qué es cada tipo de etiqueta" salen de aquí, no de cadenas if (tipo===...).
  function REG() { return global.EtiquetasRegistro; }

  // ---- Motor: tramos + longitudes → puntos {x,y} ----
  // dims: mapa { A: 120, B: 80, ... } con la longitud de cada lado.
  // Si una longitud falta, usa longitud unitaria (para previsualizar la FORMA
  // sin dimensiones reales, útil en el catálogo).
  function geometriaAPuntos(geometria, dims, unidad) {
    unidad = unidad || 100;                 // largo por defecto de un lado sin dimensión
    // 5M.8.6: si la geometría trae PUNTOS reales (dibujados), usarlos tal cual →
    // render idéntico al lienzo (sin rotar). Fallback: reconstruir desde tramos.
    if (geometria && geometria.puntos && geometria.puntos.length >= 2) {
      return geometria.puntos.map(function(p) { return { x: p.x, y: p.y }; });
    }
    var tramos = (geometria && geometria.tramos) || [];
    var pts = [{ x: 0, y: 0 }];
    var heading = 0;                        // rumbo actual en grados (0 = hacia la derecha)
    for (var i = 0; i < tramos.length; i++) {
      var t = tramos[i];
      // Girar el rumbo ANTES de trazar (salvo el primer tramo, que define el eje).
      if (i > 0) heading += _giroConSigno(t);
      var largo = _largoDeLado(dims, t.lado, unidad);
      var rad = heading * Math.PI / 180;
      var last = pts[pts.length - 1];
      pts.push({ x: last.x + largo * Math.cos(rad), y: last.y + largo * Math.sin(rad) });
    }
    return pts;
  }
  // Giro del tramo con su signo: convención izq = +, der = −.
  function _giroConSigno(t) {
    var g = Number(t.giro) || 0;
    if (t.sentido === 'der') g = -g;
    return g;
  }
  // Largo del lado según las dims de la barra; sin dimensión válida, la unidad.
  function _largoDeLado(dims, lado, unidad) {
    return (dims && dims[lado] != null && !isNaN(dims[lado]) && Number(dims[lado]) > 0)
      ? Number(dims[lado]) : unidad;
  }

  // ---- Grosor del trazo de la barra ----
  // Trazo NOMINAL cuando no hay barra detrás (catálogo/galería/preview del Diseñador y
  // del 3D): una figura del catálogo es una FORMA sin escala — sus puntos están en unidades
  // de grilla, no en cm — así que no se le puede inventar un diámetro.
  // POR QUÉ 3.4 Y NO 3 (corregido 19-ago: la razón que estaba escrita acá era falsa).
  // Decía "para que no se vea más flaca que la misma figura en Bar Manager", y es al revés:
  // el piso de allá va de 2.40 (φ8) a 3.94 (φ36), o sea que en 7 de los 10 φ del catálogo la
  // barra dimensionada es MÁS delgada que este nominal. El 3.4 se queda porque cae en medio
  // de ese rango —ni la más flaca ni la más gorda— y porque bajarlo a 3 volvería a mezclar el
  // nominal con el piso de las φ chicas. La holgura de las letras ya no depende de él.
  // 19-ago: 3.4 -> 5.5. El 3.4 era casi el 3 de siempre y el usuario no veía ninguna
  // diferencia: «es algo visual solamente… para eso invertimos en la tarea». Sin barra
  // detrás no hay diámetro que aplicar, pero sí se puede hacer que la figura se lea
  // como un FIERRO y no como un alambre, que es lo que se pedía. 5.5 px es el peso que
  // en un preview de 210x140 da cuerpo sin comerse las letras (van a 8.5 + sw/2).
  // 20-ago: 5.5 -> 2.75, LA MITAD EXACTA. El 5.5 se pasó para el otro lado: el usuario
  // lo ve «demasiado gordo». Se baja a la mitad TODA la calibración a la vez (nominal,
  // piso y tope), no sólo el nominal, para que la relación entre los tres no cambie:
  // el fierro sigue engordando con el φ igual que antes, sólo que con la mitad del peso.
  // El radio del codo NO se toca porque no hace falta: R = k × sw (ver _radioDoblado),
  // así que se divide solo — el codo mide siempre lo mismo respecto del fierro que dobla.
  var SW_NOMINAL = 2.75;

  // Grosor REAL de la barra en px, con piso y tope. Devuelve SW_NOMINAL si el llamador
  // no dio los dos datos que hacen falta (φ y "estoy dibujando en cm").
  //
  // OJO CON LAS UNIDADES — este error ya se cometió en este repo (ver el comentario de
  // template_editor.js: el círculo de la barra de punta salía 10× chico por re-aplicar
  // la conversión mm→cm, y el piso de 3 px lo tapaba dibujando todos los φ iguales):
  // `diam` viaja en MILÍMETROS (AC2_DIAMS = [8,10,…,36]; el API /barras lo entrega así;
  // el kg se calcula con diam/2000). Acá se divide por 10 UNA sola vez.
  //
  // opts.metrico es el interruptor y NO es opcional: solo cuando el llamador reconstruyó
  // los puntos con las dims reales de la barra (rama "escalable" de Bar Manager y del
  // creador de despieces) `scale` es px/cm de verdad. En la rama NO escalable (figura
  // con radio o etiqueta-manda) los puntos siguen en px del lienzo del Diseñador y `scale`
  // no es px/cm: aplicar φ ahí daría un grosor arbitrario → cae al nominal.
  function _grosorTrazo(opts, scale, pad) {
    var diamMM = Number(opts.diam_mm);
    if (!opts.metrico || !(diamMM > 0)) return SW_NOMINAL;
    // PISO ESCALONADO POR φ (no plano). El grosor real de una barra larga no llega a 1 px en
    // ningún tamaño en uso (600 cm en la miniatura de 90×72 = 0.110 px/cm → φ16 = 0.18 px), así
    // que con un piso plano el 90% de las barras se dibujaría exactamente igual que hoy. El
    // escalón separa los φ aunque el grosor real no alcance: 8→2.40, 16→2.84, 25→3.34, 32→3.72.
    // Los que SÍ alcanzan (estribos/trabas/ganchos, bbox < ~70 cm) pasan de largo el piso y se
    // dibujan con su grosor de verdad.
    // 19-ago: el escalón iba de 2.40 (φ8) a 3.94 (φ36) — píxel y medio de rango total,
    // invisible en pantalla. Ahora va de 5.0 a 9.0. El piso de la φ8 arranca EN el
    // nominal (5.5) a propósito: con un piso más bajo, una barra real de φ8 se dibujaba
    // MÁS FLACA que la misma figura en el catálogo, que es exactamente al revés de lo
    // que uno espera. Así el fierro nunca se ve más delgado que su ficha, y quedan 4 px
    // de rango entre la φ8 y la φ36 — visible sin que la escala alcance el grosor real.
    // 20-ago: la mitad, igual que el nominal — de 2.5 (φ8) a 4.5 (φ36). Las dos
    // propiedades calibradas ayer se conservan porque se dividió TODO por 2 a la vez:
    // el piso de la φ8 sigue pegado al nominal (2.5 contra 2.75 — el fierro real no
    // se ve más flaco que su ficha del catálogo) y el rango φ8→φ36 sigue siendo el
    // 80% del nominal (2 px sobre 2.75), o sea el mismo salto relativo entre φ que antes.
    var piso = 2.5 + (diamMM - 8) * 0.0715;
    // TOPE. El trazo sobresale sw/2 del bbox y la fórmula de encuadre (scale/tx) NO lo contempla
    // — no se toca, porque el lienzo del editor la replica y meter el grosor adentro descuadraría
    // el editor respecto del preview. El tope resuelve el desborde: con sw ≤ 0.9·pad lo que
    // sobresale (≤ 0.45·pad) siempre cabe en el margen. El 9 px es el techo de legibilidad (una
    // traba de 10×15 con φ32 en XL pediría 25.6 px de ancho: el dibujo sería una mancha). Con los
    // pads vivos (20 en Bar Manager, 11…35 en el creador) el que manda es siempre el 9.
    // El Math.max NO es una defensa que tape un dato malo: es el contrato de la función.
    // Con pad 0 el tope daba 0 y la barra salía INVISIBLE; con pad negativo, un
    // stroke-width negativo, que es SVG inválido. Ningún llamador vivo del repo lo hace
    // (el pad mínimo real es 11), pero el motor está expuesto en window.disenadorMotor.
    // El techo sube de 9 a 14 (19-ago): con 9 px, en L/XL un estribo de 15x15 dibujaba
    // IGUAL una φ12 que una φ36 —8 de los 10 diámetros pegados al tope—, que es el
    // efecto contrario al que se busca justo donde uno se acerca a mirar. El pad sigue
    // mandando cuando es chico, así que el encuadre no se rompe.
    // 20-ago: 14 -> 7, la mitad, junto con el nominal y el piso. Se baja el TECHO y no
    // sólo los otros dos porque si no el tope dejaba de morder: con el piso en 2.5-4.5
    // y el techo en 14, los φ gruesos de los encuadres grandes se dibujarían casi el
    // triple de gordos que su propia ficha, que es la mancha que el usuario acaba de
    // mandar a bajar. La condición de encuadre (sw <= 0.9*pad) es la misma de antes.
    var tope = Math.max(SW_NOMINAL, Math.min(7, pad * 0.9));
    return Math.min(Math.max((diamMM / 10) * scale, piso), tope);
  }
  // Grosor a texto: 2 decimales SIN ceros de relleno, para que el nominal siga saliendo tal cual
  // (string idéntico al de antes) y el calculado no arrastre 4.266666666666667.
  function _swTxt(sw) { return String(Math.round(sw * 100) / 100); }

  // ---- LA LETRA DEL LADO: cuánto se aparta, y cuánto sitio hay que guardarle ----
  // Las dos cosas viven acá juntas a propósito. El defecto que arregla (20-ago) era
  // justamente que estaban separadas: la letra se dibujaba a 8.5 + sw/2 px del eje de
  // la barra, pero el ENCUADRE (bbox → scale) sólo miraba los puntos de la figura, así
  // que nadie le reservaba ese sitio. Medido sobre las 63 figuras del catálogo × los 10
  // encuadres vivos: 128 letras cortadas por el borde del viewBox, hasta 5.72 px por
  // fuera, todas en los dos encuadres de pad chico (miniatura del catálogo, pad 12, y
  // Fabricator S, pad 11). No es un problema de la letra: es que el marco no la contaba.
  var ROT_FS = 11;        // font-size del <text> de la letra (el mismo que se emite)
  var ROT_DY = 3;         // corrimiento de la línea base respecto del centro del rótulo
  var ROT_OFF = 8.5;      // separación base al eje de la barra; + sw/2 = al BORDE del trazo
  function _offsetRotulo(sw) { return ROT_OFF + sw / 2; }
  // Semi-extensión del glifo alrededor de su punto de anclaje, en px. Vertical: la
  // ascendente (0.75·fs) menos el dy, y la descendente (0.22·fs) más el dy → 5.25 / 5.42.
  // Horizontal: ~0.30·fs por carácter (la letra suele ser una sola, pero el Diseñador
  // deja renombrar el lado, así que se mide el rótulo más largo que se va a dibujar).
  // Devuelve 0 si no hay ninguna letra que dibujar (no todos los llamadores rotulan:
  // el modo etiqueta-manda y las figuras sin `lado` llegan con el array vacío o en
  // blanco, y ahí no hay nada a lo que guardarle sitio).
  function _extensionRotulo(labels) {
    var n = 0;
    (labels || []).forEach(function(l) { var L = String(l == null ? '' : l).length; if (L > n) n = L; });
    if (!n) return 0;
    return Math.max(ROT_FS * 0.22 + ROT_DY, ROT_FS * 0.30 * n);
  }
  // El píxel de aire NO es "por si acaso": la semi-extensión de arriba es una ESTIMACIÓN
  // de la caja del glifo (el font-family real lo elige el navegador, y las coordenadas se
  // emiten con un decimal), así que sin él la letra queda calzada al ras del borde —
  // medido: 0.02 px por fuera en 82 de los 4550 rótulos, o sea pegada al marco.
  var ROT_AIRE = 1;
  // Pad MÍNIMO para que la letra quepa entera. La letra se va como mucho _offsetRotulo
  // hacia afuera del bbox de la figura, más su medio glifo: reservando eso en el margen,
  // ninguna letra puede salirse, en ningún encuadre y con cualquier φ — sin medir figura
  // por figura ni recortar nada después.
  // EL TERCIO ES EL CONTRATO, NO UNA DEFENSA: por debajo de eso el recuadro es tan chico
  // que la reserva se comería la figura entera (y la letra tampoco se leería). El motor
  // está expuesto en window.disenadorMotor y acepta cualquier tamaño; sin este límite un
  // recuadro de 30 px daría scale <= 0, o sea un SVG vacío.
  function _padRotulo(labels, sw, W, H) {
    var ext = _extensionRotulo(labels);
    if (!ext) return 0;
    return Math.min(_offsetRotulo(sw) + ext + ROT_AIRE, Math.min(W, H) / 3);
  }

  // ---- LA TINTA DE LA FIGURA: UN SOLO SITIO PARA EL COLOR ----
  // El motor dibuja siempre con la misma tinta y NO sabe —ni tiene por qué saber— de dónde
  // salió la barra que le pasan: el color entra por `opts.color` y lo decide QUIEN LLAMA.
  // Sin ese parámetro, pintar distinto una barra obligaba a ramificar acá adentro por
  // "¿esta viene del 3D?", o sea a meterle al dibujante una pregunta de negocio, y el mismo
  // render lo comparten catálogo, diseñador, Bar Manager y el editor de despiece.
  // Los dos tonos viven JUNTOS acá para poder probar otros sin cazarlos por el repo.
  var TINTA = '#00695c';        // por defecto (teal): catálogo, diseñador, cubicación a mano
  // Barras nacidas del editor 3D. Es el 900 de la MISMA familia Material (Light Blue) cuyo
  // 50 es el #e1f5fe con que la grilla ya les pinta el fondo de fila: dibujo y fila dicen lo
  // mismo. Y es el 900 y no el 800 (#0277bd, el azul de los títulos del Enfierrador) porque
  // acá el color lo llevan un trazo fino y números de 11 px: el 900 da 7.4:1 sobre blanco y
  // 6.6:1 sobre la fila azul —por encima del teal que reemplaza (6.6 / 5.9), así que las
  // cotas no pierden legibilidad—, mientras el 800 se queda en 4.8 / 4.3.
  var TINTA_3D = '#01579b';
  // Barras que vienen de aSa: no las dibujó nadie acá, son la lectura de lo que el
  // sistema de producción tiene hoy. Lo pidió el usuario (13-oct) para distinguirlas de
  // un vistazo de las nuestras.
  //
  // POR QUÉ PÚRPURA Y NO LO OBVIO. El teal estaba tomado (es la tinta por defecto, las
  // creadas acá) y el azul también (el 3D). El verde, el rojo, el ámbar y el marrón ya
  // significan algo en este módulo —resuelto, error, aviso, no aplica— y un color con
  // semántica de estado puesto en el trazo se lee como un juicio sobre la barra, que es
  // justo lo que no es. El Purple 900 queda libre y da 11:1 sobre blanco, por encima del
  // azul del 3D (7.4): el trazo es fino y los números de 11 px, así que el contraste es
  // lo que decide.
  var TINTA_ASA = '#4a148c';

  // ---- Render: puntos → <svg> string ----
  // Escala y centra la polilínea en un viewBox fijo, con margen. Dibuja los
  // vértices y etiqueta cada lado con su letra.
  // CADA RENDER CON SUS PROPIAS PUNTAS DE FLECHA (11-nov). Todos los tabs conviven en el mismo
  // documento, y `url(#id)` resuelve al PRIMER elemento con ese id: si ése está dentro de un
  // contenedor oculto (otro tab, un modal cerrado), Chrome no dibuja la punta. Medido: con un
  // <marker id="disArrowEnd"> oculto antes, la flecha visible sale sin punta. El usuario lo vio
  // en los dibujos del menú de reglas. Por eso el render numera sus markers; el lienzo del
  // Diseñador conserva los suyos (es uno solo y está a la vista cuando se usa).
  var _seqFlecha = 0;
  function svgDesdePuntos(pts, opts) {
    opts = opts || {};
    var cfg = _opcionesRender(opts);
    var W = cfg.W, H = cfg.H;
    if (!pts || pts.length < 2) {
      return '<svg width="' + W + '" height="' + H + '"><text x="' + (W/2) + '" y="' + (H/2) +
        '" text-anchor="middle" fill="#999" font-size="12">Sin geometría para dibujar</text></svg>';
    }
    // Cotas automáticas de arco en 2D: se calculan sobre los puntos ORIGINALES (mismo
    // espacio que pts, pre-tx) para poder incluirlas en el bbox y luego dibujarlas con
    // tx (escaladas junto con la figura). En 3D las cotas ya vienen (cotas_arco_iso).
    var _cotas2d = _cotas2dDe(pts, opts);
    var enc = _encuadre(_cajaFigura(pts, opts, _cotas2d), opts, cfg);
    var tx = enc.tx, scale = enc.scale, swTrazo = enc.sw;
    var tpts = pts.map(tx);
    // Radio del codo de doblado, en px del render (mismas unidades que tpts). Sale del
    // trazo, así que ya viene escalado — no se multiplica por `scale` (ver _radioDoblado).
    var rFillet = _radioDoblado(swTrazo, opts.diam_mm, opts.metrico, scale);
    var filTmax = _topeTangencia(opts.diam_mm, opts.metrico);

    var svg = '<svg width="' + W + '" height="' + H + '" viewBox="0 0 ' + W + ' ' + H + '" style="max-width:100%; height:auto;">';
    var mk = 'disArw' + (++_seqFlecha);
    svg += '<defs>' +
      '<marker id="' + mk + 'E" markerWidth="9" markerHeight="9" refX="7" refY="3" orient="auto"><path d="M0,0 L7,3 L0,6 Z" fill="#1565c0"/></marker>' +
      '<marker id="' + mk + 'S" markerWidth="9" markerHeight="9" refX="0" refY="3" orient="auto"><path d="M7,0 L0,3 L7,6 Z" fill="#1565c0"/></marker>' +
      '</defs>';
    svg += _svgGizmoEjes(opts.ejes_iso, H);
    // Línea principal: path con L (rectos) y A (arcos), usando tipos/radios de la
    // geometría (radios escalados al mismo factor que los puntos).
    var segs = _segmentosEscalados(opts, scale);
    var tiposEsc = segs.tipos, radiosEsc = segs.radios, sweepsEsc = segs.sweeps;
    var arcosTx = _arcosProyectados(opts.arcos_iso, tx);
    // LA PUNTA VA PLANA, NO REDONDA (20-ago). Un fierro se CORTA: el extremo es una cara
    // plana, no una semiesfera. Con `round` cada punta se alargaba media barra de grosor
    // en forma de domo — a 5.5 px de trazo el usuario lo señaló derecho. `butt` corta el
    // trazo exactamente en el nodo, que además es donde termina el largo del fierro.
    // El linejoin SÍ se queda en `round`, y no es lo mismo: son las UNIONES, no las
    // puntas. Con el codo tangente ya casi no se ve, pero sigue haciendo falta donde el
    // codo no se dibuja —vuelta en U, codo sub-píxel, vértice contra un arco declarado—
    // y ahí `miter` sacaría el pico de flecha que el codo vino justamente a matar.
    svg += _svgResaltes(opts, tpts, tiposEsc, swTrazo);
    svg += '<path d="' + _pathDesdePuntos(tpts, tiposEsc, radiosEsc, sweepsEsc, arcosTx, rFillet, filTmax) + '" fill="none" stroke="' + cfg.tinta + '" stroke-width="' + _swTxt(swTrazo) + '" stroke-linejoin="round" stroke-linecap="butt" />';
    // Cotas automáticas del ARCO. Dos orígenes, MISMO formato y MISMA función de dibujo:
    //  - 3D: el editor las calcula en el espacio real y las pasa proyectadas
    //    (cotas_arco_iso, en coords de la proyección) → se mapean con tx().
    //  - 2D: calculadas sobre pts originales (arriba); tx las escala/posiciona al render.
    (opts.cotas_arco_iso || _cotas2d || []).forEach(function(seg) { svg += _dibujarCotasArcoProyectadas(seg, tx, mk + 'E'); });
    // LAS PUNTAS YA NO LLEVAN NODO (20-ago). Acá se dibujaban dos círculos de r = 2.5 en
    // los extremos, con la guarda `sw < 5` para no pintarlos cuando el trazo ya los tapaba.
    // Ese bloque tenía que IRSE, no ajustarse: con el trazo a la mitad (nominal 2.75) la
    // guarda se habría abierto y los círculos habrían vuelto — 5 px de diámetro sobre un
    // trazo de 2.75, o sea un bolón en cada punta, y encima REDONDO, justo lo contrario de
    // la punta plana que se acaba de pedir (ver el linecap `butt` de arriba). El extremo del
    // fierro es el corte: no lleva adorno.
    // (Los nodos INTERMEDIOS ya se habían ido con el codo, 19-ago: con el vértice redondeado
    // el trazo no pasa por el vértice, así que el punto quedaba flotando en el hueco de la
    // curva marcando una esquina que el fierro no tiene.)
    // Etiquetas de lado AUTOMÁTICAS, desplazadas perpendicular a la línea (no encima).
    // Se pueden suprimir con opts.labels_auto === false (modo etiqueta-manda: las
    // letras las pone el usuario a mano, no se muestran las automáticas).
    // 5M.8.6: etiquetas de ÁNGULO en la bisectriz de cada vértice interno (α1…;
    // 90° gris). Se suprimen con opts.angulos===false o en modo etiqueta-manda
    // (opts.labels_auto===false: los ángulos los pone el usuario a mano).
    svg += _svgRotulosAuto(opts, cfg, pts, tpts, tiposEsc, swTrazo);
    svg += _svgAngulosIso(opts.angulos_iso, tx);
    // Etiquetas MANUALES mapeadas con tx() al render. Mismas funciones de dibujo
    // que el lienzo (registro), con los tamaños/estilos propios del render.
    var man = { tpts: tpts, radios: radiosEsc, sweeps: sweepsEsc, scale: scale, tx: tx, opts: opts,
                oR: { sw: 1.2, tope: 4, dash: '3,2', fs: 11, halo: 2.5, dy: 3, mkEnd: mk + 'E', mkStart: mk + 'S' } };
    (opts.etiquetas || []).forEach(function(e) { svg += _svgEtiquetaManual(e, man); });
    svg += '</svg>';
    return svg;
  }

  // Tinta, tamaño, margen y letras del render, con sus valores por defecto.
  function _opcionesRender(opts) {
    var W = opts.width || 320, H = opts.height || 240;
    var tinta = opts.color || TINTA;        // ver "LA TINTA DE LA FIGURA" arriba
    return {
      tinta: tinta,
      W: W, H: H,
      // Pad PROPORCIONAL al tamaño del SVG (no fijo): ~14% del lado menor, acotado.
      // Un pad fijo grande achicaba la figura en miniaturas pequeñas. Deja aire para
      // las etiquetas sin comerse el espacio.
      pad: opts.pad != null ? opts.pad : Math.max(6, Math.min(W, H) * 0.14),
      labels: opts.labels || []          // etiqueta por tramo (letra del lado)
    };
  }

  // Cotas automáticas de arco en 2D (sólo si no vienen las del 3D y hay algún arco).
  function _cotas2dDe(pts, opts) {
    if (opts.cotas_arco_iso || (opts.tipos_seg || []).indexOf('arco') === -1) return null;
    return _cotasArco2dDesde(pts, opts.tipos_seg, opts.radios_seg, opts.sweeps_seg);
  }

  // Bounding box: incluye los puntos de la figura Y las etiquetas manuales, para
  // que las letras/cotas fuera del contorno NO queden cortadas y todo salga centrado.
  function _acumCaja(c, x, y) {
    if (x < c.minX) c.minX = x; if (x > c.maxX) c.maxX = x;
    if (y < c.minY) c.minY = y; if (y > c.maxY) c.maxY = y;
  }
  function _acumEtiquetaCaja(c, e) {
    if (e.x != null && e.y != null) _acumCaja(c, e.x, e.y);        // texto (letra/ángulo)
    if (e.x1 != null) { _acumCaja(c, e.x1, e.y1); _acumCaja(c, e.x2, e.y2); }  // cota/radio/diámetro
    // arco (seg/lado): sus extremos ya están en pts, no aporta límites nuevos.
  }
  function _acumCotasArcoCaja(c, segs) {
    segs.forEach(function(seg) {
      (seg.desarrollo || []).forEach(function(p) { _acumCaja(c, p.x, p.y); });
      [seg.radio, seg.horiz, seg.vert].forEach(function(par) {
        if (par && par.length >= 2) { _acumCaja(c, par[0].x, par[0].y); _acumCaja(c, par[1].x, par[1].y); }
      });
    });
  }
  function _cajaFigura(pts, opts, cotas2d) {
    var c = { minX: Infinity, minY: Infinity, maxX: -Infinity, maxY: -Infinity };
    pts.forEach(function(p) { _acumCaja(c, p.x, p.y); });
    (opts.etiquetas || []).forEach(function(e) { _acumEtiquetaCaja(c, e); });
    if (cotas2d) _acumCotasArcoCaja(c, cotas2d);
    // 3D: los puntos del ARCO proyectado sobresalen del segmento nodo-nodo; sin esto
    // un arco muy pronunciado se sale del marco. También las COTAS del arco (desarrollo/
    // radio/vertical) que quedan por fuera. Todo va al bbox para que el encuadre las
    // incluya y nada quede cortado.
    if (opts.arcos_iso) {
      Object.keys(opts.arcos_iso).forEach(function(k) {
        (opts.arcos_iso[k] || []).forEach(function(p) { _acumCaja(c, p.x, p.y); });
      });
    }
    // (Los ejes_iso NO entran al bbox: el gizmo se dibuja FIJO en la esquina, no según
    // la posición de la figura → no debe afectar el encuadre.)
    _acumCotasArcoCaja(c, opts.cotas_arco_iso || []);
    return c;
  }

  // Escalar para llenar el marco (menos el pad), y luego CENTRAR la figura en el
  // SVG (no anclarla a la esquina). Así queda centrada y aprovecha el espacio.
  // Devuelve { scale, sw (grosor del trazo), tx (puntos → coords del SVG) }.
  function _encuadre(c, opts, cfg) {
    var W = cfg.W, H = cfg.H, pad = cfg.pad;
    var bw = Math.max(1, c.maxX - c.minX), bh = Math.max(1, c.maxY - c.minY);
    var scale = Math.min((W - 2 * pad) / bw, (H - 2 * pad) / bh);
    var swTrazo = _grosorTrazo(opts, scale, pad);
    // SITIO PARA LA LETRA DEL LADO (20-ago). El rótulo sale del bbox de la figura, así
    // que el margen tiene que alcanzarle: si el pad que pidió el llamador es más chico
    // que lo que ocupa la letra, manda la letra y la figura se dibuja un poco más chica.
    // Se hace ACÁ, en el encuadre, y no recortando o corriendo el rótulo después: la
    // letra dice cuál lado es, moverla de su lado sería mentir sobre la figura.
    // Dos pasadas y no un despeje: el grosor depende de la escala y la escala del pad.
    // La segunda escala es MENOR, y con menos escala el trazo no engorda (sw = clamp(
    // φ·scale, piso, tope)), así que el sitio reservado con el grosor de la 1ª pasada
    // nunca se queda corto. El barrido del test lo verifica figura por figura.
    if (opts.labels_auto !== false) {
      var padRot = _padRotulo(cfg.labels, swTrazo, W, H);
      if (padRot > pad) {
        pad = padRot;
        scale = Math.min((W - 2 * pad) / bw, (H - 2 * pad) / bh);
        swTrazo = _grosorTrazo(opts, scale, pad);
      }
    }
    var fw = bw * scale, fh = bh * scale;         // tamaño final de la figura
    var offX = (W - fw) / 2, offY = (H - fh) / 2; // centrado
    // El eje Y del SVG crece hacia abajo; invertimos para que no salga espejada.
    function tx(p) { return { x: offX + (p.x - c.minX) * scale, y: H - (offY + (p.y - c.minY) * scale) }; }
    return { scale: scale, sw: swTrazo, tx: tx };
  }

  // GIZMO de ejes X/Y/Z (solo 3D con vista fijada): pequeño indicador de ORIENTACIÓN
  // FIJO en la esquina inferior izquierda del preview. Muestra solo la dirección de
  // cada eje (no su posición), así NUNCA se pierde aunque la figura esté lejos del
  // origen. Usa la dirección proyectada de cada eje (p-o), a un largo fijo.
  function _svgGizmoEjes(ejes, H) {
    if (!ejes) return '';
    var ejeCols = { x: '#e57373', y: '#81c784', z: '#64b5f6' };   // rojo/verde/azul suaves
    var gcx = 20, gcy = H - 18, gL = 13;    // centro del gizmo (esquina inf. izq.) y largo
    var out = '';
    ['x','y','z'].forEach(function(k) {
      var e = ejes[k]; if (!e || !e.o || !e.p) return;
      // Dirección del eje en pantalla: (p-o) en coords de proyección; la Y se invierte
      // como en tx() (el SVG crece hacia abajo) para que coincida con la figura.
      var dx = e.p.x - e.o.x, dy = -(e.p.y - e.o.y);
      var m = Math.sqrt(dx*dx + dy*dy) || 1; dx = dx/m*gL; dy = dy/m*gL;
      var ex2 = gcx + dx, ey2 = gcy + dy;
      out += '<line x1="'+gcx+'" y1="'+gcy+'" x2="'+ex2.toFixed(1)+'" y2="'+ey2.toFixed(1)+'" stroke="'+ejeCols[k]+'" stroke-width="1.3" opacity="0.85"/>';
      out += '<text x="'+(gcx+dx*1.25).toFixed(1)+'" y="'+(gcy+dy*1.25+3).toFixed(1)+'" text-anchor="middle" fill="'+ejeCols[k]+'" font-size="8" font-weight="700">'+k.toUpperCase()+'</text>';
    });
    return out;
  }

  // En 3D, cada arco viene con sus PUNTOS ya proyectados desde el espacio real
  // (arcos_iso). Se transforman con tx() y el path los dibuja como polyline (L),
  // fiel al tubo del visor 3D, en vez de reconstruir la curva con 'A' (que se
  // invertía porque la proyección iso deforma el círculo).
  function _arcosProyectados(arcosIso, tx) {
    if (!arcosIso) return null;
    var arcosTx = {};
    Object.keys(arcosIso).forEach(function(k) {
      arcosTx[k] = (arcosIso[k] || []).map(tx);
    });
    return arcosTx;
  }

  // LOS LADOS QUE UNA REGLA MIRA (10-nov): una banda suave DEBAJO del trazo en los
  // segmentos pedidos (`resaltar_seg`, índices de tramo). Va antes del path para que la
  // tinta quede encima y la figura siga siendo la figura. Sólo rectos: una regla habla
  // de lados, y el arco de un gancho no es un lado que se compare. El color es el mismo
  // rojo con que la grilla de lados pinta la celda mala (.mal), para que sea una cosa.
  function _svgResaltes(opts, tpts, tiposEsc, swTrazo) {
    var out = '';
    (opts.resaltar_seg || []).forEach(function(i) {
      var ra = tpts[i], rb = tpts[i + 1];
      if (!ra || !rb || tiposEsc[i] === 'arco') return;
      out += '<line x1="' + ra.x.toFixed(1) + '" y1="' + ra.y.toFixed(1) + '" x2="' + rb.x.toFixed(1) + '" y2="' + rb.y.toFixed(1) +
             '" stroke="' + (opts.color_resalte || '#c62828') + '" stroke-width="' + _swTxt(swTrazo * 3.2) +
             '" stroke-linecap="butt" opacity="0.28"/>';
    });
    return out;
  }

  // Tipos de segmento y sus radios (escalados) y sweeps.
  function _segmentosEscalados(opts, scale) {
    return {
      tipos: opts.tipos_seg || [],
      radios: (opts.radios_seg || []).map(function(r) { return (r || 0) * scale; }),
      // Sweep directo: tx() ya invierte la Y, así que el arco se ve al MISMO lado
      // que en el lienzo sin invertir el sweep (invertirlo lo dejaba al revés).
      sweeps: (opts.sweeps_seg || []).map(function(sw) { return (sw != null ? sw : 1); })
    };
  }

  // Letras de lado y ángulos automáticos (nada de esto en modo etiqueta-manda).
  function _svgRotulosAuto(opts, cfg, pts, tpts, tiposEsc, swTrazo) {
    if (opts.labels_auto === false) return '';
    var tinta = cfg.tinta;
    var out = _svgLetrasLados(tpts, cfg.labels, swTrazo, (opts.color_letras || tinta));
    if (opts.angulos !== false) out += _svgAngulosAuto(pts, tpts, tiposEsc);
    return out;
  }

  // Letra de cada lado, desplazada perpendicular a la línea (no encima).
  function _svgLetrasLados(tpts, labels, swTrazo, colorLetra) {
    var out = '';
    for (var i = 1; i < tpts.length; i++) {
      var lbl = labels[i - 1] || '';
      if (lbl) out += _svgLetraLado(tpts[i - 1], tpts[i], lbl, swTrazo, colorLetra);
    }
    return out;
  }
  function _svgLetraLado(a, b, lbl, swTrazo, colorLetra) {
    var mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2;
    var svx = b.x - a.x, svy = b.y - a.y; var sl = Math.sqrt(svx*svx + svy*svy) || 1;
    // Los 10 px se medían desde el EJE de la barra. Con trazo grueso eso ya no alcanza:
    // a sw = 9 el borde del trazo está a 4.5 px del eje y la letra caía casi encima.
    // Sumando medio trazo, la separación al BORDE deja de depender del φ.
    // EL 8.5 NO ES ARBITRARIO (19-ago): con 10 fijo, las 4 vistas SIN barra —que este
    // cambio no debía tocar— perdían 1.70 px de holgura, y en la miniatura de 90×72 la
    // letra de arriba de un estribo pasaba de verse 63% a 42%. Con 8.5 el nominal da
    // 10.2, o sea la holgura de siempre, y el crecimiento con el φ se conserva igual.
    var lOff = _offsetRotulo(swTrazo);
    var lox = mx - (svy/sl) * lOff, loy = my + (svx/sl) * lOff;
    // fs y dy salen de las MISMAS constantes con las que el encuadre le reservó
    // sitio (_padRotulo): si alguien agranda la letra acá, el margen crece con ella.
    // El rótulo va con la MISMA tinta que el trazo (en la grilla el rótulo ES la
    // medida del lado): son la figura, no una anotación sobre ella. Los α rojos y
    // las cotas de arco sí conservan su color, porque ahí el color significa algo.
    // `color_letras` (12-nov): quien pinta la figura de un color claro puede pedir
    // las letras más oscuras para que se lean (el ámbar de las excepciones de reglas).
    return '<text x="' + lox.toFixed(1) + '" y="' + (loy + ROT_DY).toFixed(1) +
      '" text-anchor="middle" fill="' + colorLetra + '" font-size="' + ROT_FS + '" font-weight="700">' + lbl + '</text>';
  }

  // Ángulos automáticos en los vértices internos (α1…, 90° en gris).
  function _svgAngulosAuto(pts, tpts, tiposEsc) {
    var nAlfa = 0, out = '';
    for (var j = 1; j < tpts.length - 1; j++) {
      // Saltar vértices adyacentes a un arco (la curva es el doblez, no un ángulo).
      if (tiposEsc[j - 1] === 'arco' || tiposEsc[j] === 'arco') continue;
      // Ángulo de doblez en el vértice j (sobre los puntos ORIGINALES, no escalados).
      var giro = _giroEnVertice(pts[j - 1], pts[j], pts[j + 1]);
      if (giro === 0) continue;
      var txt, col;
      if (giro === 90) { txt = '90°'; col = '#bbb'; }
      else { nAlfa++; txt = 'α' + nAlfa; col = '#c62828'; }
      var ao = _puntoBisectriz(tpts[j - 1], tpts[j], tpts[j + 1], 14);
      out += '<text x="' + ao.x.toFixed(1) + '" y="' + (ao.y + 3).toFixed(1) + '" text-anchor="middle" fill="' + col + '" font-size="10" font-weight="700">' + txt + '</text>';
    }
    return out;
  }
  // Giro del doblez en q1 (grados enteros, sin signo).
  function _giroEnVertice(q0, q1, q2) {
    var a1 = Math.atan2(q1.y - q0.y, q1.x - q0.x);
    var a2 = Math.atan2(q2.y - q1.y, q2.x - q1.x);
    var dd = (a2 - a1) * 180 / Math.PI; while (dd > 180) dd -= 360; while (dd < -180) dd += 360;
    return Math.abs(Math.round(dd));
  }
  // Punto del rótulo del ángulo: sobre la bisectriz del vértice tv, a `dist` px de él.
  function _puntoBisectriz(ta, tv, tb, dist) {
    var w1x = ta.x - tv.x, w1y = ta.y - tv.y; var m1 = Math.sqrt(w1x*w1x + w1y*w1y) || 1;
    var w2x = tb.x - tv.x, w2y = tb.y - tv.y; var m2 = Math.sqrt(w2x*w2x + w2y*w2y) || 1;
    var cbx = w1x/m1 + w2x/m2, cby = w1y/m1 + w2y/m2; var cbl = Math.sqrt(cbx*cbx + cby*cby);
    if (cbl < 0.15) { cbx = -w1y/m1; cby = w1x/m1; cbl = 1; }
    return { x: tv.x + (cbx/cbl) * dist, y: tv.y + (cby/cbl) * dist };
  }

  // Ángulos REALES 3D (angulos_iso): los aporta el editor 3D calculados de los
  // nodos (no de la proyección). Ya vienen en coords de la proyección (espacio pts)
  // con su posición → aplicar tx() y dibujar en rojo (son los α especiales).
  function _svgAngulosIso(angulosIso, tx) {
    var out = '';
    (angulosIso || []).forEach(function(an) {
      var pt = tx({ x: an.x, y: an.y });
      out += '<text x="' + pt.x.toFixed(1) + '" y="' + (pt.y + 3).toFixed(1) + '" text-anchor="middle" fill="#c62828" font-size="10" font-weight="700">' + String(an.texto).replace(/[<>&]/g,'') + '</text>';
    });
    return out;
  }

  // Una etiqueta MANUAL en el render. `man` = { tpts, radios, sweeps, scale, tx, opts, oR }.
  function _svgEtiquetaManual(e, man) {
    var oR = man.oR, opts = man.opts;
    if (REG().esArco(e.tipo)) {
      // Cota de arco concéntrica al segmento e.seg (mismo radio/sweep escalados).
      if (e.seg == null || !man.tpts[e.seg] || !man.tpts[e.seg + 1]) return '';
      return REG().dibujarArco(man.tpts[e.seg], man.tpts[e.seg + 1], man.radios[e.seg], man.sweeps[e.seg], e.lado, 7 * man.scale, oR);
    }
    if (REG().esLinea(e.tipo)) return _svgEtiquetaLinea(e, man);
    // Texto (letra/ángulo). Las letras puestas a mano siguen `color_letras` si lo piden,
    // como las automáticas; sin él, el color de su tipo, como siempre.
    return REG().dibujarTexto(e.tipo, e.texto, man.tx({x:e.x, y:e.y}),
                              (opts.color_letras && e.tipo === 'letra') ? Object.assign({}, oR, { color: opts.color_letras }) : oR);
  }
  function _svgEtiquetaLinea(e, man) {
    var p1 = man.tx({x:e.x1, y:e.y1}), p2 = man.tx({x:e.x2, y:e.y2});
    return (e.tipo === 'cota') ? REG().dibujarCota(p1, p2, man.oR)
         : (e.tipo === 'auxiliar') ? REG().dibujarAuxiliar(p1, p2, man.oR)
         : REG().dibujarRadioDiam(e.tipo, p1, p2, man.oR);
  }

  // ---- Conveniencia: geometría + dims → SVG completo ----
  function dibujarFigura(geometria, dims, opts) {
    opts = opts || {};
    var g = geometria || {};
    var pts = geometriaAPuntos(geometria, dims, opts.unidad || 100);
    var segs = _segmentosDeGeometria(g);
    var o = { labels: segs.labels, width: opts.width, height: opts.height, pad: opts.pad,
              angulos: _angulosAutoDe(opts, g), labels_auto: _labelsAutoDe(opts, g),
              tipos_seg: segs.tipos, radios_seg: segs.radios, sweeps_seg: segs.sweeps,
              etiquetas: g.etiquetas || [],
              arcos_iso: g.arcos_iso || null,
              ejes_iso: g.ejes_iso || null,
              angulos_iso: g.angulos_iso || null,
              cotas_arco_iso: g.cotas_arco_iso || null,
              // Grosor real: φ en mm + "los puntos están en cm". Si falta cualquiera de
              // los dos, el motor usa el trazo nominal (ver _grosorTrazo).
              diam_mm: opts.diam_mm, metrico: opts.metrico,
              // Tinta: pasa tal cual; sin ella manda TINTA (ver "LA TINTA DE LA FIGURA").
              color: opts.color };
    return svgDesdePuntos(pts, o);
  }
  // Letras y tipos/radios/sweeps de segmento: del array directo o derivados de tramos[].
  function _segmentosDeGeometria(g) {
    var tramos = g.tramos || [];
    return {
      labels: tramos.map(function(t) { return t.lado; }),
      tipos: g.tipos_seg || tramos.map(function(t) { return t.tipo || 'recto'; }),
      radios: g.radios_seg || tramos.map(function(t) { return t.radio || 0; }),
      sweeps: g.sweeps_seg || tramos.map(function(t) { return (t.sweep != null ? t.sweep : 1); })
    };
  }
  // labels_auto: si la geometría es "etiqueta-manda", suprimir letras/ángulos
  // automáticos también en galería/catálogo (aunque no pasen el flag explícito).
  function _labelsAutoDe(opts, g) {
    if (opts.labels_auto === undefined && g.etiquetas_manda) return false;
    return opts.labels_auto;
  }
  // Ángulos automáticos: en 3D NO se calculan de la proyección (el ángulo proyectado
  // NO es el ángulo real 3D → daría α falsos en segmentos ortogonales). El 3D aporta
  // sus ángulos reales por separado (geometria.angulos_iso, dibujados abajo).
  function _angulosAutoDe(opts, g) {
    if (opts.angulos === undefined && g.dim === '3D') return false;
    return opts.angulos;
  }

  // ==========================================================================
  // EDITOR POR LIENZO — crear una figura NUEVA dibujando con clicks (5M.8)
  // El usuario hace click en un lienzo; los puntos se pegan (snap) a ángulos
  // limpios; cada segmento se vuelve un LADO (A, B, C…). El nombre lo pone el
  // usuario (no se autogenera). Salida = geometría (tramos) → catálogo.
  //
  // MODELO ampliable (preparado, NO todo dibujado aún):
  //   - Ø real de la barra → grosor del trazo (trivial en 2D, se activa después).
  //   - radio_doblado → esquinas redondeadas (arco por vértice; futuro).
  //   - dim:"3D" → render TubeGeometry (Three.js on-demand; futuro).
  //   - La geometría es la VERDAD; el nombre es etiqueta (multi-catálogo).
  // ==========================================================================

  var GRID = 40;                 // paso de la grilla del lienzo (px)
  var SNAP_ANG = 45;             // snap de ángulo (grados) — ángulos limpios
  var LETRAS = 'ABCDEFGHI'.split('');

  // ---------------------------------------------------------------------------
  // UNA SOLA CONVENCIÓN DE ÁNGULO: EL DEL VÉRTICE (18-ago-2026)
  // ---------------------------------------------------------------------------
  // Lo que se GUARDA en `figuras_catalogo.angulos` —y por lo tanto lo que viaja a
  // ang1..ang4 y a aSa— es el ÁNGULO DEL VÉRTICE: el que queda ENTRE LOS DOS TRAMOS
  // DE FIERRO que concurren en el doblez. NO es el recorrido del doblado.
  //
  //     vértice = 180 − recorrido        recorrido = 180 − vértice
  //
  // La 102B lista 135° porque 135° es lo que se mide entre su pata y su cuerpo; el
  // recorrido de ese doblez es 180 − 135 = 45°. Convención CERRADA POR EL USUARIO.
  //
  // HISTORIA, PORQUE ESTE ARCHIVO YA SE EQUIVOCÓ DOS VECES EN LA MISMA LÍNEA:
  //   · hasta el 13-ago guardaba el "ángulo interno" (= el vértice) y el trazador
  //     leía recorrido → figura dibujada ≠ figura sembrada;
  //   · el 14-ago se unificó al revés, en el RECORRIDO, para alinearse con el
  //     trazador. Quedó coherente pero con la lectura contraria a la ficha: una
  //     102B redibujada acá se guardaba con 45 contra el 135 de su semilla, y ese
  //     45 viajaba a aSa;
  //   · el 18-ago el usuario cierra la convención en el VÉRTICE y se corrige el
  //     TRAZADOR (figura_puntos.js::_giroDeVertice), no el dato. Este archivo vuelve
  //     a guardar el vértice — que es, además, lo que el editor 3D ya mide
  //     directamente (`disenador3dValoresAngulos` devuelve el ángulo entre los dos
  //     tramos del vértice) y por eso ese camino ya no convierte nada.
  //
  // 90° es punto fijo (180 − 90 = 90), así que las figuras de esquinas rectas no se
  // ven afectadas ni antes ni ahora. Las que sí cambian son las que tienen ángulos
  // ESPECIALES, que son justamente las que se listan (ver _guardarFigura: sólo se
  // guardan los ≠90 y ≠0).
  // LAS YA GUARDADAS NO SE TOCAN DESDE ACÁ (no hay acceso a la base). Las que
  // quedaron escritas con la convención del 14-ago se reconocen porque su
  // `angulos[k]` es el SUPLEMENTARIO del vértice del k-ésimo doblez especial de su
  // `geometria.tramos`; para ésas manda igual `geometria` (figura_puntos
  // ::tramosDeFigura prioriza los tramos dibujados sobre la lista de ángulos), así
  // que el DIBUJO sale bien y lo que queda desalineado es sólo el número facturado.
  //
  // `geometria.tramos[i].giro` SIGUE SIENDO EL RECORRIDO y no se toca: es la
  // convención del trazado (ver la cabecera del archivo y _cadena2D en el modelador).
  // La traducción entre las dos vive en esta única función.
  function _verticeDesdeGiro(giro) { return 180 - (Number(giro) || 0); }

  // ---- CODO REDONDEADO EN EL VÉRTICE (fillet) ----
  // Un fierro doblado NO tiene esquinas en punta: tiene un codo con radio. Mientras el
  // trazo era una línea de 3 px daba lo mismo, pero al subirlo a 5–14 px (19-ago) cada
  // vértice quedó como un pico de flecha y el usuario lo dijo derecho: «no parecen barras
  // reales… debiera tener las curvas como corresponde». La referencia es la vista de
  // sección del Template Editor, que dibuja el SÓLIDO 3D con toros tangentes en los
  // dobleces (motor_geom.analizarBarra). Acá se hace la MISMA construcción en 2D.
  //
  // EL RADIO (6-oct): EN UNA BARRA REAL ES EL DE NORMA, EN CENTÍMETROS, ESCALADO COMO LA
  // FIGURA. Es la receta con que el Modelador 3D arregló el estribo (figura_puntos
  // ::radioEjeCm, motor_geom::radioDobladoNorma): 2φ interno + φ/2 hasta φ16, 3.5φ + φ/2
  // sobre φ16, en cm, y el codo se achica con la figura como en el fierro de verdad. Hasta
  // acá el radio salía del TRAZO (R = k·sw, lo que sigue abajo), y como el trazo tiene
  // PISO (2.5–4.5 px en cualquier tamaño), el codo NO se achicaba con la figura: en Bar
  // Manager M un estribo 25×45 φ8 se dibuja a ~1.2 px/cm, su codo de norma mide 2.4 px y
  // el del trazo medía 6.25 —casi tres veces el real—, con el tope del 20% mordiendo cada
  // lado por los dos extremos (60% recto). El usuario lo vio en el estribo: «la esquina no
  // queda como esquina, cada lado se recoge». Con el radio real el codo cabe casi siempre y
  // el tope pasa al 0.49 del motor 3D (el límite duro de que dos codos no se pisen). Y si
  // el radio real no llega al píxel, no hay codo: queda el vértice con su linejoin redondo,
  // que es lo que se ve en un estribo chico de verdad.
  //
  // SIN φ O SIN CENTÍMETROS (catálogo, galería, previews, lienzo) sigue R = k·TRAZO:
  //   · La norma (NCh 204 / ACI 318, ver motor_geom.radioDobladoNorma) dice radio INTERNO
  //     2φ hasta φ16 y 3.5φ sobre φ16; el radio del EJE —que es lo que dibuja una línea
  //     de un solo trazo— suma medio diámetro: 2.5φ y 4φ.
  //   · `swTrazo` ES el diámetro dibujado (_grosorTrazo). Así que R = 2.5·sw da el codo de
  //     norma AUTOMÁTICAMENTE en el único caso en que el motor dibuja el φ real (cuando el
  //     grosor físico φ·scale gana al piso: R = 2.5·φ·scale, el radio de norma escalado).
  //   · Y en todos los demás casos —catálogo, galería, previews, y las barras donde manda
  //     el piso— sigue siendo coherente CON LO QUE SE VE: el codo mide siempre lo mismo
  //     respecto del fierro que dobla. Fijarlo en cm ahí daría el efecto contrario: una U
  //     de 20+300+20 cm con φ12 en Bar Manager M se dibuja a 0.233 px/cm, así que el radio
  //     de norma (2.5 × 1.2 cm) mediría 0.70 px bajo un trazo de 5.57 px — el codo quedaría
  //     ENTERO dentro del grosor, invisible, o sea la punta de siempre.
  //   · En el catálogo NO hay diámetro (los puntos están en unidades de grilla): se usa el
  //     2.5 de las φ ≤ 16 mm, que son 4 de los 10 diámetros en uso y los más frecuentes.
  var FIL_K = 2.5;          // R del eje / diámetro, φ ≤ 16 mm (2φ interno + φ/2)
  var FIL_K_GRANDE = 4;     // idem φ > 16 mm (3.5φ interno + φ/2)
  var FIL_UMBRAL_MM = 16;   // el mismo corte que NORMA.limiteDiametroCm del modelador
  // TOPE DE LA TANGENCIA, como fracción del lado más corto que llega al vértice.
  // Dos trabajos, un número:
  //   1. QUE DOS CODOS NO SE PISEN. Cada vértice se lleva como mucho esta fracción del
  //      lado que comparte con el vecino, así que entre los dos nunca pasan del 40%.
  //      (El motor 3D usa 0.49 para lo mismo — es el límite duro de no solaparse.)
  //   2. QUE LA FIGURA SIGA SIENDO ESA FIGURA. Acá manda un problema que el 3D no tiene:
  //      el trazo NO se achica con el render (tiene piso de 5.0–5.5 px en cualquier
  //      tamaño), así que en la miniatura de 90×72 el fierro dibujado es 2.2 veces más
  //      gordo respecto de la figura que en el preview de 210×140 (medido trazo/lado mayor
  //      sobre las 63: mediana 2.18×, máximo 2.64×). MEDIDO sobre las 63 figuras del
  //      catálogo × los 10 encuadres vivos: con el tope en 0.49 la miniatura se deformaba
  //      —un 104A quedaba de "squircle", con el codo comiéndose el 29% de cada lado
  //      (13.75 px de 48), y un 106A quedaba mancha— y había 62 renders con lados comidos
  //      enteros: 57 en Bar Manager S (recuadro útil de 30×12 px), con tramos rectos de
  //      0.13 a 0.34 px, y 5 en M, con 0.47 px. Con 0.20: CERO tramos comidos, el más corto
  //      de todo el barrido pasa a 4.23 px, y todo lado conserva ≥ 60% recto.
  //      Dónde entra el tope: en la miniatura, en 174 de los 199 codos (la figura es chica
  //      y el trazo no); en el preview sólo en 46, y 38 de esos son PUNTAS AGUDAS — un
  //      vértice de 45° pide una tangencia de 2.41·R contra 1.00·R de uno de 90°. Los 8
  //      restantes son dobleces de 90° sobre lados de 36–43 px (104R, 104S, 105L, 105N,
  //      105Q): lados cortos de verdad, que es justo lo que el tope está para atender.
  // NO se baja el radio "por si acaso": el 0.20 sólo entra donde el codo de norma no
  // cabe, y cuando entra se BAJA EL RADIO manteniendo la tangencia (ver _codoVertice),
  // que es lo que hace la máquina cuando le piden doblar un lado corto.
  var FIL_TMAX = 0.20;
  // El tope cuando el radio es el REAL: el del motor 3D (motor_geom.analizarBarra). Con el
  // radio de norma en cm el codo cabe casi siempre; el 0.20 estaba calibrado para el codo
  // del trazo, que no se achica con la figura.
  var FIL_TMAX_REAL = 0.49;

  // ¿La barra es REAL? Puntos en cm (`metrico`) y φ conocido: la misma puerta que el grosor.
  function _esReal(diamMM, metrico) { return !!metrico && Number(diamMM) > 0; }

  // `scale` = px por cm del encuadre. Con barra real, R = k·φ·scale (el radio de norma
  // escalado); si no, R = k·sw (el codo del trazo, ver arriba).
  function _radioDoblado(sw, diamMM, metrico, scale) {
    var k = (metrico && Number(diamMM) > FIL_UMBRAL_MM) ? FIL_K_GRANDE : FIL_K;
    if (_esReal(diamMM, metrico) && scale > 0) return k * (Number(diamMM) / 10) * scale;
    return k * sw;
  }
  function _topeTangencia(diamMM, metrico) { return _esReal(diamMM, metrico) ? FIL_TMAX_REAL : FIL_TMAX; }

  // Codo tangente en el vértice p1 entre p0→p1 y p1→p2. Devuelve {T1,T2,R,sweep} o null.
  // MISMA construcción que motor_geom.analizarBarra (el 3D que dibuja la vista de sección
  // del Template Editor), incluido el capeo: `ang` es el GIRO del doblez (0 = seguir recto),
  // la tangencia vale t = R·tan(ang/2) y no puede pasar de FIL_TMAX del lado más corto.
  // Cuando no cabe se BAJA EL RADIO manteniendo la tangencia (t = tMax → R = t/tan(ang/2)):
  // el codo queda más cerrado —que es justo lo que pasa en la máquina cuando le piden doblar
  // un lado corto— y NUNCA se recorta la pata, así que la figura no pierde largo de fierro.
  function _codoVertice(p0, p1, p2, R, tmaxFrac) {
    var u1 = _dirUnitaria(p0, p1), u2 = _dirUnitaria(p1, p2);
    if (!(R > 0) || !(u1.l > 0) || !(u2.l > 0)) return null;
    var cosA = Math.max(-1, Math.min(1, u1.x * u2.x + u1.y * u2.y));
    var ang = Math.acos(cosA);                       // giro del doblez (rad)
    // Colineal (no hay doblez) y VUELTA EN U (giro ≈ 180°, o sea vértice ≈ 0°): en la U
    // la tangente tiende a infinito y el codo degenera; se deja el vértice como está —
    // el linejoin redondo lo cierra— en vez de inventar una curva que no cabe.
    if (ang < 0.02 || ang > Math.PI - 0.02) return null;
    var tg = _tangenciaCapeada(R, ang, (tmaxFrac || FIL_TMAX) * Math.min(u1.l, u2.l));
    var t = tg.t;
    // Sub-píxel: un codo de menos de 0.4 px no se distingue de la punta ni del redondeo
    // que el propio stroke-linejoin ya hace, y sólo alarga el `d`. Se deja el vértice.
    // (El codo más chico que sobrevive en todo el catálogo mide 0.58 px, y es en el
    // recuadro de 30×12 px de Bar Manager S.)
    if (!(tg.R > 0.4) || !(t > 0.4)) return null;
    // Sentido del arco: el eje Y del SVG crece HACIA ABAJO, así que un producto cruz
    // positivo es un giro horario en pantalla, que es el sweep-flag 1 del comando A.
    var cruz = u1.x * u2.y - u1.y * u2.x;
    return { T1: { x: p1.x - u1.x * t, y: p1.y - u1.y * t },
             T2: { x: p1.x + u2.x * t, y: p1.y + u2.y * t },
             R: tg.R, sweep: cruz > 0 ? 1 : 0 };
  }
  // Dirección unitaria de a→b y su largo `l`.
  function _dirUnitaria(a, b) {
    var dx = b.x - a.x, dy = b.y - a.y, l = Math.sqrt(dx * dx + dy * dy);
    return { x: dx / l, y: dy / l, l: l };
  }
  // t = R·tan(ang/2); si pasa del tope, se baja el radio manteniendo la tangencia.
  function _tangenciaCapeada(R, ang, tMax) {
    var t = R * Math.tan(ang / 2);
    if (t > tMax) { t = tMax; R = t / Math.tan(ang / 2); }
    return { t: t, R: R };
  }

  // Redondeo a 2 decimales sin ceros de relleno (los puntos crudos del path se siguen
  // emitiendo tal cual: sin codos, el `d` sale byte a byte igual que antes).
  function _n2(v) { return String(Math.round(v * 100) / 100); }

  // ¿El segmento s es recto? (todo lo que no es 'arco').
  function _segRecto(tipos, s) { return (((tipos && tipos[s]) || 'recto') !== 'arco'); }

  // codos[i] = codo en el vértice i (sólo entre dos tramos rectos).
  function _codosIntermedios(pts, tipos, rFil, tmaxFrac) {
    var n = pts.length, codos = [], i;
    for (i = 0; i < n; i++) codos.push(null);
    if (!(rFil > 0)) return codos;
    for (i = 1; i < n - 1; i++) {
      if (_segRecto(tipos, i - 1) && _segRecto(tipos, i)) codos[i] = _codoVertice(pts[i - 1], pts[i], pts[i + 1], rFil, tmaxFrac);
    }
    return codos;
  }

  // FIGURA CERRADA (estribo, marco): el punto final vuelve al inicial, así que ese
  // "extremo" es en realidad un vértice más. Sin esto un estribo salía con 3 codos
  // redondos y el cuarto en punta — el más visible, porque es donde arranca el path.
  function _codoCierre(pts, tipos, rFil, tmaxFrac) {
    var n = pts.length;
    if (rFil > 0 && n >= 4 && _segRecto(tipos, n - 2) && _segRecto(tipos, 0) && _extremosJuntos(pts[0], pts[n - 1])) {
      return _codoVertice(pts[n - 2], pts[0], pts[1], rFil, tmaxFrac);
    }
    return null;
  }
  function _extremosJuntos(a, b) { return Math.abs(a.x - b.x) < 0.01 && Math.abs(a.y - b.y) < 0.01; }

  // Codo que remata el segmento que llega al vértice i (el del cierre en el último).
  function _codoEn(c, i) { return c.codos[i] || (i === c.n - 1 ? c.cierre : null); }

  // Un segmento del path (el que llega al punto i) más el codo del vértice i, si lo hay.
  function _segmentoPath(pts, i, c) {
    var tipo = (c.tipos && c.tipos[i - 1]) || 'recto';
    // 3D: si hay puntos proyectados del arco, dibujarlo como polyline (fiel al 3D).
    var arcPts = c.arcosTx && c.arcosTx[i - 1];
    var d;
    if (tipo === 'arco' && arcPts && arcPts.length > 1) d = _polilineaArco(arcPts);
    else if (tipo === 'arco') d = _arcoDeclarado(pts[i - 1], pts[i], i - 1, c);
    else d = _rectoHastaCodo(pts[i], _codoEn(c, i));
    var cd = _codoEn(c, i);
    if (cd) d += ' A ' + _n2(cd.R) + ' ' + _n2(cd.R) + ' 0 0 ' + cd.sweep + ' ' + _n2(cd.T2.x) + ' ' + _n2(cd.T2.y);
    return d;
  }
  function _polilineaArco(arcPts) {
    var d = '';
    for (var j = 1; j < arcPts.length; j++) {
      d += ' L ' + arcPts[j].x.toFixed(1) + ' ' + arcPts[j].y.toFixed(1);
    }
    return d;
  }
  function _arcoDeclarado(a, b, k, c) {
    var cuerda = Math.sqrt((b.x - a.x) * (b.x - a.x) + (b.y - a.y) * (b.y - a.y)) || 1;
    var r = (c.radios && c.radios[k]) ? c.radios[k] : cuerda * 0.75;
    r = Math.max(r, cuerda / 2 + 0.5);
    // sweep 0/1 define hacia qué lado curva (invertible por el usuario).
    var sw = (c.sweeps && c.sweeps[k] != null) ? c.sweeps[k] : 1;
    return ' A ' + r.toFixed(1) + ' ' + r.toFixed(1) + ' 0 0 ' + sw + ' ' + b.x + ' ' + b.y;
  }
  // El tramo recto termina en la TANGENCIA del codo que viene (o en el vértice,
  // si ese vértice no lleva codo). El fierro no se acorta: lo que el tramo deja
  // de recorrer recto lo recorre el arco.
  function _rectoHastaCodo(p, co) {
    return ' L ' + (co ? _n2(co.T1.x) + ' ' + _n2(co.T1.y) : p.x + ' ' + p.y);
  }

  // Construye el atributo `d` de un <path> desde puntos, usando L (línea) para
  // segmentos rectos y A (arco) para curvos. tipos/radios son paralelos a los
  // segmentos (índice = i-1 para el segmento entre punto i-1 e i).
  // `rFil` = radio del codo de doblado (mismas unidades que pts). 0 / ausente = vértices
  // en punta, como antes. `tmaxFrac` = tope de la tangencia como fracción del lado más
  // corto (sin él, FIL_TMAX). Los codos SÓLO se meten entre dos tramos RECTOS: donde ya hay
  // un arco declarado, la curva ES el doblez (mismo criterio que `sinFilletEnArcos` del
  // motor 3D, que tampoco le mete un toro a un vértice que ya viene de un arco).
  function _pathDesdePuntos(pts, tipos, radios, sweeps, arcosTx, rFil, tmaxFrac) {
    if (!pts || pts.length < 1) return '';
    var n = pts.length;
    var c = { n: n, tipos: tipos, radios: radios, sweeps: sweeps, arcosTx: arcosTx,
              codos: _codosIntermedios(pts, tipos, rFil, tmaxFrac),
              cierre: _codoCierre(pts, tipos, rFil, tmaxFrac) };
    var d = 'M ' + (c.cierre ? _n2(c.cierre.T2.x) + ' ' + _n2(c.cierre.T2.y) : pts[0].x + ' ' + pts[0].y);
    for (var i = 1; i < n; i++) d += _segmentoPath(pts, i, c);
    return d;
  }

  // NÚCLEO COMÚN de las 4 cotas de un arco. Trabaja en UN plano 2D (los puntos a,b
  // están en ese plano) y devuelve las cotas como puntos 2D del MISMO plano:
  //   { desarrollo:[...], radio:[m,rp], horiz:[a,b], vert:[mv,gv] }.
  // Lo usan: el editor 2D (plano = lienzo, se dibuja directo) y el 3D (plano = plano
  // del arco; luego cada punto se proyecta con _iso). Misma geometría, cero duplicación.
  //   horiz = recta entre los 2 nodos; vert = sagita (medio cuerda→guata) al costado;
  //   desarrollo = curva paralela al arco con offset; radio = medio cuerda→arco a 45°.
  function _calcCotasArco(ax, ay, bx, by, radio, sweep) {
    var cuerdaLen = Math.sqrt((bx-ax)*(bx-ax)+(by-ay)*(by-ay)) || 1;
    var r = Math.max(radio || cuerdaLen*0.75, cuerdaLen/2 + 0.5);
    var mx = (ax+bx)/2, my = (ay+by)/2;
    var hh = Math.sqrt(Math.max(0, r*r - (cuerdaLen/2)*(cuerdaLen/2)));
    var ux = (bx-ax)/cuerdaLen, uy = (by-ay)/cuerdaLen, nx = -uy, ny = ux;
    var s = (sweep ? 1 : -1);
    var cx = mx + nx*hh*s, cy = my + ny*hh*s;            // centro del arco
    var a0 = Math.atan2(ay - cy, ax - cx);
    var a1 = Math.atan2(by - cy, bx - cx);
    var da = a1 - a0; while (da > Math.PI) da -= 2*Math.PI; while (da < -Math.PI) da += 2*Math.PI;
    var angMed = a0 + da/2;
    var gx = cx + r*Math.cos(angMed), gy = cy + r*Math.sin(angMed);   // guata
    // radio inclinado ~45° (para distinguirlo de la vertical).
    var incl = Math.min(Math.PI/4, Math.abs(da)/2 * 0.85) * (da >= 0 ? 1 : -1);
    var angRad = angMed + incl;
    var rpx = cx + r*Math.cos(angRad), rpy = cy + r*Math.sin(angRad);
    // desarrollo: curva del arco empujada a r+offArco.
    var offArco = Math.max(6, r*0.14), rOff = r + offArco;
    var N = 24, desarrollo = [];
    for (var k = 0; k <= N; k++) {
      var t = a0 + da * (k / N);
      desarrollo.push({ x: cx + rOff*Math.cos(t), y: cy + rOff*Math.sin(t) });
    }
    // vert: sagita (medio cuerda→guata) desplazada al costado a lo largo de la cuerda.
    var lat = cuerdaLen * 0.5 + offArco;
    return {
      desarrollo: desarrollo,
      radio:  [ { x: mx, y: my }, { x: rpx, y: rpy } ],
      horiz:  [ { x: ax, y: ay }, { x: bx, y: by } ],
      vert:   [ { x: mx + ux*lat, y: my + uy*lat }, { x: gx + ux*lat, y: gy + uy*lat } ]
    };
  }

  // Cotas de arco para una figura 2D (plano = lienzo): recorre los segmentos arco y
  // devuelve un array de cotas ya en coords de los puntos 2D (mismo espacio que pts).
  // Formato idéntico al cotas_arco_iso del 3D → se dibuja con la misma función.
  function _cotasArco2dDesde(pts, tipos, radios, sweeps) {
    var res = [];
    for (var i = 1; i < pts.length; i++) {
      if ((tipos && tipos[i-1]) !== 'arco') continue;
      var a = pts[i-1], b = pts[i];
      // Sweep INVERTIDO: las cotas se calculan en coords originales (Y arriba) y luego
      // se aplican con tx (que invierte Y para pantalla). Esa inversión de Y espeja el
      // sentido de curvatura respecto al arco del path SVG (comando 'A', en coords de
      // pantalla). Invertir el sweep compensa → la cota comba al MISMO lado que el arco.
      var sw = (sweeps && sweeps[i-1] != null) ? sweeps[i-1] : 1;
      res.push(_calcCotasArco(a.x, a.y, b.x, b.y, (radios && radios[i-1]) || 0, sw ? 0 : 1));
    }
    return res;
  }

  // Dibuja las 4 cotas de un arco a partir de sus PUNTOS YA EN EL ESPACIO DESTINO.
  // 2D: coords del lienzo (tx identidad). 3D: puntos proyectados con _iso (tx mapea al
  // render). `seg` = { desarrollo:[...], radio:[m,rp], horiz:[a,b], vert:[mv,gv] }.
  // `mkEnd`: el id de la punta de flecha del SVG donde se dibuja (ver _seqFlecha); sin él,
  // la del lienzo del Diseñador.
  function _dibujarCotasArcoProyectadas(seg, tx, mkEnd) {
    var urlFlecha = 'url(#' + (mkEnd || 'disArrowEnd') + ')';
    var col = '#888', ar = '#1565c0', out = '';
    function linea(par, color, dash, marker) {
      if (!par || par.length < 2) return '';
      var p1 = tx(par[0]), p2 = tx(par[1]);
      return '<line x1="'+p1.x.toFixed(1)+'" y1="'+p1.y.toFixed(1)+'" x2="'+p2.x.toFixed(1)+'" y2="'+p2.y.toFixed(1)+'" stroke="'+color+'" stroke-width="0.8"'+(dash?' stroke-dasharray="3,2"':'')+(marker?' marker-end="' + urlFlecha + '"':'')+'/>';
    }
    // DESARROLLO del arco: curva (polyline) paralela al arco, con offset. NO recta.
    if (seg.desarrollo && seg.desarrollo.length > 1) {
      var d = seg.desarrollo.map(function(p, i) { var q = tx(p); return (i ? 'L' : 'M') + q.x.toFixed(1) + ',' + q.y.toFixed(1); }).join(' ');
      out += '<path d="' + d + '" fill="none" stroke="' + ar + '" stroke-width="0.9"/>';
    }
    out += linea(seg.radio, ar, false, true);      // radio: flecha azul al arco
    out += linea(seg.horiz, col, false, false);    // proy. horizontal
    out += linea(seg.vert, col, false, false);     // proy. vertical
    return out;
  }

  // Estado del editor.
  var _puntos = [];              // vértices clickeados en el lienzo {x,y} (coord lienzo)
  var _labels = [];              // letra asignada a cada LADO (segmento). editable.
  var _figurasCat = [];          // catálogo (para galería/edición/homologación)
  var _hoverPt = null;           // punto de previsualización bajo el cursor (con snap)
  var _dibujando = true;         // ¿rubber band activo? false = figura terminada
  var _editando = null;          // código de figura que se está EDITANDO (o null = nueva)
  // A1-A3: por cada SEGMENTO (entre punto i-1 e i) si es 'recto' o 'arco', y su
  // radio (px, para arcos). Paralelos a los tramos (índice de segmento = i-1).
  var _tiposSeg = [];            // ['recto'|'arco', ...] por segmento
  var _radiosSeg = [];           // radio en px por segmento (solo arcos)
  var _sweepsSeg = [];           // 0/1 por segmento arco: hacia qué lado curva
  var _segSel = -1;              // segmento seleccionado (para ajustar su radio)
  var _modoTrazo = 'recto';      // 'recto' | 'arco' — tipo del PRÓXIMO segmento
  // A5: etiquetas MANUALES (para figuras raras). Modo aparte; las simples siguen
  // con el etiquetado automático. Cada etiqueta: {tipo:'medida'|'letra'|'angulo', texto, x, y}.
  var _modoEtiquetas = false;
  var _etiquetas = [];

  // MODO ETIQUETA-MANDA (Tanda B): con Etiquetas ON, los PARÁMETROS REALES de la
  // figura (lados/ángulos que alimentan las planillas) los definen las etiquetas
  // MANUALES de letra/ángulo, no los tramos automáticos del dibujo. Las etiquetas
  // de cota/radio/diámetro/arco son decorativas (no parámetros).
  // Devuelve { parciales:[...], angulos:[...] } derivados de _etiquetas (registro).
  function _parametrosDeEtiquetas() {
    return REG().parametros(_etiquetas);
  }

  // El próximo segmento que se dibuje será recto o arco.
  global.disenadorSetTrazo = function(t) { _modoTrazo = (t === 'arco') ? 'arco' : 'recto'; };

  // Ajusta el radio del segmento seleccionado (slider).
  global.disenadorSetRadio = function(v) {
    var r = Number(v) || 80;
    var val = document.getElementById('disRadioVal'); if (val) val.textContent = r;
    if (_segSel >= 0) { _radiosSeg[_segSel] = r; _redibujarLienzo(); _redibujarPanel(); }
  };

  // Invierte hacia qué lado curva el arco seleccionado (sweep 0↔1).
  global.disenadorInvertirCurva = function() {
    if (_segSel >= 0 && _tiposSeg[_segSel] === 'arco') {
      _sweepsSeg[_segSel] = _sweepsSeg[_segSel] ? 0 : 1;
      _redibujarLienzo();
      _redibujarPanel();   // actualiza el PREVIEW con la nueva dirección de curva
    }
  };

  // ---- A5: EDITOR DE ETIQUETAS MANUALES (toggle; para figuras raras) ----
  global.disenadorToggleEtiquetas = function() {
    // Al APAGAR con etiquetas dibujadas: avisar. NO se borran (solo cambia el modo
    // de visualización: al apagar se vuelve a mostrar el etiquetado automático).
    if (_modoEtiquetas && _etiquetas.length) {
      if (!confirm('Vas a salir del modo etiquetas.\n\nTus etiquetas se CONSERVAN (no se borran), pero el panel volverá a mostrar los lados automáticos del dibujo hasta que vuelvas a activar Etiquetas.\n\n¿Continuar?')) return;
    }
    _modoEtiquetas = !_modoEtiquetas;
    // Al activar etiquetas, la figura se da por TERMINADA (no más rubber band de
    // dibujo). Si estaba dibujando, se cierra el trazo.
    if (_modoEtiquetas) { _dibujando = false; _hoverPt = null; _cotaInicio = null; _cotaHover = null; _actualizarBotonTerminar(); disenadorSetEtTipo(_etTipoActual); }
    _pintarModoEtiquetas(_modoEtiquetas);
    _redibujarLienzo();
    _redibujarPanel();   // el panel cambia de fuente (tramos ↔ etiquetas) según el modo
  };
  // Botón "Etiquetas" y su barra según el modo (ON = teal con la barra visible).
  function _pintarModoEtiquetas(on) {
    var btn = document.getElementById('disBtnEtiquetas');
    if (btn) {
      btn.textContent = on ? '🏷️ Etiquetas: ON' : '🏷️ Etiquetas';
      btn.style.background = on ? '#00695c' : '#fff';
      btn.style.color = on ? '#fff' : '#00695c';
    }
    var bar = document.getElementById('disEtiquetasBar');
    if (bar) bar.style.display = on ? 'flex' : 'none';
  }

  // ---- ETIQUETADO 3D (sobre el SVG isométrico VECTORIAL, no sobre una foto) ----
  // El 3D pasa la GEOMETRÍA iso (puntos proyectados + tramos). Se cargan al lienzo
  // 2D como una figura normal, y se etiqueta encima con TODO el sistema 2D (registro,
  // click, drag, tipos) — idéntico al 2D, pero la figura es la proyección iso del 3D.
  // Las etiquetas se guardan con la figura 3D (via disenador3dEtiquetasGet).
  global.disenadorEntrarEtiquetado3D = function(geoIso, etiquetasPrevias) {
    _fondoImagen = null;   // ya NO es foto: es el SVG vectorial de la figura iso
    // Cargar los puntos iso al lienzo (centrar + escalar a la grilla, como al editar).
    _puntos = []; _tiposSeg = []; _radiosSeg = []; _sweepsSeg = []; _labels = [];
    _arcosIso3d = null; _cotasArcoIso3d = null;
    if (geoIso && geoIso.puntos && geoIso.puntos.length >= 2) _cargarIsoAlLienzo(geoIso);
    _etiquetas = (etiquetasPrevias || []).slice();
    _modoEtiquetas = true; _dibujando = false; _etiquetando3dActivo = true;
    _cotaInicio = null; _cotaHover = null; _segSel = -1;
    _pintarModoEtiquetas(true);
    disenadorSetEtTipo(_etTipoActual);   // resalta el botón de tipo + indicador de próxima
    _redibujarLienzo();
    _redibujarPanel();
  };
  // Escalar/centrar los puntos iso al lienzo (misma idea que disenadorEditar).
  function _cargarIsoAlLienzo(geoIso) {
    // El bbox debe incluir TODO lo que se dibuja (nodos + arco proyectado + cotas),
    // no solo los nodos; si no, el arco/cotas se salen del lienzo al escalar. Mismo
    // criterio que el bbox del preview (svgDesdePuntos).
    var c = { minX: Infinity, minY: Infinity, maxX: -Infinity, maxY: -Infinity };
    geoIso.puntos.forEach(function(p) { _acumCaja(c, p.x, p.y); });
    if (geoIso.arcos_iso) { Object.keys(geoIso.arcos_iso).forEach(function(k){ (geoIso.arcos_iso[k]||[]).forEach(function(p) { _acumCaja(c, p.x, p.y); }); }); }
    _acumCotasArcoCaja(c, geoIso.cotas_arco_iso || []);
    var bw = Math.max(1, c.maxX - c.minX), bh = Math.max(1, c.maxY - c.minY);
    // MISMA fórmula de encuadre que svgDesdePuntos, escalando el pad del preview
    // (pad 18 sobre 140 de alto) al tamaño del lienzo → mismo encuadre relativo, así
    // la figura NO salta al pasar a Etiquetas ON (hereda el encuadre del preview).
    var pad = 18 * (CH / 140);
    var sc = Math.min((CW - 2*pad) / bw, (CH - 2*pad) / bh);
    var offX = (CW - bw*sc) / 2, offY = (CH - bh*sc) / 2;   // centrado (idéntico al preview)
    // Misma transformación (proyección iso → lienzo) para puntos, arcos y cotas, para
    // que el arco (guata) y las cotas 3D queden EXACTAS, sin reconstruir con 'A'.
    function alLienzo(p){ return { x: offX+(p.x-c.minX)*sc, y: CH-(offY+(p.y-c.minY)*sc) }; }
    _puntos = geoIso.puntos.map(function(p){ var q=alLienzo(p); return { x: Math.round(q.x), y: Math.round(q.y) }; });
    (geoIso.tramos||[]).forEach(function(t,i){ _labels[i]=t.lado; _tiposSeg[i]=t.tipo||'recto'; _radiosSeg[i]=t.radio||0; _sweepsSeg[i]=t.sweep!=null?t.sweep:1; });
    // Arcos proyectados → lienzo (polyline fiel, evita guata invertida).
    _arcosIso3d = _arcosProyectados(geoIso.arcos_iso, alLienzo);
    // Cotas del arco → lienzo (para no perderlas al etiquetar).
    if (geoIso.cotas_arco_iso) {
      _cotasArcoIso3d = geoIso.cotas_arco_iso.map(function(seg){
        return {
          desarrollo: (seg.desarrollo||[]).map(alLienzo),
          radio: (seg.radio||[]).map(alLienzo),
          horiz: (seg.horiz||[]).map(alLienzo),
          vert: (seg.vert||[]).map(alLienzo)
        };
      });
    }
  }
  // Bandera: estamos etiquetando una figura 3D (sobre su SVG iso en el lienzo 2D).
  var _etiquetando3dActivo = false;
  // Devuelve las etiquetas colocadas (para guardarlas con la figura 3D).
  global.disenador3dEtiquetasGet = function() { return _etiquetando3dActivo ? _etiquetas.slice() : []; };
  // Sale del etiquetado 3D (vuelve el lienzo 2D a su estado normal).
  global.disenadorSalirEtiquetado3D = function() {
    _etiquetando3dActivo = false; _fondoImagen = null; _etiquetas = []; _modoEtiquetas = false;
    _puntos = []; _tiposSeg = []; _radiosSeg = []; _sweepsSeg = []; _labels = [];
    _arcosIso3d = null; _cotasArcoIso3d = null;
    _cotaInicio = null; _cotaHover = null;
    var bar = document.getElementById('disEtiquetasBar');
    if (bar) bar.style.display = 'none';
    var btn = document.getElementById('disBtnEtiquetas');
    if (btn) { btn.textContent = '🏷️ Etiquetas'; btn.style.background = '#fff'; btn.style.color = '#00695c'; }
  };
  global.disenadorEnModoImagen = function() { return _etiquetando3dActivo; };

  // Con "Etiquetas ON", el click en el lienzo coloca DIRECTO una etiqueta del tipo
  // seleccionado (sin botón "Colocar"). La cota necesita 2 clicks: _cotaInicio
  // guarda el primero mientras espera el segundo.
  var _cotaInicio = null;

  global.disenadorLimpiarEtiquetas = function() {
    if (_etiquetas.length && !confirm('¿Borrar TODAS las etiquetas?')) return;
    _etiquetas = []; _cotaInicio = null; _cotaHover = null; _actualizarProximaEtiqueta(); _redibujarLienzo(); _redibujarPanel();
  };
  // Deshacer la ÚLTIMA etiqueta (no borrar todo).
  global.disenadorDeshacerEtiqueta = function() {
    if (_cotaInicio) { _cotaInicio = null; _cotaHover = null; _redibujarLienzo(); return; }  // cancela cota a medias
    if (_etiquetas.length) { _etiquetas.pop(); _actualizarProximaEtiqueta(); _redibujarLienzo(); _redibujarPanel(); }
  };

  // Tipo de etiqueta a colocar: 3 botones (letra/ángulo/diámetro). arco/radio/cota son
  // automáticos → no van como botón. Compartido por 2D y 3D (misma barra).
  var _etTipoActual = 'letra';
  var _ET_TIPOS = ['letra', 'angulo', 'diametro'];
  var _ET_LETRAS = ['A','B','C','D','E','F','G','H','I','R'];
  var _ET_ANGULOS = ['α1','α2','α3','α4'];
  // Valor ELEGIDO en el desplegable (qué letra/ángulo se colocará al próximo click).
  // El avance automático lo mueve solo, pero el usuario puede reelegir (incl. repetir
  // una letra ya usada → simetría; parametros() la deduplica, no suma parámetro).
  var _etLetraSel = 'A';
  var _etAnguloSel = 'α1';

  // Selecciona el tipo de etiqueta a colocar y resalta su botón.
  global.disenadorSetEtTipo = function(tipo) {
    if (_ET_TIPOS.indexOf(tipo) === -1) return;
    _etTipoActual = tipo;
    _cotaInicio = null; _cotaHover = null;   // cambiar de tipo cancela la cota en curso
    _ET_TIPOS.forEach(function(t) {
      var b = document.getElementById('disEtBtn_' + t);
      if (b) { b.style.background = (t === tipo) ? '#00695c' : '#fff'; b.style.color = (t === tipo) ? '#fff' : '#00695c'; }
    });
    _refrescarSelectsEtiqueta();
    _redibujarLienzo();
  };
  // El usuario elige manualmente una letra/ángulo del desplegable.
  global.disenadorSetEtLetra = function(v) { _etLetraSel = v; _etTipoActual = 'letra'; disenadorSetEtTipo('letra'); };
  global.disenadorSetEtAngulo = function(v) { _etAnguloSel = v; _etTipoActual = 'angulo'; disenadorSetEtTipo('angulo'); };

  // Próxima letra/ángulo LIBRE (no usada aún), para el avance automático. '' si no hay.
  function _proximaLetra() {
    var usadas = _etiquetas.filter(function(e){ return e.tipo === 'letra'; }).map(function(e){ return e.texto; });
    for (var i = 0; i < _ET_LETRAS.length; i++) if (usadas.indexOf(_ET_LETRAS[i]) === -1) return _ET_LETRAS[i];
    return '';
  }
  function _proximoAngulo() {
    var usados = _etiquetas.filter(function(e){ return e.tipo === 'angulo'; }).map(function(e){ return e.texto; });
    for (var i = 0; i < _ET_ANGULOS.length; i++) if (usados.indexOf(_ET_ANGULOS[i]) === -1) return _ET_ANGULOS[i];
    return '';
  }
  // Rellena/actualiza los desplegables. TODAS las opciones quedan disponibles (se
  // puede reelegir/repetir); la seleccionada refleja el valor actual. Las ya usadas
  // se marcan con • para orientar sin bloquear (repetir = simetría intencional).
  function _refrescarSelectsEtiqueta() {
    var usadasL = _etiquetas.filter(function(e){ return e.tipo === 'letra'; }).map(function(e){ return e.texto; });
    var usadasA = _etiquetas.filter(function(e){ return e.tipo === 'angulo'; }).map(function(e){ return e.texto; });
    var selL = document.getElementById('disEtSelLetra');
    if (selL) {
      selL.innerHTML = _ET_LETRAS.map(function(l){ return '<option value="'+l+'"'+(l===_etLetraSel?' selected':'')+'>'+l+(usadasL.indexOf(l)!==-1?' •':'')+'</option>'; }).join('');
    }
    var selA = document.getElementById('disEtSelAngulo');
    if (selA) {
      selA.innerHTML = _ET_ANGULOS.map(function(a){ return '<option value="'+a+'"'+(a===_etAnguloSel?' selected':'')+'>'+a+(usadasA.indexOf(a)!==-1?' •':'')+'</option>'; }).join('');
    }
  }
  // Alias para los sitios que llamaban a la versión anterior (entrar a etiquetas, etc.).
  function _actualizarProximaEtiqueta() { _refrescarSelectsEtiqueta(); }

  // Reset del avance automático: la selección de letra/ángulo vuelve al inicio (A/α1).
  // Se llama al empezar una figura NUEVA (2D o 3D) y al limpiar, para que las letras
  // no queden "avanzadas" de una figura anterior.
  function _resetSeleccionEtiqueta() {
    _etLetraSel = 'A'; _etAnguloSel = 'α1'; _etTipoActual = 'letra';
    _refrescarSelectsEtiqueta();
  }
  // Expuesto para que el editor 3D resetee la selección al limpiar su dibujo.
  global.disenadorResetSeleccionEtiqueta = _resetSeleccionEtiqueta;

  // Muestra/oculta el slider de radio según haya un segmento arco seleccionado.
  function _actualizarSliderRadio() {
    var wrap = document.getElementById('disRadioWrap');
    var esArco = _segSel >= 0 && _tiposSeg[_segSel] === 'arco';
    if (wrap) wrap.style.display = esArco ? 'inline-flex' : 'none';
    if (esArco) {
      var sl = document.getElementById('disRadioSlider'), val = document.getElementById('disRadioVal');
      var r = _radiosSeg[_segSel] || 80;
      if (sl) sl.value = r; if (val) val.textContent = Math.round(r);
    }
  }

  function disenadorInit(figuras) {
    if (figuras) _figurasCat = figuras;
    var res = document.getElementById('disenadorResumen');
    if (res) {
      var conGeom = _figurasCat.filter(function(f) { return f.geometria && f.geometria.tramos && f.geometria.tramos.length; }).length;
      res.textContent = conGeom + ' de ' + _figurasCat.length + ' figuras con render';
    }
    _redibujarLienzo();
    _redibujarPanel();
    _redibujarGaleria();
    // Las RETIRADAS viven en su propia lista (GET aparte): se piden acá para que la
    // sección esté al abrir el Diseñador, no sólo después de guardar o borrar algo.
    _recargarObsoletas();
    _actualizarBandaEditando();   // muestra "Nueva figura" / "Editando X" según estado
  }

  // Termina el dibujo: apaga el rubber band (deja de proponer el próximo lado).
  global.disenadorTerminar = function() {
    _dibujando = false;
    _hoverPt = null;
    _redibujarLienzo();
    _actualizarBotonTerminar();
  };

  function _actualizarBotonTerminar() {
    var b = document.getElementById('disenadorBtnTerminar');
    if (b) b.style.display = (_dibujando && _puntos.length >= 2) ? '' : 'none';
    var r = document.getElementById('disenadorBtnRetomar');
    if (r) r.style.display = (!_dibujando && _puntos.length >= 1) ? '' : 'none';
  }

  // Retoma el dibujo (vuelve a activar el rubber band para agregar más lados).
  global.disenadorRetomar = function() {
    _dibujando = true;
    _redibujarLienzo();
    _actualizarBotonTerminar();
  };

  // ---- Snap: pega un punto a la grilla y fuerza ángulo limpio desde el previo ----
  function _snap(x, y) {
    if (_puntos.length === 0) {
      // Primer punto: solo a la grilla.
      return { x: Math.round(x / GRID) * GRID, y: Math.round(y / GRID) * GRID };
    }
    // Puntos siguientes: ángulo limpio respecto al último punto + largo a la grilla.
    var last = _puntos[_puntos.length - 1];
    var dx = x - last.x, dy = y - last.y;
    var dist = Math.sqrt(dx * dx + dy * dy);
    // Si el cursor está casi encima del último punto, aún así proponer un tramo
    // hacia la derecha (nunca colapsar → el click SIEMPRE engancha un lado).
    var ang = (dist < GRID / 2) ? 0 : Math.atan2(dy, dx) * 180 / Math.PI;
    var angSnap = Math.round(ang / SNAP_ANG) * SNAP_ANG;    // ángulo limpio
    // Largo a la grilla, mínimo 1 GRID (avance garantizado).
    var distSnap = Math.max(GRID, Math.round(dist / GRID) * GRID);
    var rad = angSnap * Math.PI / 180;
    return { x: last.x + distSnap * Math.cos(rad), y: last.y + distSnap * Math.sin(rad) };
  }

  // ---- Puntos del lienzo → geometría (tramos con lado + giro + sentido) ----
  // Deriva, por cada segmento, el ángulo de doblez respecto al anterior.
  function _puntosAGeometria() {
    var tramos = [];
    for (var i = 1; i < _puntos.length; i++) tramos.push(_tramoDelLienzo(i));
    // 5M.8.6: guardar los PUNTOS reales (normalizados, Y hacia arriba) → render
    // WYSIWYG. + tipos/radios de segmento (A1) para reproducir las curvas.
    var p0 = _puntos[0] || { x: 0, y: 0 };
    var puntos = _puntos.map(function(p) { return { x: p.x - p0.x, y: -(p.y - p0.y) }; });
    // Etiquetas manuales normalizadas al origen p0 (el registro sabe la forma de
    // cada tipo: arco=seg/lado, línea=x1..y2, texto=x/y).
    var etiquetas = _etiquetas.map(function(e) { return REG().normalizar(e, p0); });
    // etiquetas_manda: la figura usa las etiquetas MANUALES como parámetros → al
    // renderizarla (galería/catálogo) NO se dibujan letras/ángulos automáticos.
    var etMandaFlag = REG().tieneParametros(_etiquetas);
    return { dim: '2D', tramos: tramos, puntos: puntos,
             tipos_seg: _tiposSeg.slice(), radios_seg: _radiosSeg.slice(),
             sweeps_seg: _sweepsSeg.slice(), etiquetas: etiquetas,
             etiquetas_manda: etMandaFlag };
  }
  // Tramo del segmento i-1 → i del lienzo: lado, giro respecto al anterior y su curva.
  function _tramoDelLienzo(i) {
    var lado = _labels[i - 1] || LETRAS[i - 1] || ('L' + i);
    var tipo = _tiposSeg[i - 1] || 'recto';
    var radio = (tipo === 'arco') ? (_radiosSeg[i - 1] || 0) : 0;
    var sweep = (tipo === 'arco') ? (_sweepsSeg[i - 1] != null ? _sweepsSeg[i - 1] : 1) : null;
    var g = (i === 1) ? { giro: 0, sentido: null } : _giroEnLienzo(_puntos[i - 2], _puntos[i - 1], _puntos[i]);
    return { lado: lado, giro: g.giro, sentido: g.sentido, tipo: tipo, radio: radio, sweep: sweep };
  }
  // Giro (grados enteros) y sentido del doblez en p1, en coords del lienzo (Y abajo).
  function _giroEnLienzo(p0v, p1v, p2v) {
    var a1 = Math.atan2(p1v.y - p0v.y, p1v.x - p0v.x);
    var a2 = Math.atan2(p2v.y - p1v.y, p2v.x - p1v.x);
    var d = (a2 - a1) * 180 / Math.PI;
    while (d > 180) d -= 360; while (d < -180) d += 360;
    return { giro: Math.abs(Math.round(d)), sentido: (d < 0) ? 'izq' : 'der' };   // pantalla: horario = der
  }

  // ---- Longitudes de cada lado desde los puntos del lienzo (en px de grilla) ----
  function _largos() {
    var out = {};
    for (var i = 1; i < _puntos.length; i++) {
      var lado = _labels[i - 1] || LETRAS[i - 1];
      var dx = _puntos[i].x - _puntos[i - 1].x, dy = _puntos[i].y - _puntos[i - 1].y;
      out[lado] = Math.round(Math.sqrt(dx * dx + dy * dy) / GRID);   // en unidades de grilla
    }
    return out;
  }

  // ---- Etiquetas de ángulo por vértice interno (α1, α2… solo para especiales) ----
  // Convención aSa: un doblez de 90° NO cuenta como α (queda implícito). Solo los
  // ángulos ≠90 reciben número α, en orden. Devuelve { indicePunto: {texto, esAlfa} }
  // donde indicePunto es la posición del vértice en _puntos (1..n-1).
  function _etiquetasAngulos() {
    var out = {};
    var nAlfa = 0;
    for (var i = 1; i < _puntos.length - 1; i++) {   // vértices internos
      // Si el segmento entrante (i) o saliente (i+1) es un ARCO, la curva ES el
      // doblez → ese vértice NO genera ángulo α (evita los 45° falsos).
      if (_tiposSeg[i - 1] === 'arco' || _tiposSeg[i] === 'arco') continue;
      var p0 = _puntos[i - 1], p1 = _puntos[i], p2 = _puntos[i + 1];
      var a1 = Math.atan2(p1.y - p0.y, p1.x - p0.x);
      var a2 = Math.atan2(p2.y - p1.y, p2.x - p1.x);
      var d = (a2 - a1) * 180 / Math.PI;
      while (d > 180) d -= 360; while (d < -180) d += 360;
      var giro = Math.abs(Math.round(d));
      if (giro === 0) continue;                       // sin doblez → nada
      if (giro === 90) {
        out[i] = { texto: '90°', esAlfa: false };     // implícito, no es α
      } else {
        nAlfa++;
        out[i] = { texto: 'α' + nAlfa, esAlfa: true }; // solo el nombre, sin el valor
      }
    }
    return out;
  }

  var CW = 420, CH = 320;   // dimensiones del lienzo
  var _svgCreado = false;
  // MODO IMAGEN DE FONDO (etiquetado 3D): cuando el 3D activa el etiquetado, pone
  // aquí el snapshot 2D de la barra. El lienzo lo dibuja como fondo (en vez de la
  // figura de puntos) y las etiquetas se colocan encima, reutilizando TODO el
  // sistema 2D (registro, click, drag, tipos). null = modo normal 2D.
  var _fondoImagen = null;
  // Etiquetado 3D: puntos del arco proyectados y cotas automáticas (ya en coords de
  // lienzo). Se dibujan igual que en el preview → el arco NO se reconstruye con 'A'
  // (evita guata invertida) y las cotas automáticas NO se pierden. null en modo 2D.
  var _arcosIso3d = null;
  var _cotasArcoIso3d = null;

  // Crea el SVG del lienzo UNA sola vez (grilla + rect capturador de eventos + una
  // capa <g> dinámica). Los listeners van con addEventListener sobre el SVG, que
  // NO se recrea → el click nunca cae sobre un nodo destruido (causa del bug).
  function _crearLienzo() {
    var wrap = document.getElementById('disenadorLienzo');
    if (!wrap) return;
    var s = '<svg id="disenadorSvgCanvas" xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="' + CW + '" height="' + CH + '" ' +
      'style="background:#fff; border-radius:6px; cursor:crosshair; touch-action:none; max-width:100%;">';
    // Flechas de acotación (radio/diámetro), estilo CAD.
    s += '<defs>' +
      '<marker id="disArrowEnd" markerWidth="9" markerHeight="9" refX="7" refY="3" orient="auto"><path d="M0,0 L7,3 L0,6 Z" fill="#1565c0"/></marker>' +
      '<marker id="disArrowStart" markerWidth="9" markerHeight="9" refX="0" refY="3" orient="auto"><path d="M7,0 L0,3 L7,6 Z" fill="#1565c0"/></marker>' +
      '</defs>';
    // Grilla (estática).
    for (var gx = 0; gx <= CW; gx += GRID) s += '<line x1="' + gx + '" y1="0" x2="' + gx + '" y2="' + CH + '" stroke="#eee" stroke-width="1"/>';
    for (var gy = 0; gy <= CH; gy += GRID) s += '<line x1="0" y1="' + gy + '" x2="' + CW + '" y2="' + gy + '" stroke="#eee" stroke-width="1"/>';
    // Rect transparente que captura mouse en toda el área.
    s += '<rect x="0" y="0" width="' + CW + '" height="' + CH + '" fill="transparent"/>';
    // Capa dinámica (polilínea, preview, vértices, etiquetas).
    s += '<g id="disenadorCapa"></g>';
    s += '</svg>';
    wrap.innerHTML = s;
    var svg = document.getElementById('disenadorSvgCanvas');
    if (svg) {
      svg.addEventListener('mousemove', global.disenadorHover);
      svg.addEventListener('mouseleave', global.disenadorHoverOut);
      svg.addEventListener('click', global.disenadorClick);
      // A6: arrastre de nodos. mousedown sobre un vértice inicia el drag.
      svg.addEventListener('mousedown', _dragStart);
      svg.addEventListener('mousemove', _dragMove);
      window.addEventListener('mouseup', _dragEnd);
    }
    _svgCreado = true;
  }

  // ---- A6: DRAG de nodos y etiquetas (arrastrar para reposicionar) ----
  var _dragIdx = -1;      // índice del vértice que se arrastra (-1 = ninguno)
  var _dragEtiq = -1;     // índice de la etiqueta manual que se arrastra (-1 = ninguna)
  var _dragMovido = false; // ¿hubo movimiento? (para suprimir el click posterior)
  function _dragStart(ev) {
    var t = ev.target; if (!t || !t.getAttribute) return;
    if (t.getAttribute('data-etiq') != null) {        // etiqueta manual
      var ei = parseInt(t.getAttribute('data-etiq'), 10);
      var et = _etiquetas[ei];
      // La cota de arco no se arrastra: un click sobre ella INVIERTE la guata.
      if (et && REG().esArco(et.tipo)) {
        et.lado = (et.lado || 1) * -1;
        _suprimirClick = true; setTimeout(function(){ _suprimirClick = false; }, 0);
        ev.preventDefault(); _redibujarLienzo(); return;
      }
      _dragEtiq = ei; _dragMovido = false; ev.preventDefault(); return;
    }
    if (t.getAttribute('data-nodo') != null) {        // vértice
      _dragIdx = parseInt(t.getAttribute('data-nodo'), 10); _dragMovido = false; ev.preventDefault();
    }
  }
  function _dragMove(ev) {
    var c = _coord(ev); if (!c) return;
    if (_dragEtiq >= 0 && _etiquetas[_dragEtiq]) {    // mover etiqueta (libre, sin snap)
      var et = _etiquetas[_dragEtiq];
      if (!REG().esArrastrable(et.tipo)) { return; }   // ej. cota de arco: enganchada, no se arrastra
      if (REG().esLinea(et.tipo)) {
        // Trasladar la línea completa (mantener su largo/ángulo). Ancla: punto medio.
        if (et._offx == null) { et._offx = c.x - (et.x1+et.x2)/2; et._offy = c.y - (et.y1+et.y2)/2; }
        var cx = c.x - et._offx, cy = c.y - et._offy;
        var hx = (et.x2-et.x1)/2, hy = (et.y2-et.y1)/2;
        et.x1 = cx-hx; et.y1 = cy-hy; et.x2 = cx+hx; et.y2 = cy+hy;
      } else { et.x = c.x; et.y = c.y; }
      _dragMovido = true; _redibujarLienzo(); return;
    }
    if (_dragIdx < 0) return;
    var p = { x: Math.round(c.x / GRID) * GRID, y: Math.round(c.y / GRID) * GRID };  // vértice snapea a grilla
    _puntos[_dragIdx] = p;
    _dragMovido = true;
    _redibujarLienzo();
    _redibujarPanel();
  }
  function _dragEnd() {
    if (_dragIdx < 0 && _dragEtiq < 0) return;
    // Limpiar el offset temporal de arrastre de cotas.
    _etiquetas.forEach(function(e){ delete e._offx; delete e._offy; });
    _dragIdx = -1; _dragEtiq = -1;
    _redibujarLienzo();
    _redibujarPanel();
    if (_dragMovido) { _suprimirClick = true; setTimeout(function(){ _suprimirClick = false; }, 0); }
  }
  var _suprimirClick = false;

  // Índice del segmento CURVO (i-1→i, tipo 'arco') cuyo punto medio esté más cerca
  // del click `pt` (coords de lienzo). -1 si no hay arcos o el click está lejos.
  function _arcoCercaDe(pt) {
    var mejor = -1, dmin = Infinity;
    for (var i = 1; i < _puntos.length; i++) {
      if (_tiposSeg[i - 1] !== 'arco') continue;
      var mx = (_puntos[i-1].x + _puntos[i].x) / 2, my = (_puntos[i-1].y + _puntos[i].y) / 2;
      var d = (mx - pt.x) * (mx - pt.x) + (my - pt.y) * (my - pt.y);
      if (d < dmin) { dmin = d; mejor = i - 1; }   // guardamos índice de SEGMENTO
    }
    // Aceptar solo si el click está razonablemente cerca del arco (< 60px del medio).
    return (mejor >= 0 && dmin < 60 * 60) ? mejor : -1;
  }

  // (El dibujo de la cota de arco vive ahora en EtiquetasRegistro.dibujarArco —
  // arco concéntrico al de la barra; un solo lugar para lienzo y render.)

  // Redibuja SOLO la capa dinámica (no toca el SVG raíz ni la grilla ni el rect
  // de eventos). Así un mousemove no destruye el nodo sobre el que caerá el click.
  function _redibujarLienzo() {
    if (!_svgCreado || !document.getElementById('disenadorSvgCanvas')) _crearLienzo();
    var capa = document.getElementById('disenadorCapa');
    if (!capa) return;
    var s = _svgTrazoLienzo() + _svgCotasArcoLienzo() + _svgRubberDibujo() + _svgNodosLienzo();
    // Etiquetas AUTOMÁTICAS (lado + ángulo). Se OCULTAN en modo etiquetas manuales
    // (el usuario toma control total de las etiquetas para figuras raras).
    if (!_modoEtiquetas) s += _svgLetrasLienzo() + _svgAngulosLienzo();
    // Etiquetas MANUALES (siempre visibles): arrastrables (data-etiq).
    _etiquetas.forEach(function(e, k) { s += _svgEtiqueta(e, k); });
    // Rubber band de la cota/radio/diámetro en curso (tras el 1er click).
    if (_modoEtiquetas && _cotaInicio && _cotaHover) s += _svgRubberCota();
    capa.innerHTML = s;
  }
  function _svgTrazoLienzo() {
    if (_puntos.length < 2) return '';
    // En etiquetado 3D, dibujar el arco con sus puntos proyectados (polyline fiel al
    // 3D), no reconstruido con 'A' (que invertía la guata). _arcosIso3d es null en 2D.
    // El lienzo dibuja el codo con el MISMO radio que el preview (6.875 px = 2.5 × el
    // nominal): si acá los vértices fueran en punta, la figura cambiaría de forma al
    // pasar del lienzo al preview. No queda idéntica —el preview reescala la figura al
    // recuadro y el lienzo no, así que en un cuadrado de 80 px de lienzo el codo se lleva
    // el 8.6% del lado— pero el doblez se ve doblez en los dos.
    // Los nodos arrastrables se siguen pintando encima, así que el vértice real se ve
    // igual aunque el trazo lo esquive. La punta va `butt` como en el render: es el
    // MISMO fierro, y con el trazo fino un domo en la punta se notaba contra el nodo.
    return '<path d="' + _pathDesdePuntos(_puntos, _tiposSeg, _radiosSeg, _sweepsSeg, _arcosIso3d, _radioDoblado(SW_NOMINAL)) + '" fill="none" stroke="#00695c" stroke-width="' + SW_NOMINAL + '" stroke-linejoin="round" stroke-linecap="butt"/>';
  }
  function _identidad(p) { return p; }
  function _svgCotasArcoLienzo() {
    var s = '';
    // Cotas automáticas del arco (3D): ya están en coords de lienzo → tx identidad.
    if (_cotasArcoIso3d) {
      _cotasArcoIso3d.forEach(function(seg){ s += _dibujarCotasArcoProyectadas(seg, _identidad); });
      return s;
    }
    // Cotas automáticas del arco en el LIENZO 2D (mientras se dibuja). _puntos ya están
    // en coords de pantalla (Y abajo, igual que el path 'A'), SIN tx posterior → se usa
    // el sweep DIRECTO (no invertido como en el preview, que sí aplica tx). Así el
    // desarrollo/cotas comban al MISMO lado que el arco del lienzo.
    for (var ai = 1; ai < _puntos.length; ai++) {
      if (_tiposSeg[ai-1] !== 'arco') continue;
      var pa = _puntos[ai-1], pb = _puntos[ai];
      var segC = _calcCotasArco(pa.x, pa.y, pb.x, pb.y, _radiosSeg[ai-1] || 0, (_sweepsSeg[ai-1] != null ? _sweepsSeg[ai-1] : 1));
      s += _dibujarCotasArcoProyectadas(segC, _identidad);
    }
    return s;
  }
  // Rubber band del próximo lado (del último punto al cursor), mientras se dibuja.
  function _svgRubberDibujo() {
    if (!(_dibujando && _puntos.length >= 1 && _hoverPt)) return '';
    var lp = _puntos[_puntos.length - 1];
    return '<line x1="' + lp.x + '" y1="' + lp.y + '" x2="' + _hoverPt.x + '" y2="' + _hoverPt.y + '" stroke="#4db6ac" stroke-width="2" stroke-dasharray="5,4"/>' +
      '<circle cx="' + _hoverPt.x + '" cy="' + _hoverPt.y + '" r="4" fill="#4db6ac" opacity="0.6"/>';
  }
  function _svgNodosLienzo() {
    var s = '';
    _puntos.forEach(function(p, i) {
      var isEnd = (i === 0 || i === _puntos.length - 1);
      // data-nodo + área de captura grande (r 8 transparente) para arrastrar fácil.
      s += '<circle cx="' + p.x + '" cy="' + p.y + '" r="9" fill="transparent" data-nodo="' + i + '" style="cursor:move;"/>';
      s += '<circle cx="' + p.x + '" cy="' + p.y + '" r="' + (isEnd ? 5 : 4) + '" fill="' + (isEnd ? '#004d40' : '#00897b') + '" data-nodo="' + i + '" style="cursor:move;"/>';
    });
    return s;
  }
  function _svgLetrasLienzo() {
    var s = '';
    for (var i = 1; i < _puntos.length; i++) {
      var a = _puntos[i - 1], b = _puntos[i];
      var mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2;
      var lbl = _labels[i - 1] || LETRAS[i - 1];
      var vx = b.x - a.x, vy = b.y - a.y;
      var len = Math.sqrt(vx * vx + vy * vy) || 1;
      var off = 15;
      var lx = mx - (vy / len) * off, ly = my + (vx / len) * off;
      s += '<circle cx="' + lx.toFixed(1) + '" cy="' + ly.toFixed(1) + '" r="9" fill="#fff" opacity="0.85"/>';
      s += '<text x="' + lx.toFixed(1) + '" y="' + (ly + 4).toFixed(1) + '" text-anchor="middle" fill="#00695c" font-size="13" font-weight="700">' + lbl + '</text>';
    }
    return s;
  }
  function _svgAngulosLienzo() {
    var s = '';
    var angs = _etiquetasAngulos();
    Object.keys(angs).forEach(function(idx) {
      idx = Number(idx);
      var info = angs[idx];
      var color = info.esAlfa ? '#c62828' : '#999';
      var lp = _puntoBisectriz(_puntos[idx - 1], _puntos[idx], _puntos[idx + 1], 20);
      s += '<text x="' + lp.x.toFixed(1) + '" y="' + (lp.y + 4).toFixed(1) + '" text-anchor="middle" fill="' + color + '" font-size="12" font-weight="700">' + info.texto + '</text>';
    });
    return s;
  }

  // SVG de una etiqueta manual (interactiva). La forma la decide el registro. Se
  // usa en el lienzo 2D normal Y en el etiquetado 3D (que ahora tiene puntos reales
  // de la proyección iso, así que la cota de arco SÍ tiene curva base).
  function _svgEtiqueta(e, k) {
    if (REG().esArco(e.tipo)) {
      if (e.seg == null || !_puntos[e.seg + 1]) return '';
      var a = _puntos[e.seg], b = _puntos[e.seg + 1];
      return REG().dibujarArco(a, b, _radiosSeg[e.seg], _sweepsSeg[e.seg], e.lado, 12, { interactivo: true, idx: k });
    }
    if (REG().esLinea(e.tipo)) {
      var p1 = { x: e.x1, y: e.y1 }, p2 = { x: e.x2, y: e.y2 };
      return (e.tipo === 'cota')
        ? REG().dibujarCota(p1, p2, { interactivo: true, idx: k })
        : REG().dibujarRadioDiam(e.tipo, p1, p2, { interactivo: true, idx: k });
    }
    return REG().dibujarTexto(e.tipo, e.texto, { x: e.x, y: e.y }, { interactivo: true, idx: k });
  }
  function _svgRubberCota() {
    var rbCol = (_cotaInicio.tipo === 'radio' || _cotaInicio.tipo === 'diametro') ? '#1565c0' : '#4db6ac';
    return '<line x1="' + _cotaInicio.x + '" y1="' + _cotaInicio.y + '" x2="' + _cotaHover.x + '" y2="' + _cotaHover.y + '" stroke="' + rbCol + '" stroke-width="1.5" stroke-dasharray="5,4"/>' +
      '<circle cx="' + _cotaInicio.x + '" cy="' + _cotaInicio.y + '" r="3" fill="' + rbCol + '"/>';
  }

  // Capa SVG de etiquetas 3D (coords del lienzo 420x320) escalada a un overlay w×h,
  // para superponer sobre el snapshot en galería/preview. Sin cota de arco (no hay
  // curva base sobre la imagen). Devuelve un <svg> absoluto o '' si no hay etiquetas.
  var _svgEtiqSeq = 0;   // contador para IDs de marker únicos por instancia
  function _svgEtiquetasEscaladas(etiquetas, w, h) {
    if (!etiquetas || !etiquetas.length) return '';
    // El overlay usa viewBox CWxCH (420x320) reducido a wxh (ej. 90x72). Ese factor
    // achica TODO, incluido el texto → letras minúsculas. Compensamos agrandando el
    // texto en el espacio del viewBox, para que al reducir quede legible.
    var fesc = CW / (w || CW);        // factor de reducción del overlay
    var fs = Math.max(13, Math.round(11 * fesc));   // texto agrandado en el viewBox
    var halo = Math.max(3, Math.round(fs * 0.28));
    var sw = Math.max(1, fesc * 0.7);
    // Solo las etiquetas de radio/diámetro usan flechas → solo entonces incluir los
    // markers. Además IDs ÚNICOS por instancia: varias miniaturas con el mismo id
    // colisionaban y algunos navegadores pintaban un marker huérfano en (0,0)
    // (la "mancha azul" en la esquina).
    var seq = (++_svgEtiqSeq);
    var mkEnd = 'disArrEnd' + seq, mkStart = 'disArrStart' + seq;
    var usaFlechas = false;
    var e = '';
    etiquetas.forEach(function(et) {
      if (REG().esArco(et.tipo)) return;   // no aplica sobre imagen
      if (REG().esLinea(et.tipo)) {
        var p1 = { x: et.x1, y: et.y1 }, p2 = { x: et.x2, y: et.y2 };
        if (et.tipo === 'cota') { e += REG().dibujarCota(p1, p2, { sw: sw }); }
        else { usaFlechas = true; e += REG().dibujarRadioDiam(et.tipo, p1, p2, { sw: sw, mkEnd: mkEnd, mkStart: mkStart }); }
      } else {
        e += REG().dibujarTexto(et.tipo, et.texto, { x: et.x, y: et.y }, { fs: fs, halo: halo, dy: fs * 0.32 });
      }
    });
    if (!e) return '';
    var defs = usaFlechas
      ? ('<defs><marker id="' + mkEnd + '" markerWidth="9" markerHeight="9" refX="7" refY="3" orient="auto"><path d="M0,0 L7,3 L0,6 Z" fill="#1565c0"/></marker>' +
         '<marker id="' + mkStart + '" markerWidth="9" markerHeight="9" refX="0" refY="3" orient="auto"><path d="M7,0 L0,3 L7,6 Z" fill="#1565c0"/></marker></defs>')
      : '';
    return '<svg viewBox="0 0 ' + CW + ' ' + CH + '" width="' + w + '" height="' + h + '" preserveAspectRatio="xMidYMid meet" ' +
      'style="position:absolute; top:0; left:0; width:' + w + 'px; height:' + h + 'px; pointer-events:none;">' +
      defs + e + '</svg>';
  }
  global.disenadorSvgEtiquetasEscaladas = _svgEtiquetasEscaladas;

  // ---- Coordenada del evento relativa al SVG ----
  function _coord(ev) {
    var svg = document.getElementById('disenadorSvgCanvas');
    if (!svg) return null;
    var r = svg.getBoundingClientRect();
    return { x: ev.clientX - r.left, y: ev.clientY - r.top };
  }

  global.disenadorHover = function(ev) {
    // En modo etiquetas con una cota iniciada: rubber band de la cota hasta el cursor.
    if (_modoEtiquetas) {
      if (_cotaInicio) { var cc = _coord(ev); if (cc) { _cotaHover = cc; _redibujarLienzo(); } }
      return;
    }
    if (!_dibujando) return;         // figura terminada → sin rubber band
    var c = _coord(ev); if (!c) return;
    _hoverPt = _snap(c.x, c.y);
    _redibujarLienzo();
  };
  var _cotaHover = null;
  global.disenadorHoverOut = function() { _hoverPt = null; _redibujarLienzo(); };

  global.disenadorClick = function(ev) {
    if (_suprimirClick) return;      // click que sigue a un drag → ignorar
    // Modo etiquetas: el click coloca DIRECTO una etiqueta del tipo seleccionado
    // (sin botón "Colocar"). Si el click cae sobre una etiqueta existente, no
    // coloca (deja arrastrarla).
    if (_modoEtiquetas) { _clickEnModoEtiquetas(ev); return; }
    _clickDibujo(ev);
  };
  // ¿El evento cayó sobre un elemento con el atributo `attr` (nodo o etiqueta)?
  function _clickSobre(ev, attr) {
    return !!(ev.target && ev.target.getAttribute && ev.target.getAttribute(attr) != null);
  }
  function _clickEnModoEtiquetas(ev) {
    if (_clickSobre(ev, 'data-etiq')) return;
    var cc = _coord(ev); if (!cc) return;
    var tipo = _etTipoActual || 'cota';
    if (REG().esArco(tipo)) _clickCotaArco(cc);
    else if (REG().esLinea(tipo)) _clickCotaLinea(cc, tipo);
    else _clickEtiquetaTexto(cc, tipo);
  }
  // Cota de ARCO: 1 click sobre un segmento CURVO → la cota sigue ese arco,
  // separada hacia afuera (offset). Se puede invertir la guata luego.
  function _clickCotaArco(cc) {
    var seg = _arcoCercaDe(cc);
    if (seg < 0) {
      if (typeof showToast === 'function') showToast('Haz click sobre un segmento CURVO de la figura para acotarlo.', 'info');
      return;
    }
    _etiquetas.push({ tipo: 'arco', seg: seg, lado: 1 });   // lado: 1/-1 = guata
    _redibujarLienzo(); _redibujarPanel();
  }
  // Cota/radio/diámetro = línea de 2 clicks (inicio y fin), sin botón previo.
  function _clickCotaLinea(cc, tipo) {
    if (!_cotaInicio) {
      _cotaInicio = { x: cc.x, y: cc.y, tipo: tipo };
      var msg = tipo === 'radio' ? 'Radio: click en el CENTRO del arco'
              : (tipo === 'diametro' ? 'Diámetro: click en el otro extremo' : 'Cota: ahora click en el punto FINAL');
      if (typeof showToast === 'function') showToast(msg, 'info');
      return;
    }
    _etiquetas.push({ tipo: _cotaInicio.tipo || 'cota', x1: _cotaInicio.x, y1: _cotaInicio.y, x2: cc.x, y2: cc.y });
    _cotaInicio = null; _cotaHover = null; _redibujarLienzo(); _redibujarPanel();
  }
  // Texto (letra/ángulo): 1 click; es PARÁMETRO en modo etiqueta-manda.
  // Coloca la letra/ángulo ELEGIDA en el desplegable (puede ser una repetida =
  // simetría; parametros() la deduplica). Luego AVANCE AUTOMÁTICO: mueve el
  // desplegable a la siguiente LIBRE, salvo que el usuario ya la haya reelegido.
  function _clickEtiquetaTexto(cc, tipo) {
    var texto = (tipo === 'letra') ? _etLetraSel : _etAnguloSel;
    _etiquetas.push({ tipo: tipo, texto: texto, x: cc.x, y: cc.y });
    // Avanzar la selección a la próxima libre (si queda).
    if (tipo === 'letra') { var nl = _proximaLetra(); if (nl) _etLetraSel = nl; }
    else { var na = _proximoAngulo(); if (na) _etAnguloSel = na; }
    _refrescarSelectsEtiqueta();   // refleja el • en las usadas y la nueva selección
    _redibujarLienzo(); _redibujarPanel();
  }
  // Modo dibujo: el click agrega un vértice (con snap) y su lado.
  function _clickDibujo(ev) {
    // Click sobre un nodo existente = seleccionar/arrastrar, no agregar punto.
    if (_clickSobre(ev, 'data-nodo')) return;
    if (!_dibujando) return;         // terminado → los clicks no agregan lados
    var c = _coord(ev); if (!c) return;
    var p = _snap(c.x, c.y);
    // Evitar duplicar el mismo punto.
    var last = _puntos[_puntos.length - 1];
    if (last && Math.abs(last.x - p.x) < 1 && Math.abs(last.y - p.y) < 1) return;
    _puntos.push(p);
    if (_puntos.length >= 2) _nuevoLado(p, last);
    _redibujarLienzo();
    _redibujarPanel();
    _actualizarBotonTerminar();
    _actualizarSliderRadio();
  }
  // Letra y tipo del segmento recién creado (last → p) según el modo de trazo.
  function _nuevoLado(p, last) {
    _labels[_puntos.length - 2] = LETRAS[_puntos.length - 2] || ('L' + (_puntos.length - 1));
    var segIdx = _puntos.length - 2;
    _tiposSeg[segIdx] = _modoTrazo;
    if (_modoTrazo === 'arco') {
      var cuerda = Math.sqrt((p.x - last.x) * (p.x - last.x) + (p.y - last.y) * (p.y - last.y));
      _radiosSeg[segIdx] = Math.round(cuerda * 0.75);   // radio inicial razonable
      _sweepsSeg[segIdx] = 1;                            // lado por defecto (invertible)
      _segSel = segIdx;                                  // seleccionarlo para el slider
    }
  }

  global.disenadorDeshacer = function() {
    if (_puntos.length === 0) return;
    _puntos.pop();
    _labels = _labels.slice(0, Math.max(0, _puntos.length - 1));
    _tiposSeg = _tiposSeg.slice(0, Math.max(0, _puntos.length - 1));
    _radiosSeg = _radiosSeg.slice(0, Math.max(0, _puntos.length - 1));
    _sweepsSeg = _sweepsSeg.slice(0, Math.max(0, _puntos.length - 1));
    _segSel = -1;
    _redibujarLienzo();
    _redibujarPanel();
    _actualizarSliderRadio();
  };

  // Limpiado real del lienzo 2D (sin confirmación). Reutilizado por el botón
  // Limpiar y por el cambio de vista 2D↔3D.
  function _limpiar2d() {
    _puntos = []; _labels = []; _hoverPt = null;
    _tiposSeg = []; _radiosSeg = []; _sweepsSeg = []; _segSel = -1;
    _etiquetas = []; _cotaInicio = null; _cotaHover = null;
    _modoEtiquetas = false;
    _dibujando = true; _editando = null;
    _resetSeleccionEtiqueta();   // letra/ángulo del desplegable vuelven a A / α1
    var nb = document.getElementById('disenadorNombre'); if (nb) nb.value = '';
    _redibujarLienzo();
    _redibujarPanel();
    _actualizarBotonTerminar();
    _actualizarSliderRadio();
  }
  global.disenadorLimpiar = function() {
    if (_puntos.length && !confirm('¿Borrar el dibujo actual?')) return;
    _limpiar2d();
    _actualizarBandaEditando();
  };

  // NUEVA FIGURA: limpia TODO (2D y 3D según la vista) y sale de "editando", para
  // empezar de cero. Funciona en ambas vistas (antes, al cargar una 3D no había
  // forma de vaciar). Pide confirmación si hay algo dibujado o se está editando.
  global.disenadorNuevaFigura = function() {
    var hay2d = _puntos.length >= 2;
    var hay3d = (typeof disenador3dEstado === 'function' && disenador3dEstado().nodos >= 2);
    if ((hay2d || hay3d || _editando) && !confirm('Se vaciará el editor para empezar de cero.\n\nSe descartará lo que no hayas guardado (esto NO borra las figuras del catálogo).\n\n¿Continuar?')) return;
    _limpiar2d();                                   // limpia el lienzo 2D
    if (typeof disenador3dLimpiarDibujo === 'function') disenador3dLimpiarDibujo();   // limpia el 3D
    if (typeof disenador3dSetEtiquetas === 'function') disenador3dSetEtiquetas([]);   // etiquetas 3D
    _editando = null;
    var nb = document.getElementById('disenadorNombre'); if (nb) nb.value = '';
    _actualizarBandaEditando();
  };

  // Alterna el indicador de estado: "● Nueva figura" (creando) vs "✏️ Editando X"
  // (editando una figura cargada). Se llama al cargar, guardar y crear nueva.
  function _actualizarBandaEditando() {
    // Solo la banda "Editando X" (naranja) al cargar una figura del catálogo. Al crear
    // nueva no se muestra nada (el indicador "Nueva figura" se eliminó por ruido visual).
    var editBanda = document.getElementById('disEditandoBanda');
    var nom = document.getElementById('disEditandoNombre');
    if (_editando) {
      if (editBanda) { editBanda.style.display = 'inline-flex'; if (nom) nom.textContent = _editando; }
    } else {
      if (editBanda) editBanda.style.display = 'none';
    }
  }
  global.disenadorActualizarBandaEditando = _actualizarBandaEditando;

  // Helpers para el switch de vista 2D↔3D (los usa disenador3d.js).
  global.disenador2dTieneFigura = function() { return _puntos.length >= 2; };
  global.disenador2dLimpiarSilencioso = function() { _limpiar2d(); };

  // Cambiar la LETRA asignada a un lado (requerimiento: reasignar A/B/C…).
  global.disenadorSetLetra = function(idx, valor) {
    valor = (valor || '').trim().toUpperCase();
    if (valor) _labels[idx] = valor;
    _redibujarLienzo();
    _redibujarPanel();
  };

  // ---- Panel lateral de PARÁMETROS en vivo (el resumen que gustó) ----
  function _redibujarPanel() {
    var cont = document.getElementById('disenadorPanel');
    if (!cont) return;
    if (_puntos.length < 2) {
      cont.innerHTML = '<div class="muted" style="font-size:12px;">Haz click en el lienzo para trazar el primer lado. Cada click agrega un lado; el ángulo se ajusta a 45/90/135°.</div>';
      disenadorActualizarPreview2d();   // sin figura → limpiar el preview (no dejar la anterior pegada)
      return;
    }
    // MODO ETIQUETA-MANDA: los parámetros son las etiquetas MANUALES, no los tramos.
    if (_modoEtiquetas) { _redibujarPanelEtiquetas(cont); return; }
    var geo = _puntosAGeometria();
    var largos = _largos();
    var ladosUsados = geo.tramos.map(function(t) { return t.lado; });
    // Ángulos de cada vértice, para el rótulo α del panel: el ÁNGULO DEL VÉRTICE,
    // que es lo que se GUARDA y lo que viaja a aSa (ver _verticeDesdeGiro). Tiene
    // que ser el MISMO número que el guardado: si el rótulo dijera 45 y la ficha
    // guardara 135, la pantalla estaría desmintiendo al archivo.
    // La tabla de al lado muestra el GIRO (el recorrido del doblado) y por eso su
    // encabezado dice "Giro prev.": son dos lecturas del mismo vértice y están
    // rotuladas distinto A PROPÓSITO — suman 180.
    var angulos = geo.tramos.filter(function(t, i) { return i > 0; }).map(function(t) { return _verticeDesdeGiro(t.giro); });

    var html = '<div style="font-weight:700; color:#00695c; margin-bottom:8px;">Parámetros de la figura</div>';
    html += '<table style="width:100%; font-size:12px; border-collapse:collapse;">';
    html += '<tr style="color:#666; text-align:left;"><th style="padding:2px 4px;">Lado</th><th style="padding:2px 4px;">Largo (grilla)</th><th style="padding:2px 4px;" title="Recorrido del doblado antes de trazar este lado. El ángulo del VÉRTICE (el que se guarda) es su suplementario: 180 − giro.">Giro prev.</th></tr>';
    geo.tramos.forEach(function(t, i) {
      html += '<tr style="border-top:1px solid #eee;">' +
        '<td style="padding:2px 4px;"><input value="' + t.lado + '" maxlength="2" onchange="disenadorSetLetra(' + i + ', this.value)" style="width:34px; font-weight:700; color:#00695c; text-align:center; font-size:12px;" /></td>' +
        '<td style="padding:2px 4px;">' + (largos[t.lado] || '—') + '</td>' +
        '<td style="padding:2px 4px;">' + (i === 0 ? '—' : (t.giro + '° ' + (t.sentido || ''))) + '</td>' +
        '</tr>';
    });
    html += '</table>';
    // Ángulos como α (solo especiales ≠90; los 90° son implícitos, convención aSa).
    // ESPECIALES leídos como VÉRTICE (18-ago): el implícito de esquina recta sigue
    // siendo 90 y el "sin doblez" ahora es 180 (vértice llano), no 0. Es el mismo
    // conjunto de dobleces que selecciona _guardarFigura filtrando por giro∉{0,90}:
    // los dos filtros tienen que elegir los MISMOS vértices y en el mismo orden, o
    // el α que se rotula en pantalla no sería el α que se guarda.
    var especiales = angulos.filter(function(v) { return v !== 90 && v !== 180; });
    var alfaTxt = especiales.length
      ? especiales.map(function(v, k) { return 'α' + (k + 1) + '=' + v + '°'; }).join(', ')
      : '— (todos 90° o rectos)';
    // Radio: hay curva → la figura tiene radio (o etiqueta R/radio/diámetro/arco).
    var hayRadio = _tiposSeg.some(function(t) { return t === 'arco'; }) || REG().parametros(_etiquetas).radio;
    html += '<div style="margin-top:8px; font-size:12px; color:#444;">' +
      '<div><b>Lados:</b> ' + ladosUsados.join(', ') + '</div>' +
      '<div><b>Ángulos α (≠90°):</b> ' + alfaTxt + '</div>' +
      '<div><b>Radio:</b> ' + (hayRadio ? 'Sí' : '—') + '</div>' +
      '<div><b>N° de lados:</b> ' + ladosUsados.length + '</div>' +
      (especiales.length > 4 ? '<div style="color:#c62828; margin-top:4px;">⚠ ' + especiales.length + ' ángulos especiales — el sistema soporta máx. 4 (α1-α4).</div>' : '') +
      '</div>';
    cont.innerHTML = html;
    disenadorActualizarPreview2d();
  }

  // Panel en MODO ETIQUETA-MANDA: los parámetros REALES son las etiquetas manuales.
  // MISMA tabla que el panel automático (Lado / Largo / Ángulo), orden alfabético.
  function _redibujarPanelEtiquetas(cont) {
    // Etiquetas de letra (lados) ordenadas alfabéticamente; a cada una le asociamos
    // el LARGO del tramo cuyo punto medio esté más cerca de la etiqueta (en grilla).
    var letras = _etiquetas.filter(function(e) { return e.tipo === 'letra' && e.texto !== 'R'; });
    letras.sort(function(a, b) { return String(a.texto).localeCompare(String(b.texto)); });
    var angs = _etiquetas.filter(function(e) { return e.tipo === 'angulo'; })
                         .map(function(e) { return e.texto; });

    var html = '<div style="font-weight:700; color:#00695c; margin-bottom:8px;">Parámetros de la figura 🏷️</div>';
    if (!letras.length && !angs.length) {
      html += '<div class="muted" style="font-size:12px;">Coloca etiquetas de <b>letra</b> (lados) y <b>ángulo</b> sobre la figura. Esas serán los parámetros reales que alimentan las planillas. Cota/arco/radio/diámetro son solo visuales.</div>';
      cont.innerHTML = html;
      disenadorActualizarPreview2d();
      return;
    }
    html += '<table style="width:100%; font-size:12px; border-collapse:collapse;">';
    html += '<tr style="color:#666; text-align:left;"><th style="padding:2px 4px;">Lado</th><th style="padding:2px 4px;">Largo (grilla)</th></tr>';
    letras.forEach(function(e) {
      html += '<tr style="border-top:1px solid #eee;">' +
        '<td style="padding:2px 4px; font-weight:700; color:#00695c; text-align:center;">' + String(e.texto).replace(/[<>&]/g, '') + '</td>' +
        '<td style="padding:2px 4px;">' + _largoCercaDe(e) + '</td>' +
        '</tr>';
    });
    html += '</table>';
    var p = REG().parametros(_etiquetas);
    html += '<div style="margin-top:8px; font-size:12px; color:#444;">' +
      '<div><b>Lados:</b> ' + letras.map(function(e){ return e.texto; }).join(', ') + '</div>' +
      '<div><b>Ángulos:</b> ' + (angs.length ? angs.join(', ') : '— (todos 90°/implícitos)') + '</div>' +
      '<div><b>Radio:</b> ' + (p.radio ? 'Sí' : '—') + '</div>' +
      '<div><b>N° de lados:</b> ' + letras.length + '</div>' +
      (angs.length > 4 ? '<div style="color:#c62828; margin-top:4px;">⚠ ' + angs.length + ' ángulos — el sistema soporta máx. 4 (α1-α4).</div>' : '') +
      '</div>';
    cont.innerHTML = html;
    // Preview: el lienzo tiene los puntos (2D o iso del 3D) + etiquetas → mismo motor.
    disenadorActualizarPreview2d();
  }

  // Largo (en grilla) del tramo dibujado cuyo punto medio esté más cerca de la
  // etiqueta `e` (en coords de lienzo). Devuelve '—' si no hay tramos.
  function _largoCercaDe(e) {
    if (_puntos.length < 2) return '—';
    var mejor = -1, dmin = Infinity;
    for (var i = 1; i < _puntos.length; i++) {
      var mx = (_puntos[i-1].x + _puntos[i].x) / 2, my = (_puntos[i-1].y + _puntos[i].y) / 2;
      var d = (mx - e.x) * (mx - e.x) + (my - e.y) * (my - e.y);
      if (d < dmin) { dmin = d; mejor = i; }
    }
    if (mejor < 0) return '—';
    var dx = _puntos[mejor].x - _puntos[mejor-1].x, dy = _puntos[mejor].y - _puntos[mejor-1].y;
    return Math.round(Math.sqrt(dx*dx + dy*dy) / GRID);
  }

  // Preview 2D: pone la figura como FONDO del preview (el módulo de etiquetas del
  // preview la muestra + permite etiquetar encima). Mismo motor de render.
  global.disenadorActualizarPreview2d = function() {
    var prev = document.getElementById('disPreview');
    if (!prev) return;
    if (_puntos.length < 2) { prev.innerHTML = '<span class="muted" style="font-size:11px;">Dibuja para ver el preview.</span>'; return; }
    // ETIQUETADO 3D: NO redibujar el preview como figura 2D (eso reconstruía el arco
    // con 'A' → guata invertida y cotas descoordinadas). El preview lo mantiene el
    // módulo 3D con su proyección iso + vista fijada + arcos_iso (idéntico al canvas).
    // Se le pide refrescar; si no está disponible, se deja el preview 3D como estaba.
    if (_etiquetando3dActivo) {
      if (typeof disenador3dRefrescarPreview === 'function') disenador3dRefrescarPreview();
      return;
    }
    try {
      var geo = _puntosAGeometria();
      // Render a tamaño de preview. En modo etiqueta-manda NO dibujar las letras/
      // ángulos automáticos (labels_auto:false): solo se ven las etiquetas manuales.
      prev.innerHTML = dibujarFigura(geo, null, { width: 210, height: 140, pad: 18, labels_auto: _modoEtiquetas ? false : undefined });
    } catch (e) { prev.innerHTML = '<span class="muted" style="font-size:11px;">Preview no disponible.</span>'; }
  };

  // ---- Guardar la figura dibujada (crear en el catálogo con nombre del usuario) ----
  global.disenadorGuardar = async function() {
    var nombre = ((document.getElementById('disenadorNombre') || {}).value || '').trim();
    if (!nombre) { alert('Ponle un nombre a la figura antes de guardar.'); return; }
    // Si estamos en modo 3D, guardar la figura 3D (nodos + snapshot).
    if (typeof disenador3dEstado === 'function' && disenador3dEstado().vista === '3D') {
      return _guardarFigura3d(nombre);
    }
    if (_puntos.length < 2) { alert('Dibuja al menos un lado (dos puntos) antes de guardar.'); return; }
    var geo = _puntosAGeometria();
    var par = _parametrosParaGuardar(geo);
    if (par.angulos.length > 4) {
      alert('Esta figura tiene ' + par.angulos.length + ' ángulos especiales (≠90°), pero el sistema soporta máximo 4 (α1-α4).\n\nAjusta la figura antes de guardar.');
      return;
    }
    var payload = { codigo: nombre, parciales: par.parciales, angulos: par.angulos, radio: par.radio, geometria: geo };
    // Endpoint de creación (se implementa en backend). Por ahora avisamos si no existe.
    await _postFiguraCatalogo(payload, function() { return _trasGuardar2d(nombre); }, 'Error al guardar la figura: ');
  };
  // Los parámetros salen de UNA sola fuente coherente (nunca se mezclan lados de un lado y
  // ángulos de otro → eso guardaba figuras inconsistentes, ej. 4 lados pero 0 ángulos, y sus
  // barras salían "inválidas"). Se usa el modo ETIQUETA-MANDA solo si el usuario etiquetó LADOS
  // a mano (pe.parciales); en ese caso mandan las etiquetas (lados+ángulos+radio, todo junto).
  // En cualquier otro caso, TODO sale de los tramos dibujados.
  function _parametrosParaGuardar(geo) {
    var pe = _parametrosDeEtiquetas();
    if (_modoEtiquetas && pe.parciales.length) {
      return { parciales: pe.parciales, angulos: pe.angulos, radio: pe.radio };
    }
    return {
      parciales: geo.tramos.map(function(t) { return t.lado; }).filter(function(L){ return L; }),
      // Sólo los ángulos ESPECIALES (≠90 y ≠0) van a `angulos` (el 90° es implícito,
      // convención aSa) — y van como ÁNGULO DEL VÉRTICE, la ÚNICA convención
      // (ver _verticeDesdeGiro). El FILTRO se hace sobre el `giro` del tramo porque
      // es donde vive el dato del trazado; el VALOR guardado es su suplementario.
      // Filtrar sobre el giro y sobre el vértice selecciona exactamente los mismos
      // dobleces (giro∉{0,90} ⟺ vértice∉{180,90}), así que el orden de esta lista
      // sigue siendo el mapa α1..α4 → vértice que lee el modelador
      // (figura_puntos._mapaAngDibujo replica exactamente este filtro).
      angulos: geo.tramos.filter(function(t) { return t.tipo !== 'arco' && t.giro !== 90 && t.giro !== 0; })
                         .map(function(t) { return _verticeDesdeGiro(t.giro); }),
      radio: false
    };
  }
  // Limpiar el lienzo y refrescar el catálogo/galería con lo recién guardado.
  async function _trasGuardar2d(nombre) {
    if (typeof showToast === 'function') showToast('Figura "' + nombre + '" guardada en el catálogo', 'success');
    _puntos = []; _labels = []; _hoverPt = null; _dibujando = true; _editando = null;
    _tiposSeg = []; _radiosSeg = []; _sweepsSeg = []; _segSel = -1; _etiquetas = [];
    var nb = document.getElementById('disenadorNombre'); if (nb) nb.value = '';
    _actualizarBandaEditando();
    await _recargarCatalogo();
    _redibujarLienzo(); _redibujarPanel(); _actualizarBotonTerminar();
  }

  // POST de una figura al catálogo (2D y 3D). Si el backend la acepta corre `alExito`;
  // si no, avisa con su detalle. Un error en cualquier punto (red o `alExito`) se
  // avisa con `prefijoError` + el mensaje.
  async function _postFiguraCatalogo(payload, alExito, prefijoError) {
    try {
      var res = await fetch(apiUrl('/figuras-catalogo'), {
        method: 'POST',
        headers: Object.assign({ 'Content-Type': 'application/json' }, (typeof authHeaders === 'function' ? authHeaders() : {})),
        body: JSON.stringify(payload)
      });
      if (res.ok) {
        await alExito();
      } else {
        var d = await res.json().catch(function() { return {}; });
        alert('No se pudo guardar: ' + (d.detail || res.status));
      }
    } catch (e) {
      alert(prefijoError + e.message);
    }
  }

  // Guardar una figura 3D (dim:"3D"). Reutiliza el mismo POST/catálogo del 2D.
  async function _guardarFigura3d(nombre) {
    if (typeof disenador3dGeometria !== 'function') { alert('Editor 3D no disponible.'); return; }
    var geo = disenador3dGeometria();
    if (!geo) { alert('Dibuja la figura 3D (al menos 2 nodos) antes de guardar.'); return; }
    var etiq3d = _etiquetas3dParaGuardar();
    if (etiq3d.length) geo.etiquetas = etiq3d;
    var par = _parametros3d(geo, etiq3d);
    if (par.angulos.length > 4) {
      alert('Esta figura tiene ' + par.angulos.length + ' ángulos, pero el sistema soporta máximo 4 (α1-α4).'); return;
    }
    var payload = { codigo: nombre, parciales: par.parciales, angulos: par.angulos, radio: par.radio, geometria: geo };
    await _postFiguraCatalogo(payload, function() { return _trasGuardar3d(nombre); }, 'Error al guardar la figura 3D: ');
  }
  // Etiquetas colocadas sobre el snapshot 2D → van con la geometría y definen los
  // parámetros REALES (modo etiqueta-manda, igual que el 2D). Si el usuario guarda
  // AÚN en modo etiquetado (sin cerrarlo), las etiquetas están en el lienzo actual
  // (disenador3dEtiquetasGet las lee de ahí); si ya cerró, están en _etiquetas3d
  // (disenador3dEtiquetas). Tomar las del lienzo si están disponibles.
  function _etiquetas3dParaGuardar() {
    if (typeof disenadorEnModoImagen === 'function' && disenadorEnModoImagen() && typeof disenador3dEtiquetasGet === 'function') {
      return disenador3dEtiquetasGet();   // etiquetas del lienzo en curso
    }
    if (typeof disenador3dEtiquetas === 'function') return disenador3dEtiquetas();      // etiquetas ya guardadas al cerrar etiquetado
    return [];
  }
  function _parametros3d(geo, etiq3d) {
    var pe = REG().parametros(etiq3d);
    if (pe.parciales.length || pe.angulos.length || pe.radio) {
      geo.etiquetas_manda = true;
      return { parciales: pe.parciales, angulos: pe.angulos, radio: pe.radio };
    }
    // Sin etiquetas manuales: derivar los ángulos reales de la geometría 3D,
    // homologado con el 2D. `disenador3dValoresAngulos` mide con arcocoseno el
    // ángulo entre los dos tramos que concurren en el vértice — o sea EXACTAMENTE
    // el ÁNGULO DEL VÉRTICE, que es la convención que se guarda (18-ago, ver
    // _verticeDesdeGiro). Por eso acá NO se convierte nada: el `.map(...)` que
    // había (pasar al recorrido) era el paso de la convención vieja y sacarlo es
    // lo que alinea este camino con el 2D y con la ficha del catálogo.
    var angulos = ((typeof disenador3dValoresAngulos === 'function') ? disenador3dValoresAngulos() : []);
    return {
      parciales: geo.parciales || [],
      angulos: angulos,
      radio: (geo.tramos || []).some(function(t) { return t.tipo === 'arco'; })
    };
  }
  async function _trasGuardar3d(nombre) {
    if (typeof showToast === 'function') showToast('Figura 3D "' + nombre + '" guardada', 'success');
    var nb = document.getElementById('disenadorNombre'); if (nb) nb.value = '';
    if (typeof disenador3dLimpiarDibujo === 'function') disenador3dLimpiarDibujo();
    if (typeof disenador3dSetEtiquetas === 'function') disenador3dSetEtiquetas([]);
    _etiquetas = []; _editando = null;
    _actualizarBandaEditando();
    await _recargarCatalogo();
  }

  // Recarga el catálogo desde el backend (tras guardar/borrar) y refresca galería.
  async function _recargarCatalogo() {
    try {
      var data = await apiGet('/figuras-catalogo');
      _figurasCat = (data && data.figuras) || _figurasCat;
    } catch (e) {}
    _recargarObsoletas();   // las retiradas viven en su propia lista (ver más abajo)
    disenadorInit();   // refresca resumen + galería del diseñador
    // También refrescar la TABLA del catálogo (index.js tiene su propio estado
    // _figurasData) para que la figura recién guardada aparezca sin refrescar a mano.
    if (typeof recargarCatalogoFiguras === 'function') { try { recargarCatalogoFiguras(); } catch (e) {} }
  }

  // ---- GALERÍA de figuras YA dibujadas (con render): editar / eliminar ----
  function _redibujarGaleria() {
    var cont = document.getElementById('disenadorGaleria');
    if (!cont) return;
    var conGeom = _figurasCat.filter(function(f) { return f.geometria && f.geometria.tramos && f.geometria.tramos.length; });
    if (conGeom.length === 0) {
      cont.innerHTML = '<div class="muted" style="font-size:12px;">Aún no hay figuras dibujadas. Las que guardes aparecerán aquí para editarlas o borrarlas.</div>';
      return;
    }
    cont.innerHTML = conGeom.map(function(f) {
      var es3d = f.geometria && f.geometria.dim === '3D';
      // Render VECTORIAL (SVG) tanto 2D como 3D: la geometría 3D guarda `puntos`
      // = proyección isométrica de los nodos, y dibujarFigura los dibuja igual que
      // el 2D (paramétrico, sin foto). Antes las 3D usaban <img> del snapshot.
      var vis = dibujarFigura(f.geometria, null, { width: 90, height: 72, pad: 12 });
      var cod = String(f.codigo).replace(/'/g, "\\'");
      // Badge "3D": z-index alto para que no lo tape el SVG de la figura.
      var badge3d = es3d ? '<span style="position:absolute; top:4px; left:4px; z-index:10; background:#1976d2; color:#fff; font-size:9px; font-weight:700; padding:1px 5px; border-radius:3px; pointer-events:none;">3D</span>' : '';
      return '<div style="border:1px solid #e0e0e0; border-radius:6px; padding:6px; text-align:center; background:#fff; position:relative;">' +
        '<div style="cursor:pointer;" title="Editar" onclick="disenadorEditar(\'' + cod + '\')">' + vis + '</div>' +
        badge3d +
        '<div style="font-size:11px; font-weight:700; color:#00695c; margin-top:2px;">' + f.codigo + '</div>' +
        '<button title="Borrar" onclick="disenadorEliminar(\'' + cod + '\')" style="position:absolute; top:2px; right:2px; width:18px; height:18px; line-height:1; padding:0; border:none; background:#fdecea; color:#c62828; border-radius:4px; cursor:pointer; font-size:12px;">✕</button>' +
        '</div>';
    }).join('');
  }

  // ---- FIGURAS RETIRADAS (soft erase) --------------------------------------
  // Van APARTE de la galería viva, no mezcladas con un badge: son otra cosa. Una
  // figura retirada no se elige para una barra nueva —se retiró justamente para
  // dejar de usarse— pero sigue dibujando las recetas que la nombran, así que
  // tiene que poder verse y recuperarse.
  // EL GRIS ES EL MENSAJE: el mismo trazo, otra tinta. Y no se pinta a mano acá —
  // el color entra por parámetro al motor, igual que TINTA/TINTA_3D, así que el
  // dibujante no sabe nada de figuras retiradas.
  var TINTA_OBSOLETA = '#90a4ae';   // blue grey 300: se lee, pero no compite con las vivas
  // El codigo de una figura es texto que escribe el usuario y aca entra en HTML y
  // dentro de atributos `title`. La galeria viva lo inserta crudo desde siempre;
  // esto no arregla aquello, pero no estrena el mismo agujero.
  function _escH(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  var _obsoletas = [];

  async function _recargarObsoletas() {
    try {
      var d = await apiGet('/figuras-catalogo-obsoletas');
      _obsoletas = (d && d.obsoletas) || [];
    } catch (e) { _obsoletas = []; }
    _redibujarObsoletas();
  }

  function _redibujarObsoletas() {
    var wrap = document.getElementById('disenadorObsoletasWrap');
    var cont = document.getElementById('disenadorObsoletas');
    if (!wrap || !cont) return;
    // Sin retiradas, el bloque entero desaparece: una sección vacía permanente es
    // ruido, y este caso es el normal en una instalación sana.
    wrap.style.display = _obsoletas.length ? '' : 'none';
    var cnt = document.getElementById('disenadorObsoletasCnt');
    if (cnt) cnt.textContent = _obsoletas.length ? ('(' + _obsoletas.length + ')') : '';
    if (!_obsoletas.length) { cont.innerHTML = ''; return; }
    cont.innerHTML = _obsoletas.map(function (f) {
      var vis = (f.geometria && f.geometria.tramos && f.geometria.tramos.length)
        ? dibujarFigura(f.geometria, null, { width: 90, height: 72, pad: 12, color: TINTA_OBSOLETA })
        : '<div style="height:72px; display:flex; align-items:center; justify-content:center;' +
          ' color:#b0bec5; font-size:10px;">sin dibujo</div>';
      var cod = String(f.codigo).replace(/'/g, "\\'");
      // REACTIVAR sólo si su código original sigue libre. Si alguien ya redibujó
      // ahí, el botón se muestra APAGADO CON EL MOTIVO: esconderlo dejaría al
      // usuario preguntándose por qué esa figura no se puede recuperar.
      var puede = !f.codigo_ocupado;
      var btn = puede
        ? '<button onclick="disenadorReactivar(\'' + cod + '\')" title="Devolverla a su código ' +
          _escH(f.obsoleta_de) + ' y volver a ofrecerla" style="margin-top:3px; font-size:10px;' +
          ' padding:2px 8px; border:1px solid #6FA622; background:#fff; color:#4E7F16;' +
          ' border-radius:4px; cursor:pointer;">Recuperar</button>'
        : '<button disabled title="El código ' + _escH(f.obsoleta_de) + ' ya lo ocupa otra figura.' +
          ' Para recuperar ésta, primero retira la que está usando ese código."' +
          ' style="margin-top:3px; font-size:10px; padding:2px 8px; border:1px solid #cfd8dc;' +
          ' background:#fafafa; color:#b0bec5; border-radius:4px; cursor:not-allowed;">Recuperar</button>';
      var cuando = f.retirada_fecha ? String(f.retirada_fecha).slice(0, 10) : '';
      return '<div style="border:1px dashed #cfd8dc; border-radius:6px; padding:6px;' +
        ' text-align:center; background:#fafafa;">' + vis +
        '<div style="font-size:11px; font-weight:700; color:#78909c; margin-top:2px;">' +
        _escH(f.codigo) + '</div>' +
        '<div style="font-size:9.5px; color:#b0bec5;">era ' + _escH(f.obsoleta_de) +
        (cuando ? ' · ' + cuando : '') + '</div>' + btn + '</div>';
    }).join('');
  }

  // Devuelve una retirada a su código original. El backend rechaza con 409 si el
  // código ya está ocupado — acá se pregunta antes sólo para no hacer viajar un
  // clic que ya sabemos que falla; la regla vive allá.
  global.disenadorReactivar = async function (codigo) {
    var f = _obsoletas.find(function (x) { return x.codigo === codigo; });
    if (!f) return;
    if (!confirm('Recuperar esta figura como "' + f.obsoleta_de + '".\n\n' +
                 'Las recetas que quedaron apuntando a "' + codigo + '" vuelven con ella.')) return;
    try {
      var res = await fetch(apiUrl('/figuras-catalogo/' + encodeURIComponent(codigo) + '/reactivar'),
        { method: 'POST', headers: authHeaders() });
      var data = null; try { data = await res.json(); } catch (e) {}
      if (!res.ok) {
        alert('No se pudo recuperar: ' + ((data && data.detail) || 'error inesperado') + '.');
        return;
      }
      alert(_avisoRecuperada(data));
      _recargarCatalogo();
    } catch (e) { alert('No se pudo recuperar la figura (sin conexión).'); }
  };
  function _avisoRecuperada(data) {
    return 'Figura recuperada como "' + (data && data.codigo) + '".' +
      (data && (data.templates || data.estructuras)
        ? '\n' + data.templates + ' template(s) y ' + data.estructuras +
          ' estructura(s) volvieron con ella.' : '');
  }

  // Carga una figura del catálogo al lienzo para EDITARLA. Convierte su geometría
  // a puntos del lienzo (misma dirección de armado; se escala a la grilla).
  global.disenadorEditar = function(codigo) {
    var f = _figurasCat.find(function(x) { return x.codigo === codigo; });
    if (!f || !f.geometria || !f.geometria.tramos) return;
    // Figura 3D → cargarla en el EDITOR 3D (no interpretarla como 2D, que la rompía).
    if (f.geometria.dim === '3D') { _editarFigura3d(f, codigo); return; }
    _cargarFiguraAlLienzo(f.geometria);
    _segSel = -1;
    _dibujando = false;    // cargada = terminada (sin rubber band); "Retomar" para seguir
    _editando = codigo;
    _hoverPt = null;
    // Si la figura fue creada en modo etiqueta-manda (o tiene etiquetas manuales),
    // reabrir en ese modo → así el render usa las etiquetas y NO reaparece la A auto.
    _modoEtiquetas = !!(f.geometria.etiquetas_manda || (_etiquetas && _etiquetas.length));
    _pintarModoEtiquetas(_modoEtiquetas);
    var nb = document.getElementById('disenadorNombre'); if (nb) nb.value = f.codigo;
    _actualizarBandaEditando();
    _redibujarLienzo(); _redibujarPanel(); _actualizarBotonTerminar();
    if (typeof showToast === 'function') showToast('Editando "' + codigo + '".', 'info');
  };
  function _editarFigura3d(f, codigo) {
    if (typeof disenadorSetVista === 'function') disenadorSetVista('3D');
    var okCarga = (typeof disenador3dCargarFigura === 'function') && disenador3dCargarFigura(f.geometria);
    var nb3 = document.getElementById('disenadorNombre'); if (nb3) nb3.value = f.codigo;
    _editando = codigo;
    _actualizarBandaEditando();
    if (typeof showToast === 'function') showToast(okCarga ? ('Editando figura 3D "' + codigo + '"') : 'No se pudo cargar la figura 3D', okCarga ? 'info' : 'error');
  }
  // Puntos, letras, tipos/radios/sweeps y etiquetas de una geometría 2D, al lienzo.
  function _cargarFiguraAlLienzo(g) {
    // geometriaAPuntos usa Y hacia arriba; el lienzo usa Y hacia abajo → invertir Y.
    var pts = geometriaAPuntos(g, null, GRID);   // largo unidad = 1 grilla
    // Centrar en el lienzo (offset simple).
    var offX = 120, offY = 140;
    _puntos = pts.map(function(p) { return { x: Math.round(p.x) + offX, y: offY - Math.round(p.y) }; });
    _labels = g.tramos.map(function(t) { return t.lado; });
    // Cargar tipos/radios de segmento (arcos) si la figura los tiene.
    _tiposSeg = g.tipos_seg ? g.tipos_seg.slice()
      : g.tramos.map(function(t) { return t.tipo || 'recto'; });
    _radiosSeg = g.radios_seg ? g.radios_seg.slice()
      : g.tramos.map(function(t) { return t.radio || 0; });
    _sweepsSeg = g.sweeps_seg ? g.sweeps_seg.slice()
      : g.tramos.map(function(t) { return t.sweep != null ? t.sweep : 1; });
    // Cargar etiquetas manuales (guardadas relativas a p0, Y arriba → lienzo).
    // El registro sabe la forma de cada tipo (arco/línea/texto).
    _etiquetas = (g.etiquetas || []).map(function(e) { return REG().desnormalizar(e, offX, offY); });
  }

  // Elimina una figura del catálogo (solo admin; confirma).
  global.disenadorEliminar = async function(codigo) {
    if (!confirm('¿Eliminar la figura "' + codigo + '" del catálogo?\n\nEsto la quita del catálogo Armacero. No se puede deshacer.')) return;
    try {
      var res = await fetch(apiUrl('/figuras-catalogo/' + encodeURIComponent(codigo)), {
        method: 'DELETE',
        headers: (typeof authHeaders === 'function' ? authHeaders() : {})
      });
      if (res.ok) {
        if (typeof showToast === 'function') showToast('Figura "' + codigo + '" eliminada', 'success');
        await _recargarCatalogo();
      } else {
        var d = await res.json().catch(function() { return {}; });
        alert('No se pudo eliminar: ' + (d.detail || res.status));
      }
    } catch (e) {
      alert('Error al eliminar: ' + e.message);
    }
  };

  // Exponer al scope global.
  global.disenadorInit = disenadorInit;
  // Motor reutilizable (SVG 2D; base para 3D TubeGeometry y export BVBS futuros).
  // Las tintas se exportan para que el llamador NOMBRE el color en vez de repetir el
  // hex: cambiar el azul de las barras del 3D se hace en una línea, no cazando #01579b.
  global.disenadorMotor = { geometriaAPuntos: geometriaAPuntos, svgDesdePuntos: svgDesdePuntos, dibujarFigura: dibujarFigura, puntosAGeometria: _puntosAGeometria,
                            TINTA: TINTA, TINTA_3D: TINTA_3D, TINTA_ASA: TINTA_ASA };
})(window);
