// PROGRAMA C&D › CAPACIDAD › PEGAR DESDE EXCEL (2-dic, SPECS §18.5) — lee el bloque copiado del
// Excel de la planta. Sin pantalla ni servidor: se prueba con node (tests/test_programa_cyd_pegar.js).
//
// EL FORMATO DE LA PLANTA va con los días a lo ancho: una fila de fechas («01-dic») y debajo las
// toneladas: total, fino, 8, 10, 12, 16, grueso, 18, 22/25, 28/32 (10 filas con números; las
// vacías se saltan). También sirve el bloque con sólo las 7 filas de diámetros, y el mismo
// bloque con los días hacia abajo (fechas en la primera columna).
(function (global) {
  'use strict';

  var GRUPOS = ['8', '10', '12', '16', '18', '22-25', '28-32'];
  // Qué filas de números son los diámetros, según cuántas trae el bloque.
  var FILAS = { 7: [0, 1, 2, 3, 4, 5, 6], 9: [1, 2, 3, 4, 6, 7, 8], 10: [2, 3, 4, 5, 7, 8, 9] };
  var MESES = { ene: 1, feb: 2, mar: 3, abr: 4, may: 5, jun: 6, jul: 7, ago: 8, sep: 9, set: 9, oct: 10, nov: 11, dic: 12 };

  function dos(n) { return String(n).padStart(2, '0'); }

  // El año de «01-dic» es el que deja la fecha más cerca de hoy.
  function anioCercano(mes, dia, hoy) {
    var mejor = null;
    [hoy.getFullYear() - 1, hoy.getFullYear(), hoy.getFullYear() + 1].forEach(function (a) {
      var dist = Math.abs(new Date(a, mes - 1, dia) - hoy);
      if (mejor === null || dist < mejor[1]) mejor = [a, dist];
    });
    return mejor[0];
  }

  // «01-dic», «1-dic-26», «01/12/2026», «2026-12-01» → «2026-12-01»; si no es fecha, null.
  function fecha(txt, hoy) {
    var s = String(txt || '').trim().toLowerCase();
    var m = /^(\d{4})-(\d{1,2})-(\d{1,2})$/.exec(s);
    if (m) return m[1] + '-' + dos(m[2]) + '-' + dos(m[3]);
    m = /^(\d{1,2})[-/ ]([a-zé]{3})[a-zé]*\.?(?:[-/ ](\d{2,4}))?$/.exec(s);
    if (m && MESES[m[2]]) return conAnio(+m[1], MESES[m[2]], m[3], hoy);
    m = /^(\d{1,2})[-/](\d{1,2})(?:[-/](\d{2,4}))?$/.exec(s);
    if (m) return conAnio(+m[1], +m[2], m[3], hoy);
    return null;
  }

  function conAnio(dia, mes, anio, hoy) {
    if (mes < 1 || mes > 12 || dia < 1 || dia > 31) return null;
    var a = anio ? (String(anio).length === 2 ? 2000 + +anio : +anio) : anioCercano(mes, dia, hoy);
    return a + '-' + dos(mes) + '-' + dos(dia);
  }

  // «17,0» o «17.0» → 17; vacío → null; texto → NaN (no es fila de números).
  function numero(txt) {
    var s = String(txt == null ? '' : txt).trim().replace(/\s/g, '');
    if (s === '' || s === '-' || s === '—') return null;
    if (/^-?\d+(\.\d{3})*,\d+$/.test(s)) s = s.replace(/\./g, '').replace(',', '.');
    else s = s.replace(',', '.');
    var n = Number(s);
    return isNaN(n) ? NaN : n;
  }

  function tabla(texto) {
    return String(texto || '').replace(/\r/g, '').split('\n').map(function (l) { return l.split('\t'); });
  }

  function transponer(filas) {
    var ancho = Math.max.apply(null, filas.map(function (f) { return f.length; }));
    var out = [];
    for (var c = 0; c < ancho; c++) out.push(filas.map(function (f) { return f[c] == null ? '' : f[c]; }));
    return out;
  }

  // La fila con más fechas manda: sus columnas son los días.
  function filaDeFechas(filas, hoy) {
    var mejor = { i: -1, cols: [] };
    filas.forEach(function (f, i) {
      var cols = [];
      f.forEach(function (c, j) { var d = fecha(c, hoy); if (d) cols.push([j, d]); });
      if (cols.length > mejor.cols.length) mejor = { i: i, cols: cols };
    });
    return mejor;
  }

  // Filas con números en las columnas de los días (las vacías y las de texto se saltan).
  function filasDeNumeros(filas, desde, cols) {
    return filas.slice(desde + 1).filter(function (f) {
      var vals = cols.map(function (c) { return numero(f[c[0]]); });
      return vals.some(function (v) { return v !== null; }) && vals.every(function (v) { return v === null || !isNaN(v); });
    });
  }

  function leerHorizontal(filas, hoy) {
    var cab = filaDeFechas(filas, hoy);
    if (cab.cols.length === 0) return null;
    var nums = filasDeNumeros(filas, cab.i, cab.cols);
    var idx = FILAS[nums.length];
    if (!idx) return { error: 'Se leyeron ' + nums.length + ' filas con números: se esperaban las 7 de diámetros ' +
                              'o el bloque de la planta con sus totales (10).', dias: [] };
    return { dias: cab.cols.map(function (c) {
      var t = {};
      GRUPOS.forEach(function (g, k) { t[g] = numero(nums[idx[k]][c[0]]); });
      return { fecha: c[1], t: t };
    }) };
  }

  // Elige la orientación con más fechas: días a lo ancho (planta) o hacia abajo.
  function leer(texto, hoy) {
    hoy = hoy || new Date();
    var filas = tabla(texto);
    var ancho = leerHorizontal(filas, hoy), alto = leerHorizontal(transponer(filas), hoy);
    var candidatos = [ancho, alto].filter(function (r) { return r && r.dias.length; });
    if (!candidatos.length) {
      var err = (ancho && ancho.error) || (alto && alto.error);
      return { error: err || 'No se encontraron fechas en lo pegado (ej. «01-dic»).', dias: [] };
    }
    candidatos.sort(function (a, b) { return (a.error ? 1 : 0) - (b.error ? 1 : 0) || b.dias.length - a.dias.length; });
    return candidatos[0];
  }

  global.PCydPegar = { leer: leer, fecha: fecha, numero: numero, GRUPOS: GRUPOS };
})(typeof window !== 'undefined' ? window : globalThis);
