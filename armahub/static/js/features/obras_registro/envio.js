/* obras_registro/envio.js — el PDF y el envío por correo del Protocolo de cubicación (7-dic, programa fila 8.4;
 * SPECS §5.3). Los botones «PDF» y «Enviar» están en la barra del protocolo (protocolo.js), que guarda lo escrito
 * antes: el PDF y el correo llevan lo guardado.
 *
 *   POST /protocolo/obra/{id}/pdf               {version, laminas}: el PDF de la versión a la vista (otra pestaña)
 *   POST /protocolo/obra/{id}/enviar            {version, para, mensaje, laminas}: el correo con el PDF; devuelve el registro
 *
 * `laminas` (9-dic): lo dibujado de la versión guardada, en SVG, para que el PDF lo lleve como en pantalla: cada
 * Detalle de armadura respondido (el detalle armado y cada barra) y cada tabla dibujada (la figura de cada fila).
 *
 * El registro de envíos (fecha, versión, a quién, quién) llega con el protocolo (`envios`) y se ve en la ventana
 * «Enviar protocolo».
 */
(function (global) {
  'use strict';
  var A = global.Obr, esc = A.esc, el = A.el;
  // ctx: {vista, ruta(fin)} del protocolo abierto, que pasa protocolo.js.
  var est = { ctx: null, listo: false, ocupado: false };

  // Lo dibujado de la versión a la vista (lo guardado), con el mismo componente de la pantalla.
  function laminas(p) {
    var D = global.DetalleArmadura, out = {};
    ((p.contenido && p.contenido.secciones) || []).forEach(function (s) {
      (s.criterios || []).forEach(function (c) {
        var v = ((p.respuestas || {})[c.clave] || {}).valor;
        if (c.tipo === 'detalle' && D.respondido(c.detalle, v)) out[c.clave] = D.paraPdf(c.detalle, v);
        if (c.tipo === 'tabla' && c.figura && D.conLados(c.columnas) && Array.isArray(v) && v.length) {
          out[c.clave] = D.filasParaPdf(c.figura, c.columnas, v);
        }
      });
    });
    return out;
  }

  // El PDF se pide con fetch y no con un enlace: el token va en la cabecera (como el informe de Auditorías).
  async function pdf(ctx) {
    var p = ctx.vista.protocolo;
    var res = await fetch(global.apiUrl(ctx.ruta('/pdf')), {
      method: 'POST', headers: Object.assign({ 'Content-Type': 'application/json' }, global.authHeaders()),
      body: JSON.stringify({ version: p.version, laminas: laminas(p) })
    }).catch(function () { return null; });
    if (res && res.status === 401) { global.logout(); return; }
    if (!res || !res.ok) {
      var d = res ? await res.json().catch(function () { return null; }) : null;
      global.showToast((d && d.detail) || 'No se pudo generar el PDF.', 'error');
      return;
    }
    global.open(URL.createObjectURL(await res.blob()), '_blank');
  }

  function pintarRegistro() {
    var envios = est.ctx.vista.envios || [];
    el('obrPrEnvios').innerHTML = envios.map(function (e) {
      return '<tr><td>' + esc(e.cuando) + '</td><td class="num">v' + esc(e.version) + '</td><td>' + esc(e.para) +
        '</td><td>' + esc(e.por) + '</td></tr>';
    }).join('');
    el('obrPrEnviosTabla').style.display = envios.length ? '' : 'none';
    el('obrPrEnviosVacio').style.display = envios.length ? 'none' : '';
  }

  // «Para» parte con los destinatarios del último envío de la obra (se suele mandar de nuevo al mismo cliente).
  function abrir(ctx) {
    unaVez();
    est.ctx = ctx;
    var v = ctx.vista, p = v.protocolo, o = v.obra || {}, ultimo = (v.envios || [])[0];
    el('obrPrEnviarQue').innerHTML = esc(o.nombre || '') + ' · <strong>v' + esc(p.version) + '</strong> ' + A.tagEstado(p.estado) +
      ' · PDF adjunto';
    el('obrPrEnviarPara').value = ultimo ? ultimo.para : '';
    el('obrPrEnviarMensaje').value = '';
    pintarRegistro();
    global.showModal('obrPrEnviarModal');
    el('obrPrEnviarPara').focus();
  }

  function cerrar() { global.hideModal('obrPrEnviarModal'); }

  function ocupado(si) {
    est.ocupado = si;
    var b = el('obrPrEnviarBoton');
    b.disabled = si;
    b.textContent = si ? 'Enviando…' : 'Enviar';
  }

  async function enviar() {
    var para = el('obrPrEnviarPara').value.trim(), p = est.ctx.vista.protocolo;
    if (est.ocupado) return;
    if (!para) { global.showToast('Falta a quién enviarlo.', 'warning'); el('obrPrEnviarPara').focus(); return; }
    ocupado(true);
    var d = await A.enviar(est.ctx.ruta('/enviar'), { version: p.version, para: para, mensaje: el('obrPrEnviarMensaje').value,
                                                      laminas: laminas(p) });
    ocupado(false);
    if (!d) return;   // el servidor ya dijo por qué (correo inválido, correo no configurado…)
    est.ctx.vista.envios = d.envios;
    cerrar();
    global.showToast('Protocolo v' + p.version + ' enviado a ' + d.envios[0].para + '.', 'success');
  }

  function unaVez() {
    if (est.listo) return;
    est.listo = true;
    el('obrPrEnviarCerrar').addEventListener('click', cerrar);
    el('obrPrEnviarBoton').addEventListener('click', enviar);
    el('obrPrEnviarModal').addEventListener('click', function (ev) { if (ev.target === this) cerrar(); });
    document.addEventListener('keydown', function (ev) {
      if (ev.key === 'Escape' && global.isModalOpen && global.isModalOpen('obrPrEnviarModal')) cerrar();
    });
  }

  A.envio = { pdf: pdf, abrir: abrir };
})(window);
