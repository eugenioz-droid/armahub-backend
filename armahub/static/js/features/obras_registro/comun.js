/* obras_registro/comun.js — lo que comparten las piezas de la caluga Obras (SPECS §5): el estado de la pantalla
 * y lo de siempre para escribir números, fechas y pedir a ArmaHub. Esto último es lo de la caluga ArmaScanner
 * (armascanner/comun.js, que se carga antes): no se duplica. Ver index.js.
 */
(function (global) {
  'use strict';
  var base = global.Asc;

  // obras: las agregadas (GET /obras/registro). obra: el trabajo de aSa abierto en su ventana; ficha: sus datos;
  // edificio: lo de aSa en vivo (foto, cubicadores, cortado) y edificioLeido si ya llegó (cargando · listo · error ·
  // sin_respuesta, a los 60 s);
  // colorEdificio: «Color» del edificio (estado · cubicador).
  // protocolos: {id_proyecto: estado} (GET /protocolo/obras; protocolo.js lo mantiene al día).
  var est = { obras: [], obra: null, ficha: null, sec: 'estado', listo: false, admin: false, sinRespuesta: false,
              asaObras: null, protocolos: {}, hayPlantilla: true, edificio: null, edificioLeido: '',
              colorEdificio: 'estado' };

  // Los estados del protocolo de la obra, con su etiqueta (DESIGN_RULES: estado = etiqueta de color).
  var ESTADO_PROTOCOLO = {
    borrador: { txt: 'Borrador', tag: 'arm-tag arm-tag--warning' },
    revisado: { txt: 'Revisado con el cliente', tag: 'arm-tag arm-tag--info' },
    cerrado: { txt: 'Cerrado', tag: 'arm-tag arm-tag--success' }
  };

  function el(id) { return document.getElementById(id); }
  // Toneladas con un decimal (los kg de una obra son cientos de miles: en t se leen de un vistazo).
  function ton(kg) { return kg == null ? '—' : base.dec((Number(kg) || 0) / 1000, 1); }
  function esAdmin() { return ['admin', 'admin_calidad'].indexOf(global.currentRole) !== -1; }
  function tagEstado(estado) {
    var e = ESTADO_PROTOCOLO[estado] || { txt: estado, tag: 'arm-tag' };
    return '<span class="' + e.tag + '">' + base.esc(e.txt) + '</span>';
  }

  // POST a la API (JSON, o un archivo en FormData). Devuelve los datos, o null tras avisar el motivo del servidor.
  async function enviar(ruta, cuerpo, esArchivo) {
    var res, cabeceras = global.authHeaders();
    if (!esArchivo) cabeceras['Content-Type'] = 'application/json';
    try {
      res = await fetch(global.apiUrl(ruta), { method: 'POST', headers: cabeceras,
                                               body: esArchivo ? cuerpo : JSON.stringify(cuerpo || {}) });
    } catch (e) {
      global.showToast('Sin conexión. Vuelve a intentar.', 'error');
      return null;
    }
    if (res.status === 401) { global.logout(); return null; }
    var data = await res.json().catch(function () { return {}; });
    if (!res.ok) {
      global.showToast(typeof data.detail === 'string' ? data.detail : 'Error ' + res.status, 'error');
      return null;
    }
    return data;
  }

  var O = { est: est, el: el, ton: ton, esAdmin: esAdmin, tagEstado: tagEstado, enviar: enviar, protocolo: null,
            plantilla: null };
  ['esc', 'entero', 'fecha', 'quien', 'poner', 'decimal', 'dec', 'enc', 'sinTildes', 'mb', 'kpiKg', 'kpiM2',
   'postJson'].forEach(function (k) { O[k] = base[k]; });
  global.Obr = O;
})(window);
