/* mis_obras/visor.js — el plano en PDF, en una ventana (21-nov, SPECS §5.4 «Vista previa sin CAD»).
 *
 * ArmaScanner imprime el plano de trabajo a PDF (fondo blanco, el plano del calculista en gris,
 * las barras y los ciclos en color) y lo guarda en ArmaHub con el plano. Acá se muestra con el
 * visor del navegador (zoom, búsqueda de texto): es la foto del plano, no el DWG.
 *
 *   window.obrVerPlano(obra, plano, titulo)
 *     GET /armascanner/planos-linea/pdf?obra=&plano=  →  {url}  enlace firmado al PDF de la entrega del plano
 *     titulo (opcional): lo que se lee arriba (si no, el plano)
 *
 * La ventana se arma desde acá (no está en la plantilla) y reutiliza las clases de «Ver barras»
 * (.obr-modal, .obr-modal__caja, .obr-modal__cabeza, .arm-button, .obr-vacio). Va en un contenedor
 * .arm-ds.obr propio al final de la página: se puede abrir desde cualquier pestaña.
 * Cierran: «Cerrar», Esc y el clic fuera de la ventana.
 */
(function (global) {
  'use strict';

  var ID = 'obrVisorModal';
  var est = { pedido: 0, foco: null };

  var ESTILO =
    '.obr.obr-visor-raiz { padding: 0; display: block; background: transparent; }' +
    '.obr .obr-modal.obr-visor { padding: 16px 0; overflow: hidden; align-items: stretch; }' +
    '.obr .obr-visor .obr-modal__caja { max-width: none; width: calc(100% - 32px); height: 100%; margin: 0 auto;' +
    '  display: flex; flex-direction: column; }' +
    '.obr .obr-visor .obr-modal__cabeza h3 { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }' +
    '.obr .obr-visor__acciones { display: flex; gap: 8px; flex: none; }' +
    '.obr .obr-visor__acciones a.arm-button { text-decoration: none; }' +
    '.obr .obr-visor__cuerpo { flex: 1; min-height: 0; display: flex; border: 1px solid var(--arm-border);' +
    '  border-radius: var(--arm-radius-sm); background: var(--arm-background); overflow: hidden; }' +
    '.obr .obr-visor__cuerpo iframe { flex: 1; width: 100%; height: 100%; border: 0; background: #fff; }' +
    '.obr .obr-visor__cuerpo .obr-vacio { margin: auto; }';

  function el(id) { return document.getElementById(id); }

  function armar() {
    if (el(ID)) return;
    var estilo = document.createElement('style');
    estilo.textContent = ESTILO;
    document.head.appendChild(estilo);
    var raiz = document.createElement('div');
    raiz.className = 'arm-ds obr obr-visor-raiz';
    raiz.innerHTML =
      '<div id="' + ID + '" class="obr-modal obr-visor" style="display:none;" role="dialog" aria-modal="true" aria-labelledby="obrVisorTitulo">' +
        '<div class="obr-modal__caja">' +
          '<div class="obr-modal__cabeza">' +
            '<h3 id="obrVisorTitulo"></h3>' +
            '<div class="obr-visor__acciones">' +
              '<a class="arm-button" id="obrVisorAbrir" target="_blank" rel="noopener" style="display:none;">Abrir en pestaña nueva</a>' +
              '<button type="button" class="arm-button" id="obrVisorCerrar">Cerrar</button>' +
            '</div>' +
          '</div>' +
          '<div class="obr-visor__cuerpo">' +
            '<div class="obr-vacio" id="obrVisorEstado"></div>' +
            '<iframe id="obrVisorMarco" title="Plano en PDF" style="display:none;"></iframe>' +
          '</div>' +
        '</div>' +
      '</div>';
    document.body.appendChild(raiz);
    el('obrVisorCerrar').addEventListener('click', cerrar);
    el(ID).addEventListener('click', function (ev) { if (ev.target === this) cerrar(); });
    document.addEventListener('keydown', function (ev) {
      if (ev.key === 'Escape' && abierto()) cerrar();
    });
  }

  function abierto() {
    var m = el(ID);
    return !!(m && m.style.display !== 'none');
  }

  // Un solo estado a la vista: el aviso (cargando, sin PDF, error) o el PDF.
  function mostrar(aviso, url) {
    var marco = el('obrVisorMarco'), estado = el('obrVisorEstado'), abrir = el('obrVisorAbrir');
    estado.textContent = aviso || '';
    estado.style.display = url ? 'none' : '';
    marco.style.display = url ? '' : 'none';
    abrir.style.display = url ? '' : 'none';
    if (url) {
      marco.src = url;
      abrir.href = url;
    } else {
      marco.removeAttribute('src');
      abrir.removeAttribute('href');
    }
  }

  function cerrar() {
    est.pedido += 1;  // una respuesta que llegue después ya no se muestra
    mostrar('', '');
    el(ID).style.display = 'none';
    if (est.foco && est.foco.focus) est.foco.focus();
    est.foco = null;
  }

  global.obrVerPlano = async function (obra, plano, titulo) {
    armar();
    var pedido = est.pedido += 1;
    est.foco = document.activeElement;
    el('obrVisorTitulo').textContent = titulo || plano || 'Plano';
    mostrar('Cargando…', '');
    el(ID).style.display = 'flex';
    el('obrVisorCerrar').focus();
    var d = null;
    try {
      d = await global.apiGet('/armascanner/planos-linea/pdf?obra=' + encodeURIComponent(obra == null ? '' : obra) +
                              '&plano=' + encodeURIComponent(plano == null ? '' : plano));
    } catch (e) {
      d = null;
    }
    if (pedido !== est.pedido) return;  // se cerró, o se abrió otro plano, mientras se pedía
    if (!d) return mostrar('No se pudo abrir el PDF.', '');
    if (!d.url) return mostrar('Este plano no tiene PDF.', '');
    mostrar('', d.url);
  };

  global.obrCerrarVisor = cerrar;
})(window);
