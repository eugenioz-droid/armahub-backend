// EDIFICIO DE OBRA (componente común; SPECS §5 y §16.1) — el edificio en corte de una obra. Nació en Deep Audit
// (26-nov) y desde el 7-dic es una pieza común con nombre propio [usuario: «renombra el componente, ya que no es
// exclusivo de deep audit (o no lo será)»]. Hoy lo usan Deep Audit (auditorias/deep_audit.js) y el Estado de obra de
// la caluga Obras (obras_registro/ficha.js); una mejora acá se ve en todas.
//
// Los pisos apilados como la obra (la torre arriba, los subterráneos bajo la línea de terreno, la fundación al
// fondo) y los ciclos en columnas. Cada CC es una ficha (código · descripción · kg) con su estado en color y con
// palabra: Open · En producción · Despachado dd-mm. Lo que no tiene piso ni ciclo va abajo en lista, por tipo.
// Al pasar el mouse, el detalle de aSa. Los estilos (.edo-*): static/css/edificio_obra.css. Los datos: la foto de
// una corrida de Deep Audit o edificio_obra.edificio_vivo (el mismo armado en el servidor).
//
// Para usarlo en una pantalla nueva: cargar este archivo (app.html), pedir la foto (edificio_obra.edificio_vivo en
// una ruta propia, con el permiso de esa pantalla) y pintar EdificioObra.mapa(EdificioObra.armar(foto), opciones),
// listaFuera(...), leyenda(...) y, si quiere el detalle al pasar el mouse, detalleAlPasar(caja, cc => tarjeta(...)).
// Cada pantalla pone lo suyo con opciones, todas optativas (sin ninguna: el Estado de obra, sólo el estado):
//   abre        la ficha es un botón (Deep Audit abre la ventana del CC)
//   mover       las fichas se arrastran y aparecen «+ Ciclo» y «+ Piso» donde soltarlas («Reubicar»)
//   color(c)    el color de la ficha; sin esto, el de su estado (por cubicador: colorCubicador, más abajo)
//   fuerte      el color manda (por cubicador): el fondo va teñido al 25 % y no al 13 %
//   apagada(c)  la ficha se apaga (el filtro de hallazgos)
//   marca(c)    lo que va junto al código y al final de la fila de la lista (la marca de hallazgos)
//   detalle(c)  filas más para el detalle al pasar el mouse: [[etiqueta, valor]]
(function (global) {
  'use strict';

  var ESTADO = { Open: '#9CA3AF', Processed: '#D97706', Shipped: '#7EBA27', reciente: '#2E7D0F' };
  // Los estados de aSa, con palabra (usuario, 7-dic: «una marca clara de cuándo está en producción y cuándo despachada»).
  var ESTADO_NOMBRE = { Open: 'Open', Processed: 'En producción', Shipped: 'Despachado' };
  var ESTADO_TXT = [['Open', 'Open'], ['Processed', 'En producción'], ['Shipped', 'Despachado'], ['reciente', 'Despachado últimas 3 semanas']];
  var FUND = 'Fundación';

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; });
  }
  function num(n) { return Math.round(Number(n) || 0).toLocaleString('es-CL'); }
  function nom(login) { return global.nomCub ? global.nomCub(login) : (login || ''); }
  function dia(iso) { return iso ? String(iso).slice(8, 10) + '-' + String(iso).slice(5, 7) : ''; }

  // ── EL ARMADO (puro) ───────────────────────────────────────────────────────────
  function filaPiso(c) { return c.sector === 'FUND' ? FUND : (c.piso || ''); }
  function enGrilla(c) { return c.tipo === 'normal' && !!filaPiso(c) && !!c.ciclo; }

  // La torre arriba, los subterráneos abajo, la fundación al fondo.
  function ordenPiso(p) {
    var m = /^([PS])(\d+)$/.exec(p || '');
    if (!m) return [3, 0];
    return m[1] === 'P' ? [0, -Number(m[2])] : [1, Number(m[2])];
  }
  function cmpPiso(a, b) { var x = ordenPiso(a), y = ordenPiso(b); return x[0] - y[0] || x[1] - y[1]; }
  function cmpCiclo(a, b) { return a[0] === b[0] ? Number(a.slice(1)) - Number(b.slice(1)) : (a < b ? -1 : 1); }

  function armar(foto) {
    var dentro = foto.filter(enGrilla), pisos = {}, ciclos = {};
    dentro.forEach(function (c) { pisos[filaPiso(c)] = 1; ciclos[c.ciclo] = 1; });
    return { pisos: Object.keys(pisos).sort(cmpPiso), ciclos: Object.keys(ciclos).sort(cmpCiclo), dentro: dentro,
             fuera: foto.filter(function (c) { return !enGrilla(c); }) };
  }

  // ── EL ESTADO, CON PALABRA: Open · En producción · Despachado y su fecha ────────
  function estadoTxt(c) {
    var n = ESTADO_NOMBRE[c.estado] || c.estado || '';
    return c.estado === 'Shipped' && c.envio ? n + ' ' + dia(c.envio) : n;
  }

  function marcaEstado(c) {
    return '<span class="edo-est edo-est--' + esc(c.estado) + (c.reciente ? ' edo-est--reciente' : '') + '">' +
           esc(estadoTxt(c)) + '</span>';
  }

  function colorEstado(c) { return c.reciente ? ESTADO.reciente : (ESTADO[c.estado] || '#D9DDE3'); }

  // Dónde está un CC, en palabras: «S1 · Z2».
  function lugar(piso, ciclo) { return [piso, ciclo].filter(Boolean).join(' · ') || 'sin piso ni ciclo'; }
  function lugarNombre(r) { return lugar(r.sector === 'FUND' ? FUND : r.piso, r.ciclo); }

  // ── LA GRILLA ──────────────────────────────────────────────────────────────────
  // En «Reubicar» la ficha se arrastra: va como caja y no como botón (Firefox no arrastra botones). Sin nada que
  // abrir es una caja quieta.
  function etiqueta(op) {
    if (op.mover) return 'div role="button" tabindex="0" draggable="true"';
    return op.abre ? 'button type="button"' : 'div';
  }

  // El fondo, teñido con el color de la ficha: apenas (13 %) por estado; con «fuerte» (por cubicador), el 25 %, para que
  // el color se lea en toda la ficha y no sólo en el borde. Más no: el texto chico deja de leerse (25 % ⇒ 4,8:1).
  function ficha(c, op) {
    var col = op.color ? op.color(c) : colorEstado(c), tag = etiqueta(op);
    return '<' + tag + ' class="edo-ficha' + (op.apagada && op.apagada(c) ? ' apagada' : '') + (op.mover ? ' edo-arrastra' : '') +
           (tag === 'div' ? ' edo-quieta' : '') + '" data-cc="' + esc(c.cc) + '"' +
           ' style="border-left-color:' + col + ';background:' + col + (op.fuerte ? '40' : '22') + '">' +
           '<b>' + esc(c.cc) + '</b>' + (op.marca ? op.marca(c) : '') +
           '<small>' + esc(c.descr) + ' · ' + num(c.kg) + ' kg</small>' + marcaEstado(c) +
           (c.reubicado ? '<span class="edo-est edo-est--mov">Reubicado</span>' : '') + '</' + tag.split(' ')[0] + '>';
  }

  function filaEdificio(p, e, op) {
    var celdas = e.ciclos.map(function (z) {
      var de = e.dentro.filter(function (c) { return filaPiso(c) === p && c.ciclo === z; });
      return '<td data-piso="' + esc(p) + '" data-ciclo="' + esc(z) + '">' + de.map(function (c) { return ficha(c, op); }).join('') + '</td>';
    }).join('') + (op.mover ? celdaMas(p, '') : '');
    var kg = e.dentro.filter(function (c) { return filaPiso(c) === p; }).reduce(function (s, c) { return s + c.kg; }, 0);
    return '<tr><th class="edo-piso">' + esc(p) + '</th>' + celdas + '<td class="edo-tot">' + num(kg) + '</td></tr>';
  }

  // CON «REUBICAR», UN CICLO Y UN PISO QUE TODAVÍA NO ESTÁN (usuario, 7-dic: «debiera poder soltarlo en
  // cualquier parte… agregar un ciclo adicional o un piso si no existiera»): una columna «+ Ciclo» y
  // una fila «+ Piso» donde soltar; al soltar se pregunta cuál.
  function celdaMas(piso, ciclo) {
    return '<td class="edo-mas" data-piso="' + esc(piso) + '" data-ciclo="' + esc(ciclo) + '">' +
           (piso ? '' : '+ piso') + (piso || ciclo ? '' : ' y ') + (ciclo ? '' : '+ ciclo') + '</td>';
  }

  function filaMas(e) {
    return '<tr><th class="edo-piso edo-mas">+ Piso</th>' + e.ciclos.map(function (z) { return celdaMas('', z); }).join('') +
           celdaMas('', '') + '<td class="edo-tot"></td></tr>';
  }

  // La tabla del edificio, con la línea de terreno bajo el primer piso.
  function mapa(e, op) {
    var ultimoP = e.pisos.filter(function (p) { return p.charAt(0) === 'P'; }).pop();
    var filas = e.pisos.map(function (p) {
      var f = filaEdificio(p, e, op);
      return p === ultimoP ? f + '<tr class="edo-terreno"><td colspan="' + (e.ciclos.length + (op.mover ? 3 : 2)) + '">terreno</td></tr>' : f;
    }).join('') + (op.mover ? filaMas(e) : '');
    return '<table class="edo-ed"><thead><tr><th></th>' + e.ciclos.map(function (z) {
      return '<th>' + esc(z) + '</th>'; }).join('') + (op.mover ? '<th class="edo-mas">+ Ciclo</th>' : '') +
      '<th class="edo-tot">kg</th></tr></thead><tbody>' + filas + '</tbody></table>';
  }

  // ── FUERA DE LA GRILLA, EN LISTA Y POR TIPO (usuario, 26-nov) ──────────────────
  // Reposiciones, adicionales, barra en punta y lo que no dice piso o ciclo en el nombre.
  var GRUPOS_FUERA = [['rep', 'Reposiciones'], ['adi', 'Adicionales'], ['stock', 'Barra en punta (stock)'],
                      ['otro', 'Sin piso o ciclo en el nombre']];

  function grupoFuera(c) {
    var d = String(c.descr || '').toUpperCase().trim();
    if (/^(REP\b|REPOSICI)/.test(d)) return 'rep';
    if (/^ADICIONAL/.test(d)) return 'adi';
    return c.tipo === 'aparte' ? 'stock' : 'otro';
  }

  function filaFuera(c, op) {
    var lleva = op.mover && c.tipo === 'normal';
    return '<tr class="' + (op.abre ? 'fila' : '') + (lleva ? ' edo-arrastra' : '') + '" data-cc="' + esc(c.cc) + '"' +
      (lleva ? ' draggable="true"' : '') + '><td class="cc">' + esc(c.cc) + '</td><td>' + esc(c.descr) + '</td>' +
      '<td><i class="edo-punto" style="background:' + colorEstado(c) + '"></i>' + esc(ESTADO_NOMBRE[c.estado] || c.estado) + '</td>' +
      '<td>' + dia(c.fecha) + '</td><td>' + (c.envio ? dia(c.envio) : '') + '</td><td class="num">' + num(c.kg) + '</td>' +
      (op.marca ? '<td>' + op.marca(c) + '</td>' : '') + '</tr>';
  }

  function listaFuera(fuera, op) {
    if (!fuera.length) return '';
    return GRUPOS_FUERA.map(function (g) {
      var de = fuera.filter(function (c) { return grupoFuera(c) === g[0]; })
        .sort(function (a, b) { return String(a.fecha).localeCompare(String(b.fecha)); });
      if (!de.length) return '';
      var kg = de.reduce(function (s, c) { return s + c.kg; }, 0);
      return '<div class="edo-sub">' + esc(g[1]) + ' · ' + de.length + ' · ' + num(kg) + ' kg</div>' +
        '<table class="edo-fuera"><thead><tr><th>CC</th><th>Descripción</th><th>Estado</th><th>Creado</th><th>Despacho</th>' +
        '<th class="num">Kg</th>' + (op.marca ? '<th></th>' : '') + '</tr></thead><tbody>' +
        de.map(function (c) { return filaFuera(c, op); }).join('') + '</tbody></table>';
    }).join('');
  }

  // La leyenda: [[color, nombre]]. La del estado, con las mismas palabras de las fichas.
  function leyenda(pares) {
    return pares.map(function (p) {
      return '<span class="edo-ley"><i style="background:' + p[0] + '"></i>' + esc(p[1]) + '</span>';
    }).join('');
  }
  function paresEstado() { return ESTADO_TXT.map(function (e) { return [ESTADO[e[0]], e[1]]; }); }

  // ── POR CUBICADOR (usuario: «quién cubicó qué»; Deep Audit 26-nov, Estado de obra 7-dic) ──────
  // LA PALETA (7-dic, cuarta tanda): la de series del Design System (DESIGN_RULES, «Gráficos»), sin su gris, que acá es «Otros».
  // Seis tonos bien separados: el par más parecido (azul y morado) queda a ΔE 15,7 (OKLab, visión normal), sobre el
  // piso de 15. Antes eran siete en orden alfabético y se repetían desde el octavo: en HOSPITAL ILLAPEL dos personas
  // quedaban con el mismo azul y otras dos con el mismo verde. Ahora los colores no se repiten: van por kilos en la
  // obra, el que más cubicó primero (el mismo orden de la tabla «Por cubicador»), y los que no alcanzan van juntos en
  // «Otros», en gris. Sin DetailPerson en aSa, «—» en su gris claro. El nombre de cada uno, el de toda ArmaHub (nomCub).
  // EL ORDEN (7-dic, quinta tanda): parte por el azul y deja al final el naranjo y el verde, los de «En producción»
  // (ΔE 8,5) y «Despachado» (el mismo verde). Partía por el verde: en HOSPITAL ILLAPEL J Rodriguez tiene el 87 %, casi
  // todo el edificio quedaba verde y el modo Cubicador se veía igual que el modo Estado. Van del más lejano a los
  // colores de estado al más cercano: azul y morado (ΔE ≥ 25 de todos), turquesa, rojo, naranjo y verde.
  var SERIES = ['#104F9E', '#8344AD', '#278E86', '#DB3B3B', '#FF8A00', '#7EBA27'];
  var SIN_CUBICADOR = '—', GRIS_SIN_CUBICADOR = '#C3C8D0', GRIS_OTROS = '#687582';

  function cubicadorDe(c) { return c.cubicador || SIN_CUBICADOR; }

  function porKilos(kg) {
    return function (a, b) { return kg[b] - kg[a] || (a < b ? -1 : a > b ? 1 : 0); };
  }

  // {cubicador: color}: el de más kilos, el primer color; del séptimo en adelante, «Otros».
  function colorCubicador(foto) {
    var kg = {}, out = {};
    foto.forEach(function (c) { var n = cubicadorDe(c); kg[n] = (kg[n] || 0) + (Number(c.kg) || 0); });
    Object.keys(kg).filter(function (n) { return n !== SIN_CUBICADOR; }).sort(porKilos(kg)).forEach(function (n, i) {
      out[n] = i < SERIES.length ? SERIES[i] : GRIS_OTROS;
    });
    if (SIN_CUBICADOR in kg) out[SIN_CUBICADOR] = GRIS_SIN_CUBICADOR;
    return out;
  }

  // La leyenda: uno por color, en el orden de los kilos; después «Otros · n» y «—».
  function paresCubicador(cubs) {
    var nombres = Object.keys(cubs), otros = nombres.filter(function (n) { return cubs[n] === GRIS_OTROS; }).length;
    return nombres.filter(function (n) { return SERIES.indexOf(cubs[n]) >= 0; })
      .sort(function (a, b) { return SERIES.indexOf(cubs[a]) - SERIES.indexOf(cubs[b]); })
      .map(function (n) { return [cubs[n], nom(n)]; })
      .concat(otros ? [[GRIS_OTROS, 'Otros · ' + otros]] : [], SIN_CUBICADOR in cubs ? [[GRIS_SIN_CUBICADOR, nom(SIN_CUBICADOR)]] : []);
  }

  // La tabla «Por cubicador» del Estado de obra: [{cubicador, cc, kg, pct}] de edificio_obra.cubicadores_obra, ya en
  // orden. Con los colores (cubs, en «Color: Cubicador»), cada fila lleva el suyo.
  function listaCubicadores(filas, cubs) {
    if (!filas.length) return '';
    return '<div class="edo-sub">Por cubicador · ' + filas.length + '</div>' +
      '<table class="edo-fuera"><thead><tr><th>Cubicador</th><th class="num">CC</th><th class="num">Kg</th>' +
      '<th class="num">% de la obra</th></tr></thead><tbody>' + filas.map(function (f) {
        var punto = cubs ? '<i class="edo-punto" style="background:' + (cubs[f.cubicador] || GRIS_SIN_CUBICADOR) + '"></i>' : '';
        return '<tr><td>' + punto + esc(nom(f.cubicador)) + '</td><td class="num">' + f.cc + '</td><td class="num">' + num(f.kg) +
               '</td><td class="num">' + num(f.pct) + ' %</td></tr>';
      }).join('') + '</tbody></table>';
  }

  // ── EL DETALLE AL PASAR EL MOUSE (7-dic): sólo informa, no esconde controles ────
  function filaTip(etiqueta, valor) {
    return valor ? '<tr><th>' + esc(etiqueta) + '</th><td>' + esc(valor) + '</td></tr>' : '';
  }

  function despachoTip(c) {
    if (c.envio) return dia(c.envio) + ((c.remitos || []).length ? ' · ' + c.remitos.length + ' remito(s): ' + c.remitos.join(', ') : '');
    return c.envio_plan ? 'Programado ' + dia(c.envio_plan) : (c.estado === 'Open' ? '' : 'Sin fecha en aSa');
  }

  function tarjeta(c, op) {
    var r = c.reubicado, mas = op.detalle ? op.detalle(c) : [];
    return '<b>' + esc(c.cc) + '</b> ' + esc(c.descr) + '<div>' + marcaEstado(c) +
      (c.reciente ? '<span class="edo-linea"> últimas 3 semanas</span>' : '') + '</div><table>' +
      filaTip('Planta', c.planta) + filaTip('Cubicador', nom(c.cubicador)) + filaTip('Kilos', num(c.kg) + ' kg') +
      filaTip('Creado', dia(c.fecha)) + filaTip('Fabricación', c.fab ? dia(c.fab) : '') + filaTip('Despacho', despachoTip(c)) +
      mas.map(function (f) { return filaTip(f[0], f[1]); }).join('') +
      filaTip('Ubicación', r ? 'A mano en ' + lugar(filaPiso(c), c.ciclo) + ' · el nombre dice ' + lugarNombre(r) : '') + '</table>';
  }

  function tip() {
    var t = document.getElementById('edoTip');
    if (!t) {
      t = document.createElement('div');
      t.id = 'edoTip';
      t.className = 'edo-tip';
      document.body.appendChild(t);
    }
    return t;
  }

  function mostrarTip(el, html) {
    var t = tip(), r = el.getBoundingClientRect();
    t.innerHTML = html;
    t.style.display = 'block';
    var alto = t.offsetHeight, ancho = t.offsetWidth;
    var arriba = r.bottom + 6 + alto > global.innerHeight ? r.top - alto - 6 : r.bottom + 6;
    t.style.top = Math.max(4, arriba) + 'px';
    t.style.left = Math.max(4, Math.min(r.left, global.innerWidth - ancho - 8)) + 'px';
  }

  function ocultarTip() { var t = document.getElementById('edoTip'); if (t) t.style.display = 'none'; }

  // El detalle de la ficha o de la fila de la lista bajo el mouse: contenido(cc) da lo que se muestra ('' = nada).
  function detalleAlPasar(caja, contenido) {
    caja.addEventListener('mouseover', function (e) {
      var f = e.target.closest('.edo-ficha[data-cc], .edo-fuera tr[data-cc]'), html = f ? contenido(f.dataset.cc) : '';
      if (html) mostrarTip(f, html); else ocultarTip();
    });
    caja.addEventListener('mouseleave', ocultarTip);
  }

  global.EdificioObra = { ESTADO: ESTADO, ESTADO_NOMBRE: ESTADO_NOMBRE, FUND: FUND, esc: esc, num: num, nom: nom, dia: dia,
                      filaPiso: filaPiso, enGrilla: enGrilla, cmpPiso: cmpPiso, cmpCiclo: cmpCiclo, armar: armar,
                      estadoTxt: estadoTxt, marcaEstado: marcaEstado, colorEstado: colorEstado, lugar: lugar,
                      lugarNombre: lugarNombre, ficha: ficha, filaEdificio: filaEdificio, filaMas: filaMas, mapa: mapa,
                      grupoFuera: grupoFuera, filaFuera: filaFuera, listaFuera: listaFuera, leyenda: leyenda,
                      paresEstado: paresEstado, cubicadorDe: cubicadorDe, colorCubicador: colorCubicador, SERIES: SERIES,
                      paresCubicador: paresCubicador, listaCubicadores: listaCubicadores, tarjeta: tarjeta, mostrarTip: mostrarTip, ocultarTip: ocultarTip,
                      detalleAlPasar: detalleAlPasar };
})(window);
