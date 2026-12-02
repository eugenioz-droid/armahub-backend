// PROGRAMA C&D › CAPACIDAD (2-dic, SPECS §18.5) — lo único que Planificación escribe a mano.
// La plantilla de un día hábil, sábado y día reducido (kg por grupo), el margen de seguridad y,
// en el calendario, los días que no siguen la regla (feriado trabajado, 24-dic reducido, cierre).
// Reemplaza los pantallazos «Cap_mes» de la planilla.
(function (global) {
  'use strict';

  var C = global.PCyd;
  var EST = { mes: '', datos: null };
  var PLANTILLAS = [['habil', 'Día hábil'], ['sabado', 'Sábado'], ['reducido', 'Día reducido']];
  var TIPOS = [['auto', 'Calendario'], ['habil', 'Hábil'], ['sabado', 'Sábado'], ['reducido', 'Reducido'],
               ['cerrado', 'Cerrado'], ['manual', 'Manual']];

  function inputKg(attrs, valor, apagado) {
    return '<input type="number" min="0" class="arm-input pcyd-kg" ' + attrs + ' value="' + Math.round(valor || 0) + '"' +
      (apagado ? ' disabled' : '') + '>';
  }

  function pintarPlantilla(d) {
    C.$('pcydCapPlantilla').innerHTML = '<table class="arm-table"><thead><tr><th></th>' +
      C.GRUPOS.map(function (g) { return '<th class="num">' + C.NOMBRE[g] + '</th>'; }).join('') +
      '<th class="num">Total</th></tr></thead><tbody>' + PLANTILLAS.map(function (p) {
        var kg = d.plantilla[p[0]] || {};
        return '<tr><td>' + p[1] + '</td>' + C.GRUPOS.map(function (g) {
          return '<td class="num">' + inputKg('data-pl="' + p[0] + '" data-g="' + g + '"', kg[g]) + '</td>';
        }).join('') + '<td class="num"><b>' + C.num(C.total(kg)) + '</b></td></tr>';
      }).join('') + '</tbody></table>';
    C.$('pcydCapMargen').value = d.config.margen_pct || '';
    C.$('pcydCapUmbral').value = d.config.umbral_pct;
  }

  function segTipo(dia) {
    var actual = dia.ajustado ? dia.tipo : 'auto';
    return '<span class="pcyd-seg">' + TIPOS.map(function (t) {
      return '<button type="button" class="arm-button' + (t[0] === actual ? ' is-on' : '') + '" data-dia="' + dia.fecha +
        '" data-tipo="' + t[0] + '">' + t[1] + '</button>';
    }).join('') + '</span>';
  }

  function filaDia(dia) {
    var manual = dia.tipo === 'manual';
    var etiqueta = dia.feriado ? ' ' + C.tag('Feriado', '') : '';
    return '<tr' + (dia.tipo === 'cerrado' ? ' class="pcyd-apagado"' : '') + '><td>' + C.esc(C.fechaCorta(dia.fecha)) + etiqueta +
      '</td><td>' + segTipo(dia) + '</td>' + C.GRUPOS.map(function (g) {
        return '<td class="num">' + (manual ? inputKg('data-man="' + dia.fecha + '" data-g="' + g + '"', dia.kg[g])
          : C.num(dia.kg[g])) + '</td>';
      }).join('') + '<td><input type="text" class="arm-input" data-nota="' + dia.fecha + '" value="' + C.esc(dia.nota) +
      '" placeholder="Nota" style="min-height:30px;width:160px;"' + (dia.ajustado ? '' : ' disabled') + '></td></tr>';
  }

  function pintarDias(d) {
    var p = d.mes.split('-');
    C.$('pcydCapMes').textContent = ['Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio', 'Julio', 'Agosto', 'Septiembre',
      'Octubre', 'Noviembre', 'Diciembre'][+p[1] - 1] + ' ' + p[0];
    C.$('pcydCapDias').innerHTML = '<table class="arm-table"><thead><tr><th>Día</th><th>Tipo</th>' +
      C.GRUPOS.map(function (g) { return '<th class="num">' + C.NOMBRE[g] + '</th>'; }).join('') +
      '<th>Nota</th></tr></thead><tbody>' + d.dias.map(filaDia).join('') + '</tbody></table>';
  }

  async function cargar() {
    var d = await global.apiGet('/programa-cyd/capacidad' + (EST.mes ? '?mes=' + EST.mes : ''));
    if (!d) { C.$('pcydCapDias').innerHTML = '<div class="pcyd-vacio">No se pudo cargar la capacidad.</div>'; return; }
    EST.datos = d;
    EST.mes = d.mes;
    pintarPlantilla(d);
    pintarDias(d);
  }

  async function guardarPlantilla() {
    var plantilla = {};
    document.querySelectorAll('#pcydCapPlantilla [data-pl]').forEach(function (i) {
      plantilla[i.dataset.pl] = plantilla[i.dataset.pl] || {};
      plantilla[i.dataset.pl][i.dataset.g] = Number(i.value) || 0;
    });
    var r = await global.apiPostJson('/programa-cyd/capacidad/plantilla', { plantilla: plantilla,
      margen_pct: Number(C.$('pcydCapMargen').value) || 0, umbral_pct: Number(C.$('pcydCapUmbral').value) || 0 });
    if (!r || !r.ok) { C.aviso((r && r.detail) || 'No se pudo guardar.'); return; }
    C.ok('Capacidad guardada.');
    await cargar();
    C.recargarPrograma();
  }

  function datosDia(fecha, tipo) {
    var kg = {};
    document.querySelectorAll('#pcydCapDias [data-man="' + fecha + '"]').forEach(function (i) { kg[i.dataset.g] = Number(i.value) || 0; });
    var nota = document.querySelector('#pcydCapDias [data-nota="' + fecha + '"]');
    return { fecha: fecha, tipo: tipo, kg: kg, nota: nota ? nota.value : '' };
  }

  function diaDe(fecha) { return EST.datos.dias.filter(function (d) { return d.fecha === fecha; })[0]; }

  async function guardarDia(fecha, tipo) {
    var cuerpo = datosDia(fecha, tipo);
    // Al pasar a manual se parte de lo que el día tenía.
    if (tipo === 'manual' && !Object.keys(cuerpo.kg).length) cuerpo.kg = diaDe(fecha).kg;
    var r = await global.apiPostJson('/programa-cyd/capacidad/dia', cuerpo);
    if (!r || !r.ok) { C.aviso((r && r.detail) || 'No se pudo guardar el día.'); return; }
    await cargar();
    C.recargarPrograma();
  }

  function tipoActual(fecha) { var d = diaDe(fecha); return d.ajustado ? d.tipo : 'auto'; }

  function mover(n) {
    var p = EST.mes.split('-').map(Number), d = new Date(p[0], p[1] - 1 + n, 1);
    EST.mes = d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0');
    cargar();
  }

  function enganchar() {
    C.$('pcydCapGuardar').addEventListener('click', guardarPlantilla);
    C.$('pcydCapAnt').addEventListener('click', function () { mover(-1); });
    C.$('pcydCapSig').addEventListener('click', function () { mover(1); });
    C.$('pcydCapDias').addEventListener('click', function (e) {
      var b = e.target.closest('[data-tipo]');
      if (b) guardarDia(b.dataset.dia, b.dataset.tipo);
    });
    C.$('pcydCapDias').addEventListener('change', function (e) {
      var f = e.target.dataset.man || e.target.dataset.nota;
      if (f) guardarDia(f, tipoActual(f));
    });
  }

  C.paneles.cap = { cargar: cargar, enganchar: enganchar };
  global.__programaCydCapacidadTest = { filaDia: filaDia, segTipo: segTipo };
})(window);
