// ArmaHub — Orden de PISOS: fuente única del frontend (M1.2).
// Espejo EXACTO de armahub/orden.py::piso_order — si cambia el criterio, cambiar AMBOS.
// Criterio (decisión de negocio 2026-08-05): FUND (fundación) al fondo < subterráneos
// (S2<S1) < P1..Pn < SM/PM (techumbre). Texto libre desconocido cae al medio (0).
(function(global) {
  var FIJOS = { 'FUND': -1000000, 'FUNDACION': -1000000, 'FUNDACIÓN': -1000000,
                'SM': 9999, 'PM': 9999, 'SALA DE MAQUINAS': 9999 };
  function pisoOrder(p) {
    var up = (p || '').toUpperCase().trim();
    if (Object.prototype.hasOwnProperty.call(FIJOS, up)) return FIJOS[up];
    var m = up.match(/^S(\d+)/);
    if (m) return -parseInt(m[1], 10);
    m = up.match(/^P(\d+)/);
    if (m) return parseInt(m[1], 10);
    m = up.match(/(\d+)/);
    if (m) return parseInt(m[1], 10);
    return 0;
  }
  global.pisoOrder = pisoOrder;
})(window);
