/* mis_obras/comun.js — lo que comparten las piezas de la caluga Obras (3-dic, SPECS §5): el estado de la pantalla
 * y lo de siempre para escribir números, fechas y pedir a ArmaHub. Esto último es lo de la caluga ArmaScanner
 * (armascanner/comun.js, que se carga antes): Mis obras salió de ahí y no se duplica. Ver index.js.
 */
(function (global) {
  'use strict';
  var base = global.Asc;

  var est = { obras: [], obra: null, sec: 'planos', planos: [], asa: null, verBarras: null, plElemento: '', plBuscar: '',
              listo: false, admin: false, trabaja: false, asaObras: null, protocolos: {}, hayPlantilla: true };

  // Los estados del protocolo de la obra, con su etiqueta (DESIGN_RULES: estado = etiqueta de color).
  var ESTADO_PROTOCOLO = {
    borrador: { txt: 'Borrador', tag: 'arm-tag arm-tag--warning' },
    revisado: { txt: 'Revisado con el cliente', tag: 'arm-tag arm-tag--info' },
    cerrado: { txt: 'Cerrado', tag: 'arm-tag arm-tag--success' }
  };

  function el(id) { return document.getElementById(id); }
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

  var O = { est: est, el: el, esAdmin: esAdmin, tagEstado: tagEstado, enviar: enviar, protocolo: null, plantilla: null };
  ['esc', 'entero', 'fecha', 'quien', 'poner', 'decimal', 'dec', 'enc', 'sinTildes', 'mb', 'kpiKg', 'kpiM2',
   'postJson'].forEach(function (k) { O[k] = base[k]; });
  global.Obr = O;
})(window);
