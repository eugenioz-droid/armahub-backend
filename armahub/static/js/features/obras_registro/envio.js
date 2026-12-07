/* obras_registro/envio.js — el PDF y el envío por correo del Protocolo de cubicación (7-dic, programa fila 8.4;
 * SPECS §5.3). Los botones «PDF» y «Enviar» están en la barra del protocolo (protocolo.js), que guarda lo escrito
 * antes: el PDF y el correo llevan lo guardado.
 *
 *   GET  /protocolo/obra/{id}/pdf?version=n     el PDF de la versión a la vista (se abre en otra pestaña)
 *   POST /protocolo/obra/{id}/enviar            {version, para, mensaje}: el correo con el PDF; devuelve el registro
 *
 * El registro de envíos (fecha, versión, a quién, quién) llega con el protocolo (`envios`) y se ve en la ventana
 * «Enviar protocolo».
 */
(function (global) {
  'use strict';
  var A = global.Obr, esc = A.esc, el = A.el;
  // ctx: {vista, ruta(fin)} del protocolo abierto, que pasa protocolo.js.
  var est = { ctx: null, listo: false, ocupado: false };

  // El PDF se pide con fetch y no con un enlace: el token va en la cabecera (como el informe de Auditorías).
  async function pdf(ctx) {
    var res = await fetch(global.apiUrl(ctx.ruta('/pdf') + '?version=' + ctx.vista.protocolo.version),
                          { headers: global.authHeaders() }).catch(function () { return null; });
    if (res && res.status === 401) { global.logout(); return; }
    if (!res || !res.ok) { global.showToast('No se pudo generar el PDF.', 'error'); return; }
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
    var d = await A.enviar(est.ctx.ruta('/enviar'), { version: p.version, para: para, mensaje: el('obrPrEnviarMensaje').value });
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
