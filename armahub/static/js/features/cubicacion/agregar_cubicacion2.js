// ArmaHub — "Agregar Cubicación 2" (creador de lotes, maqueta Etapa 1f → cableado 5N.20).
// Sub-paso 1: contexto REAL (Obra·Ciclo·Eje) desde la API; la grilla/guardado siguen siendo
// maqueta (datos de ejemplo) y se cablean en sub-pasos 2-5.
//
// Estilo: scope global compartido (como el resto de features de cubicación). Las funciones
// ac2* se exponen en window (las llama el HTML via onclick). Estado en el objeto AC2 (NO se
// lee del DOM para el contexto). IDs 'ac2*'. Reusa /filters (obras + ciclos/ejes por obra),
// shared/api.js (apiGet) y shared/combobox.js (Combobox.crear).

/* Estado de la maqueta/creador. */
var AC2 = {
  render:true, tam:'m', tipo:'TODOS', orden:'piso', masiva:false, terminado:false, verMult:false,
  seleccion:{},    // { _id: true } — barras marcadas en modo masivo. Estado JS (NO en el DOM):
                   // así sobrevive a los re-renders de fila (antes se perdía → bug masivo).
  // Contexto real (vive en JS, no en el DOM):
  proyecto:null,   // id de la obra elegida (GET /filters → proyectos[].id)
  ciclo:'',        // ciclo elegido/escrito (texto libre)
  eje:'',          // eje/losa elegido/escrito (texto libre)
  sector:'',       // sector constructivo elegido (FUND/ELEV/VCIELO/LCIELO)
  estructura:'',   // estructura elegida (MURO/LOSA/VIGA/COLUMNA/FUNDACION/GENERAL)
  loteId:null,     // id GLOBAL del lote (para la API). null = aún no creado.
  loteNum:null,    // correlativo del lote DENTRO de la obra (lo que ve el usuario: #1, #2…)
  loteEstado:'',   // '' | 'borrador' | 'terminada'
  plano:'',        // M1.10: plano del despiece (edificio = un plano por lote/despiece)
  creando:false,   // flujo por etapas: true tras "Crear despiece" (etapa 2) hasta crear el lote o volver
  ctxFijado:false, // ciclo+eje confirmados con "Fijar" → habilita elegir Sector/Estructura (etapa 3)
  // 5N.20 sub-paso 1: la "tipología" (subtab MH/MV/TR/EC/TC/CB) ES el campo `marca` de la
  // barra (decisión de producto CERRADA). AC2.tipo = valor de `marca` que se asignará a las
  // barras nuevas. NO es un campo nuevo; el guardado (sub-paso siguiente) estampará marca=tipo.
  barras: [],  // vacío: se llena al agregar barras (＋ barra / ＋ barras M) o al cargar un lote
  // Estructuras del despiece abierto, tal como las devolvió GET /lotes/{id}/elementos
  // (las llena _ac2CargarEstructuras). No es una copia decorativa del listado: es de
  // donde la confirmación de borrado saca CUÁNTAS barras y CUÁNTOS kilos se van.
  _estructuras: []
};
var AC2_LADOS=['A','B','C','D','E','F','G','H','I'];
// Sectores constructivos (enum fijo, orden canónico de barras.py) — sin endpoint.
var AC2_SECTORES=['ELEV','LCIELO','VCIELO','FUND'];
// Estructuras y sus tipologías: se cargan de GET /tipologias (agrupado por estructura). Cada
// tipología trae sus `figuras`. AC2_TIPOS_MAP[estructura]=[{codigo,nombre,figuras}]. Fallback
// mínimo (catálogo _TIPOLOGIAS_SEED) por si la API no responde; 'GEN' = estructura GENERAL.
var AC2_ESTRUCTURAS=['MURO','LOSA','VIGA','COLUMNA','FUNDACION','GEN'];
// Estructuras VÁLIDAS por sector (regla del negocio): ELEV=vertical (muro/columna), LCIELO=losa,
// VCIELO=viga, FUND=fundación. GEN (GENERAL) sirve para todos. Evita combinaciones inconsistentes
// (ej. ELEV+Losa). Si un sector no está en el mapa, se permiten todas (fallback seguro).
var AC2_ESTRUCT_POR_SECTOR={
  ELEV:   ['MURO','COLUMNA','GEN'],
  LCIELO: ['LOSA','GEN'],
  VCIELO: ['VIGA','GEN'],
  FUND:   ['FUNDACION','GEN']
};
// ¿La estructura `e` es válida para el sector `s`? Sin sector elegido → todas (aún no filtra).
function ac2EstructValida(e, s){ if(!s) return true; var v=AC2_ESTRUCT_POR_SECTOR[s]; return !v || v.indexOf(e)>=0; }
var AC2_TIPOS_MAP={
  MURO:[{codigo:'MH'},{codigo:'MV'},{codigo:'TR'},{codigo:'EC'},{codigo:'TC'},{codigo:'CB'}],
  LOSA:[{codigo:'Fi'},{codigo:'Fs'},{codigo:"F'i"},{codigo:"F's"},{codigo:'F'},{codigo:"F'"},{codigo:"F+F'"},{codigo:'SP'},{codigo:'Rp'},{codigo:'TRL'},{codigo:'ESL'}],
  VIGA:[{codigo:'CBS'},{codigo:'CBS2'},{codigo:'CBSn'},{codigo:'CBI'},{codigo:'CBI2'},{codigo:'CBIn'},{codigo:'LT'},{codigo:'ES'},{codigo:'TRV'}],
  COLUMNA:[{codigo:'CB'},{codigo:'CB2'},{codigo:'CBn'},{codigo:'TRC'},{codigo:'ESC'}],
  FUNDACION:[{codigo:'Fi'},{codigo:'Fs'},{codigo:"F'i"},{codigo:"F's"},{codigo:'SPF'},{codigo:'TRF'}],
  GEN:[{codigo:'CB'},{codigo:'F'},{codigo:"F'"}]
};
// AC2_TIPOS = códigos de tipología de la estructura ACTUAL (subtabs). Se recalcula al elegir
// estructura (ac2SetEstructura). AC2_ORD_TIPO deriva del orden de esa lista.
var AC2_TIPOS=AC2_TIPOS_MAP.MURO.map(function(t){return t.codigo;});
var AC2_ORD_TIPO={}; AC2_TIPOS.forEach(function(t,i){ AC2_ORD_TIPO[t]=i; });
// Tamaños del render. Se agrandaron para que las ETIQUETAS (cotas/ángulos, que salen fuera del
// contorno) quepan sin cortarse. + XL para figuras densas.
// TAMAÑOS DEL DIBUJO (26-sep, maqueta aprobada). S y M son SILUETA MUDA: la forma —U, L,
// estribo— sin rótulos, porque las medidas que el dibujo repetía ya están en las celdas de
// al lado. Con eso la fila baja de ~88 px a ~42 y caben el doble de barras. L y XL conservan
// los rótulos para quien quiera leer el dibujo completo.
var AC2_TAM={ s:{w:56,h:28,mudo:true}, m:{w:72,h:34,mudo:true}, l:{w:160,h:118}, xl:{w:220,h:160} };
var AC2_DIAMS=[8,10,12,16,18,22,25,28,32,36];        // diámetros estándar (diametros.py)
// EL DIÁMETRO MARCA EL CAMBIO, NO EL VALOR (26-sep). Antes cada φ llevaba un gris de una
// rampa de diez tonos, para "ver de un vistazo un 18 donde iba 16". Fallaba justo ahí: 16 y
// 18 eran dos grises casi iguales, y además había que memorizar la rampa. Lo que el
// cubicador quiere es que el cambio le SALTE: ahora, cuando el φ de una fila es distinto al
// de la fila de arriba (dentro de su grupo), esa celda lleva barra ámbar y negrita. Un 18
// colado entre dieciséis queda rodeado por dos marcas. Un solo color, sin leyenda.
// El mapa se calcula en ac2Render sobre las filas VISIBLES en su orden (ac2CalcMarcasDiam);
// las filas se pintan leyendo de aquí, porque una fila sola no sabe quién tiene arriba.
var _ac2MarcaDiam={};
// Aire a la izquierda de la primera columna de cada grupo (φ y primer lado). «Pequeño, no
// mucho» (usuario 26-sep): 10 px. Lo aplica ac2Layout, que es quien conoce los grupos.
var AC2_PL=10;
// Id de la barra cuya fila está ACTIVA (tiene el foco). null = ninguna. Ver _ac2Init.
var _ac2FilaActiva=null;
function ac2CalcMarcasDiam(){
  var m={}, grupoCampo=ac2AgrupaPor(), prev=null, grupo=null;
  ac2Visibles().forEach(function(b){
    var g=grupoCampo?b[grupoCampo]:null;
    if (g!==grupo){ grupo=g; prev=null; }   // cada grupo parte de cero: la primera fila no marca
    var d=(b.diam==null||b.diam==='')?null:Number(b.diam);
    m[b._id]=(prev!=null && d!=null && d!==prev);
    prev=d;
  });
  _ac2MarcaDiam=m;
  return m;
}
var AC2_DIMKEYS=['dim_a','dim_b','dim_c','dim_d','dim_e','dim_f','dim_g','dim_h','dim_i'];

// Catálogo de figuras (GET /figuras-catalogo). _ac2Figuras[codigo] = {parciales,angulos,radio,geometria}.
var _ac2Figuras = {};
var _ac2Seq = 1;   // correlativo para _id estable de cada barra (handlers/id de fila)
// Pisos disponibles de la obra (combinados: existentes + plantilla), para el <select> de la
// grilla y el menú "＋barras M". Se cargan al elegir obra (GET /pisos-combinados).
var _ac2Pisos = [];   // ['S2','S1','P1',...] en orden lógico (subterráneos → P1..Pn → SM)

// Crea una barra NUEVA con el shape del backend (dim_a..i, marca, etc.). En un subtab la barra
// nace con esa tipología; en TODOS nace SIN marca (el cubicador la elige en el selector de la
// columna Tipología) — según diseño: en TODOS la barra nueva NO tiene tipología fija.
function ac2NuevaBarra(over){
  var b = { _id: _ac2Seq++, piso:'', marca:(AC2.tipo==='TODOS'?'':AC2.tipo),
            diam:null, cant:1, mult:1, figura:'', suf_tipo:'',
            dim_a:null,dim_b:null,dim_c:null,dim_d:null,dim_e:null,dim_f:null,dim_g:null,dim_h:null,dim_i:null,
            ang1:null,ang2:null,ang3:null,ang4:null, radio:null,
            rev:false, _invalida:false };
  if (over) for (var k in over) b[k]=over[k];
  return b;
}

// Qué slots pide una figura del catálogo (dims parciales, nº de ángulos, si usa radio).
// Portado de _acDimsDeFigura del v1. Si la figura no está en el catálogo → nada habilitado.
function ac2DimsDeFigura(codigo){
  var f = _ac2Figuras[codigo];
  if (!f) return { dims:[], angs:0, radio:false };
  var dims = (f.parciales||[]).map(function(L){ return 'dim_'+String(L).toLowerCase(); });
  return { dims:dims, angs:(f.angulos||[]).length, radio:!!f.radio };
}

// Largo por defecto de los lados EXTREMOS = 10 × diámetro, PERO en unidades coherentes: el
// diámetro está en MM y las medidas de la barra en CM. 10×φ(mm) = 10φ mm = φ cm.
// → extremo (cm) = FACTOR × diámetro(mm) / 10. Ej: φ10mm → 10cm; φ16mm → 16cm.
var AC2_FACTOR_EXTREMO=10;      // veces el diámetro
var AC2_MM_A_CM=10;             // 1 cm = 10 mm (el diámetro viene en mm; las medidas en cm)
var AC2_LARGO_INTERMEDIO=100;   // cm, estándar para lados intermedios
var AC2_MIN_LADO_REL=0.28;      // en el render, ningún lado se dibuja menor a 28% del lado más grande (evita que los chicos se pierdan)
// Valores por DEFECTO al elegir figura/diámetro (regla del cubicador, estilo ADetailer):
//  - Ángulos: los del CATÁLOGO de la figura (f.angulos), se rellenan al elegir figura.
//  - Lados EXTREMOS (1º y último parcial): AC2_FACTOR_EXTREMO × diámetro (al elegir diámetro).
//  - Lados INTERMEDIOS: AC2_LARGO_INTERMEDIO, al elegir figura.
//  - RADIO: NO se rellena (queda vacío para llenar a mano).
// Solo rellena celdas VACÍAS (no pisa lo que el usuario ya escribió).
function ac2AplicarDefaults(b, motivo){
  var f=_ac2Figuras[b.figura]; if(!f) return;
  var dims=(f.parciales||[]).map(function(L){ return 'dim_'+String(L).toLowerCase(); });
  var nExtremo=dims.length-1;   // índice del último lado
  if (motivo==='figura'){
    _ac2DefaultsDeFigura(b, f, dims, nExtremo);
  } else if (motivo==='diam'){
    if (b.figura && b.diam!=null) ac2RellenarExtremos(b, dims, nExtremo);
  }
}
function _ac2DefaultsDeFigura(b, f, dims, nExtremo){
  // LIMPIEZA: al cambiar de figura, borrar los slots que la NUEVA figura NO usa. Si no, quedan
  // valores "pegados" de la figura anterior y ac2Validar los marca como inválidos ("sobran").
  // Ej: de 3 lados (a,b,c) a 2 (a,b) → borra dim_c; de 2 ángulos a 0 → borra ang1/ang2.
  var _nAng=(f.angulos||[]).length;
  AC2_DIMKEYS.forEach(function(k){ if(dims.indexOf(k)===-1) b[k]=null; });   // dims que no usa
  for (var _ia=0; _ia<4; _ia++){ if(_ia>=_nAng) b['ang'+(_ia+1)]=null; }     // ángulos sobrantes
  if (!f.radio) b.radio=null;                                                // radio si no aplica
  // Ángulos del catálogo (valores reales de la figura).
  (f.angulos||[]).forEach(function(av,i){ var k='ang'+(i+1); if(i<4 && (b[k]==null||b[k]==='')) b[k]=Number(av); });
  // Lados intermedios (ni el primero ni el último).
  dims.forEach(function(k,idx){ if(idx>0 && idx<nExtremo && (b[k]==null||b[k]==='')) b[k]=AC2_LARGO_INTERMEDIO; });
  // Si ya hay diámetro, aprovecha para llenar los extremos también.
  if (b.diam!=null) ac2RellenarExtremos(b, dims, nExtremo);
}
function ac2RellenarExtremos(b, dims, nExtremo){
  // 10 × φ(mm) convertido a cm = φ(mm) × 10 / 10 = φ. (φ10mm→10cm, φ16mm→16cm.)
  var v8=AC2_FACTOR_EXTREMO*Number(b.diam)/AC2_MM_A_CM;
  if (dims.length>=1 && (b[dims[0]]==null||b[dims[0]]==='')) b[dims[0]]=v8;                 // primer lado
  if (nExtremo>0 && (b[dims[nExtremo]]==null||b[dims[nExtremo]]==='')) b[dims[nExtremo]]=v8; // último lado
}

// LARGO = suma de las dims que la figura usa (el radio NO suma). null si falta alguna o no hay
// figura. Espeja _largo_desde_figura del backend (lotes.py). El backend recalcula el definitivo.
function ac2Largo(b){
  if (!b.figura || !_ac2Figuras[b.figura]) return null;
  var info=ac2DimsDeFigura(b.figura), total=0;
  for (var i=0;i<info.dims.length;i++){ var v=b[info.dims[i]]; if(v==null||isNaN(v)) return null; total+=Number(v); }
  return total;
}
// PESO = 7850·π·(φ/2000)²·(largo/100)·cant·mult. Espeja _peso_teorico del backend (sin el factor
// de obra, que el backend aplica al guardar). Preview en pantalla.
function ac2Peso(b){
  var largo=ac2Largo(b);
  if (b.diam==null || largo==null) return null;
  var pu=7850*Math.PI*(Number(b.diam)/2000)*(Number(b.diam)/2000)*(largo/100);
  return pu*((Number(b.cant)||0)*(Number(b.mult)||1));
}
// Cantidad TOTAL = cant × mult (solo para mostrar; el peso YA incluye este factor). Coincide con
// cant_total del backend (lotes.py) y del importador (CANT del CSV = total).
function ac2CantTotal(b){ return ac2Num((Number(b.cant)||0)*(Number(b.mult)||1)); }
// Texto de la celda de peso: el valor, o "—" con pista de qué falta (φ o dims).
function ac2PesoTxt(b){
  var p=ac2Peso(b);
  if (p!=null) return ac2Num(p,1);
  if (ac2Largo(b)!=null && b.diam==null) return '<span style="color:#e57373;" title="Elige el diámetro (φ) para calcular el peso">—</span>';
  return '';
}

// Validación de geometría contra el catálogo (espeja validar_geometria del backend, catalogo.py):
// la figura EXIGE valor en sus slots (dims parciales, N ángulos, radio) y VACÍO en el resto.
// Devuelve el SET de columnas a marcar en rojo (faltan las que exige, sobran las que no usa).
function ac2TieneVal(v){ return v!=null && v!=='' && !isNaN(v); }
function ac2Validar(b){
  var rojas={};
  if (!b.figura) return { ok:true, rojas:rojas };   // sin figura aún → no se valida
  var info=ac2DimsDeFigura(b.figura);
  // Dims A-I: usa → debe tener; no usa → debe estar vacío.
  AC2_DIMKEYS.forEach(function(k){
    var usa=info.dims.indexOf(k)!==-1, tiene=ac2TieneVal(b[k]);
    if (_ac2SlotMal(usa, tiene)) rojas[k]=1;
  });
  // Ángulos: los primeros N exigen valor; el resto vacío.
  for (var i=0;i<4;i++){ var ak='ang'+(i+1), usa=i<info.angs, tiene=ac2TieneVal(b[ak]);
    if (_ac2SlotMal(usa, tiene)) rojas[ak]=1; }
  // Radio.
  var uR=info.radio, tR=ac2TieneVal(b.radio);
  if (_ac2SlotMal(uR, tR)) rojas['radio']=1;
  return { ok:Object.keys(rojas).length===0, rojas:rojas };
}
// Un slot está mal si la figura lo usa y está vacío, o no lo usa y trae valor.
function _ac2SlotMal(usa, tiene){ return (usa&&!tiene)||(!usa&&tiene); }

function ac2Esc(s){ return String(s==null?'':s).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c];}); }
function ac2Num(v,d){ if(v==null||v===''||isNaN(v)) return ''; return d? Number(v).toFixed(d): Math.round(Number(v)); }
// Render de la mini-figura desde la geometría REAL del catálogo, ESCALADA a las medidas que
// ingresó el usuario (dims {A:val,B:val,...} desde b.dim_a..i). Portado de _acMiniFigura del v1.
function ac2FigSvg(b){
  var t=AC2_TAM[AC2.tam];
  var f = _ac2Figuras[b.figura];
  var geo = f && f.geometria;
  if (geo && window.disenadorMotor && window.disenadorMotor.dibujarFigura) {
    var svg=_ac2FigSvgMotor(b, f, geo, t);
    if (svg!=null) return svg;
  }
  return _ac2FigSvgSinDibujo(b, t);
}
// Dibujo con el motor del Diseñador. null si el motor falló (se cae al "sin dibujo").
function _ac2FigSvgMotor(b, f, geo, t){
  var dims=_ac2DimsBarra(b);
  // PARAMÉTRICO: el motor, si la geometría trae `puntos` dibujados, los usa tal cual e IGNORA
  // las medidas. Para escalar con las dims reales, si la figura tiene `tramos` (y no usa radio
  // ni etiquetas manuales) le pasamos una copia SIN `puntos` → el motor reconstruye desde
  // tramos escalando a cada lado. En figuras con radio/etiquetas manuales dejamos el dibujo
  // original (deuda 5N.27: los radios aún no tienen geometría real).
  var tieneDims=Object.keys(dims).length>0;
  // Escalable = tiene tramos Y puntos dibujados (para tomar la orientación real), sin radio y sin
  // que las etiquetas SEAN los parámetros (etiquetas_manda). Antes se excluía escalable si había
  // CUALQUIER etiqueta, aunque fuera decorativa → figuras simples (ej. 101A recreada con una
  // etiqueta residual) mostraban la LETRA en vez del VALOR. Ahora solo las etiqueta-manda o con
  // radio caen al dibujo original (deuda 5N.27).
  var escalable=(tieneDims && geo.tramos && geo.tramos.length && geo.puntos && geo.puntos.length>=2
                 && !f.radio && !geo.etiquetas_manda);
  var esc=escalable ? _ac2GeoEscalada(geo, dims) : { geo:geo, todoCm:true };
  try { return '<span style="display:inline-block; vertical-align:middle;">' +
    // Trazo = φ real solo si los puntos se reconstruyeron en cm (escalable); si no, el motor
    // cae al nominal (`scale` no sería px/cm). φ en mm, como lo guarda la barra.
    window.disenadorMotor.dibujarFigura(esc.geo, dims, _ac2OpcionesDibujo(b, t, escalable, esc.todoCm)) + '</span>'; }
  catch(e){}
  return null;
}
// Medidas de la barra por letra de lado ({A:val,B:val,...}), sólo las numéricas.
function _ac2DimsBarra(b){
  var dims={};
  AC2_LADOS.forEach(function(L){ var v=b['dim_'+L.toLowerCase()]; if(v!=null && !isNaN(v)) dims[L]=Number(v); });
  return dims;
}
// PARAMÉTRICO SIN ROTAR: reconstruyo los PUNTOS conservando la DIRECCIÓN de cada segmento
// original (de geo.puntos → mantiene la orientación de la figura dibujada) pero con la
// LONGITUD nueva (dims). Reconstruir desde `tramos` puros rotaba la figura (siempre
// arrancaba hacia la derecha). Así escala cada lado y no cambia la orientación.
function _ac2GeoEscalada(geo, dims){
  var lg=_ac2LargosEscala(geo, dims);
  var geoUse={}; for(var kk in geo) geoUse[kk]=geo[kk];
  geoUse.puntos=_ac2PuntosEscalados(geo, lg.largos);             // puntos re-escalados, misma orientación
  geoUse.etiquetas=[];                                           // sin etiquetas decorativas sobre el valor
  // MOSTRAR EL VALOR en vez de la letra en cada lado.
  geoUse.tramos=geo.tramos.map(function(tr){
    var vv=dims[tr.lado]; var nt={}; for(var k2 in tr) nt[k2]=tr[k2];
    if (vv!=null) nt.lado=String(vv); return nt;
  });
  return { geo:geoUse, todoCm:lg.todoCm };
}
// Largo de cada lado: la medida real o, si no la tiene, el largo de grilla del dibujo.
// todoCm: ¿TODOS los lados traen medida real? `escalable` NO sirve como interruptor
// del grosor del trazo — se prende con UNA sola dim, y un lado sin medida conserva su
// largo de GRILLA, con lo que la escala deja de ser px/cm y el φ daría un grosor
// arbitrario (medido: dims vacías + φ32 daba 7.2 px donde tocaba el nominal 3.4).
function _ac2LargosEscala(geo, dims){
  var largos=[], todoCm=true;
  for (var mi=0; mi<geo.tramos.length && mi+1<geo.puntos.length; mi++){
    var dxm=geo.puntos[mi+1].x-geo.puntos[mi].x, dym=geo.puntos[mi+1].y-geo.puntos[mi].y;
    var l0=Math.sqrt(dxm*dxm+dym*dym)||1;
    var vm=dims[geo.tramos[mi].lado];
    if (vm!=null && !isNaN(vm) && vm>0) { largos.push(Number(vm)); }
    else { largos.push(l0); todoCm=false; }   // cayó a grilla → ya no es px/cm
  }
  return { largos:largos, todoCm:todoCm };
}
// LÍMITE A LADOS CHICOS: si un lado es enorme y otro diminuto, el motor escala todo al
// viewport y el chico se pierde. Comprimimos el rango dando a cada lado un mínimo relativo
// al lado más grande (AC2_MIN_LADO_REL). Se pierde algo de proporción realista (aceptado),
// pero los lados chicos siguen siendo visibles.
function _ac2PuntosEscalados(geo, largos){
  var maxLado=Math.max.apply(null, largos.concat([1]));
  var minLado=maxLado*AC2_MIN_LADO_REL;                          // piso visual por lado
  var op=geo.puntos, np=[{x:op[0].x, y:op[0].y}];
  for (var si=0; si<geo.tramos.length && si+1<op.length; si++){
    var dx=op[si+1].x-op[si].x, dy=op[si+1].y-op[si].y;
    var len0=Math.sqrt(dx*dx+dy*dy)||1;
    var lnew=Math.max(largos[si], minLado);                      // longitud nueva, no menor al piso visual
    var ux=dx/len0, uy=dy/len0;                                  // dirección unitaria original
    var last=np[np.length-1];
    np.push({ x:last.x+ux*lnew, y:last.y+uy*lnew });
  }
  return np;
}
function _ac2OpcionesDibujo(b, t, escalable, todoCm){
  return { width:t.w, height:t.h,
    // Silueta MUDA en S y M: sin letras ni ángulos, y menos margen porque no hay rótulos
    // que reservar sitio (el motor agranda el pad para que quepan; sin ellos, sobra).
    pad:Math.round(Math.min(t.w,t.h)*(t.mudo?0.12:0.22)),
    labels_auto:(t.mudo?false:undefined), angulos:(t.mudo?false:undefined),
    diam_mm:b.diam, metrico:(escalable && todoCm),
    // TINTA: la barra nacida del Enfierrador se DIBUJA azul, no sólo su fila. El criterio es
    // el VÍNCULO a la instancia (ac2BarraDeEstructura), el mismo del candado y del fondo de
    // fila — no el campo `origen`, que es una etiqueta y ya convive en dos versiones.
    color:(ac2BarraDeEstructura(b) ? window.disenadorMotor.TINTA_3D : window.disenadorMotor.TINTA) };
}
// Fallback: la figura NO tiene geometría dibujada en el catálogo (o el motor no cargó). Antes
// mostraba el código crudo (parecía "letras" = un error). Ahora muestra "sin dibujo" + el código
// en chico, con tooltip, para que se entienda que hay que dibujarla en el Diseñador (Catálogo).
// SIN FIGURA NO SE RESERVA LA CAJA ENTERA (25-sep). Una fila recién creada no tiene nada que
// dibujar, y el recuadro punteado de 70 px la hacía tan alta como una fila con dibujo: tres
// filas nuevas ocupaban media pantalla para mostrar tres rectángulos vacíos. Se deja una marca
// discreta; la caja aparece cuando hay figura, que es cuando hay algo que ver.
function _ac2FigSvgSinDibujo(b, t){
  if (!b.figura){
    return '<span title="Elige la figura para ver su dibujo" style="display:inline-block; width:'+t.w+'px; height:16px; vertical-align:middle; text-align:center; line-height:16px; color:#cfd8dc; font-size:11px;">▱</span>';
  }
  return '<span title="La figura '+ac2Esc(b.figura)+' no tiene dibujo en el catálogo. Dibújala en el Diseñador (tab Catálogo)." style="display:inline-block; width:'+t.w+'px; height:'+t.h+'px; border:1px dashed #cfd8dc; border-radius:3px; vertical-align:middle; text-align:center; line-height:1.1; color:#b0bec5; font-size:8px; padding:2px; box-sizing:border-box; overflow:hidden;">'+('sin dibujo · '+ac2Esc(b.figura))+'</span>';
}

// Orden de marca para agrupar (las conocidas primero en su orden; el resto al final alfabético).
function ac2OrdMarca(m){ return (m in AC2_ORD_TIPO) ? AC2_ORD_TIPO[m] : 90; }
// Orden de piso según la plantilla de la obra (_ac2Pisos: S2,S1,P1..Pn,SM). Los que no están
// en la plantilla van al final. Respeta el orden lógico configurado, más el manual (ac2MoverGrupo).
// Orden de un piso: índice en el orden manual (flechas) o en _ac2Pisos, aplicando la dirección
// GLOBAL asc/desc (_ac2PisoDir). Los no encontrados van siempre al final.
function ac2OrdPiso(p){
  var base=(_ac2PisosOrden.length?_ac2PisosOrden:_ac2Pisos);
  var i=base.indexOf(p); if(i<0) return 999999;
  return _ac2PisoDir<0 ? (base.length-1-i) : i;   // desc = invierte el índice
}
var _ac2PisosOrden=[];   // orden manual de grupos de piso (flechas subir/bajar); vacío = usa _ac2Pisos
var _ac2PisoDir=1;       // dirección global del orden por piso: 1 = ascendente, -1 = descendente

// AC2.orden ∈ 'creacion' | 'piso' | 'tipo'. Filtra por el subtab (o TODOS) y ordena/agrupa.
function ac2Visibles(){
  var arr = AC2.barras.filter(function(b){ return AC2.tipo==='TODOS' || b.marca===AC2.tipo; });
  if (AC2.orden==='creacion'){
    // Orden de CREACIÓN = el orden real en AC2.barras (por _id incremental).
    arr.sort(function(a,b){ return a._id-b._id; });
  } else if (AC2.orden==='piso'){
    arr.sort(function(a,b){ return (ac2OrdPiso(a.piso)-ac2OrdPiso(b.piso)) || (ac2OrdMarca(a.marca)-ac2OrdMarca(b.marca)) || (a._id-b._id); });
  } else { // 'tipo'
    arr.sort(function(a,b){ return (ac2OrdMarca(a.marca)-ac2OrdMarca(b.marca)) || (ac2OrdPiso(a.piso)-ac2OrdPiso(b.piso)) || (a._id-b._id); });
  }
  return arr;
}
// ¿Se agrupa la vista? (por piso o por tipología). En creación no se agrupa.
function ac2AgrupaPor(){ return (AC2.orden==='piso') ? 'piso' : (AC2.orden==='tipo' ? 'marca' : null); }
function ac2BarraPorId(id){ for(var i=0;i<AC2.barras.length;i++){ if(AC2.barras[i]._id===id) return AC2.barras[i]; } return null; }

// ── QUÉ COLUMNAS DE GEOMETRÍA NECESITA ESTA VISTA (25-sep) ────────────────────────────────
// La unión de lo que piden las figuras de las barras VISIBLES. Lo que no pide nadie no se
// pinta: reservar 9 lados + 4 ángulos + radio "por si acaso" dejaba media tabla en blanco
// (ningún despiece de la base pasa de 6 lados ni de 2 ángulos, y el radio no lo usa ninguno).
// Al cambiar una figura el conjunto puede crecer o encogerse; de eso se encarga ac2SetBarra,
// que en ese caso re-renderiza la tabla ENTERA (si no, la fila quedaría con más o menos
// celdas que la cabecera y la tabla se descuadra).
// Firma del último juego de columnas PINTADO. La usa ac2SetBarra para saber si un cambio de
// figura obliga a repintar la tabla entera en vez de sólo su fila.
var _ac2SigCols='';
function ac2ColsGeom(){
  var usa={}, angs=0, radio=false;
  var suma=function(cod){
    var info=ac2DimsDeFigura(cod);
    info.dims.forEach(function(k){ usa[k]=1; });
    if (info.angs>angs) angs=info.angs;
    if (info.radio) radio=true;
  };
  ac2Visibles().forEach(function(b){ if (b.figura) suma(b.figura); });
  // ESTABLE MIENTRAS SE TRABAJA EN UNA TIPOLOGÍA (26-sep, pedido del usuario: «que las
  // posiciones no varíen»). Además de las figuras de las barras visibles se cuentan las que
  // la tipología activa OFRECE (AC2_TIPOS_MAP): las columnas de medidas son las de la figura
  // más ancha de esa tipología y no se mueven cuando alguien escribe una figura nueva. En
  // TODOS, las de todas las tipologías de la estructura. Lo que sigue sin reservarse es lo
  // que NINGUNA figura de la estructura usa (G, H, I, α3, α4, R en la práctica).
  var tips=(AC2_TIPOS_MAP[AC2.estructura]||[]);
  if (AC2.tipo && AC2.tipo!=='TODOS') tips=tips.filter(function(t){ return t && t.codigo===AC2.tipo; });
  tips.forEach(function(t){
    (t && t.figuras || []).forEach(function(x){
      var cod=(typeof x==='string') ? x : (x && (x.codigo||x.figura));
      if (cod && _ac2Figuras[cod]) suma(cod);
    });
  });
  var dims=AC2_DIMKEYS.filter(function(k){ return usa[k]; });
  // PISO MÍNIMO: siempre al menos tres lados (con menos «se ve raro», y una vista de filas
  // recién creadas sin ninguna columna de medidas se vería rota).
  while (dims.length<3){ var sig_=AC2_DIMKEYS[dims.length]; if (dims.indexOf(sig_)<0) dims.push(sig_); else break; }
  dims=AC2_DIMKEYS.filter(function(k){ return dims.indexOf(k)>=0; });   // en orden A..I
  return { dims:dims, angs:angs, radio:radio,
           sig:dims.join(',')+'|'+angs+'|'+(radio?'r':'') };
}

// ── LA DISPOSICIÓN DE LA GRILLA, EN UN SOLO SITIO (26-sep) ───────────────────────────────
// Cabecera, filas, encabezados de grupo y <colgroup> salen de ESTA lista: mismo orden, mismo
// número de columnas, mismos anchos. Antes cada uno contaba por su cuenta y bastaba olvidar
// un `if (AC2.verMult)` para descuadrar la tabla.
// ANCHOS FIJOS (pedido del usuario: «es mejor que las cosas sean fijas»): con
// table-layout:fixed cada columna mide lo que dice aquí y no lo que le dé la gana al
// contenido; el sobrante lo absorbe la columna `esp` (vacía, sin ancho), que además deja Rev
// y las acciones PEGADAS A LA DERECHA. Orden, también del usuario: piso · tipología · sufijo
// | φ · cant · figura · forma · largo · peso | medidas | … rev · acciones.
function ac2Layout(){
  var g=ac2ColsGeom(), cols=[];
  var add=function(id,w,al,pl){ cols.push({ id:id, w:w, al:(al||'right'), pl:(pl||0) }); };
  if (AC2.masiva) add('sel',24,'center');
  add('piso',66,'left'); add('marca',62,'left'); add('suf',66,'left');
  add('diam',62,'right',AC2_PL); add('cant',60);
  if (AC2.verMult){ add('mult',60); add('cantt',54); }
  add('figura',62,'left');
  if (AC2.render) add('forma',AC2_TAM[AC2.tam].w+12,'left');
  add('largo',60); add('peso',64);
  g.dims.forEach(function(k,i){ add(k,62,'right',(i===0?AC2_PL:0)); });
  for (var a=1;a<=g.angs;a++) add('ang'+a,58);
  if (g.radio) add('radio',58);
  add('esp',null,'left');
  add('rev',40,'center'); add('acc',66,'left');
  var minW=cols.reduce(function(s,c){ return s+(c.w||0)+(c.pl||0); },0)+24;
  return { cols:cols, geom:g, minW:minW };
}
function ac2Colgroup(lay){
  return '<colgroup>'+lay.cols.map(function(c){
    return '<col'+(c.w?' style="width:'+(c.w+(c.pl||0))+'px;"':'')+'>';
  }).join('')+'</colgroup>';
}

function ac2Thead(){
  var h='<tr style="color:#666; background:#fafafa;">';
  // Solo en modo masivo, el check MACRO al inicio: marca/desmarca TODAS las barras visibles.
  // Borde derecho para separarlo VISUALMENTE de la columna Piso (antes se confundían).
  if (AC2.masiva) h+='<th style="padding:3px 6px; text-align:center; width:22px; border-right:1px solid #e0e0e0;"><input type="checkbox" id="ac2_selTodo" onclick="ac2SelTodo(this)" title="Marcar/desmarcar todas"/></th>';
  // Header Piso: al ordenar por piso, iconos ▲/▼ para ordenar TODOS los pisos asc/descendente.
  // Iconos ▲/▼ SIEMPRE visibles en el header de Piso (en las 3 vistas). Al presionarlos se ordena
  // por piso asc/descendente (si estabas en Creación o Tipología, cambia a orden por piso). Se
  // resaltan según la dirección activa solo cuando la vista ya es por piso.
  var pisoActivo=(AC2.orden==='piso');
  var ordPiso='<span style="margin-left:6px; white-space:nowrap;">'+
    '<span onclick="ac2OrdenarPisos(1)" title="Ordenar por piso, ascendente" style="cursor:pointer; font-size:10px; color:'+((pisoActivo&&_ac2PisoDir>0)?'#7EBA27':'#b0bec5')+';">▲</span>'+
    '<span onclick="ac2OrdenarPisos(-1)" title="Ordenar por piso, descendente" style="cursor:pointer; font-size:10px; margin-left:2px; color:'+((pisoActivo&&_ac2PisoDir<0)?'#7EBA27':'#b0bec5')+';">▼</span></span>';
  // LA CABECERA SALE DEL LAYOUT (ac2Layout): mismo orden y mismas columnas que las filas y el
  // colgroup. Aquí sólo se decide QUÉ DICE cada una. La unidad va en la cabecera (mm, cm, kg),
  // como en cualquier tabla de ingeniería. Tipología y Sufijo van siempre (25-sep): una barra
  // mal clasificada se corrige donde se cubica. Sufijo dice "(opc.)": era un campo vacío en el
  // recorrido del Tab y se leía como obligatorio. Cant.T sólo con Mult (26-sep): sin él repite
  // Cant. "Forma", no "Dibujo": en S y M es silueta muda.
  var lay = ac2Layout();
  _ac2SigCols = lay.geom.sig;   // queda anotado lo que se PINTÓ (ver ac2SetBarra)
  var sub=function(u){ return '<small style="display:block; font-weight:400; color:#90a4ae; font-size:9px;">'+u+'</small>'; };
  var ROT={
    piso:'Piso'+ordPiso, marca:'Tipología',
    suf:'Sufijo <span style="font-weight:400; color:#b0bec5; font-size:10px;">(opc.)</span>',
    diam:'φ'+sub('mm'), cant:'Cant', mult:'Mult', cantt:'Cant.T', figura:'Figura', forma:'Forma',
    largo:'Largo'+sub('cm'), peso:'Peso'+sub('kg'), radio:'R', rev:'Rev', esp:'', acc:''
  };
  var TIT={
    suf:'OPCIONAL. Sufijo que se concatena a la tipología SOLO al exportar a aSa; no altera la tipología del sistema ni es necesario para guardar.',
    mult:'Multiplicador (doble/triple malla)', cantt:'Cantidad total = Cant × Mult', rev:'Revisada por el cubicador'
  };
  lay.cols.forEach(function(c){
    if (c.id==='sel') return;   // ya emitida arriba (el check maestro)
    var rot = (c.id in ROT) ? ROT[c.id]
      : (c.id.indexOf('dim_')===0 ? AC2_LADOS[AC2_DIMKEYS.indexOf(c.id)] : (c.id.indexOf('ang')===0 ? 'α'+c.id.slice(3) : ''));
    h+='<th style="text-align:'+c.al+'; padding:3px 6px 3px '+(c.pl||6)+'px; overflow:hidden;"'+(TIT[c.id]?' title="'+TIT[c.id]+'"':'')+'>'+rot+'</th>';
  });
  h+='</tr>';
  return h;
}

// Estilos de celda reutilizables.
// SEPARADOR DE FILAS — gris OSCURO y solido (25-ago: «esta demasiado tenue»).
// El #f0f0f0 de antes practicamente no se veia sobre blanco. Primer intento: #b0bec5.
// El usuario lo probo y siguio corto («siguen estando un poco tenues»), asi que va a
// #78909c — blue grey 400, que sobre blanco se lee de corrido sin convertirse en una
// reja. Si aun asi queda corto, el siguiente escalon es #546e7a.
// SE DESCARTO LA SEGMENTADA EN NEGRO que el usuario planteaba como primera opcion: en
// una grilla de ~30 columnas, una linea de guiones repetida fila a fila genera un
// patron que vibra al recorrerla con la vista, y ademas una linea discontinua se lee
// como "provisional / cortar por aqui". Lo que hacia falta era CONTRASTE, no textura.
// (26-sep, maqueta aprobada) La línea oscura se reemplaza por CEBREADO: el fondo alternado
// separa las filas sin dibujar una raya por fila — el contraste que se pedía, sin reja. La
// línea queda muy tenue; la fuerte pasa al ENCABEZADO DE GRUPO (ac2GrupoHdr), que es donde
// de verdad cambia algo. El cebreado vive en CSS (agregar_cubicacion2.html, #ac2_grid).
var AC2_TDS='padding:2px 5px; border-top:1px solid #edf0f3;';
// input numérico editable en celda (clase .ac2cell = estilo Bar Manager). class ac2nav marca
// las celdas navegables con Tab/flechas tipo Excel (ac2NavKey). data-col/data-row para que
// ↑↓ vayan a la MISMA columna de la fila de arriba/abajo (robusto aunque las filas difieran).
function ac2Inp(id, campo, val, w, rojo, bloq){
  var wst = w ? ' style="width:'+w+'px;"' : '';
  // lote eliminado (histórico) o barra de una estructura del modelador → inputs bloqueados
  var ro = (ac2SoloLectura() || bloq) ? ' disabled' : '';
  return '<input type="number" value="'+(val==null?'':ac2Esc(val))+'" '+
    'class="ac2cell ac2nav'+(rojo?' rojo':'')+'" data-col="'+campo+'" data-row="'+id+'"'+wst+ro+' '+
    'onchange="ac2SetBarra('+id+',\''+campo+'\',this.value)" onkeydown="ac2NavKey(event,this)"/>';
}
// celda deshabilitada (la figura no usa ese slot).
// Celda que la figura NO usa: vacía y transparente, para no pelear con el cebreado ni con el
// fondo de la fila activa (antes traía su propio gris). `pl` = aire a la izquierda cuando es
// la primera columna de un grupo (ver AC2_PL).
function ac2CeldaOff(pl){ return '<td style="'+AC2_TDS+(pl?' padding-left:'+pl+'px;':'')+'"></td>'; }

// Navegación tipo Excel entre celdas editables (.ac2nav) de la grilla:
//   Tab / → / Enter  → siguiente celda a la DERECHA   ·  Shift+Tab / ←  → anterior
//   ↓ → misma columna, fila de abajo  ·  ↑ → fila de arriba
// Trabaja sobre el orden VISUAL de los inputs .ac2nav en el DOM y el nº de columnas por fila.
// TAB SOBRE UNA CELDA QUE RE-RENDERIZA LA FILA (figura, φ) — el defecto que reportaban
// (21-sep: «con TAB se sale del box o no avanza»). La navegacion corre en keydown y
// elige la celda siguiente de la fila VIEJA; recien despues, en el blur, dispara el
// onchange de la figura, que re-renderiza la fila (cambian las celdas de dims) y
// re-enfoca la celda editada. Dos resultados, los dos malos: el foco vuelve a
// «figura» en vez de avanzar, o cae en una celda que ya no existe y se va al body.
// Solucion: el handler deja anotada la INTENCION («me quiero mover a la columna X de
// la fila Y»), y el re-render la respeta en vez de volver a la celda editada.
var _ac2NavPendiente=null;   // { row, col } o null

window.ac2NavKey=function(ev, el){
  var k=ev.key;
  if (_ac2NavMasNumerico(ev, el, k)) return;
  if (_ac2NavIgnorar(k, el)) return;
  var grid=document.getElementById('ac2_grid'); if(!grid) return;
  var target=(k==='ArrowUp' || k==='ArrowDown') ? _ac2NavVertical(grid, el, k) : _ac2NavHorizontal(grid, el, ev, k);
  if (target) _ac2NavIr(target, el, ev);
};
// «+» DEL TECLADO NUMERICO = agregar una barra debajo de la fila actual, con su
// tipologia (mismo gesto que el «+» verde de la fila). Solo el numerico: el «+» de
// la fila superior (Shift+=) se deja pasar por si alguien lo escribe en un texto.
// Devuelve true si la tecla era ese «+» (ya atendida).
function _ac2NavMasNumerico(ev, el, k){
  if (!(k==='+' && ev.location===3 && !ac2SoloLectura())) return false;
  var idMas=el.getAttribute('data-row');
  if (idMas){ ev.preventDefault(); ac2CopiarTipologia(Number(idMas)); }
  return true;
}
// ¿La tecla no es de navegación, o la maneja el navegador?
function _ac2NavIgnorar(k, el){
  var navKeys={'Tab':1,'ArrowRight':1,'ArrowLeft':1,'ArrowUp':1,'ArrowDown':1,'Enter':1};
  if (!navKeys[k]) return true;
  // Datalist abierto (figura): ↑/↓ navegan la lista nativa; no interceptar.
  return !!((k==='ArrowUp'||k==='ArrowDown') && el.getAttribute('list'));
}
// ↑↓: ir a la MISMA columna (data-col) de la fila anterior/siguiente. Robusto aunque las
// filas tengan distinto nº de celdas (dims según figura).
function _ac2NavVertical(grid, el, k){
  var col=el.getAttribute('data-col');
  var filas=[].slice.call(grid.querySelectorAll('tr[id^="ac2row_"]'));
  var trAct=el.closest('tr'); var fi=filas.indexOf(trAct);
  var dir=(k==='ArrowUp')?-1:1;
  for (var r=fi+dir; r>=0 && r<filas.length; r+=dir){
    var cand=filas[r].querySelector('input.ac2nav[data-col="'+col+'"], select.ac2nav[data-col="'+col+'"]');
    if (cand) return cand;   // salta filas donde esa columna está deshabilitada
  }
  return null;
}
// ←→/Tab/ENTER: celda anterior/siguiente en el orden visual del DOM (inputs y selects). Enter
// avanza a la DERECHA igual que Tab (pedido del usuario). Shift+Tab/← retroceden.
function _ac2NavHorizontal(grid, el, ev, k){
  var NAV='input.ac2nav, select.ac2nav';   // celdas navegables (inputs Y selects: piso/φ/marca)
  var inputs=[].slice.call(grid.querySelectorAll(NAV));
  var i=inputs.indexOf(el); if(i<0) return null;
  var atras=(k==='ArrowLeft' || (k==='Tab'&&ev.shiftKey));
  var ni=atras? i-1 : i+1;
  var target=(ni>=0 && ni<inputs.length) ? inputs[ni] : null;
  // Enter/Tab en la última celda: prevenir el default (submit/blur) para no perder el foco.
  if (!target && (k==='Enter'||k==='Tab')) ev.preventDefault();
  return target;
}
function _ac2NavIr(target, el, ev){
  ev.preventDefault();
  // Si la celda que se abandona re-renderiza su fila al perder el foco (figura, φ),
  // el destino se anota para que el re-render lo honre. Se guarda por fila+columna
  // (no el elemento), porque el elemento destino puede ser reemplazado.
  var colAct=el.getAttribute('data-col');
  if (colAct==='figura' || colAct==='diam'){
    _ac2NavPendiente={ row:target.getAttribute('data-row'), col:target.getAttribute('data-col') };
  }
  target.focus(); if(target.select) target.select();
}

// FONDO + TÍTULO de una fila de la grilla — UNA sola escala de prioridades, en un solo lugar.
// La fila la pintan TRES caminos distintos (render completo ac2Fila, edición de una medida
// ac2ActualizarGeom y marcado masivo ac2PintarFilaSel); mientras cada uno traía su propia lista
// de colores, uno se quedaba atrás y el fondo terminaba MINTIENDO (el rosado "pegado" tras
// corregir una barra ya costó un fix). Con esta función los tres dicen lo mismo por construcción.
// Prioridad: el ERROR manda sobre el foco del usuario, y el foco sobre "ya está guardada" — una
// barra inválida tiene que verse aunque venga del Enfierrador y ya esté en la BD. (El ORIGEN
// estaba en medio de esa escala con un azul propio hasta el 25-ago; ver la nota de abajo.)
// Devuelve el título en CRUDO: quien lo meta en un atributo HTML
// es el que lo escapa (asignado a tr.title no se escapa nada).
function ac2EstiloFila(b, val){
  val = val || ac2Validar(b);
  if (b.figura && !val.ok)
    return { bg:'#fff5f5', tit:'Geometría inválida: revisa las celdas en rojo (faltan o sobran medidas para la figura '+(b.figura||'')+')' };
  if (AC2.masiva && AC2.seleccion[b._id])
    return { bg:'#e3f2fd', tit:'' };
  // LA BARRA DEL 3D YA NO PINTA SU FILA (25-ago). El usuario probó el dibujo en azul y
  // dijo: «el fondo azul de la fila eso sí no me gusta, déjalo blanco nomás como
  // siempre». Y tiene razón de fondo: la fila ya lleva TRES marcas de lo mismo —el
  // DIBUJO en azul, la insignia 3D y los campos deshabilitados— sobre una escala de
  // fondos que ya tenía rosado, celeste y verde.
  // Lo que sí se queda es el TÍTULO, que es el que dice CÓMO se edita.
  //
  // Y VA BLANCA SIEMPRE, no verde. Al sacar el azul se dejó caer a la cascada y la fila
  // aterrizaba en el verde de "guardada" (una barra del 3D siempre lo está). El usuario
  // lo vio y lo corrigió: «el color verde no me encantó, antes era blanco y me parece
  // que está bien que ese fondo sea siempre el mismo». Tiene sentido: el verde le sirve
  // al cubicador para saber qué alcanzó a guardar de lo que está tecleando, y una barra
  // del 3D nunca se teclea — nace guardada. Pintarla verde no le informa nada y le mete
  // ruido a la única pregunta que ese color contesta.
  var titEstr = '';
  if (ac2BarraDeEstructura(b)) {
    titEstr = 'Barra generada por el Enfierrador (estructura #'+b._instanciaId+'): se modifica reabriendo su estructura con el botón 3D de la fila.';
    return { bg:'', tit:titEstr };
  }
  // EL FONDO ES ÚNICO: BLANCO (decisión del usuario, 25-ago). «Creo que está bien que
  // ese fondo sea siempre el mismo… no necesitamos más ruido.»
  // Acá vivía el verde #f1f8e9 de "ya guardada". Se retira, y con él la última marca de
  // ESTADO en el fondo: lo que queda pintando fila son sólo dos cosas, y las dos son
  // TRANSITORIAS y accionables —el rosado de una barra con la geometría mal y el celeste
  // de lo que el usuario tiene marcado en masiva—. El origen de la barra lo dice su
  // DIBUJO (teal a mano, azul del 3D) y su insignia; el estado de guardado lo dice el
  // contador del botón 💾 («N barras por guardar»), que es donde el usuario ya mira
  // antes de guardar.
  // LO QUE SE PIERDE, dicho para que no se descubra tarde: mientras se teclean barras
  // nuevas, el verde era el único indicador POR FILA de cuál ya entró a la base. Si eso
  // hace falta, la forma de reponerlo SIN volver a pintar fondos es marcar la que está
  // PENDIENTE (una franja al borde izquierdo), que además es la que pide atención —
  // marcar lo normal y dejar sin marcar lo excepcional es al revés.
  return { bg:'', tit:titEstr };
}

function ac2Fila(b){
  var info = b.figura ? ac2DimsDeFigura(b.figura) : {dims:[],angs:0,radio:false};
  var val = ac2Validar(b);                          // {ok, rojas:{campo:1}}
  // Celda de dato con input; el input se marca ROJO (clase) si el campo está inválido.
  var bloq = ac2BarraDeEstructura(b);   // barra nacida del Enfierrador: solo lectura
  // LAS CELDAS SE ARMAN POR ID Y SE EMITEN EN EL ORDEN DEL LAYOUT (ac2Layout). La fila no
  // decide ni el orden ni cuántas columnas hay: lo decide el mismo sitio que la cabecera y el
  // colgroup, así no pueden descuadrarse. El aire de grupo (pl) también viene de ahí.
  var lay=ac2Layout();
  var PL={}; lay.cols.forEach(function(col){ PL[col.id]=col.pl||0; });
  var f={ b:b, val:val, bloq:bloq, dis:(bloq ? ' disabled' : ''), PL:PL };
  var c=_ac2CeldasFila(f);
  var h=_ac2AperturaFila(b, val);
  // EMISIÓN EN EL ORDEN DEL LAYOUT. Las de geometría se resuelven aquí: input si la figura de
  // ESTA barra usa ese lado/ángulo/radio, celda apagada si no (dos barras con figuras distintas
  // conviven en la misma tabla). `esp` es la columna elástica que empuja Rev y acciones a la
  // derecha: siempre vacía.
  lay.cols.forEach(function(col){ h+=_ac2CeldaEnLayout(col, c, info, f); });
  return h+'</tr>';
}
// <tr> de apertura de una fila: fondo/título (ac2EstiloFila) y la clase de la fila activa.
function _ac2AperturaFila(b, val){
  // Fondo/título de la fila: la escala completa vive en ac2EstiloFila (rosado inválida > celeste
  // seleccionada > azul Enfierrador > verde guardada > blanco). Se reusa la validación ya
  // calculada en ac2Fila para no validar la misma barra dos veces por fila.
  var est = ac2EstiloFila(b, val);
  var trStyle = est.bg ? ' style="background:'+est.bg+';"' : '';
  var trTitle = est.tit ? ' title="'+ac2Esc(est.tit)+'"' : '';
  // FILA ACTIVA (26-sep): la que tiene el foco lleva la clase; con ella se ven ⎘ y ✕ (＋ se ve
  // siempre) y una franja verde al borde. Sigue al FOCO, nunca al hover — ver _ac2Init.
  return '<tr id="ac2row_'+b._id+'"'+(b._id===_ac2FilaActiva?' class="ac2activa"':'')+trStyle+trTitle+'>';
}
// Celda de la columna `col` del layout: la ya armada en `c` o, si es de geometría, la que pide la figura.
function _ac2CeldaEnLayout(col, c, info, f){
  var id=col.id;
  if (c[id]!=null) return c[id];
  if (id.indexOf('dim_')===0) return (info.dims.indexOf(id)!==-1) ? _ac2TdDato(f,id,54,col.pl) : ac2CeldaOff(col.pl);
  if (id.indexOf('ang')===0){ var n=Number(id.slice(3)); return (n<=info.angs) ? _ac2TdDato(f,id,52,col.pl) : ac2CeldaOff(col.pl); }
  if (id==='radio') return info.radio ? _ac2TdDato(f,'radio',52,col.pl) : ac2CeldaOff(col.pl);
  return ac2CeldaOff(col.pl);
}
// Celda de dato numérico (lado, ángulo, radio) con su input; rojo si el campo está inválido.
function _ac2TdDato(f, campo, w, pl){
  var b=f.b;
  return '<td style="'+AC2_TDS+' text-align:right;'+(pl?' padding-left:'+pl+'px;':'')+'">'+ac2Inp(b._id,campo,b[campo],w,!!f.val.rojas[campo],f.bloq)+'</td>';
}
// <td> con el aire de grupo (pl) que le asigna el layout a la columna `id`.
function _ac2Tdc(f, id, extra, inner){ return '<td style="'+AC2_TDS+(f.PL[id]?' padding-left:'+f.PL[id]+'px;':'')+(extra||'')+'">'+inner+'</td>'; }
// Las celdas de la fila que no dependen de la figura, por id de columna.
function _ac2CeldasFila(f){
  var b=f.b, c={};
  // data-grp = valor del campo por el que se agrupa (piso o marca), para que el maestro del
  // header de grupo encuentre a sus hijos. En "creación" (sin agrupar) no hay maestro, da igual.
  if (AC2.masiva) c.sel=_ac2CeldaSel(b);
  c.piso=_ac2CeldaPiso(f);
  c.marca=_ac2CeldaMarca(f);
  // Sufijo de tipología: OPCIONAL. Se concatena a la tipología SOLO al exportar (aSa); NO
  // altera b.marca. Estado en b.suf_tipo. Input directo (no re-render). El placeholder dice
  // "opcional" en vez de un guión: como campo vacío en el recorrido del Tab se leía como
  // obligatorio y hay barras guardadas con un "." puesto sólo para salir del paso.
  c.suf=_ac2Tdc(f,'suf','',
    '<input type="text"'+f.dis+' value="'+ac2Esc(b.suf_tipo||'')+'" maxlength="20" class="ac2cell ac2nav" data-col="suf_tipo" data-row="'+b._id+'" style="width:56px; font-size:11px; padding:1px 3px;" onchange="ac2SetBarra('+b._id+',\'suf_tipo\',this.value)" onkeydown="ac2NavKey(event,this)" placeholder="opcional" title="OPCIONAL: no hace falta para guardar. Se concatena a la tipología solo al exportar a aSa."/>');
  c.diam=_ac2CeldaDiam(f);
  _ac2CeldasCantidad(f, c);
  // Figura (input+datalist del catálogo). Cambiarla re-renderiza SOLO la fila (cambian las dims).
  c.figura=_ac2Tdc(f,'figura','',
    '<input type="text"'+f.dis+' list="ac2_figDatalist" value="'+ac2Esc(b.figura)+'" class="ac2cell ac2nav" data-col="figura" data-row="'+b._id+'" style="width:54px; text-align:left;" onchange="ac2SetBarra('+b._id+',\'figura\',this.value)" onkeydown="ac2NavKey(event,this)" placeholder="fig"/>');
  if (AC2.render) c.forma='<td id="ac2dib_'+b._id+'" style="'+AC2_TDS+' overflow:hidden;">'+ac2FigSvg(b)+'</td>';
  // Largo y Peso (calculados en vivo) — solo lectura, con id para la actualización granular.
  // Van DESPUÉS de figura y forma (orden pedido por el usuario 26-sep): son el resultado.
  c.largo='<td id="ac2largo_'+b._id+'" style="'+AC2_TDS+' text-align:right; color:#1565c0; font-weight:600;">'+ac2Num(ac2Largo(b))+'</td>';
  c.peso='<td id="ac2peso_'+b._id+'" style="'+AC2_TDS+' padding-right:10px; text-align:right; color:#4E7F16; font-weight:600;">'+ac2PesoTxt(b)+'</td>';
  c.rev=_ac2CeldaRev(b);
  c.acc=_ac2CeldaAcciones(b, f.bloq);
  return c;
}
function _ac2CeldaSel(b){
  var gc=ac2AgrupaPor(); var grpVal=(gc==='piso')?(b.piso||''):b.marca;
  return '<td style="'+AC2_TDS+' text-align:center; border-right:1px solid #e0e0e0;"><input type="checkbox" class="ac2sel" data-grp="'+ac2Esc(grpVal)+'" data-id="'+b._id+'"'+(AC2.seleccion[b._id]?' checked':'')+' onclick="ac2SelFila(this)"/></td>';
}
// Piso: <select> con los pisos configurados de la obra. Si la barra trae un piso que no está
// en la lista (ej. retomado de un lote), se agrega como opción para no perderlo.
function _ac2CeldaPiso(f){
  var b=f.b;
  var pisosOps=_ac2Pisos.slice();
  if (b.piso && pisosOps.indexOf(b.piso)<0) pisosOps.unshift(b.piso);
  var opPiso='<option value=""'+(b.piso?'':' selected')+'>—</option>'+
    pisosOps.map(function(p){ return '<option'+(p===b.piso?' selected':'')+'>'+ac2Esc(p)+'</option>'; }).join('');
  // Piso OBLIGATORIO: si la barra ya tiene figura pero le falta el piso, se resalta en rojo (igual
  // que las medidas faltantes) para que el cubicador vea que debe elegirlo antes de guardar/revisar.
  var _pisoFalta = (b.figura && !ac2TienePiso(b));
  return _ac2Tdc(f,'piso', (AC2.masiva?' padding-left:12px;':''),
    '<select'+f.dis+' class="ac2cell ac2nav'+(_pisoFalta?' rojo':'')+'" data-col="piso" data-row="'+b._id+'" style="width:56px; text-align:left;'+(_pisoFalta?' background:#ffebee;':'')+'" onchange="ac2SetBarra('+b._id+',\'piso\',this.value)" onkeydown="ac2NavKey(event,this)">'+opPiso+'</select>');
}
// Tipología (marca) — SIEMPRE visible y editable, también dentro de un subtab: una barra mal
// clasificada se corrige donde se está cubicando. Cambiarla en un subtab la saca de esta vista
// (se va a la suya) — eso lo resuelve el re-render de ac2SetBarra.
// La opción vacía "— tipo —" SOLO existe mientras la barra no tenga tipología: ofrecerla
// siempre permitía DEJAR una barra sin tipología, que es data mala (en toda la BD no hay
// ninguna así). Sin tipología la barra no cuenta como completa y no se guarda.
function _ac2CeldaMarca(f){
  var b=f.b;
  var _tipoFalta = !(b.marca && String(b.marca).trim());
  var op=(_tipoFalta ? '<option value="" selected>— tipo —</option>' : '')+
    AC2_TIPOS.map(function(m){return '<option'+(m===b.marca?' selected':'')+'>'+m+'</option>';}).join('');
  return _ac2Tdc(f,'marca','',
    '<select'+f.dis+' class="ac2cell ac2nav'+(_tipoFalta?' rojo':'')+'" data-col="marca" data-row="'+b._id+'" onchange="ac2SetBarra('+b._id+',\'marca\',this.value)" onkeydown="ac2NavKey(event,this)" style="font-size:11px; padding:1px 2px;'+(_tipoFalta?' background:#ffebee;':'')+'">'+op+'</select>');
}
// φ (diámetro) — select de lista fija, navegable con teclado. Sin colores por valor (ver
// ac2CalcMarcasDiam): lo que se marca es el CAMBIO respecto de la fila de arriba.
function _ac2CeldaDiam(f){
  var b=f.b;
  var opd='<option value=""></option>'+
    AC2_DIAMS.map(function(d){ return '<option'+(Number(b.diam)===d?' selected':'')+'>'+d+'</option>'; }).join('');
  var _chg=!!_ac2MarcaDiam[b._id];
  return '<td style="'+AC2_TDS+' text-align:right;'+(f.PL.diam?' padding-left:'+f.PL.diam+'px;':'')+'"'+(_chg?' title="Diámetro distinto al de la fila de arriba"':'')+'>'+
     '<select'+f.dis+' class="ac2cell ac2nav'+(_chg?' ac2chg':'')+'" data-col="diam" data-row="'+b._id+'" onchange="ac2SetBarra('+b._id+',\'diam\',this.value)" onkeydown="ac2NavKey(event,this)" style="font-size:11px; padding:1px 2px;">'+opd+'</select></td>';
}
// Cant (unitaria) · Mult (multiplicador) · Cant.T (= cant×mult, SOLO LECTURA — no re-multiplica
// el peso, que ya usa cant×mult; solo informa el total).
// 56px (= .ac2cell, como las dims): con 40 una cantidad de 3+ cifras se CORTABA.
function _ac2CeldasCantidad(f, c){
  var b=f.b;
  c.cant=_ac2Tdc(f,'cant',' text-align:right;', ac2Inp(b._id,'cant',b.cant,56,false,f.bloq));
  // Mult y Cant.T van JUNTOS: Cant.T sólo tiene sentido cuando el multiplicador está a la
  // vista (si no, repite Cant). ac2ActualizarLargoPeso ya tolera que la celda no exista.
  if (AC2.verMult){
    c.mult=_ac2Tdc(f,'mult',' text-align:right;', ac2Inp(b._id,'mult',b.mult,56,false,f.bloq));
    c.cantt='<td id="ac2cantt_'+b._id+'" style="'+AC2_TDS+' text-align:right; color:#607d8b; font-weight:600;">'+ac2CantTotal(b)+'</td>';
  }
}
// Rev (revisada): solo marcable si la barra está COMPLETA y VÁLIDA (φ+figura+medidas ok).
function _ac2CeldaRev(b){
  var lista=ac2BarraLista(b);
  return '<td style="'+AC2_TDS+' text-align:center;"><input type="checkbox" class="ac2rev"'+(b.rev&&lista?' checked':'')+(lista?'':' disabled')+' onclick="ac2ToggleRev('+b._id+',this)" title="'+(lista?'Marcar/desmarcar revisada':'Completa la barra (φ, figura y sus medidas) para poder revisarla.')+'"/></td>';
}
// Acciones por fila. Una barra de estructura no se agrega, ni se duplica, ni se
// quita suelta: su única acción es REABRIR la estructura que la generó.
function _ac2CeldaAcciones(b, bloq){
  if (bloq){
    return '<td style="'+AC2_TDS+' white-space:nowrap;">'+
       // INSIGNIA DE TEXTO, NO EMOJI: un emoji lo dibuja la fuente del sistema, y uno que no
       // renderiza deja el control mudo (ya costó tres rondas). Dos letras en un recuadro
       // (.b3d, app.css) se leen en cualquier máquina.
       '<span class="b3d click" onclick="ac2AbrirEditor3D('+b._instanciaId+')" title="Abrir la estructura 3D que generó esta barra" style="margin-right:6px; color:#01579b;">3D</span>'+
       '<span title="Barra generada por el Enfierrador: se modifica reabriendo su estructura" style="color:#90a4ae;">🔒</span></td>';
  }
  return '<td style="'+AC2_TDS+' white-space:nowrap;">'+
     // ＋ SIEMPRE (es la acción que se usa todo el rato); ⎘ y ✕ sólo en la fila ACTIVA (clase
     // ac2accx, ocultas por CSS fuera de ella). Cuesta un clic más para borrar una fila lejana
     // —hay que entrar a ella—; ahorra unos sesenta glifos por pantalla. Maqueta aprobada 26-sep.
     '<span onclick="ac2CopiarTipologia('+b._id+')" title="Agregar barra '+ac2Esc(b.marca)+' debajo" style="color:#4E7F16; cursor:pointer; font-weight:700; margin-right:6px;">＋</span>'+
     '<span class="ac2accx" onclick="ac2Duplicar('+b._id+')" title="Duplicar" style="color:#1565c0; cursor:pointer; margin-right:6px;">⎘</span>'+
     '<span class="ac2accx" onclick="ac2Quitar('+b._id+')" title="Quitar" style="color:#c62828; cursor:pointer;">✕</span></td>';
}

// Header de grupo. porPiso=true muestra flechas para reordenar el grupo (subir/bajar). El check
// maestro de grupo (masiva) se genera con data-grp = valor del grupo.
function ac2GrupoHdr(valor, cnt, porPiso){
  // Columnas: [masiva] + Piso + [Tipología + Sufijo] + φ,Cant,[Mult],Cant.T,Largo,PesoTot,Figura(6+mult)
  //           + [Dibujo] + 9 lados + 4 áng + R + Rev + acciones.
  // Tipología + Sufijo SIEMPRE suman 2 (25-sep: dejaron de aparecer sólo en TODOS). Las de
  // geometría son las que esta vista muestra, no las 14 de antes (ver ac2ColsGeom).
  // El colspan abarca TODAS las columnas del layout (incluida la elástica `esp`): mismo
  // recuento que la cabecera y las filas, porque sale del mismo sitio.
  var cols = ac2Layout().cols.length;
  // Flechas para reordenar el PISO completo (solo en modo agrupado-por-piso). Botones claros con
  // texto "mover piso" para que se entienda que actúan sobre el grupo, no sobre una fila.
  // El nombre del grupo va en data-grp y el onclick lo lee de ahí — misma regla que los botones
  // de tipología: un piso con apóstrofe rompía el texto del onclick y la flecha no hacía nada.
  var b=function(dir,fl,tit){ return '<button data-grp="'+ac2Esc(valor)+'" onclick="ac2MoverGrupo(this.dataset.grp,'+dir+')" title="'+tit+'" '+
    'style="font-size:11px; line-height:1; padding:2px 6px; margin-left:4px; background:#fff; color:#4E7F16; border:1px solid #7EBA27; border-radius:3px; cursor:pointer;">'+fl+'</button>'; };
  var flechas = porPiso
    ? '<span style="float:right; white-space:nowrap; font-weight:400;"><span style="font-size:10px; color:#78909c; margin-right:2px;">mover piso</span>'+
      b(-1,'▲','Subir este piso')+b(1,'▼','Bajar este piso')+'</span>'
    : '';
  // El encabezado de grupo lleva AHORA la línea fuerte (2px) que antes iba en cada fila: es
  // donde de verdad cambia algo (otro piso, otra tipología). Clase ac2grupo: el cebreado del
  // CSS lo salta y ac2CalcMarcasDiam no lo cuenta.
  return '<tr class="ac2grupo" style="background:#f1f4f6;"><td colspan="'+cols+'" style="padding:5px 8px; border-top:2px solid #cfd8dc; font-weight:700; color:#37474f;">'+
    (AC2.masiva?'<input type="checkbox" class="ac2grp" data-grp="'+ac2Esc(valor)+'" onclick="ac2SelGrupo(this)" style="vertical-align:middle; margin-right:6px;" title="Marcar/desmarcar todo el grupo"/>':'')+
    '▎'+ac2Esc(valor||'(sin '+(porPiso?'piso':'tipo')+')')+' · '+cnt+' barra'+(cnt>1?'s':'')+flechas+'</td></tr>';
}

window.ac2Render=function(){
  var cont=document.getElementById('ac2_grid'); if(!cont) return;
  var renderEl=document.getElementById('ac2_render'); if(renderEl) AC2.render=renderEl.checked;
  var arr=ac2Visibles();
  // EMPTY STATE: sin barras aún, mostrar un mensaje según haya obra elegida o no.
  if (!arr.length) { _ac2RenderVacio(cont); return; }
  var grupoCampo=ac2AgrupaPor();   // 'piso' | 'marca' | null (creación = sin agrupar)
  ac2CalcMarcasDiam();             // qué φ cambia respecto de la fila de arriba (las filas lo leen)
  // tabular-nums: cifras del mismo ancho, así los números quedan alineados en columna aunque
  // la fuente sea proporcional. Es lo que hace que una tabla se lea como de ingeniería.
  // table-layout:fixed + colgroup (ac2Layout): cada columna mide lo que dice el layout, no lo
  // que le dé la gana al contenido, así la grilla NO se acomoda ni se mueve al escribir
  // (pedido del usuario 26-sep). Si no cabe, hay scroll horizontal (min-width), no apretón.
  var lay0=ac2Layout();
  var html='<table style="table-layout:fixed; width:100%; min-width:'+lay0.minW+'px; font-size:11px; border-collapse:collapse; white-space:nowrap; font-variant-numeric:tabular-nums;">'+ac2Colgroup(lay0)+'<thead>'+ac2Thead()+'</thead><tbody>';
  html+=_ac2FilasGrilla(arr, grupoCampo, lay0);
  html+='</tbody></table>';
  cont.innerHTML=html;
  // Lote ELIMINADO (histórico): grilla en gris y TODOS los controles bloqueados (solo consulta).
  if (ac2SoloLectura()){
    cont.style.opacity='0.75';
    cont.querySelectorAll('input,select,button').forEach(function(el){ el.disabled=true; });
  } else { cont.style.opacity=''; }
  ac2ActualizarContadores();                        // rollup + revisadas + inválidas (una sola fuente)
  if (AC2.masiva){ ac2SelSyncMaestros(); ac2SelResumen(); }   // refresca contador/maestros/macro desde el estado
  // El elemento ac2_ctx fue removido del layout: solo actualizarlo si existe (antes esta línea
  // hacía innerHTML sobre null → TypeError que ABORTABA ac2Render a la mitad y dejaba la UI y la
  // validación inconsistentes: la X no limpiaba, botones colgados, barras no se revalidaban).
  var cx=document.getElementById('ac2_ctx'); if(cx) cx.innerHTML=ac2CtxText();
};
// Las filas de la grilla: agrupadas (piso/tipología, con su encabezado de grupo) o en orden de creación.
function _ac2FilasGrilla(arr, grupoCampo, lay0){
  var html='';
  if (grupoCampo) {
    var porPiso=(grupoCampo==='piso'), actual=null;
    arr.forEach(function(b){
      var v=b[grupoCampo];
      if(v!==actual){ actual=v; html+=ac2GrupoHdr(v, arr.filter(function(x){return x[grupoCampo]===v;}).length, porPiso); }
      html+=ac2Fila(b);
    });
  } else {
    // Sin agrupar (orden por creación): separador SUTIL entre filas de distinto piso.
    var pisoAnt=null;
    arr.forEach(function(b){
      if (pisoAnt!==null && b.piso!==pisoAnt) html+='<tr class="ac2sep"><td colspan="'+lay0.cols.length+'" style="height:4px; background:#f5f7f5; border-top:2px solid #e3ebe0; padding:0;"></td></tr>';
      pisoAnt=b.piso; html+=ac2Fila(b);
    });
  }
  return html;
}
// Grilla sin barras visibles: mensaje según haya obra elegida o no.
function _ac2RenderVacio(cont){
    // LOS BOTONES VAN DENTRO DEL MENSAJE (25-sep): decir "usa ＋ barra" y dejar que el
    // usuario los busque arriba es mandarlo de viaje justo la primera vez, que es cuando
    // menos sabe dónde están. Son los MISMOS botones (llaman a lo mismo); arriba siguen.
    var msg, acciones='';
    if (!AC2.proyecto){
      msg = 'Elige una <b>obra</b> arriba para empezar a cubicar.';
    } else {
      // En TODOS también se agregan barras (26-sep): nacen sin tipología y se les elige en la fila.
      msg = (AC2.tipo==='TODOS')
        ? 'Este despiece todavía no tiene barras. Al agregar una aquí, elígele la <b>tipología</b> en su fila.'
        : 'Este despiece todavía no tiene barras en <b>'+ac2Esc(AC2.tipo)+'</b>.';
      acciones = '<div style="margin-top:12px; display:flex; gap:8px; justify-content:center; flex-wrap:wrap;">'+
        '<button onclick="ac2AgregarBarra()" style="font-size:13px; font-weight:600; padding:7px 16px; background:#7EBA27; color:#172408; border:none; border-radius:4px; cursor:pointer;">＋ barra</button>'+
        '<button onclick="ac2AgregarBarrasMulti()" title="Una barra por cada piso seleccionado" style="font-size:13px; font-weight:600; padding:7px 16px; background:#7cb342; color:#fff; border:none; border-radius:4px; cursor:pointer;">＋ barras M</button>'+
        '</div>';
    }
    cont.innerHTML='<div style="padding:26px 16px; text-align:center; color:#90a4ae; font-size:13px;">'+msg+acciones+'</div>';
    var rc=document.getElementById('ac2_revcount'); if(rc) rc.textContent='';
    var ro=document.getElementById('ac2_rollup'); if(ro) ro.innerHTML='';
    var cx=document.getElementById('ac2_ctx'); if(cx) cx.innerHTML=ac2CtxText();
}

// Texto de contexto REAL (obra/ciclo/eje/tipología elegidos), sin datos hardcodeados.
function ac2CtxText(){
  var obra = AC2.proyecto ? ('Obra '+ac2Esc(AC2.proyecto)) : '—';
  var partes=[obra];
  if (AC2.ciclo) partes.push('Ciclo '+ac2Esc(AC2.ciclo));
  if (AC2.eje)   partes.push('Eje '+ac2Esc(AC2.eje));
  if (AC2.tipo && AC2.tipo!=='TODOS') partes.push(ac2Esc(AC2.tipo));
  return 'contexto: <b>'+partes.join(' · ')+'</b>';
}

// ── SECTOR + ESTRUCTURA (FILA 2): chips clickeables. Se BLOQUEAN al elegir; desbloqueo solo
//    si el lote no tiene barras. La estructura define las tipologías (subtabs). ──
// Sector/Estructura NO se pueden tocar hasta CREAR el lote (antes se podían elegir sueltos, sin
// contexto). Y quedan bloqueados si ya hay barras o el lote está terminado (no se puede cambiar
// el sector de un lote con barras → rompería el modelo).
// Sector/Estructura se BLOQUEAN cuando el despiece ya tiene barras (para no cambiar su ubicación con
// data dentro) o está terminado/eliminado. En el FLUJO NUEVO se pueden elegir ANTES de que exista el
// lote (etapa 3: ciclo+eje listos, sin lote) → justamente al elegirlos se crea el lote. Por eso ya no
// se bloquea por "no hay lote"; solo por barras presentes o estado cerrado.
function ac2Bloqueado(){ return (AC2.barras.length>0) || AC2.loteEstado==='terminada' || AC2.loteEstado==='eliminado'; }
// Solo-lectura DURA: un lote eliminado es histórico congelado; no se edita nada de su grilla.
function ac2SoloLectura(){ return AC2.loteEstado==='eliminado'; }
// BARRA DE UNA ESTRUCTURA DEL MODELADOR: se ve, no se toca. Es el resultado de una
// receta — editarla suelta dejaría la estructura diciendo una cosa y el despiece otra,
// y la próxima regeneración pisaría el cambio sin avisar. Se modifica REABRIENDO la
// estructura en el Enfierrador (el botón 3D de la fila). El backend hace lo mismo:
// DELETE /lotes/{id}/barras/{id} responde 409 para estas barras.
// NO cubre el check de REVISADA: esa marca es del cubicador y el sync la conserva.
// EL DATO DE RAÍZ ES EL VÍNCULO A LA INSTANCIA (_instanciaId), no la etiqueta _origen: en la
// misma columna conviven 'template' (las históricas) y 'enfierrador' (las nuevas), y mañana
// puede aparecer otra etiqueta. Mirar el origen dejaba fuera del candado a barras que SÍ
// pertenecen a una estructura — el candado tiene que seguir al vínculo, que es el que hace
// que la próxima regeneración las pise.
function ac2BarraDeEstructura(b){ return !!(b && b._instanciaId!=null); }
// Reconcilia el TEXTO visible de los comboboxes de ciclo/eje hacia el estado. Necesario porque el
// combobox solo copia su texto a AC2 en el blur (con delay); si el usuario hace clic en un botón
// antes del blur, el texto se perdía (causa de lotes guardados sin ciclo/eje). Llamar SIEMPRE
// antes de crear el lote o guardar.
function _ac2LeerContexto(){
  if (_ac2CbCiclo){ var c=_ac2CbCiclo.getTexto(); if(c!=null) AC2.ciclo=String(c).trim(); }
  if (_ac2CbEje){   var e=_ac2CbEje.getTexto();   if(e!=null) AC2.eje=String(e).trim(); }
}

function ac2PintarSectorEstructura(){
  var bloq=ac2Bloqueado();
  var chip=function(txt,activo,onclick){
    var base='font-size:12px; padding:4px 12px; border-radius:14px; font-weight:600; margin:0;';
    if (activo) return '<span style="'+base+' border:1px solid #1565C0; background:#1565C0; color:#fff;">'+ac2Esc(txt)+'</span>';
    if (bloq)   return '<span style="'+base+' border:1px dashed #cfd8dc; background:#fff; color:#cfd8dc; cursor:not-allowed;">'+ac2Esc(txt)+'</span>';
    return '<button onclick="'+onclick+'" style="'+base+' border:1px solid #90a4ae; background:#fff; color:#546e7a; cursor:pointer;">'+ac2Esc(txt)+'</button>';
  };
  // Chip DESHABILITADO (no aplica): gris tenue, no clickeable (distinto del "bloqueado por barras").
  var chipOff=function(txt,tit){ var base='font-size:12px; padding:4px 12px; border-radius:14px; font-weight:600; margin:0;';
    return '<span title="'+ac2Esc(tit||'')+'" style="'+base+' border:1px solid #eceff1; background:#f7f8f9; color:#cfd8dc; cursor:not-allowed;">'+ac2Esc(txt)+'</span>'; };
  var sc=document.getElementById('ac2_sectorChips');
  if (sc) sc.innerHTML=AC2_SECTORES.map(function(s){ return chip(s, AC2.sector===s, "ac2SetSector('"+s+"')"); }).join(' ');
  var ec=document.getElementById('ac2_estructChips');
  if (ec) ec.innerHTML=AC2_ESTRUCTURAS.map(function(e){
    var lbl=(e==='GEN'?'GENERAL':e);
    // Estructura no válida para el sector elegido → chip deshabilitado (regla ELEV/LCIELO/VCIELO/FUND).
    if (AC2.sector && !ac2EstructValida(e, AC2.sector)) return chipOff(lbl, 'No aplica a '+AC2.sector);
    return chip(lbl, AC2.estructura===e, "ac2SetEstructura('"+e+"')");
  }).join(' ');
  var lk=document.getElementById('ac2_sectorLock');
  if (lk) lk.textContent = bloq ? '🔒 bloqueado (hay barras) — para cambiar, descarta/elimina el despiece' : '';
  ac2PintarPlano();   // M1.10: el plano vive en esta misma fila
}
window.ac2SetSector=function(s){ if(ac2Bloqueado()) return;
  AC2.sector=s;
  // Si la estructura ya elegida NO aplica al nuevo sector, se resetea (evita ELEV+Losa colgado).
  if (AC2.estructura && !ac2EstructValida(AC2.estructura, s)){ AC2.estructura=''; AC2_TIPOS=[]; ac2PintarSubtabs(); }
  ac2PintarSectorEstructura(); ac2ActualizarBotonesCrear();
  ac2ActualizarCabecera();   // el sector se lee en la línea de contexto: hay que repintarla
};
window.ac2SetEstructura=function(e){
  if(ac2Bloqueado()) return;
  if(!ac2EstructValida(e, AC2.sector)){ return; }   // defensa: no permitir una estructura inválida para el sector
  AC2.estructura=e;
  // Las tipologías (subtabs) dependen de la estructura (en su orden funcional del catálogo).
  _ac2FijarTiposDeEstructura(e);
  ac2PintarSectorEstructura(); ac2PintarSubtabs();
  // El botón "3D Enfierrador" depende del elemento, así que se repinta al cambiarlo: si no,
  // quedaba encendido/apagado según la estructura ANTERIOR hasta la próxima recarga del lote.
  ac2ActualizarCabecera();
  // Entrar por defecto a la PRIMERA tipología (no a TODOS) → los botones de crear ya quedan
  // habilitados y el flujo es directo. Si la estructura no tuviera tipologías, cae a TODOS.
  ac2SetTipo(AC2_TIPOS.length ? AC2_TIPOS[0] : 'TODOS');
  // FLUJO POR ETAPAS: el lote se crea AHORA (al completar sector+estructura), NO al presionar "Crear
  // despiece" con solo ciclo+eje. Así el despiece nunca aparece en el histórico sin su ubicación
  // completa (ciclo+eje+sector). Solo si aún no hay lote y el contexto está completo.
  if (!AC2.loteId && AC2.proyecto && AC2.ciclo && AC2.eje && AC2.sector && AC2.estructura){
    ac2CrearLote();
  }
};

// ── M1.10 · PLANO del despiece (chip fijo ↔ input editable) ──────────────────
// Estado en AC2.plano. Se pinta como chip verde (parece fijo); click en el chip lo
// vuelve editable; al salir/Enter se fija y persiste. Solo editable en borrador.
function ac2PintarPlano(){
  var inp=document.getElementById('ac2_planoInput'), chip=document.getElementById('ac2_planoChip');
  if(!inp||!chip) return;
  var editable = AC2.loteEstado==='borrador' || !AC2.loteId;
  var val=(AC2.plano||'').trim();
  if (val){
    chip.textContent='📄 '+val;
    chip.style.display='inline-block';
    chip.style.cursor=editable?'pointer':'default';
    chip.title=editable?'Click para editar el plano':'Plano fijo (despiece terminado)';
    inp.style.display='none';
  } else {
    // sin plano aún: input visible si editable, nada si no
    chip.style.display='none';
    inp.style.display=editable?'inline-block':'none';
  }
}
window.ac2EditarPlano=function(){
  if (!(AC2.loteEstado==='borrador' || !AC2.loteId)) return;   // terminado = fijo de verdad
  var inp=document.getElementById('ac2_planoInput'), chip=document.getElementById('ac2_planoChip');
  if(!inp||!chip) return;
  inp.value=AC2.plano||''; chip.style.display='none'; inp.style.display='inline-block'; inp.focus(); inp.select();
};
window.ac2FijarPlano=async function(){
  var inp=document.getElementById('ac2_planoInput'); if(!inp) return;
  var nuevo=(inp.value||'').trim().slice(0,60);
  if (nuevo===(AC2.plano||'')){ ac2PintarPlano(); return; }   // sin cambio
  AC2.plano=nuevo;
  ac2PintarPlano();
  _ac2PintarResumen();   // el plano se muestra en la línea de contexto del editor
  // Persistir si ya hay lote (si aún no, se guarda al crearlo — ver ac2CrearLote).
  if (AC2.loteId && AC2.loteEstado==='borrador'){
    var r=await _ac2Patch('/lotes/'+AC2.loteId+'/plano', { plano:nuevo });
    if (!r.ok){ alert('No se pudo guardar el plano.'); }
  }
};

// Genera los botones de subtab de tipología según AC2_TIPOS + TODOS.
function ac2PintarSubtabs(){
  var cont=document.getElementById('ac2_subtabs'); if(!cont) return;
  var h='<span style="font-size:11px; color:#607d8b; font-weight:700; margin-right:8px;">Tipología:</span>';
  // EL CÓDIGO VA EN data-tipo, NO PEGADO DENTRO DEL onclick (bug reportado 25-sep). Con F'i,
  // F's y F' (losa, fundación, gen) el apóstrofe cerraba el texto del onclick antes de tiempo y
  // el clic moría sin ningún error visible: esas tipologías estuvieron muertas en el editor
  // desde que existe (0 barras manuales con ellas; las 1.929 que hay entraron por CSV).
  // Escapar con ac2Esc NO lo arregla: el navegador decodifica la entidad ANTES de que el JS
  // lea el onclick, así que 'F&#39;i' vuelve a ser 'F'i' adentro. Lo que sirve es no construir
  // código a partir de datos: el dato vive en un atributo y el onclick lo LEE de ahí.
  AC2_TIPOS.forEach(function(t){ h+='<button id="ac2t_'+ac2Esc(t)+'" data-tipo="'+ac2Esc(t)+'" onclick="ac2SetTipo(this.dataset.tipo)" class="ac2tab">'+ac2Esc(t)+'</button>'; });
  // TODOS no es una tipología, es una VISTA (ver todas juntas). Va separado y con otra
  // pinta: mezclado entre los chips parecía una tipología más de la estructura.
  h+='<span style="width:1px; height:22px; background:#ddd; margin:0 10px;"></span>';
  h+='<button id="ac2t_TODOS" onclick="ac2SetTipo(\'TODOS\')" class="ac2tab vista" title="Ver todas las tipologías juntas (no es una tipología)">TODOS</button>';
  cont.innerHTML=h;
}

// Habilita ＋barra/＋barras M solo con LOTE creado + sector + estructura + un subtab (no TODOS).
// TAMBIÉN EN TODOS (26-sep, pedido del usuario). El bloqueo «entra a una tipología para
// agregar» existía porque la barra nueva nacía sin tipología y no había dónde ponérsela: la
// columna Tipología sólo se veía en TODOS y ahí no se podía crear. Desde que la tipología se
// ve y se edita en cada fila (25-sep) el bloqueo sobra: en TODOS la barra nace sin
// tipología, la celda queda en rojo y no cuenta como completa hasta que se elige.
function ac2ActualizarBotonesCrear(){
  var puede = AC2.loteId && AC2.sector && AC2.estructura && AC2.loteEstado!=='terminada';
  ['ac2_barraBtn','ac2_barrasMBtn'].forEach(function(bid){
    var btn=document.getElementById(bid); if(!btn) return;
    btn.disabled=!puede; btn.style.opacity=puede?'1':'0.45'; btn.style.cursor=puede?'pointer':'not-allowed';
    btn.title=puede?'':(!AC2.loteId?'Crea el lote primero (Obra, Ciclo y Eje).':(!AC2.sector||!AC2.estructura?'Elige Sector y Estructura primero.':'El despiece está terminado.'));
  });
}

// Cabecera del formulario según haya lote o no:
//  - SIN lote: se muestra "🆕 Crear lote" (pintado vivo si obra+ciclo+eje listos) y se ocultan
//    guardar/terminar/eliminar (no hay lote sobre el cual actuar).
//  - CON lote: se ocultan Crear lote; se muestran 💾 guardar, 🚩 terminar, ✕ descartar y 🗑 eliminar.
// En lote TERMINADO/bloqueado, la única acción real es 🗑 Eliminar (el resto queda deshabilitado).
function ac2ActualizarCabecera(){
  var hayLote=!!AC2.loteId, terminado=(AC2.loteEstado==='terminada'), eliminado=(AC2.loteEstado==='eliminado');
  // Botón Crear lote: visible solo sin lote; pintado vivo si la ubicación está completa.
  // Leemos las 3 fuentes DIRECTO del DOM/estado en el momento (no dependemos de que los eventos
  // onElegir/onInput hayan corrido antes): obra del BuscadorObra, ciclo/eje del texto visible.
  _ac2LeerContexto();
  if (_ac2CbObra){ var oid=_ac2CbObra.getId(); if(oid) AC2.proyecto=oid; }
  _ac2PintarBotonCrearLote(hayLote);
  _ac2Mostrar('ac2_bandera', hayLote && !eliminado); _ac2Mostrar('ac2_guardarBtn', hayLote && !eliminado);
  _ac2Mostrar('ac2_descartarBtn', hayLote);   // la X (cerrar/volver) sigue disponible siempre
  _ac2Mostrar('ac2_eliminarBtn', hayLote && !eliminado);   // ya eliminado → no se puede re-eliminar
  // Botón "3D Enfierrador" (Modelador): visible en un despiece BORRADOR (donde se pueden agregar barras).
  _ac2Mostrar('ac2_modelador3dBtn', hayLote && !eliminado && !terminado);
  _ac2PintarBoton3D();
  _ac2PintarCorregirContexto(hayLote);
  // En terminado, guardar/terminar quedan inertes; Eliminar sigue vivo. En eliminado, todo inerte
  // salvo la X (para salir y crear otro lote).
  _ac2Inerte('ac2_guardarBtn', terminado); _ac2Inerte('ac2_bandera', terminado);
  // Flujo por etapas: tras ajustar la cabecera, decidir qué BLOQUES se muestran según la etapa.
  ac2AplicarEtapa();
}
// show(id, on, disp): al MOSTRAR usa el display correcto (por defecto '' = block; para los
// contenedores flex hay que pasar 'flex', si no style.display='' los resetea a block y rompe el
// layout en línea de la fila de contexto). Al ocultar, 'none'.
function _ac2Mostrar(id, on, disp){ var el=document.getElementById(id); if(el) el.style.display=on?(disp||''):'none'; }
// Botón visible pero inerte (deshabilitado y atenuado) cuando `off`.
function _ac2Inerte(id, off){ var el=document.getElementById(id); if(!el) return; el.disabled=off; el.style.opacity=off?'0.45':'1'; el.style.cursor=off?'not-allowed':'pointer'; }
function _ac2PintarBotonCrearLote(hayLote){
  var listo = AC2.proyecto && AC2.ciclo && AC2.eje;
  var crear=document.getElementById('ac2_crearLoteBtn');
  if (!crear) return;
  crear.style.display=hayLote?'none':'';
  crear.style.background=listo?'#7EBA27':'#eceff1';
  crear.style.color=listo?'#fff':'#90a4ae';
  crear.style.cursor=listo?'pointer':'not-allowed';
  crear.title=listo?'Crear el despiece y empezar a cubicar':'Completa Obra, Ciclo y Eje/Losa.';
}
// ...y APAGADO si el editor todavía no sabe modelar el elemento de este despiece (hoy: losa).
// No se decide con una lista de acá: se le pregunta al propio editor, que es quien sabe qué
// elementos tiene completos. Con el editor aún sin cargar no se opina (queda encendido): la
// puerta templateEditorAbrirEnObra lo frena igual y con el motivo escrito. Esto es la cortesía
// de no dejar clicar hacia un aviso, no la protección.
function _ac2PintarBoton3D(){
  var b3d=document.getElementById('ac2_modelador3dBtn');
  if (!b3d) return;
  var puede3d = (typeof window.templateEditorPuedeModelar!=='function') || !AC2.estructura ||
                window.templateEditorPuedeModelar(AC2.estructura);
  b3d.disabled=!puede3d;
  b3d.style.opacity=puede3d?'1':'0.45';
  b3d.style.cursor=puede3d?'pointer':'not-allowed';
  b3d.title=puede3d ? 'Modelar la estructura y cargar sus barras al despiece'
    : ('El editor 3D todavía no modela '+String(AC2.estructura||'').toLowerCase()+
       ': las barras de este despiece se ingresan a mano en la grilla.');
}
// Editar ciclo/eje: en un despiece BORRADOR (con o sin barras) se puede corregir la ubicación. Con
// barras es más delicado (reasigna todas), pero también sin barras (recién creado). En
// terminado/eliminado no aplica.
function _ac2PintarCorregirContexto(hayLote){
  var borradorEditable = hayLote && AC2.loteEstado==='borrador';
  if (borradorEditable && _ac2ModoCorregir){
    // En plena corrección: ocultar "Editar", mostrar Aplicar/Cancelar, mantener resalte.
    _ac2Mostrar('ac2_reasignarBtn', false); _ac2Mostrar('ac2_reasignarAplicarBtn', true); _ac2Mostrar('ac2_reasignarCancelarBtn', true);
    _ac2LockContexto(false);
    return;
  }
  // Fuera de corrección: borrador → candado en ciclo/eje + botón "Editar ciclo/eje".
  if (_ac2ModoCorregir){ _ac2ModoCorregir=false; _ac2HighlightContexto(false); var _h=document.getElementById('ac2_corregirHint'); if(_h) _h.style.display='none'; }
  _ac2Mostrar('ac2_reasignarBtn', borradorEditable); _ac2Mostrar('ac2_reasignarAplicarBtn', false); _ac2Mostrar('ac2_reasignarCancelarBtn', false);
  var _rb=document.getElementById('ac2_reasignarBtn'); if(_rb) _rb.textContent='✎ Editar ciclo/eje';
  _ac2LockContexto(borradorEditable);
}

// ── FLUJO POR ETAPAS (revelación progresiva) ──────────────────────────────────────────────────
// Deriva la etapa (0-4) del estado YA existente (no inventa fuentes de verdad) y muestra/oculta los
// BLOQUES del editor según corresponda. No toca el cableado de ningún control: la lógica fina de cada
// control (botones de estado, masiva, corregir eje/ciclo) sigue en ac2ActualizarCabecera; la etapa
// solo decide si el bloque contenedor está visible. Ver docs/programa_flujo_editor_despieces.md.
//  0 landing        : sin obra
//  1 obra sin lote  : obra elegida, sin lote abierto (retomar histórico o crear)
//  2 creando ctx    : presionó "Crear despiece", aún sin ciclo+eje
//  3 ctx listo      : ciclo+eje completos, aún sin lote creado
//  4 editor         : lote abierto/creado
function ac2Etapa(){
  if (!AC2.proyecto) return 0;
  if (AC2.loteId) return 4;
  if (!AC2.creando) return 1;
  // Etapa 3 (elegir Sector/Estructura) recién cuando ciclo+eje están listos Y FIJADOS (botón Fijar).
  // Así el usuario confirma las coordenadas antes de que aparezca el sector; hasta entonces, etapa 2.
  return (_ac2CtxListo() && AC2.ctxFijado) ? 3 : 2;
}
// ¿Ciclo y eje están escritos (no sólo espacios)?
function _ac2CtxListo(){ return (AC2.ciclo && String(AC2.ciclo).trim() && AC2.eje && String(AC2.eje).trim()); }
function ac2AplicarEtapa(){
  var e = ac2Etapa();
  // Gráfico: solo en la landing (etapa 0, todas las obras) y en la obra elegida (etapa 1, esa obra).
  // Al iniciar la creación de un despiece (etapa 2+) DESAPARECE → foco en crear. Lista de obras: etapa 0.
  _ac2Mostrar('ac2_grafico', e<=1);
  _ac2Mostrar('ac2_landingObras', e===0);
  // Botón "Crear despiece" (landing): solo etapa 1. Volver a obras: etapas 1-3 (en 4 la ✕ hace de volver).
  _ac2Mostrar('ac2_crearDespieceWrap', e===1);
  _ac2Mostrar('ac2_volverObras', e>=1 && e<=3);
  // ── CONTEXTO COMPRIMIDO EN EL EDITOR (25-sep) ───────────────────────────────────────
  // Cubicando, lo YA DECIDIDO se muestra decidido: una línea con obra · despiece · ciclo ·
  // eje · sector · estructura · plano, en vez de tres filas de formulario abierto que
  // ocupaban el tercio superior repitiendo datos que no se vuelven a tocar. "✎ Editar"
  // devuelve las filas de siempre cuando hay que corregir algo de verdad.
  // Fuera del editor NO aplica: ahí esas filas SON el trabajo (elegir obra, escribir el eje).
  var enEditor = (e===4);
  var ctxAbierto = !enEditor || _ac2CtxAbierto;
  _ac2EtapaContexto(e, enEditor, ctxAbierto);
  _ac2EtapaFijar(e);
  _ac2EtapaEditor(e, enEditor, ctxAbierto);
  _ac2EtapaRotulos(e);
}
// Fila de contexto (caja turquesa): SIEMPRE con su fondo. Es un contenedor FLEX (campos en línea);
// por eso se muestra con 'flex'. Los divs de campo (ac2_fld*) también son flex-column → 'flex'.
function _ac2EtapaContexto(e, enEditor, ctxAbierto){
  var _ctxDesde2 = (e>=2);
  _ac2Mostrar('ac2_resumenCtx', enEditor, 'flex');
  if (enEditor) _ac2PintarResumen();
  _ac2Mostrar('ac2_filaContexto', ctxAbierto, 'flex');
  _ac2Mostrar('ac2_fldObra', e<=1, 'flex');
  // En la landing el campo obra es un BUSCADOR (elegir obra); el label lo refleja.
  var _lbl=document.getElementById('ac2_lblObra'); if(_lbl) _lbl.textContent = (e===0) ? 'Buscar obra' : 'Obra';
  _ac2Mostrar('ac2_fldCiclo', _ctxDesde2, 'flex');
  _ac2Mostrar('ac2_fldEje', _ctxDesde2, 'flex');
  // El botón "Crear despiece" de la fila de contexto YA NO se usa (el lote se crea al elegir
  // sector+estructura). Oculto siempre.
  var _crear=document.getElementById('ac2_crearLoteBtn'); if(_crear) _crear.style.display='none';
}
// Flujo de creación (sin lote): en etapa 2, si ciclo+eje están listos → botón "✓ Fijar" (confirma y
// habilita elegir sector); si falta ciclo/eje → hint. Al fijar → etapa 3 (sector visible), sin botón.
function _ac2EtapaFijar(e){
  var _ctxListo = _ac2CtxListo();
  var _fijar=document.getElementById('ac2_fijarBtn');
  var _hint=document.getElementById('ac2_ctxHint');
  if (_fijar) _fijar.style.display = (e===2 && _ctxListo) ? '' : 'none';
  if (_hint)  _hint.style.display  = (e===2 && !_ctxListo) ? '' : 'none';
}
function _ac2EtapaEditor(e, enEditor, ctxAbierto){
  // ⚙ Configuración: en el editor lo lleva la línea de resumen, así que el de esta fila se
  // apaga — si no, con el contexto abierto quedarían dos botones iguales a 20 cm.
  var _cfg=document.getElementById('ac2_cfgBtn'); if(_cfg) _cfg.style.display=((e>=2) && !enEditor)?'':'none';
  // Sector/Estructura: etapas 3-4. Tipologías, toolbar, grilla, rollup: solo editor (4). Todos son
  // contenedores FLEX en su HTML original → se muestran con 'flex' (el grid es block normal).
  _ac2Mostrar('ac2_filaSector', (e>=3) && ctxAbierto, 'flex');
  _ac2Mostrar('ac2_filaTipologia', e===4, 'flex');   // fila con subtabs de tipología + campo Plano
  _ac2Mostrar('ac2_toolbar', e===4, 'flex');
  _ac2Mostrar('ac2_grid', e===4);            // grid: div block normal
  _ac2Mostrar('ac2_rollupWrap', e===4, 'flex');
  // HISTÓRICO: SÓLO en etapa 1 (25-sep). Estaba también dentro del editor, donde era lo más
  // grande de la pantalla; su única razón era poder cambiarse de despiece a mitad de camino,
  // y lo sano es terminar el eje que se está cubicando antes de mirar otra cosa. Se vuelve a
  // ver al cerrar el despiece (✕) o al elegir obra.
  _ac2Mostrar('ac2_historicoWrap', e===1);
}
function _ac2EtapaRotulos(e){
  // Título: nombre de la obra desde etapa 1; genérico en la landing.
  var tit = document.getElementById('ac2_tituloObra');
  if (tit) tit.textContent = (e>=1 && AC2._nombreObra) ? ('📋 ' + AC2._nombreObra) : '📋 Despiece de Cubicación';
  // EL ASTERISCO ES DEL ALTA, NO DEL DESPIECE YA CREADO: marcaba "obligatorio para crear" y
  // seguía ahí cuando el despiece llevaba rato existiendo, pidiendo algo que ya estaba dado.
  var _lo=document.getElementById('ac2_lblObra');
  if (_lo && e>=1) _lo.textContent = AC2.loteId ? 'Obra' : (e===0 ? 'Buscar obra' : 'Obra *');
  var _le=document.getElementById('ac2_lblEje');
  if (_le) _le.textContent = AC2.loteId ? 'Eje / Losa' : 'Eje / Losa *';
}

// ── LÍNEA DE CONTEXTO DEL EDITOR ────────────────────────────────────────────────────────
// Abierta = se ven las filas de formulario de siempre (corregir ciclo/eje/sector). Cerrada =
// sólo la línea de resumen. Arranca CERRADA en cada despiece que se abre: el caso normal es
// cubicar, no corregir la ubicación.
var _ac2CtxAbierto = false;
window.ac2ToggleCtxAbierto = function(){
  _ac2CtxAbierto = !_ac2CtxAbierto;
  ac2AplicarEtapa();
};
function _ac2PintarResumen(){
  var el = document.getElementById('ac2_resumenTxt');
  var btn = document.getElementById('ac2_resumenEditar');
  if (btn) btn.textContent = _ac2CtxAbierto ? '✕ Listo' : '✎ Editar';
  if (btn) btn.title = _ac2CtxAbierto
    ? 'Volver a la línea compacta'
    : 'Corregir ciclo, eje, sector o estructura de este despiece';
  if (!el) return;
  // Cada dato con su etiqueta implícita por posición, separados por puntos medios: es una
  // FRASE, no una tabla. El estado va como píldora al final porque es lo que cambia.
  var sep = '<span style="color:#80cbc4;">·</span>';
  el.innerHTML = _ac2PartesResumen().join(' '+sep+' ');
}
function _ac2DatoResumen(v, tit){
  return '<b title="'+ac2Esc(tit)+'" style="font-weight:700;">'+ac2Esc(v)+'</b>';
}
function _ac2PartesResumen(){
  var dato = _ac2DatoResumen;
  var partes = [];
  if (AC2._nombreObra) partes.push(dato(AC2._nombreObra, 'Obra'));
  if (AC2.loteId) partes.push(dato('Despiece #'+(AC2.loteNum||AC2.loteId), 'Número del despiece en esta obra'));
  if (AC2.ciclo) partes.push(dato(AC2.ciclo, 'Ciclo'));
  if (AC2.eje) partes.push(dato(AC2.eje, 'Eje / Losa'));
  if (AC2.sector) partes.push(dato(AC2.sector, 'Sector constructivo'));
  if (AC2.estructura) partes.push(dato(AC2.estructura, 'Estructura'));
  // El PLANO es identidad del despiece, igual que el ciclo y el eje — por eso se muestra
  // acá y no perdido en la fila de tipologías, con la que no tiene nada que ver.
  // El plano va un punto MÁS GRANDE que el resto (pedido del usuario): es el dato que el
  // cubicador cruza contra el papel que tiene al lado, así que tiene que saltar sin buscarlo.
  partes.push(AC2.plano
    ? '<span title="Plano de este despiece" style="font-size:14px; font-weight:700; color:#004d40; background:#b2dfdb; padding:1px 9px; border-radius:10px;">📐 '+ac2Esc(AC2.plano)+'</span>'
    : '<span title="Este despiece aún no tiene plano: se escribe con ✎ Editar" style="font-size:13px; color:#80cbc4; font-style:italic;">📐 sin plano</span>');
  return partes;
}
// "Crear despiece" (etapa 1 → 2): abre el flujo de creación (aparecen Ciclo/Eje). Parte NO fijado.
window.ac2IniciarCreacion=function(){ AC2.creando=true; AC2.ctxFijado=false; ac2ActualizarCabecera(); };
// "✓ Fijar ciclo/eje" (etapa 2 → 3): confirma ciclo+eje, los bloquea y habilita elegir Sector/Estructura.
window.ac2FijarContexto=function(){
  _ac2LeerContexto();   // vuelca el texto visible de ciclo/eje al estado
  if (!AC2.ciclo || !String(AC2.ciclo).trim() || !AC2.eje || !String(AC2.eje).trim()){
    alert('Completa Ciclo y Eje/Losa antes de fijar.'); return;
  }
  AC2.ctxFijado=true;
  _ac2LockContexto(true);        // bloquea ciclo/eje (candado); "Editar" los desbloquea después
  ac2ActualizarCabecera();
};
// Landing: TODAS las obras que tienen despieces (para retomar/ver). Para crear en una obra SIN
// despieces se usa el buscador de arriba (encuentra cualquier obra). Al click en una fila → etapa 1.
window.ac2CargarLandingObras=async function(){
  var tb=document.getElementById('ac2_landingObrasBody'); if(!tb) return;
  var d; try { d=await _ac2Get('/despieces/obras-activas'); } catch(e){ d=null; }
  var obras=(d&&d.obras)||[];
  if (!obras.length){
    tb.innerHTML='<tr><td colspan="6" style="padding:10px 8px; color:#90a4ae; font-style:italic; text-align:center;">Aún no hay obras con despieces. Busca una obra arriba para crear el primero.</td></tr>';
    return;
  }
  tb.innerHTML=obras.map(function(o){
    // Columna "Despieces": total + cuántos en edición (borrador). Ej. "3 (2 en edición)".
    var enEd = o.en_edicion||0;
    var despTxt = (o.total||0) + (enEd ? ' <span style="color:#e65100;">('+enEd+' en edición)</span>' : '');
    return '<tr class="ac2loterow" onclick="ac2ElegirObraLanding('+"'"+ac2Esc(o.id_proyecto)+"','"+ac2Esc((o.nombre||'').replace(/'/g,"\\'"))+"'"+')" style="cursor:pointer; border-top:1px solid #f0f0f0;">'+
      '<td style="padding:6px 8px; font-weight:600; color:#4E7F16;">'+ac2Esc(o.nombre||o.id_proyecto)+'</td>'+
      '<td style="padding:6px 8px;">'+despTxt+'</td>'+
      '<td style="padding:6px 8px; text-align:right;">'+(o.items||0)+'</td>'+
      '<td style="padding:6px 8px; text-align:right;">'+ac2Num(o.barras||0)+'</td>'+
      '<td style="padding:6px 8px; text-align:right;">'+ac2Num(o.kg,1)+'</td>'+
      '<td style="padding:6px 8px; color:#888;">'+ac2Esc(o.ultimo||'')+'</td>'+
    '</tr>';
  }).join('');
};
// Click en una obra de la landing: setea la obra (mismo efecto que elegirla en el buscador) → etapa 1.
window.ac2ElegirObraLanding=function(idProyecto, nombre){
  _ac2SincronizarBuscadorObra(idProyecto, nombre);
  // Efecto de "obra elegida" (mismo camino que el buscador).
  AC2.proyecto=idProyecto; AC2._nombreObra=nombre||''; AC2.creando=false;
  AC2.ciclo=''; AC2.eje=''; AC2.sector=''; AC2.estructura=''; AC2.loteId=null; AC2.loteEstado=''; AC2.barras=[]; AC2.plano='';
  if (_ac2CbCiclo) _ac2CbCiclo.limpiar(); if (_ac2CbEje) _ac2CbEje.limpiar();
  ac2PintarEstado(); ac2PintarSectorEstructura(); ac2PintarSubtabs();
  ac2ActualizarBotonesCrear(); ac2ActualizarCabecera(); ac2Render(); ac2CargarLotes();
  _ac2Pisos=[]; ac2PintarMenuPisos();
  _ac2CargarContexto(idProyecto); _ac2CargarPisos();
  ac2CargarGrafico();   // gráfico filtrado a esta obra
};

// ── PANEL DE CUBICACIÓN (componente compartido shared/panel_cubicacion.js) ────────────────────
// El gráfico de kilos por cubicador es el componente ESTÁNDAR "Panel de Cubicación": formato y
// funcionalidad viven en shared/ (toggle S/M·S/M·D/A, años checkbox, valores, totales, resalte).
// Aquí solo se CABLEA la data del editor: filtro por obra (AC2.proyecto) y el alcance del título
// (nombre de la obra + resalte cuando se está dentro de una). Instancia perezosa (el div ac2_grafico
// existe desde el mount; el panel se crea la primera vez que se pide recargar).
// Sincronizar el buscador de obra (input visible + select oculto), para que getId() devuelva la obra
// y ac2ActualizarCabecera no pise AC2.proyecto con vacío. El select oculto ya tiene las opciones.
function _ac2SincronizarBuscadorObra(idProyecto, nombre){
  var io=document.getElementById('ac2_obra'); if(io) io.value=nombre||'';
  var sel=document.getElementById('ac2_obraSel');
  if (sel){
    var found=false;
    for (var i=0;i<sel.options.length;i++){ if(sel.options[i].value===idProyecto){ sel.selectedIndex=i; found=true; break; } }
    if (!found){ var op=document.createElement('option'); op.value=idProyecto; op.text=nombre||idProyecto; sel.appendChild(op); sel.value=idProyecto; }
  }
}

var _ac2Panel=null;
window.ac2CargarGrafico=function(){
  if (!_ac2Panel){
    var el=document.getElementById('ac2_grafico');
    if (!el || !window.PanelCubicacion) return;
    _ac2Panel=PanelCubicacion.crear(el, {
      getParams:  function(){
        // ESTA SECCIÓN CUENTA SOLO LO CUBICADO EN LA PLATAFORMA: despieces a mano y
        // enfierrador 3D. Nunca el CSV — eso es Bar Manager y el Hub, que miran el
        // universo completo. Antes la landing (sin obra) pedía origen:'todos' y por
        // eso al marcar el año aparecía toda la carga histórica importada.
        var p = { origen: 'cubicado' };
        if (AC2.proyecto) p.proyecto = AC2.proyecto;
        return p;
      },
      getAlcance: function(){
        var enObra=!!(AC2.proyecto && AC2._nombreObra);
        return { texto: enObra ? (' · '+AC2._nombreObra) : ' · todas las obras', resaltar: enObra };
      }
    });
    if (!_ac2Panel) return;
  }
  _ac2Panel.recargar();
};
// "← Volver a obras": regresa a la landing (etapa 0). Descarta lo no guardado y limpia la obra.
window.ac2VolverObras=function(){
  if (!_ac2ConfirmarVolverObras()) return;
  _ac2ResetTanda();              // limpia lote/barras/contexto (reusa lo existente); borra el lote vacío
  AC2.creando=false;
  AC2.proyecto=null; AC2._nombreObra='';
  if (_ac2CbObra && _ac2CbObra.limpiar) _ac2CbObra.limpiar();
  var io=document.getElementById('ac2_obra'); if(io) io.value='';
  ac2ActualizarCabecera();
  if (typeof ac2CargarLandingObras==='function') ac2CargarLandingObras();   // refrescar landing
  if (typeof ac2CargarGrafico==='function') ac2CargarGrafico();             // gráfico → todas las obras
};

// Avisos al salir: (a) barras sin guardar se descartan; (b) un despiece creado SIN barras (en blanco)
// se BORRA de la BD al salir (los despieces sin barras no se conservan). El aviso lo deja claro.
function _ac2ConfirmarVolverObras(){
  var pend = AC2.barras && AC2.barras.filter(function(b){return !b._guardada;}).length;
  var loteVacio = AC2.loteId && !(AC2.barras && AC2.barras.some(function(b){return b._guardada;}));
  if (pend && !confirm('Tienes '+pend+' barra(s) sin guardar. Si vuelves a obras se descartarán.\n\n¿Continuar?')) return false;
  if (!pend && loteVacio && !confirm('Este despiece no tiene barras guardadas.\n\nSi vuelves a obras, el registro se BORRARÁ (no se conservan despieces en blanco).\n\n¿Continuar?')) return false;
  return true;
}

window.ac2SetTipo=function(t){
  AC2.tipo=t;
  AC2_TIPOS.concat(['TODOS']).forEach(function(x){
    var b=document.getElementById('ac2t_'+x); if(!b) return;
    // TODOS conserva su clase de VISTA (ver ac2PintarSubtabs): sin esto, el primer clic lo
    // convertía en un chip de tipología más.
    b.className='ac2tab'+(x==='TODOS'?' vista':'')+(x===t?' on':'');
  });
  // Al cambiar de tipología, la selección masiva NO debe arrastrar barras que dejan de verse (si
  // marqué en TODOS y entro a MH, no quiero seguir con la traba marcada por detrás). Se depura la
  // selección para dejar SOLO lo visible en la nueva vista → estado coherente con lo que veo.
  _ac2DepurarSeleccionVisible();
  ac2ActualizarBotonesCrear();
  ac2Render();
};
// Quita de AC2.seleccion cualquier barra que NO sea visible en la vista actual (tipología activa).
// La selección siempre debe corresponder a lo que el usuario ve; así la masiva y el check global
// operan exactamente sobre pantalla.
function _ac2DepurarSeleccionVisible(){
  if (!AC2.masiva) return;
  var vis={}; ac2Visibles().forEach(function(b){ vis[b._id]=true; });
  Object.keys(AC2.seleccion).forEach(function(k){ if(!vis[k]) delete AC2.seleccion[k]; });
}
// ── PREFERENCIAS DE VISTA, RECORDADAS POR USUARIO (25-sep) ──────────────────────────────
// Orden, columna Multiplicador, dibujo y su tamaño se fijan UNA vez y no se vuelven a tocar,
// pero se perdían en cada recarga y había que reponerlos. Viven en localStorage (son gusto
// de quien mira la pantalla, no dato del despiece: no tienen por qué viajar al servidor).
var AC2_PREFS_KEY='ac2.vista.v1';
function _ac2GuardarPrefs(){
  try{
    localStorage.setItem(AC2_PREFS_KEY, JSON.stringify({
      orden:AC2.orden, verMult:!!AC2.verMult, render:!!AC2.render, tam:AC2.tam
    }));
  }catch(e){}   // modo incógnito / almacenamiento bloqueado: se sigue sin recordar, no es un error
}
// Se llama UNA vez al montar el editor. Aplica lo guardado a los controles y al estado, sin
// re-renderizar (todavía no hay grilla): el primer ac2Render ya sale con la preferencia puesta.
function _ac2CargarPrefs(){
  var p=null;
  try{ p=JSON.parse(localStorage.getItem(AC2_PREFS_KEY)||'null'); }catch(e){}
  if(!p) return;
  if (['creacion','piso','tipo'].indexOf(p.orden)>=0) AC2.orden=p.orden;
  if (['s','m','l','xl'].indexOf(p.tam)>=0) AC2.tam=p.tam;
  if (typeof p.verMult==='boolean') AC2.verMult=p.verMult;
  if (typeof p.render==='boolean') AC2.render=p.render;
  var cm=document.getElementById('ac2_verMult'); if(cm) cm.checked=!!AC2.verMult;
  var cr=document.getElementById('ac2_render');  if(cr) cr.checked=!!AC2.render;
  _ac2PintarBotonesVista();
}
// Deja los botones del menú Vista mostrando lo que está activo (los pinta el propio setter,
// pero al cargar preferencias no se pasa por él).
function _ac2PintarBotonesVista(){
  ['creacion','piso','tipo'].forEach(function(x){ var b=document.getElementById('ac2o_'+x);
    if(b){var on=(AC2.orden===x); b.style.background=on?'#7EBA27':'#fff'; b.style.color=on?'#172408':'#4E7F16';} });
  ['s','m','l','xl'].forEach(function(x){ var b=document.getElementById('ac2r_'+x);
    if(b){var on=(AC2.tam===x); b.style.background=on?'#7EBA27':'#fff'; b.style.color=on?'#fff':'#607d8b';} });
}
window.ac2SetOrden=function(o){ AC2.orden=o; _ac2PisosOrden=[]; _ac2PisoDir=1;   // reset orden manual + dirección
  ['creacion','piso','tipo'].forEach(function(x){ var b=document.getElementById('ac2o_'+x); if(b){var on=(o===x); b.style.background=on?'#7EBA27':'#fff'; b.style.color=on?'#172408':'#4E7F16';} });
  _ac2GuardarPrefs();
  ac2Render(); };
// Orden GLOBAL de pisos ascendente (dir=1) o descendente (dir=-1). Los iconos ▲/▼ del header de
// Piso están visibles en las 3 vistas; al presionarlos, si no estabas ordenando por piso, se
// cambia a "Orden: Piso" (para que la acción SIEMPRE tenga efecto visible). Resetea el orden
// manual de grupos (flechas "mover piso") para que la dirección mande.
window.ac2OrdenarPisos=function(dir){
  if (AC2.orden!=='piso'){ ac2SetOrden('piso'); }   // fuerza el modo piso y re-pinta los botones de Orden
  _ac2PisosOrden=[]; _ac2PisoDir=(dir<0?-1:1);       // DESPUÉS de ac2SetOrden (que resetea la dirección)
  ac2Render();
};
// Sube/baja un grupo de PISO en el orden de la grilla (flechas del header). dir=-1 sube, +1 baja.
window.ac2MoverGrupo=function(piso, dir){
  // SIEMPRE partimos del orden VISIBLE actual (los pisos que tienen barras, en el orden en que se
  // muestran) para que el swap sea consistente aunque _ac2PisosOrden esté vacío o desactualizado.
  var base=[];
  ac2Visibles().forEach(function(b){ if(base.indexOf(b.piso)<0) base.push(b.piso); });
  var i=base.indexOf(piso); if(i<0) return;
  var j=i+dir; if(j<0||j>=base.length) return;   // ya en el tope/fondo
  var t=base[i]; base[i]=base[j]; base[j]=t;      // swap con el vecino
  _ac2PisosOrden=base;                            // este orden manda en ac2OrdPiso
  ac2Render();
};
window.ac2ToggleMasiva=function(){ AC2.masiva=!AC2.masiva;
  // Color AZUL estilo Bar Manager (acciones masivas = azul en toda la app). On = azul lleno.
  var b=document.getElementById('ac2_masivaBtn'); b.style.background=AC2.masiva?'#1565c0':'#fff'; b.style.color=AC2.masiva?'#fff':'#1565c0'; b.style.borderColor='#1565c0';
  document.getElementById('ac2_masivaBar').style.display=AC2.masiva?'flex':'none';
  if (AC2.masiva) ac2SetColTipo('lados');   // poblar dropdowns de columna al abrir
  else ac2LimpiarSeleccion();               // al apagar masivas, limpiar selección
  ac2Render(); };
// Muestra/oculta la columna Multiplicador en la grilla (checkbox "Mult").
window.ac2ToggleMult=function(on){ AC2.verMult=!!on; _ac2GuardarPrefs(); ac2Render(); };
// El dibujo tiene su propio setter (antes el checkbox llamaba a ac2Render y éste leía la
// casilla): así la preferencia se guarda al CAMBIARLA, y no en cada uno de los cientos de
// re-render que hace la grilla mientras se cubica.
window.ac2ToggleRender=function(on){ AC2.render=!!on; _ac2GuardarPrefs(); ac2Render(); };
window.ac2SetTam=function(t){ AC2.tam=t;
  ['s','m','l','xl'].forEach(function(x){ var b=document.getElementById('ac2r_'+x); if(b){var on=(t===x); b.style.background=on?'#7EBA27':'#fff'; b.style.color=on?'#fff':'#607d8b';} });
  _ac2GuardarPrefs();
  ac2Render(); };
window.ac2ToggleRev=function(id,el){
  // Revisión de a 1 (proceso real). Solo se puede marcar si la barra está completa y válida
  // (defensa: el checkbox ya está disabled si no lo está, pero por si acaso).
  var b=ac2BarraPorId(id); if(!b) return;
  if (el.checked && !ac2BarraLista(b)){ el.checked=false; return; }
  b.rev=el.checked;
  ac2ActualizarContadores();
  // Si la barra YA está guardada, persistir el estado revisada al instante (/revisar). Antes
  // vivía solo en el front y la BD no se enteraba → la bandera veía "sin revisar" (bug). Las
  // barras aún NO guardadas viajan con revisada en ac2Payload al guardar.
  if (b._guardada && b._dbid){
    _ac2Post('/lotes/'+AC2.loteId+'/revisar', { barra_ids:[b._dbid], revisada:!!b.rev })
      .then(function(r){ if(!r.ok){ b.rev=!b.rev; el.checked=b.rev; ac2ActualizarContadores(); alert('No se pudo actualizar la revisión en el servidor. Reintenta.'); } });
  }
};

// ── Edición de celda: muta el dato. Sin re-render (el input ya muestra el valor). Solo la
//    FIGURA re-renderiza su fila (cambian qué dims pide). Casting numérico donde aplica. ──
var AC2_CAMPOS_NUM={diam:1,cant:1,mult:1,radio:1,ang1:1,ang2:1,ang3:1,ang4:1,
  dim_a:1,dim_b:1,dim_c:1,dim_d:1,dim_e:1,dim_f:1,dim_g:1,dim_h:1,dim_i:1};
// Muta SOLO el dato de una barra (casting numérico + defaults por figura/diámetro), sin re-render.
// Lo usa la edición masiva en tándem para aplicar el mismo cambio a varias barras y re-render una vez.
function ac2SetBarraDato(id, campo, valor){
  var b=ac2BarraPorId(id); if(!b) return;
  // El input ya va disabled, pero el bloqueo de verdad va ACÁ: la edición masiva en
  // tándem escribe sobre barras que el usuario no está tocando, y por ahí se colaba.
  if (ac2BarraDeEstructura(b)) return;
  if (campo in AC2_CAMPOS_NUM){ b[campo]=_ac2ValorCampoNum(valor); }
  else if (campo==='figura') b[campo]=_ac2NormFigura(valor);   // normalizar para que matchee el catálogo
  else b[campo]=valor;
  // mult NUNCA queda vacío ni <1: si el usuario lo borra o pone 0, vuelve a 1 (cant_total = cant×mult).
  if (campo==='mult' && !(Number(b.mult)>=1)) b.mult=1;
  _ac2DefaultsPorCampo(b, campo);
}
// Valor de un campo numérico tal como lo escribió el usuario: vacío → null; si no, Number().
function _ac2ValorCampoNum(valor){ var s=String(valor).trim(); return (s===''?null:Number(s)); }
// Valores por defecto (rellena solo celdas vacías): al elegir figura → ángulos+intermedios;
// al elegir diámetro → lados extremos = 10×diam.
function _ac2DefaultsPorCampo(b, campo){
  if (campo==='figura') ac2AplicarDefaults(b,'figura');
  else if (campo==='diam') ac2AplicarDefaults(b,'diam');
}
// ¿El campo es de geometría (lados, ángulos, radio)? Esos repintan dibujo/largo/peso/rojo.
function _ac2EsCampoGeom(campo){ return campo.indexOf('dim_')===0 || campo.indexOf('ang')===0 || campo==='radio'; }
// Normaliza el código de figura que teclea el usuario para que SIEMPRE matchee la clave del catálogo
// (_ac2Figuras usa códigos como '101A', '102A'). Sin esto, si el cubicador escribe '102a' o '102A '
// la figura no se encontraba → ac2AplicarDefaults salía sin limpiar los slots de la figura anterior
// → quedaba "geometría inválida" con datos pegados, hasta reescribir el código exacto. Raíz del bug.
function _ac2NormFigura(v){ return String(v==null?'':v).trim().toUpperCase(); }
window.ac2SetBarra=function(id,campo,valor){
  var b=ac2BarraPorId(id); if(!b) return;
  if (_ac2SetBarraMasiva(id, campo, valor)) return;
  _ac2SetBarraValor(b, id, campo, valor);
  if (campo==='figura' || campo==='diam'){
    if (_ac2SetBarraFiguraDiam(id, campo)) return;
  } else if (_ac2EsCampoGeom(campo)){
    // Editar una MEDIDA: NO re-render (perdería el foco/cursor). Actualiza granularmente el
    // dibujo, largo/peso y el marcado rojo de validación, sin recrear los inputs.
    ac2ActualizarGeom(id);
  } else if (_ac2SetBarraOtroCampo(b, id, campo)) return;
  ac2ActualizarContadores();                              // rollup (items/barras/kg/revisadas)
};
// EDICIÓN MASIVA EN TÁNDEM (igual que Bar Manager): si el modo masivo está activo y la barra
// editada está MARCADA, aplicar este mismo cambio a TODAS las marcadas. Actualización GRANULAR
// por fila (NO re-render completo → antes destruía el input enfocado y al presionar Enter se
// perdía el cursor). La fila que el usuario está editando NO se re-renderiza (conserva el foco);
// el resto se actualiza según el campo (geometría re-pinta su fila, cant/mult solo largo/peso).
// Devuelve true si la edición se aplicó en tándem (hay más de una barra marcada).
function _ac2SetBarraMasiva(id, campo, valor){
  if (!(AC2.masiva && AC2.seleccion[id])) return false;
  var ids=ac2IdsSeleccionados();
  if (ids.length<=1) return false;
  var esGeom = _ac2EsCampoGeom(campo);
  var esFigDiam = (campo==='figura' || campo==='diam');
  ids.forEach(function(oid){ _ac2SetBarraEnTandem(oid, id, campo, valor, esFigDiam, esGeom); });
  // La fila ACTIVA sí necesita reflejar el cambio de figura/diam (cambian sus celdas). En ese
  // caso re-renderizamos SOLO esa fila y re-enfocamos la celda editada explícitamente.
  if (esFigDiam) ac2ReRenderFila(id, { row:String(id), col:campo });
  else if (esGeom) ac2ActualizarGeom(id);
  else ac2ActualizarLargoPeso(id);
  ac2ActualizarContadores();
  return true;
}
// Una barra marcada de la edición en tándem: muta su dato y repinta lo que corresponda.
function _ac2SetBarraEnTandem(oid, id, campo, valor, esFigDiam, esGeom){
  ac2SetBarraDato(oid, campo, valor);   // muta el dato (con defaults de figura/diam)
  if (oid===id) return;                 // la fila activa: no la tocamos (conserva el foco)
  if (esFigDiam){ ac2ReRenderFila(oid); return; }   // figura/diam re-renderizan la fila entera
  // dims/ángulos/radio/cant/mult NO re-renderizan → hay que reescribir a mano el VALUE del
  // input de esas filas con el dato ya normalizado (si no, el input muestra el valor viejo
  // aunque el dato y los cálculos sí cambien → parece que "no propaga"). Este era el bug: al
  // pasar la masiva de re-render completo a granular, se perdió el refresco de los inputs.
  var _bo=ac2BarraPorId(oid);
  var _inp=document.querySelector('input.ac2nav[data-row="'+oid+'"][data-col="'+campo+'"]');
  if (_inp && _bo){ _inp.value = (_bo[campo]==null ? '' : _bo[campo]); }
  if (esGeom) ac2ActualizarGeom(oid);   // dims/áng/radio: dibujo/largo/peso/rojo
  else ac2ActualizarLargoPeso(oid);     // cant/mult: largo/peso/cant.T
}
// Escribe el valor editado en la barra (y en su input cuando se normaliza) + defaults.
function _ac2SetBarraValor(b, id, campo, valor){
  if (campo in AC2_CAMPOS_NUM){ b[campo]=_ac2ValorCampoNum(valor); }
  else if (campo==='figura'){ b[campo]=_ac2NormFigura(valor);   // normalizar para que matchee el catálogo
    var fi=document.querySelector('input.ac2nav[data-row="'+id+'"][data-col="figura"]'); if(fi && fi.value!==b.figura) fi.value=b.figura; }
  else b[campo]=valor;
  // mult NUNCA vacío ni <1: si lo borran o ponen 0, vuelve a 1 (cant_total = cant×mult siempre).
  if (campo==='mult' && !(Number(b.mult)>=1)){ b.mult=1; var mi=document.querySelector('input.ac2nav[data-row="'+id+'"][data-col="mult"]'); if(mi) mi.value=1; }
  _ac2DefaultsPorCampo(b, campo);
}
// Repinta tras cambiar figura o φ. Devuelve true si repintó la tabla entera.
function _ac2SetBarraFiguraDiam(id, campo){
  // CAMBIAR LA FIGURA PUEDE CAMBIAR EL JUEGO DE COLUMNAS de toda la tabla (ac2ColsGeom):
  // pasar de 103A a 105A agrega lados que antes no existían. Si sólo se re-renderizara esta
  // fila, quedaría con más o menos celdas que la cabecera y la tabla se descuadra. Así que
  // cuando el conjunto cambia se repinta ENTERA; cuando no, se sigue con el re-render
  // granular de siempre, que es el que conserva el foco mientras se escribe.
  if (campo==='figura' && _ac2SigCols && ac2ColsGeom().sig !== _ac2SigCols){ ac2Render(); return true; }
  // CAMBIAR EL φ mueve las marcas de cambio de esta fila Y de la de abajo (que ahora tiene
  // otro vecino arriba). Se recalculan y se repintan SÓLO las filas cuya marca cambió —la
  // editada se repinta igual más abajo—, sin re-render completo (que perdería el foco).
  if (campo==='diam') _ac2RepintarMarcasDiam(id);
  // Cambian QUÉ celdas existen (dims/ángulos según figura) o los defaults → re-render de fila.
  // Pasamos focoCol EXPLÍCITO (no lo deducimos de document.activeElement, que en un <input list>
  // o <select> ya perdió el foco al disparar el change → antes el cursor desaparecía).
  ac2ReRenderFila(id, { row:String(id), col:campo });
  return false;
}
function _ac2RepintarMarcasDiam(id){
  var antes=_ac2MarcaDiam, ahora=ac2CalcMarcasDiam();
  Object.keys(ahora).forEach(function(k){ if (String(k)!==String(id) && !!antes[k]!==!!ahora[k]) ac2ReRenderFila(Number(k)); });
}
// Repinta tras cambiar piso, tipología, sufijo, cant o mult. Devuelve true si repintó la tabla entera.
function _ac2SetBarraOtroCampo(b, id, campo){
  if (campo==='cant' || campo==='mult') ac2ActualizarLargoPeso(id);   // solo largo/peso/cant.T
  if (campo==='piso') _ac2PintarPisoFila(b, id);
  if (_ac2CampoReubicaFila(b, campo)){ ac2Render(); return true; }
  // Quitar/poner la tipología cambia si la barra está COMPLETA → refrescar su check Rev.
  if (campo==='marca') ac2ActualizarRevHabilitado(id, b);
  return false;
}
// Piso obligatorio: al elegirlo/quitarlo, refrescar su resalte rojo y el check Rev (granular).
function _ac2PintarPisoFila(b, id){
  var _sp=document.querySelector('select.ac2nav[data-row="'+id+'"][data-col="piso"]');
  if (_sp){ var _falta=(b.figura && !ac2TienePiso(b)); _sp.classList.toggle('rojo', !!_falta); _sp.style.background=_falta?'#ffebee':''; }
  ac2ActualizarRevHabilitado(id, b);
}
// ¿El cambio obliga a re-renderizar la tabla para reubicar la fila?
function _ac2CampoReubicaFila(b, campo){
  // Si cambió el campo por el que se ORDENA/AGRUPA la vista (piso cuando ordenas por piso, marca
  // cuando ordenas por tipo), hay que re-renderizar para REUBICAR la fila en su grupo. Antes solo
  // se reordenaba al cambiar la marca → cambiar el PISO no movía la barra a su grupo de piso.
  var campoOrden = ac2AgrupaPor();   // 'piso' | 'marca' | null
  // CAMBIAR LA TIPOLOGÍA DENTRO DE UN SUBTAB saca la barra de esta vista: ya pertenece a otra
  // tipología. Hay que re-renderizar para que se vaya de aquí — si no, la fila se queda a la
  // vista rotulada con una tipología que no es la del subtab, y el siguiente re-render la
  // hace desaparecer "sola". Esto se volvió alcanzable al dejar la tipología editable en
  // todas las vistas (25-sep).
  var saleDeLaVista = (campo==='marca' && AC2.tipo!=='TODOS' && b.marca!==AC2.tipo);
  return (campo===campoOrden) || (campo==='marca' && AC2.masiva) || saleDeLaVista;
}

// Recalcula y pinta largo+peso de UNA fila (granular, sin re-render). No toca los inputs.
function ac2ActualizarLargoPeso(id){
  var b=ac2BarraPorId(id); if(!b) return;
  var l=document.getElementById('ac2largo_'+id); if(l) l.textContent=ac2Num(ac2Largo(b));
  var p=document.getElementById('ac2peso_'+id);  if(p) p.innerHTML=ac2PesoTxt(b);
  var ct=document.getElementById('ac2cantt_'+id); if(ct) ct.textContent=ac2CantTotal(b);   // cant×mult
}
// Al editar una MEDIDA (dim/áng/radio): actualiza el DIBUJO (escala), largo/peso, el marcado
// ROJO de validación de cada celda, y el estado del check Rev — TODO sin recrear los inputs
// (el foco/cursor se conserva → Tab y flechas siguen funcionando).
function ac2ActualizarGeom(id){
  var b=ac2BarraPorId(id); if(!b) return;
  ac2ActualizarLargoPeso(id);
  var dib=document.getElementById('ac2dib_'+id); if(dib) dib.innerHTML=ac2FigSvg(b);
  // Marcado rojo por celda según la validación en vivo.
  var val=ac2Validar(b);
  var tr=document.getElementById('ac2row_'+id);
  if (tr) tr.querySelectorAll('input.ac2nav[data-row="'+id+'"]').forEach(function(inp){
    inp.classList.toggle('rojo', !!val.rojas[inp.getAttribute('data-col')]);
  });
  // FONDO de la fila (mismo criterio que ac2Fila, vía ac2EstiloFila). Antes solo lo pintaba/quitaba
  // el re-render completo (ac2Fila) → si el usuario corregía una barra editando una MEDIDA (que no
  // re-renderiza la fila), el fondo rosado "inválida" quedaba PEGADO aunque la barra ya fuera válida,
  // hasta forzar un re-render (cambiar figura/diám). Ahora el fondo se recalcula aquí también.
  if (tr){
    var est=ac2EstiloFila(b, val);
    tr.style.background=est.bg;
    tr.title=est.tit;
  }
  // El check Rev solo se puede marcar si la barra está completa y válida (ver ac2Fila).
  ac2ActualizarRevHabilitado(id, b);
}
// ¿La barra tiene PISO? (obligatorio, como sector/ciclo/eje). El piso es el único de la ubicación que
// vive por barra (sector/ciclo/eje vienen del contexto global). Sin piso, la barra queda sin ubicar.
function ac2TienePiso(b){ return !!(b.piso && String(b.piso).trim()); }
// Habilita/deshabilita el checkbox Rev de una fila según si la barra está lista para revisar.
// Exige φ, figura, geometría válida Y piso (obligatorio → no se guardan barras sin ubicar).
// TIPOLOGÍA obligatoria igual que el piso (25-sep): antes no se pedía, así que una barra a la
// que se le dejaba "— tipo —" se guardaba con marca vacía y quedaba fuera de todo subtab y de
// cualquier agrupación por tipología. En la BD no hay ninguna así; la puerta se cierra ahora
// que la tipología es editable desde cualquier vista.
function ac2TieneTipo(b){ return !!(b.marca && String(b.marca).trim()); }
function ac2BarraLista(b){ return b.diam!=null && b.figura && ac2TienePiso(b) && ac2TieneTipo(b) && ac2Validar(b).ok; }
function ac2ActualizarRevHabilitado(id, b){
  b=b||ac2BarraPorId(id); if(!b) return;
  var chk=document.querySelector('#ac2row_'+id+' input.ac2rev'); if(!chk) return;
  var lista=ac2BarraLista(b);
  if (!lista && chk.checked){ chk.checked=false; b.rev=false; }   // si dejó de estar válida, se desmarca
  chk.disabled=!lista;
  chk.title=lista?'Marcar/desmarcar revisada':'Completa la barra (φ, figura y sus medidas) para poder revisarla.';
}

// Re-render GRANULAR: reemplaza SOLO el <tr> de esa barra (no toda la tabla). PRESERVA el foco:
// el onchange dispara este re-render y recrea los inputs → si no re-enfocamos, el usuario pierde
// el cursor (no puede seguir con Tab/flechas). Guardamos la celda enfocada (fila+col) y la
// re-enfocamos tras re-pintar. focoCol = data-col a re-enfocar (por si el foco ya se movió).
function ac2ReRenderFila(id, focoCol){
  var b=ac2BarraPorId(id); if(!b) return;
  focoCol=_ac2FocoReRender(focoCol);
  var tr=document.getElementById('ac2row_'+id);
  if (tr) tr.outerHTML=ac2Fila(b);
  // Re-enfocar la celda que estaba activa (misma fila+columna), si sigue existiendo. Incluye
  // <select> (φ) además de <input>, porque la celda editada puede ser cualquiera de los dos.
  if (focoCol && focoCol.row!=null) _ac2ReEnfocar(focoCol);
}
// Celda que debe quedar con el foco tras re-renderizar una fila.
function _ac2FocoReRender(focoCol){
  // La INTENCION de navegacion manda sobre la celda editada (ver ac2NavKey): si el
  // usuario ya tabulo hacia otra celda, el re-render lo lleva AHI, no de vuelta.
  if (_ac2NavPendiente){ focoCol=_ac2NavPendiente; _ac2NavPendiente=null; }
  // Si no se indicó, deducir la celda activa (la que tiene el foco ahora).
  if (focoCol===undefined){
    var act=document.activeElement;
    if (act && act.classList && act.classList.contains('ac2nav')) focoCol={ row:act.getAttribute('data-row'), col:act.getAttribute('data-col') };
  }
  return focoCol;
}
function _ac2ReEnfocar(focoCol){
    var sel='input.ac2nav[data-row="'+focoCol.row+'"][data-col="'+focoCol.col+'"],'+
            'select.ac2nav[data-row="'+focoCol.row+'"][data-col="'+focoCol.col+'"]';
    var again=document.querySelector(sel);
    if (again){ again.focus(); if(again.select) again.select(); }
    else {
      // La celda destino ya no existe en la fila nueva (la figura nueva tiene menos
      // lados que la anterior): en vez de dejar el foco en el body, ir a la PRIMERA
      // celda navegable de esa fila que quede a la derecha de la figura.
      var tr2=document.getElementById('ac2row_'+focoCol.row);
      var sig=tr2 && tr2.querySelector('input.ac2nav[data-col^="dim_"], input.ac2nav[data-col="cant"]');
      if (sig){ sig.focus(); if(sig.select) sig.select(); }
    }
}
// Refresca contador de revisadas + rollup sin reconstruir la tabla.
function ac2ActualizarContadores(){
  var arr=ac2Visibles();
  var rev=arr.filter(function(b){return b.rev;}).length;
  // ITEMS = nº de filas (arr.length). BARRAS FÍSICAS = Σ(cant×mult) (no solo cant → antes el "uds"
  // subreportaba con mult>1). Nomenclatura estandarizada: "items" = filas, "barras" = físicas.
  var barrasFis=arr.reduce(function(s,b){return s+((Number(b.cant)||0)*(Number(b.mult)||1));},0);
  var kg=arr.reduce(function(s,b){return s+(Number(ac2Peso(b))||0);},0);
  // Barras inválidas: contamos SOLO las que ya tienen figura (una fila recién agregada, vacía, no
  // es "inválida", está a medio llenar). Y armamos un detalle para el tooltip (cuáles son).
  var malas=arr.filter(function(b){ return b.figura && !ac2Validar(b).ok; });
  var inval=malas.length;
  var detalle=malas.map(function(b){
    var faltan=Object.keys(ac2Validar(b).rojas).map(function(c){ return c.indexOf('dim_')===0?('lado '+c.split('_')[1].toUpperCase()):(c.indexOf('ang')===0?('áng '+c.slice(3)):c); });
    return '• '+(b.piso||'?')+' '+(b.marca||'')+' fig '+b.figura+(faltan.length?(' → revisa: '+faltan.join(', ')):'');
  }).join('\n');
  var rc=document.getElementById('ac2_revcount');
  if(rc){ rc.innerHTML = !arr.length ? '' :
    ('✓ '+rev+' de '+arr.length+' revisadas' + (inval?(' · <b style="color:#c62828; cursor:help;" title="'+ac2Esc(detalle)+'">⚠ '+inval+' con geometría inválida</b>'):'')); }
  var ro=document.getElementById('ac2_rollup'); if(ro) ro.innerHTML=arr.length?('<b style="color:#37474f;">'+arr.length+'</b> items · <b style="color:#37474f;">'+ac2Num(barrasFis)+'</b> barras · <b style="color:#4E7F16;">'+ac2Num(kg,1)+'</b> kg'):'';
  // LA LEYENDA SE ENCIENDE SOLO CUANDO APLICA (25-sep). Explicar el dibujo azul en un
  // despiece sin ninguna barra del Enfierrador, o el fondo rosado sin ninguna medida mala,
  // son dos líneas permanentes que el ojo tiene que descartar cada vez. Se decide acá
  // porque esta función ya recorre las barras visibles: no cuesta un recorrido extra.
  var hay3d=arr.some(function(b){ return ac2BarraDeEstructura(b); });
  var l3=document.getElementById('ac2_leyenda3d'); if(l3) l3.style.display=hay3d?'':'none';
  var lm=document.getElementById('ac2_leyendaMal'); if(lm) lm.style.display=inval?'':'none';
}

// ── Agregar / copiar / duplicar / quitar barras (cambios estructurales → re-render completo) ──
function ac2PuedeCrear(){
  if (!AC2.proyecto){ alert('Elige primero una obra.'); return false; }
  if (!AC2.loteId){ alert('Crea el lote primero (🆕 Crear lote) definiendo Obra, Ciclo y Eje.'); return false; }
  if (AC2.loteEstado==='terminada'){ alert('El despiece está terminado; se edita desde Bar Manager.'); return false; }
  if (!AC2.sector || !AC2.estructura){ alert('Elige Sector y Estructura antes de agregar barras.'); return false; }
  // En TODOS también se puede (26-sep): la barra nace sin tipología y se le elige en su fila.
  return true;
}
window.ac2AgregarBarra=function(){
  if (!ac2PuedeCrear()) return;
  // Nace en el piso MÁS BAJO configurado (ya poblado); el cubicador lo cambia si quiere.
  var nb=ac2NuevaBarra({ piso:_ac2PisoMasBajo() });
  AC2.barras.push(nb);
  ac2PintarSectorEstructura();   // al haber barras, sector/estructura se bloquean
  ac2Render();
  // EL FOCO VA A LO PRIMERO QUE FALTA. En TODOS la barra nace sin tipología (26-sep): el
  // foco cae en esa celda, que es la que está en rojo. En un subtab la tipología ya viene
  // puesta y lo primero que falta es el φ.
  var col=(AC2.tipo==='TODOS')?'marca':'diam';
  var el=document.querySelector('select.ac2nav[data-row="'+nb._id+'"][data-col="'+col+'"]');
  if (el){ el.focus(); }
};
window.ac2CopiarTipologia=function(id){
  var b=ac2BarraPorId(id); if(!b) return;
  var idx=AC2.barras.indexOf(b);
  var nueva=ac2NuevaBarra({ marca:b.marca, piso:b.piso });
  AC2.barras.splice(idx+1,0, nueva);
  ac2Render();
  // EL FOCO SE VA A LA FILA NUEVA (primera celda editable: el φ, que es lo primero
  // que falta). Con el «+» del teclado numerico (21-sep) esto es lo que hace que el
  // atajo sirva: sin foco el usuario tenia que ir al mouse, que es justo lo que el
  // atajo evita. Con el «+» del mouse tambien ayuda: la fila nueva queda lista.
  var tr=document.getElementById('ac2row_'+nueva._id);
  var c=tr && tr.querySelector('select.ac2nav[data-col="diam"], input.ac2nav[data-col="figura"], .ac2nav');
  if (c){ c.focus(); if(c.select) c.select(); }
};
window.ac2Duplicar=function(id){
  var b=ac2BarraPorId(id); if(!b) return;
  if (ac2BarraDeEstructura(b)) return;   // una copia suelta no pertenecería a la estructura
  var copia=JSON.parse(JSON.stringify(b)); copia._id=_ac2Seq++; copia.rev=false;
  // La copia nace SIN el estado de guardado del original. Antes heredaba _guardada y
  // _dbid: el 💾 la saltaba para siempre (fila fantasma que desaparecía al recargar —
  // "las modificaciones no se guardan") y peor, quitarla borraba de la BD la barra
  // ORIGINAL (compartían _dbid). _sync/_idu por lo mismo: son identidad del original.
  delete copia._guardada; delete copia._dbid; delete copia._sync; delete copia._idu;
  AC2.barras.splice(AC2.barras.indexOf(b)+1,0, copia);
  ac2Render();
};
window.ac2Quitar=async function(id){
  var b=ac2BarraPorId(id);
  if (ac2BarraDeEstructura(b)){
    alert('Esta barra viene de una estructura del Enfierrador. Ábrela con el botón 3D de la fila para quitarla:\nal regenerar, las barras que dejan de existir se borran solas.');
    return;
  }
  // Si la barra YA está guardada en BD, hay que borrarla también allá; si no, quedaría huérfana y
  // 'terminar' la contaría como no revisada (aunque el usuario ya no la vea).
  if (b && b._guardada && b._dbid){
    if (!confirm('Esta barra ya está guardada en el despiece. ¿Eliminarla también del despiece guardado?')) return;
    var r=await _ac2Delete('/lotes/'+AC2.loteId+'/barras/'+b._dbid);
    if (!r.ok){ alert('No se pudo eliminar la barra del despiece'+(r.data&&r.data.detail?': '+(r.data.detail.msg||r.data.detail):'')+'.'); return; }
  }
  AC2.barras=AC2.barras.filter(function(x){return x._id!==id;});
  delete AC2.seleccion[id];
  ac2Render(); ac2CargarLotes();
};
// La SELECCIÓN vive en AC2.seleccion (estado JS), NO en el DOM → sobrevive a los re-renders de
// fila (antes se perdía y la edición masiva fallaba de forma inconsistente).
// Check MAESTRO del grupo: marca/desmarca todas las barras del grupo (en el estado). El grupo
// puede ser por TIPOLOGÍA o por PISO según la vista → comparamos contra el campo vigente.
window.ac2SelGrupo=function(el){
  var grp=el.getAttribute('data-grp'), on=el.checked;
  var gc=ac2AgrupaPor(), campo=(gc==='piso')?'piso':'marca';
  ac2Visibles().forEach(function(b){ if((b[campo]||'')===grp){ if(on) AC2.seleccion[b._id]=true; else delete AC2.seleccion[b._id]; ac2PintarFilaSel(b._id); } });
  document.querySelectorAll('.ac2sel[data-grp="'+grp+'"]').forEach(function(c){ c.checked=on; });
  el.indeterminate=false;
  ac2SelSyncMaestros(); ac2SelResumen();
};
// Check MACRO: marca/desmarca TODAS las barras visibles de una, sin importar el grupo/piso.
window.ac2SelTodo=function(el){
  var on=el.checked;
  ac2Visibles().forEach(function(b){ if(on) AC2.seleccion[b._id]=true; else delete AC2.seleccion[b._id]; });
  ac2Render();   // re-render: repinta filas y maestros de grupo desde el estado
};
// Pinta (o despinta) el FONDO de resaltado de una fila seleccionada, granular (sin re-render, no
// pierde foco). Pasa por ac2EstiloFila: al DESMARCAR no se puede dejar la fila en blanco a secas
// porque debajo del celeste puede haber azul (barra del Enfierrador) o verde (ya guardada) —
// pintarla blanca borraba esa información hasta el siguiente re-render.
function ac2PintarFilaSel(id){
  var tr=document.getElementById('ac2row_'+id); if(!tr) return;
  var b=ac2BarraPorId(id); if(!b) return;
  var est=ac2EstiloFila(b);
  tr.style.background=est.bg;
  tr.title=est.tit;
}
// Al marcar/desmarcar UNA fila: actualiza el estado + resalta la fila + sincroniza el maestro.
window.ac2SelFila=function(el){
  if (el){ var id=Number(el.getAttribute('data-id')); if(el.checked) AC2.seleccion[id]=true; else delete AC2.seleccion[id]; ac2PintarFilaSel(id); }
  ac2SelSyncMaestros(); ac2SelResumen();
};
// Sincroniza los checkboxes maestros de grupo (checked / indeterminate) desde el estado.
function ac2SelSyncMaestros(){
  document.querySelectorAll('.ac2grp').forEach(function(m){
    var grp=m.getAttribute('data-grp');
    var hijos=[].slice.call(document.querySelectorAll('.ac2sel[data-grp="'+grp+'"]'));
    var marc=hijos.filter(function(c){return c.checked;}).length;
    m.checked=(marc>0 && marc===hijos.length);
    m.indeterminate=(marc>0 && marc<hijos.length);
  });
}
// Contador de seleccionadas (desde el estado) + estado del check MACRO (todas/algunas/ninguna).
function ac2SelResumen(){
  var s=document.getElementById('ac2_selcount');
  var nsel=ac2IdsSeleccionados().length;
  if (s) s.textContent = nsel? (nsel+' seleccionada'+(nsel>1?'s':'')) : 'ninguna seleccionada';
  var macro=document.getElementById('ac2_selTodo');
  if (macro){ var total=ac2Visibles().length;
    macro.checked=(nsel>0 && nsel===total);
    macro.indeterminate=(nsel>0 && nsel<total);
  }
}
// ── ACCIONES MASIVAS: operan sobre las barras MARCADAS *Y VISIBLES* (AC2.seleccion, estado JS) ──
// El universo de una acción masiva es SIEMPRE lo que se ve en pantalla: si estoy en la tipología MH,
// solo toca barras MH; si estoy en TODOS, toca lo visible en TODOS. Nunca una barra fuera de la vista
// activa (antes una selección hecha en otra tipología se arrastraba y editaba barras que no se veían
// → p.ej. cambiar B en MH le cambiaba el B a una traba). Filtrar por visibles es la garantía de raíz.
function ac2IdsSeleccionados(){
  var vis={}; ac2Visibles().forEach(function(b){ vis[b._id]=true; });
  return Object.keys(AC2.seleccion).map(Number).filter(function(id){ return vis[id] && !!ac2BarraPorId(id); });
}
// Limpia toda la selección (al descartar, retomar lote, cambiar de obra…).
function ac2LimpiarSeleccion(){ AC2.seleccion={}; }
// Columnas por tipo (mismo criterio que Bar Manager): lados A-I o ángulos α1-α4. R/φ/cant no aplican.
var AC2_COLS_LADOS=[['dim_a','A'],['dim_b','B'],['dim_c','C'],['dim_d','D'],['dim_e','E'],['dim_f','F'],['dim_g','G'],['dim_h','H'],['dim_i','I']];
var AC2_COLS_ANG=[['ang1','α1'],['ang2','α2'],['ang3','α3'],['ang4','α4']];
// Puebla los dropdowns de columna origen/destino con el grupo del tipo activo.
window.ac2SetColTipo=function(tipo){
  var cols=(tipo==='angulos')?AC2_COLS_ANG:AC2_COLS_LADOS;
  var opts=cols.map(function(c){ return '<option value="'+c[0]+'">'+c[1]+'</option>'; }).join('');
  var so=document.getElementById('ac2ColOrigen'), sd=document.getElementById('ac2ColDestino');
  if(so) so.innerHTML=opts; if(sd){ sd.innerHTML=opts; if(sd.options.length>1) sd.selectedIndex=1; }
  ac2ColFlecha();
};
window.ac2ColFlecha=function(){
  var op=document.getElementById('ac2ColOp'); if(!op) return;
  // (la flecha ya está en el texto de la opción; nada extra que hacer, hook por consistencia)
};
// Copiar/intercambiar una columna a otra (mismo tipo) en las barras MARCADAS. Igual que Bar Manager.
window.ac2OperarColumnas=function(){
  var ids=ac2IdsSeleccionados();
  if (!ids.length){ alert('Marca al menos una barra.'); return; }
  var op=(document.getElementById('ac2ColOp')||{}).value||'copiar';
  var origen=(document.getElementById('ac2ColOrigen')||{}).value;
  var destino=(document.getElementById('ac2ColDestino')||{}).value;
  if (!origen||!destino) return;
  if (origen===destino){ alert('La columna de origen y destino deben ser distintas.'); return; }
  ids.forEach(function(id){
    var b=ac2BarraPorId(id); if(!b) return;
    if (op==='intercambiar'){ var t=b[destino]; b[destino]=b[origen]; b[origen]=t; }
    else { b[destino]=b[origen]; }   // copiar: origen → destino
  });
  ac2Render();   // re-render (cambian dims → largo/peso/validación/dibujo de varias filas)
};
// Duplicar las barras marcadas en el mismo piso. Las copias se insertan JUNTAS tras la última
// original (no intercaladas) y quedan PRE-SELECCIONADAS para editarlas de una sin marcar nada.
window.ac2CopiarSeleccionadas=function(){
  var ids=ac2IdsSeleccionados();
  if (!ids.length){ alert('Marca al menos una barra.'); return; }
  var origen=AC2.barras.filter(function(b){ return ids.indexOf(b._id)>=0; });
  var copias=[], ultimoIdx=-1;
  origen.forEach(function(b){
    var copia=JSON.parse(JSON.stringify(b)); copia._id=_ac2Seq++; copia.rev=false; delete copia._guardada;
    // _dbid/_sync/_idu son identidad del ORIGINAL: si la copia los hereda, la
    // sincronización de revisadas y el quitar tocan la barra equivocada en la BD.
    delete copia._dbid; delete copia._sync; delete copia._idu;
    copias.push(copia);
    ultimoIdx=Math.max(ultimoIdx, AC2.barras.indexOf(b));
  });
  Array.prototype.splice.apply(AC2.barras, [ultimoIdx+1,0].concat(copias));
  AC2.seleccion={}; copias.forEach(function(c){ AC2.seleccion[c._id]=true; });   // selección → copias
  ac2Render();
};
// Duplicar las marcadas moviéndolas un piso (dir=+1 sube, dir=-1 baja). _ac2Pisos va de más
// bajo (índice 0) a más alto, así que subir = índice+1, bajar = índice-1.
// ORDENADO: las copias se insertan TODAS JUNTAS después de la última original (no intercaladas),
// en el mismo orden en que estaban las originales, y quedan SELECCIONADAS (para encadenar +piso).
window.ac2DuplicarPiso=function(dir){
  var ids=ac2IdsSeleccionados();
  if (!ids.length){ alert('Marca al menos una barra.'); return; }
  if (!_ac2Pisos.length){ alert('No hay pisos configurados en la obra.\nÁbrelos en ⚙ Configuración de obra para poder duplicar por piso.'); return; }
  // Originales en su orden actual dentro de AC2.barras (para que las copias salgan ordenadas).
  var origen=AC2.barras.filter(function(b){ return ids.indexOf(b._id)>=0; });
  var copias=[], sinDestino=0, ultimoIdx=-1;
  origen.forEach(function(b){
    var i=_ac2Pisos.indexOf(b.piso);
    if (i<0){ sinDestino++; return; }                          // sin piso / fuera de plantilla
    var j=i+dir;
    if (j<0 || j>=_ac2Pisos.length){ sinDestino++; return; }   // ya en el tope / piso más bajo
    var copia=JSON.parse(JSON.stringify(b)); copia._id=_ac2Seq++; copia.rev=false; delete copia._guardada;
    // _dbid/_sync/_idu son identidad del ORIGINAL (ver ac2CopiarSeleccionadas).
    delete copia._dbid; delete copia._sync; delete copia._idu;
    copia.piso=_ac2Pisos[j];
    copias.push(copia);
    ultimoIdx=Math.max(ultimoIdx, AC2.barras.indexOf(b));      // insertaremos tras la última original
  });
  if (!copias.length){ alert('Ninguna barra pudo moverse '+(dir>0?'un piso arriba':'un piso abajo')+'.\n(Ya están en el '+(dir>0?'piso más alto':'piso más bajo')+' o no tienen piso asignado.)'); return; }
  // Insertar el bloque de copias junto, tras la última original.
  var args=[ultimoIdx+1,0].concat(copias);
  Array.prototype.splice.apply(AC2.barras, args);
  // La selección pasa a las copias (encadenar: duplicar +piso otra vez sube otro nivel).
  AC2.seleccion={}; copias.forEach(function(c){ AC2.seleccion[c._id]=true; });
  if (sinDestino) alert(copias.length+' barra(s) duplicada(s). '+sinDestino+' no se movieron (tope de pisos o sin piso).');
  ac2Render();
};
// Borrar las barras marcadas (con confirmación). Las que ya están guardadas en BD se borran
// también allá (si no, quedarían huérfanas y 'terminar' las contaría como no revisadas).
window.ac2BorrarSeleccionadas=async function(){
  var ids=ac2IdsSeleccionados();
  if (!ids.length){ alert('Marca al menos una barra.'); return; }
  var guardadas=ids.map(ac2BarraPorId).filter(function(b){ return b && b._guardada && b._dbid; });
  var msg='Borrar '+ids.length+' barra(s) seleccionada(s)?';
  if (guardadas.length) msg+='\n\n'+guardadas.length+' de ellas YA están guardadas y se eliminarán también del despiece guardado.';
  if (!confirm(msg)) return;
  // Borrar del backend las ya guardadas.
  for (var i=0;i<guardadas.length;i++){
    var r=await _ac2Delete('/lotes/'+AC2.loteId+'/barras/'+guardadas[i]._dbid);
    if (!r.ok){ alert('No se pudo eliminar una barra guardada. Se detiene el borrado; reintenta.'); ac2Render(); ac2CargarLotes(); return; }
  }
  AC2.barras=AC2.barras.filter(function(b){ return ids.indexOf(b._id)<0; });
  ids.forEach(function(id){ delete AC2.seleccion[id]; });
  ac2Render(); ac2CargarLotes();
};
// ── Estado visual del badge/bandera según el estado del lote (sin número inventado) ──
function ac2PintarEstado(){
  var b=document.getElementById('ac2_bandera'), badge=document.getElementById('ac2_estadoBadge');
  var terminado=(AC2.loteEstado==='terminada');
  // Mostramos el correlativo POR OBRA (AC2.loteNum), no el id global. Fallback al id si no vino.
  // Incluye el nombre de la obra para que NUNCA se pierda del encabezado.
  // CON DESPIECE ABIERTO el badge dice SÓLO el estado: la obra y el número ya los lleva la
  // línea de contexto justo debajo, y el título de arriba repite la obra otra vez — eran
  // tres veces el mismo nombre en 40 píxeles (25-sep).
  var obraTxt=(AC2._nombreObra?(AC2._nombreObra+' · '):'');
  var lote=AC2.loteId?'':obraTxt;
  if (b) _ac2PintarBandera(b, terminado);
  if (badge){
    if (terminado){ badge.textContent=lote+'🔒 Terminado'; badge.style.background='#e8f5e9'; badge.style.color='#2e7d32'; badge.style.borderColor='#a5d6a7'; }
    else if (AC2.loteId){ badge.textContent=lote+'En edición'; badge.style.background='#fff3e0'; badge.style.color='#e65100'; badge.style.borderColor='#ffb74d'; }
    else { badge.textContent='Nuevo Despiece'; badge.style.background='#eceff1'; badge.style.color='#607d8b'; badge.style.borderColor='#cfd8dc'; }
  }
}
function _ac2PintarBandera(b, terminado){
  b.textContent=terminado?'🏁':'🚩';
  b.style.background=terminado?'#e8f5e9':'#ffebee'; b.style.color=terminado?'#2e7d32':'#c62828'; b.style.borderColor=terminado?'#a5d6a7':'#ef9a9a';
}

// M1.4: los /lotes ahora también viven bajo /api/v1 → estos helpers usan la MISMA
// convención (apiUrl) y auth (authHeaders) de shared/api.js. Conservan el shape
// {ok,status,data} porque el editor maneja sus errores EN LÍNEA (409/404/estado),
// sin el toast/logout global de apiGet.
async function _ac2Req(method, url, body){
  var headers = Object.assign({}, authHeaders());
  var opts = { method: method, headers: headers };
  if (body !== undefined){ headers['Content-Type']='application/json'; opts.body = JSON.stringify(body||{}); }
  var res = await fetch(apiUrl(url), opts);
  var data=null; try{ data=await res.json(); }catch(e){}
  return { ok:res.ok, status:res.status, data:data };
}
async function _ac2Post(url, body){ return _ac2Req('POST', url, body||{}); }
async function _ac2Patch(url, body){ return _ac2Req('PATCH', url, body||{}); }
async function _ac2Delete(url){ return _ac2Req('DELETE', url); }
async function _ac2Get(url){
  var r = await _ac2Req('GET', url);
  return r.ok ? r.data : null;
}

// Barras COMPLETAS (con figura, φ, piso y geometría válida) y NO guardadas aún, listas para guardar.
// Usa ac2BarraLista (mismo criterio que habilita el check Rev) → NO se guardan barras sin piso.
function ac2BarrasListas(){
  return AC2.barras.filter(function(b){ return !b._guardada && ac2BarraLista(b); });
}
// IDENTIDAD ESTABLE DE LA BARRA A TRAVÉS DE REINTENTOS (bug "guardé de nuevo y se
// duplicaron las barras"): cada barra recibe UNA vez un id_unico local (mismo formato
// 'M-…' del backend) que viaja en el POST. Si el guardado se repite — doble clic con
// el primer POST en vuelo, o reintento tras "Error de red" cuando el INSERT sí había
// entrado — el backend reconoce el id por su índice único y NO inserta de nuevo.
// La colisión (astronómicamente improbable) la resuelve el backend con id propio.
function _ac2IdUnicoLocal(){
  var s='';
  for (var i=0;i<12;i++) s+='0123456789ABCDEF'[Math.floor(Math.random()*16)];
  return 'M-'+s;
}
// Campos de la barra que viven en la BD y son editables en la grilla. Con ellos se
// hace la FOTO (_sync) del estado guardado de cada barra: comparando la foto con el
// estado actual se sabe QUÉ campos editó el usuario en una barra YA guardada, para
// mandarlos por PATCH al guardar (antes esas ediciones se perdían en silencio: el 💾
// solo insertaba barras nuevas y una barra _guardada editada no viajaba nunca).
var AC2_CAMPOS_SYNC=['piso','marca','suf_tipo','diam','cant','mult','figura','radio',
                     'ang1','ang2','ang3','ang4'].concat(AC2_DIMKEYS);
function _ac2Snapshot(b){
  var s={};
  AC2_CAMPOS_SYNC.forEach(function(k){ s[k]=(b[k]==null||b[k]==='')?null:b[k]; });
  return JSON.stringify(s);
}
// Diff contra la foto: {campo: valorNuevo} SOLO con lo que cambió, o null si nada.
// Sin foto (barra de sesiones anteriores a este fix) no hay contra qué comparar → null.
function _ac2CambiosBarra(b){
  if (!b._sync) return null;
  var prev; try{ prev=JSON.parse(b._sync); }catch(e){ return null; }
  var out=null;
  AC2_CAMPOS_SYNC.forEach(function(k){
    var c=_ac2CambioCampo(k, (b[k]==null||b[k]==='')?null:b[k], prev[k]);
    if (c) (out=out||{})[k]=c.v;
  });
  return out;
}
// {v: valorNuevo} si el campo k cambió respecto de la foto (pv), o null.
function _ac2CambioCampo(k, v, pv){
  // Comparación tolerante a "5" vs 5 (los selects entregan string): en campos
  // numéricos se compara el número.
  if (k in AC2_CAMPOS_NUM){
    v=(v==null)?null:Number(v); var p=(pv==null)?null:Number(pv);
    return (v!==p && !(v==null&&p==null)) ? { v:v } : null;
  }
  return (v!==pv) ? { v:v } : null;
}
function _ac2Editadas(){
  return AC2.barras.filter(function(b){ return b._guardada && b._dbid && _ac2CambiosBarra(b); });
}
// Mapea una barra del estado al payload del backend (mismo shape; solo limpia nulls/estampa contexto).
function ac2Payload(b){
  var it=_ac2UbicacionPayload(b);
  it.diam=Number(b.diam); it.figura=b.figura||null; it.marca=b.marca||null;
  it.cant=Number(b.cant)||1; it.mult=Number(b.mult)||1; it.radio=(b.radio!=null?Number(b.radio):null);
  it.revisada=!!b.rev; it.suf_tipo=(b.suf_tipo||'').trim()||null;
  it.id_unico=(b._idu||null);   // identidad estable (ver _ac2IdUnicoLocal)
  AC2_DIMKEYS.forEach(function(k){ it[k]=(b[k]!=null?Number(b[k]):null); });
  ['ang1','ang2','ang3','ang4'].forEach(function(a){ it[a]=(b[a]!=null?Number(b[a]):null); });
  return it;
}

// Ubicación que se estampa en cada barra (las primeras claves del payload, en este orden).
function _ac2UbicacionPayload(b){
  return { sector:AC2.sector||null, ciclo:AC2.ciclo||null, piso:(b.piso||null), eje:AC2.eje||null };
}

// 🆕 CREAR LOTE (paso EXPLÍCITO y previo): exige ubicación completa (obra + ciclo + eje) ANTES
// de poder elegir sector/estructura y agregar barras. Reconcilia el texto de los comboboxes para
// no perder lo escrito. Sin lote creado, la ubicación está bloqueada (ver ac2Bloqueado).
window.ac2CrearLote=async function(){
  if (AC2.loteId){ return; }   // ya hay lote en curso
  if (!AC2.proyecto){ alert('Elige primero una obra.'); return; }
  _ac2LeerContexto();          // vuelca el texto visible de ciclo/eje al estado (evita perderlo)
  if (_ac2AvisarFaltaCicloEje()) return;
  try{ await _ac2CrearLoteEnBD(); }
  catch(e){ alert('Error de red al crear el despiece. Reintenta.'); }
};
// Avisa (y devuelve true) si falta ciclo o eje para crear el despiece.
function _ac2AvisarFaltaCicloEje(){
  var faltan=[];
  if (!AC2.ciclo) faltan.push('Ciclo');
  if (!AC2.eje)   faltan.push('Eje / Losa');
  if (faltan.length){ alert('Para crear el despiece completa: '+faltan.join(' y ')+'.'); return true; }
  return false;
}
async function _ac2CrearLoteEnBD(){
  // Estampar la ubicación en el lote → el histórico la muestra aunque el despiece aún no tenga barras.
  var r=await _ac2Post('/lotes', _ac2UbicacionNuevoLote());
  if (!r.ok || !r.data || !r.data.lote_id){ alert('No se pudo crear el despiece'+_ac2DetalleTxt(r)+'.'); return; }
  AC2.loteId=r.data.lote_id; AC2.loteNum=r.data.num_obra||null; AC2.loteEstado='borrador';
  // M1.10: si ya se había escrito un plano antes de existir el lote, persistirlo ahora.
  if ((AC2.plano||'').trim()){ _ac2Patch('/lotes/'+AC2.loteId+'/plano', { plano:AC2.plano.trim() }); }
  ac2PintarEstado(); ac2PintarSectorEstructura(); ac2ActualizarBotonesCrear();
  ac2ActualizarCabecera(); ac2Render(); ac2CargarLotes();
}
function _ac2UbicacionNuevoLote(){
  return { id_proyecto:AC2.proyecto, ciclo:AC2.ciclo||null, eje:AC2.eje||null,
           sector:AC2.sector||null, estructura:AC2.estructura||null };
}
// Detalle del error del backend para un alert: ': <msg>' o '' (detail texto u objeto {msg}).
function _ac2DetalleTxt(r){ var d=r.data&&r.data.detail; return d?': '+(d.msg||d):''; }
// Igual, con el detail completo en JSON si no trae msg; sin detail, el código HTTP.
function _ac2DetalleJson(r){ var d=r.data&&r.data.detail; return d?': '+(d.msg||JSON.stringify(d)):''; }
function _ac2DetalleOError(r){ var d=r.data&&r.data.detail; return d?': '+(d.msg||JSON.stringify(d)):' (error '+r.status+')'; }

// ── CORRECCIÓN DE EJE/CICLO (modo explícito de 2 pasos) ────────────────────────────────────────
// En un despiece BORRADOR con barras guardadas, ciclo/eje quedan BLOQUEADOS (candado visual) para
// que no se editen por error. Para corregir un eje/ciclo mal escrito, el usuario entra a "modo
// corrección": el botón ✎ Corregir desbloquea y RESALTA ciclo/eje; luego ✓ Aplicar hace el PATCH.
// Así el gesto es explícito y no hay que adivinar "modifica y después presiona".
var _ac2ModoCorregir=false;

// Aplica/quita el look BLOQUEADO (candado) a los inputs ciclo/eje. locked=true → readonly + gris.
function _ac2LockContexto(locked){
  ['ac2_ciclo','ac2_eje'].forEach(function(id){
    var el=document.getElementById(id); if(!el) return;
    el.readOnly=locked;
    el.style.background=locked?'#f4f6f7':'';
    el.style.color=locked?'#607d8b':'';
    el.style.cursor=locked?'not-allowed':'';
    el.title=locked?'🔒 Bloqueado. Usa "✎ Corregir eje/ciclo" para cambiarlo.':'';
  });
}
// Aplica/quita el RESALTE (ámbar) de edición durante el modo corrección.
function _ac2HighlightContexto(on){
  ['ac2_ciclo','ac2_eje'].forEach(function(id){
    var el=document.getElementById(id); if(!el) return;
    el.style.border=on?'2px solid #ffa000':'';
    el.style.boxShadow=on?'0 0 0 3px rgba(255,193,7,.25)':'';
    el.style.background=on?'#fffdf5':'';
  });
}

// Paso 1: entrar a modo corrección → desbloquea + resalta ciclo/eje, muestra hint y botones.
window.ac2CorregirContextoInicio=function(){
  if (!AC2.loteId || AC2.loteEstado!=='borrador'){ return; }
  _ac2ModoCorregir=true;
  _ac2LockContexto(false);
  _ac2HighlightContexto(true);
  var hint=document.getElementById('ac2_corregirHint'); if(hint) hint.style.display='';
  var show=function(id,on){ var el=document.getElementById(id); if(el) el.style.display=on?'':'none'; };
  show('ac2_reasignarBtn', false);
  show('ac2_reasignarAplicarBtn', true);
  show('ac2_reasignarCancelarBtn', true);
  var e=document.getElementById('ac2_ciclo'); if(e){ e.focus(); e.select&&e.select(); }
};

// Cancelar: descarta la corrección, restaura ciclo/eje al valor real y re-bloquea.
window.ac2CorregirContextoCancelar=function(){
  _ac2ModoCorregir=false;
  _ac2HighlightContexto(false);
  // Restaurar el ciclo/eje visible al valor real del despiece (por si el usuario alcanzó a tipear).
  var iC=document.getElementById('ac2_ciclo'), iE=document.getElementById('ac2_eje');
  if (iC) iC.value=AC2.ciclo||''; if (iE) iE.value=AC2.eje||'';
  var hint=document.getElementById('ac2_corregirHint'); if(hint) hint.style.display='none';
  ac2ActualizarCabecera();   // re-pinta botones y re-bloquea contexto
};

// Paso 2: aplicar. Aplica el nuevo ciclo/eje a TODAS las barras guardadas del despiece (PATCH).
// Un despiece terminado ya no se puede reasignar (backend 409). Al terminar, sale del modo.
window.ac2ReasignarContexto=async function(){
  if (!AC2.loteId || AC2.loteEstado!=='borrador'){ return; }
  _ac2LeerContexto();   // toma el ciclo/eje que el usuario tiene escrito ahora
  if (!AC2.ciclo || !AC2.eje){ alert('Ciclo y Eje no pueden quedar vacíos.'); return; }
  var hayGuardadas=AC2.barras.some(function(b){ return b._guardada; });
  var msg = hayGuardadas
    ? 'Reasignar el despiece a Ciclo "'+AC2.ciclo+'" · Eje "'+AC2.eje+'".\nSe aplica a TODAS las barras guardadas del despiece.\n\n¿Continuar?'
    : 'Cambiar el Ciclo/Eje del despiece a Ciclo "'+AC2.ciclo+'" · Eje "'+AC2.eje+'".\n\n¿Continuar?';
  if (!confirm(msg)) return;
  // El PATCH /contexto actualiza el lote (ubicación en el histórico) y sus barras si las hay.
  var r=await _ac2Patch('/lotes/'+AC2.loteId+'/contexto', { ciclo:AC2.ciclo, eje:AC2.eje });
  if (!r.ok){ alert('No se pudo reasignar'+_ac2DetalleTxt(r)+'.'); return; }
  // Actualizar las barras del front (ciclo/eje) para reflejar el cambio sin recargar.
  AC2.barras.forEach(function(b){ if(b._guardada){ b.ciclo=AC2.ciclo; b.eje=AC2.eje; } });
  _ac2ModoCorregir=false;
  _ac2HighlightContexto(false);
  ac2CargarLotes();
  ac2ActualizarCabecera();
  alert('✎ Despiece reasignado a Ciclo '+AC2.ciclo+' · Eje '+AC2.eje+' ('+(r.data&&r.data.barras)+' barras).');
};

// 💾 GUARDAR AVANCE: persiste las barras COMPLETAS y válidas en el lote YA creado. Las incompletas
// NO se pierden: quedan en el formulario para completarlas y guardar después. (El backend solo
// acepta barras con geometría válida + ubicación completa; guardar avance = fijar lo listo.)
// Además persiste las EDICIONES de barras ya guardadas (PATCH por barra, el mismo canal del Bar
// Manager): antes esas ediciones vivían solo en el front y se perdían al recargar — el síntoma
// clásico era un despiece DUPLICADO (nace con todas sus barras _guardada) al que "no se le
// guardaban las modificaciones".
var _ac2Guardando=false;   // guardado EN VUELO: un segundo clic no dispara otro POST (duplicaba barras)
window.ac2Guardar=async function(opts){
  var silencioso=!!(opts&&opts.silencioso);   // sin alerts (lo llama la bandera antes de terminar)
  if (_ac2Guardando) return;   // el guardado anterior aún no responde: NO repetir el envío
  var plan=_ac2PlanGuardado(silencioso); if (!plan) return;
  _ac2LeerContexto();   // reconciliar ciclo/eje por si el usuario los ajustó justo antes de guardar
  _ac2Guardando=true;
  var _gb=document.getElementById('ac2_guardarBtn'); if(_gb) _gb.disabled=true;
  try{ await _ac2EjecutarGuardado(plan, silencioso); }
  catch(e){ alert('Error de red al guardar. Reintenta.'); }
  finally{ _ac2Guardando=false; if(_gb) _gb.disabled=false; }
};
// Qué se va a guardar. null = nada que hacer (ya avisó al usuario, salvo en silencioso).
function _ac2PlanGuardado(silencioso){
  if (!AC2.loteId){ if(!silencioso) alert('Primero crea el despiece (🆕 Crear despiece) definiendo Obra, Ciclo y Eje.'); return null; }
  if (AC2.loteEstado==='terminada'){ if(!silencioso) alert('El despiece está terminado; se edita desde Bar Manager.'); return null; }
  var listas=ac2BarrasListas();
  // Barras ya guardadas con ediciones pendientes: solo las COMPLETAS viajan (el backend valida la
  // geometría del PATCH igual que la del alta); las editadas a medio llenar esperan en pantalla.
  var editadas=_ac2Editadas();
  var editListas=editadas.filter(function(b){ return ac2BarraLista(b); });
  var plan={ listas:listas, editListas:editListas, editIncompletas:editadas.length-editListas.length,
             pendientes:AC2.barras.filter(function(b){ return !b._guardada; }).length - listas.length };
  if (!listas.length && !editListas.length){
    if (!silencioso) _ac2AvisarNadaQueGuardar(plan.editIncompletas);
    return null;
  }
  return plan;
}
// EL MENSAJE TIENE QUE DECIR LA VERDAD (25-sep). Antes había UNO solo —"Aún no hay
// ninguna barra COMPLETA para guardar"— y saltaba también cuando TODO estaba guardado
// y sin cambios, que es el caso normal de volver a apretar 💾. El cubicador leía que
// sus barras estaban incompletas, miraba la fila buscando qué le faltaba y concluía
// que era la única celda vacía que veía: el Sufijo. De ahí salieron las barras del
// lote 305 guardadas con un "." — el sufijo nunca tuvo nada que ver.
function _ac2AvisarNadaQueGuardar(editIncompletas){
  var sinGuardar=AC2.barras.filter(function(b){ return !b._guardada; }).length;
  if (!AC2.barras.length){
    alert('Este despiece todavía no tiene barras.\n\nAgrégalas con ＋ barra o ＋ barras M y vuelve a guardar.');
  } else if (!sinGuardar && !editIncompletas){
    alert('✅ Todo guardado.\n\nLas '+AC2.barras.length+' barra(s) de este despiece ya están en la base y no hay cambios pendientes.\n\nPara cerrarlo marca "Rev" en cada barra y usa 🏁 Terminar.');
  } else {
    alert('Aún no hay ninguna barra COMPLETA para guardar.\n\nGuardar fija en el despiece las barras que ya tienen φ, figura, piso y tipología, con sus medidas válidas. Las que están a medio llenar (celdas en rojo/vacías) se quedan en pantalla para que las completes; guarda de nuevo cuando estén listas.\n\nEl Sufijo es OPCIONAL: nunca hace falta para guardar.'+(editIncompletas?'\n\n('+editIncompletas+' barra(s) guardadas tienen ediciones a medio llenar: complétalas para poder guardarlas.)':''));
  }
}
async function _ac2EjecutarGuardado(plan, silencioso){
  var n=plan.listas.length ? await _ac2GuardarNuevas(plan.listas) : 0;
  if (n===null) return;
  var ed=plan.editListas.length ? await _ac2GuardarEditadas(plan.editListas) : { ok:0, fail:0, msg:'' };
  // El disquete NUNCA limpia el formulario: el usuario debe poder guardar SEGUIDO (avance) sin
  // perder lo que tiene en pantalla si se corta el internet. Para limpiar y crear otro lote está
  // la X (ac2Descartar). Las barras guardadas quedan marcadas _guardada; las incompletas siguen ahí.
  ac2PintarEstado(); ac2ActualizarCabecera(); ac2Render(); ac2CargarLotes();
  if (silencioso) return;   // guardado desde la bandera: solo persistir + refrescar, sin alert
  alert(_ac2MensajeGuardado(n, ed, plan));
}
// Barras NUEVAS completas → POST al lote. Devuelve cuántas se crearon, o null si el backend las rechazó.
async function _ac2GuardarNuevas(listas){
  // Identidad estable ANTES del envío: el mismo lote de barras reintentado viaja con los
  // MISMOS id_unico y el backend no lo inserta dos veces (ver _ac2IdUnicoLocal).
  listas.forEach(function(b){ if(!b._idu) b._idu=_ac2IdUnicoLocal(); });
  // Agregar las barras (transaccional en el backend; rechaza si falta ubicación).
  var rb=await _ac2Post('/lotes/'+AC2.loteId+'/barras', { barras: listas.map(ac2Payload) });
  if (!rb.ok){
    alert('No se guardaron las barras'+_ac2DetalleOError(rb)+'.');
    return null;
  }
  var n=(rb.data&&rb.data.creadas)||listas.length;
  // Las barras guardadas PERMANECEN en la grilla (marcadas _guardada) para poder revisarlas
  // ahí (el check "revisada" es por fila) y terminar el lote. NO se vacían. Guardamos el id de
  // BD (_dbid) de cada una — el backend los devuelve en ORDEN — para poder sincronizar luego su
  // estado "revisada" (/revisar) sin re-insertarlas, y la FOTO (_sync) del estado recién
  // guardado para detectar ediciones posteriores.
  var idsDb=(rb.data&&rb.data.ids)||[];
  listas.forEach(function(b,i){ b._guardada=true; if(idsDb[i]!=null) b._dbid=idsDb[i]; b._sync=_ac2Snapshot(b); });
  return n;
}
// EDICIONES de barras ya guardadas → PATCH por barra, en paralelo (patrón del Bar Manager).
// Solo viajan los campos que CAMBIARON respecto de la foto (_sync): así la auditoría del
// backend registra exactamente la edición y nada más.
async function _ac2GuardarEditadas(editListas){
  var ed={ ok:0, fail:0, msg:'' };
  var resultados=await Promise.all(editListas.map(_ac2PatchEditada));
  resultados.forEach(function(r){
    if (r.ok) ed.ok++;
    else { ed.fail++; if(!ed.msg && r.detail) ed.msg=(r.detail.mensaje||r.detail.msg||(typeof r.detail==='string'?r.detail:'')); }
  });
  return ed;
}
async function _ac2PatchEditada(b){
  var cambios=_ac2CambiosBarra(b);
  if (!cambios) return { ok:true, sin_cambios:true };
  var r=await _ac2Patch('/barras/'+b._dbid, cambios);
  if (r.ok) b._sync=_ac2Snapshot(b);   // la foto pasa a ser el estado recién guardado
  return { ok:r.ok, detail:r.data&&r.data.detail };
}
function _ac2MensajeGuardado(n, ed, plan){
  var partes=[];
  if (n) partes.push(n+' barra(s) guardadas');
  if (ed.ok) partes.push(ed.ok+' edición(es) actualizadas');
  var msg='✅ '+(partes.join(' · ')||'Sin cambios')+' en el despiece #'+(AC2.loteNum||AC2.loteId)+'.';
  if (ed.fail) msg+='\n\n⚠ '+ed.fail+' edición(es) NO se guardaron'+(ed.msg?': '+ed.msg:'')+'. Corrige y guarda de nuevo.';
  if (plan.editIncompletas) msg+='\n\n'+plan.editIncompletas+' barra(s) guardadas tienen ediciones a medio llenar — complétalas y guarda de nuevo.';
  if (plan.pendientes>0) msg+='\n\nQuedan '+plan.pendientes+' barra(s) sin completar en el formulario — complétalas y guarda de nuevo.';
  else if (!ed.fail) msg+='\n\nMarca "Rev" y 🏁 Terminar, o sigue agregando. Para vaciar el formulario usa la X.';
  return msg;
}

// 🏁 TERMINAR: cierra el lote. El backend exige que TODAS sus barras estén revisadas (5N.19).
// GUARDA PRIMERO lo pendiente (barras nuevas + su estado revisada) para que la BD refleje lo que
// el usuario ve marcado en la grilla — antes la bandera veía "sin revisar" porque el check vivía
// solo en el front (bug: 14 con ticket = 14 sin revisar).
window.ac2ToggleTerminado=async function(){
  if (!AC2.loteId){ alert('Primero crea el despiece y guarda barras (💾) antes de terminarlo.'); return; }
  if (AC2.loteEstado==='terminada'){ alert('El despiece ya está terminado.'); return; }
  // Guardar avance si hay barras completas sin persistir O ediciones pendientes de barras
  // guardadas (sincroniza revisada de las nuevas y fija las ediciones antes de cerrar).
  if (ac2BarrasListas().length || _ac2Editadas().length){ await ac2Guardar({ silencioso:true }); }
  if (_ac2AvisarPendientesAlTerminar()) return;
  await _ac2SincronizarRevisadas();
  if (!confirm('Terminar el despiece #'+(AC2.loteNum||AC2.loteId)+' lo cierra: sus barras se editarán solo desde Bar Manager.\n\n¿Continuar?')) return;
  var r=await _ac2Post('/lotes/'+AC2.loteId+'/terminar', {});
  if (!r.ok){
    alert('No se pudo terminar'+_ac2DetalleJson(r)+'.');   // 409 si faltan revisadas / lote vacío
    return;
  }
  var numTerm=(AC2.loteNum||AC2.loteId);
  AC2.loteEstado='terminada';
  // Terminar CIERRA la tanda → limpiamos el formulario para crear otro lote. El lote terminado
  // queda en el repositorio (se puede ver desde ahí; sus barras se corrigen en Bar Manager).
  _ac2ResetTanda();
  alert('🏁 Despiece #'+numTerm+' terminado.\nEl formulario quedó listo para crear otro despiece. El despiece terminado está en el repositorio (corrige barras desde Bar Manager).');
};
// ¿Queda algo sin fijar que impida terminar? Avisa y devuelve true.
function _ac2AvisarPendientesAlTerminar(){
  var pendientes=AC2.barras.filter(function(b){ return !b._guardada; }).length;
  if (pendientes){ alert('Quedan '+pendientes+' barra(s) sin completar en el formulario. Complétalas y guárdalas, o descártalas, antes de terminar.'); return true; }
  // Ediciones que el guardado NO pudo fijar (incompletas o rechazadas por el backend): terminar
  // ahora las perdería en silencio — la BD quedaría con el valor viejo y la grilla se limpia.
  var editPend=_ac2Editadas().length;
  if (editPend){ alert('Hay '+editPend+' barra(s) guardadas con ediciones sin fijar (a medio llenar o con error al guardar). Corrígelas y guarda (💾) antes de terminar.'); return true; }
  return false;
}
// Sincronizar el estado "revisada" de TODAS las barras guardadas (por si alguna se marcó en el
// front antes de este fix y nunca llegó a la BD). Marcamos revisadas y desmarcamos las no-rev.
async function _ac2SincronizarRevisadas(){
  var revIds=AC2.barras.filter(function(b){return b._dbid && b.rev;}).map(function(b){return b._dbid;});
  var noRevIds=AC2.barras.filter(function(b){return b._dbid && !b.rev;}).map(function(b){return b._dbid;});
  if (revIds.length)   await _ac2Post('/lotes/'+AC2.loteId+'/revisar', { barra_ids:revIds,   revisada:true });
  if (noRevIds.length) await _ac2Post('/lotes/'+AC2.loteId+'/revisar', { barra_ids:noRevIds, revisada:false });
}
window.ac2TogglePisos=function(){
  var m=document.getElementById('ac2_pisosMenu'); if(!m) return;
  m.style.display=(m.style.display==='none')?'block':'none';
};
// ＋ barras M: una barra por cada piso seleccionado, con SU piso y la tipología activa.
// Los pisos vienen de la CONFIG de pisos de la obra (tarea aparte, aún no disponible).
window.ac2AgregarBarrasMulti=function(){
  if (!ac2PuedeCrear()) return;
  var pisos=[].slice.call(document.querySelectorAll('.ac2piso:checked')).map(function(c){return c.value;});
  if(!pisos.length){ alert('Aún no hay pisos configurados para esta obra.\nLa configuración de pisos es una tarea pendiente.'); return; }
  pisos.forEach(function(p){ AC2.barras.push(ac2NuevaBarra({ piso:p })); });
  ac2PintarSectorEstructura();
  ac2Render();
};
// ✕ DESCARTAR / LIMPIAR: vacía el formulario y vuelve al inicio (crear lote). NO borra de la BD
// las barras ya guardadas (para eso está 🗑 Eliminar); el lote guardado queda en el repositorio.
// Es EL botón para limpiar la pantalla (el disquete ya no limpia, para poder guardar seguido).
window.ac2Descartar=function(){
  var sinGuardar=AC2.barras.filter(function(b){return !b._guardada;}).length;
  var hayGuardadas=AC2.barras.some(function(b){return b._guardada;});
  // Si no hay nada abierto, no hay qué limpiar.
  if (!AC2.loteId && !AC2.barras.length){ return; }
  var msg = sinGuardar
    ? ('Se vaciará el formulario. Las '+sinGuardar+' barra(s) que aún NO guardaste se descartarán.'+
       (hayGuardadas||AC2.loteId ? '\nEl despiece guardado NO se borra (queda en el repositorio; para borrarlo usa 🗑 Eliminar).' : '')+
       '\n\n¿Continuar?')
    : ('Se cerrará el despiece actual y el formulario quedará listo para crear otro.\nEl despiece guardado NO se borra (queda en el repositorio).\n\n¿Continuar?');
  if (!confirm(msg)) return;
  _ac2ResetTanda();   // limpia lote/barras/ciclo/eje/sector/estructura y refresca cabecera+botones
};

// 🗑 ELIMINAR LOTE: borra el lote y TODAS sus barras. ES LA ÚNICA forma de borrar un lote
// (diseno_editor_cubicacion.md §146). Aplica INCLUSO a lotes terminados/bloqueados (única acción
// posible ahí). Pide escribir ELIMINAR para confirmar (acción destructiva e irreversible).
window.ac2EliminarLote=async function(){
  if (!AC2.loteId){ alert('No hay despiece abierto para eliminar.'); return; }
  var n=AC2.barras.filter(function(b){return b._guardada;}).length;
  var txt=prompt('⚠ Vas a ELIMINAR el despiece #'+(AC2.loteNum||AC2.loteId)+' y sus '+n+' barra(s) guardada(s).\n'+
    'Esta acción es IRREVERSIBLE.\n\nEscribe ELIMINAR para confirmar:');
  if (txt===null) return;                          // canceló
  if (txt.trim().toUpperCase()!=='ELIMINAR'){ alert('No se eliminó: debes escribir ELIMINAR.'); return; }
  try{
    var r=await _ac2Delete('/lotes/'+AC2.loteId);
    if (!r.ok){ alert('No se pudo eliminar el despiece'+_ac2DetalleOError(r)+'.'); return; }
    var borradas=(r.data&&r.data.barras_eliminadas)||0;
    _ac2ResetTanda();
    await ac2CargarLotes();   // esperar el refresco de la lista ANTES del alert (así la lápida ya se ve)
    alert('🗑 Despiece eliminado ('+borradas+' barra(s) borradas). Queda registrado como eliminado en el histórico.');
  }catch(e){ alert('Error de red al eliminar el despiece. Reintenta.'); }
};
// ¿El usuario actual es administrador? (admin o admin_calidad → puede purgar del histórico).
function _ac2EsAdmin(){
  return (typeof currentRole !== 'undefined') && (currentRole === 'admin' || currentRole === 'admin_calidad');
}

// 🗑 PURGAR (ADMIN): borra DEFINITIVAMENTE un despiece eliminado del histórico (no deja lápida).
// Sirve para limpiar registros mal asignados por usuarios nuevos. Irreversible. Solo admin (el
// backend también lo exige: 403 si no lo es). Pide confirmación escribiendo BORRAR.
window.ac2PurgarLote=async function(loteId, numObra){
  if (!_ac2EsAdmin()){ alert('Solo un administrador puede borrar despieces del histórico.'); return; }
  var txt=prompt('⚠ ADMIN: vas a BORRAR DEFINITIVAMENTE el despiece #'+numObra+' del histórico.\n'+
    'No quedará ningún rastro (esto NO es "eliminar con lápida", es purga total).\n\nEscribe BORRAR para confirmar:');
  if (txt===null) return;
  if (txt.trim().toUpperCase()!=='BORRAR'){ alert('No se borró: debes escribir BORRAR.'); return; }
  try{
    var r=await _ac2Delete('/lotes/'+loteId+'/purgar');
    if (!r.ok){ var d=r.data&&r.data.detail; alert('No se pudo purgar el despiece'+(d?': '+(d.msg||JSON.stringify(d)):' (error '+r.status+')')+'.'); return; }
    await ac2CargarLotes();
    alert('🗑 Despiece #'+numObra+' borrado definitivamente del histórico.');
  }catch(e){ alert('Error de red al purgar el despiece. Reintenta.'); }
};

// Resetea el FORMULARIO para volver a "crear lote" (sin cambiar de obra): limpia lote/barras/
// sector/estructura/ciclo/eje y vuelve a la cabecera con el botón Crear lote. Reutilizado tras
// guardar un lote (volver a crear otro) y tras eliminar.
// Si el lote en curso está VACÍO (borrador, sin ninguna barra guardada), lo borra físicamente en
// el backend para no ensuciar el histórico y liberar su num_obra. Fire-and-forget (no bloquea). El
// backend solo borra si de verdad está vacío (0 barras, borrador), así que es seguro llamarlo.
function _ac2DescartarLoteVacioSiCorresponde(){
  if (!AC2.loteId || AC2.loteEstado!=='borrador') return;
  var hayGuardadas=AC2.barras.some(function(b){ return b._guardada; });
  if (hayGuardadas) return;   // tiene barras guardadas → NO es vacío, no se toca
  _ac2Delete('/lotes/'+AC2.loteId+'/vacio');   // fire-and-forget
}
function _ac2ResetTanda(){
  _ac2DescartarLoteVacioSiCorresponde();   // borra el lote vacío antes de soltarlo
  AC2.loteId=null; AC2.loteNum=null; AC2.loteEstado=''; AC2.barras=[]; AC2.sector=''; AC2.estructura=''; AC2.tipo='TODOS'; AC2.plano='';
  AC2.ciclo=''; AC2.eje='';
  AC2.creando=false; AC2.ctxFijado=false;   // flujo por etapas: tras descartar/cerrar, volver a etapa 1 (obra sin lote)
  ac2LimpiarSeleccion();
  if (_ac2CbCiclo) _ac2CbCiclo.limpiar();
  if (_ac2CbEje)   _ac2CbEje.limpiar();
  ac2PintarEstado(); ac2PintarSectorEstructura(); ac2PintarSubtabs();
  ac2ActualizarBotonesCrear(); ac2ActualizarCabecera(); ac2SetTipo('TODOS'); ac2CargarLotes();
  // Soltamos el lote → el índice de estructuras que se ve en pantalla es del lote anterior.
  // Se vacía aquí y no en cada llamador para que no quede colgando en ninguna ruta de salida.
  window.ac2PintarEstructuras([]);
}


// ── KPIs (Ø prom · PPB · PPI) — UNA sola fórmula y UN solo formato ─────────────────
// Los pintan DOS tablas: el repositorio de despieces y el índice de estructuras del
// despiece. Se escriben acá una vez para que no puedan decir cosas distintas del mismo
// número (que es exactamente lo que pasa cuando cada tabla calcula lo suyo).
//   Ø prom = ponderado POR PESO, Σ(φ·kg)/Σkg → lo calcula el SQL (backend), no el front:
//            desde una fila ya agregada no se puede reconstruir.
//   PPB    = Kg / Barras FÍSICAS (Σ cant×mult).
//   PPI    = Kg / Items (entradas).
// Sin dato va '—', nunca 0: un 0 se lee como "pesa cero", no como "no hay dato".
// `o` = {kg, n_barras, n_items, diam_prom} — el shape que devuelven GET /lotes y
// GET /lotes/{id}/elementos (los dos usan la MISMA nomenclatura a propósito).
function ac2KpisTd(o, pad){
  var x=o||{};
  var kg=Number(x.kg||0);
  var dp=Number(x.diam_prom||0);
  var ppb=_ac2Cociente(kg, x.n_barras);
  var ppi=_ac2Cociente(kg, x.n_items);
  return _ac2TdKpi(pad, dp?ac2Num(dp,1):'—','Ø promedio ponderado por peso')+
         _ac2TdKpi(pad, ppb!=null?ac2Num(ppb,2):'—','Peso Por Barra física = Kg / Barras')+
         _ac2TdKpi(pad, ppi!=null?ac2Num(ppi,2):'—','Peso Por Item = Kg / Items');
}
// kg / n, o null si n no es un número positivo.
function _ac2Cociente(kg, n){ return (Number(n)>0)?(kg/Number(n)):null; }
function _ac2TdKpi(pad, txt, tit){ return '<td style="padding:'+pad+'; text-align:right; color:#0d47a1; font-weight:600;" title="'+tit+'">'+txt+'</td>'; }

// Carga TODOS los lotes de la obra en el repositorio (GET /lotes?proyecto=X, con n_barras/kg
// reales). Permite ver que los lotes guardados SIGUEN existiendo entre sesiones y (a futuro)
// retomarlos. Los datos viven en BD; esta lista los muestra aunque recargues la página.
// Ver despieces eliminados en el histórico (checkbox "Ver eliminados"). Por defecto OCULTOS para no
// ensuciar la vista; el usuario los muestra si quiere consultarlos.
var _ac2VerEliminados=false;
window.ac2ToggleVerEliminados=function(on){ _ac2VerEliminados=!!on; ac2CargarLotes(); };
async function ac2CargarLotes(){
  var tb=document.getElementById('ac2_lotesBody'); if(!tb) return;
  if (!AC2.proyecto){ tb.innerHTML='<tr><td colspan="8" style="padding:10px 8px; color:#90a4ae; font-style:italic; text-align:center;">Elige una obra para ver sus despieces.</td></tr>'; return; }
  var lotes=[];
  try { var d=await _ac2Get('/lotes?proyecto='+encodeURIComponent(AC2.proyecto)); lotes=(d&&d.lotes)||[]; }
  catch(e){ lotes=[]; }
  // Filtrar eliminados salvo que el checkbox esté marcado.
  if (!_ac2VerEliminados) lotes=lotes.filter(function(l){ return l.estado!=='eliminado'; });
  if (!lotes.length){ tb.innerHTML='<tr><td colspan="12" style="padding:10px 8px; color:#90a4ae; font-style:italic; text-align:center;">'+(_ac2VerEliminados?'Esta obra aún no tiene despieces.':'Esta obra no tiene despieces activos.')+'</td></tr>'; return; }
  tb.innerHTML=lotes.map(_ac2FilaLote).join('');
}
// Una fila del repositorio de despieces.
function _ac2FilaLote(l){
  var estado=_ac2EstadoLoteHtml(l.estado);
  var fecha=(l.creado_fecha||'').slice(0,10);
  // KPIs del despiece (azul fuerte). Fórmula y formato en ac2KpisTd — los mismos que
  // usa el índice de estructuras, para que las dos tablas se lean igual.
  var kpis=ac2KpisTd(l,'6px 4px');
  if (l.estado==='eliminado') return _ac2FilaLoteEliminado(l, estado, fecha, kpis);
  return _ac2FilaLoteVigente(l, estado, fecha, kpis);
}
function _ac2EstadoLoteHtml(estado){
  if (estado==='eliminado') return '<span style="background:#f5f5f5; color:#9e9e9e; border:1px solid #e0e0e0; padding:1px 8px; border-radius:8px; white-space:nowrap;">🗑 Eliminado</span>';
  if (estado==='terminada') return '<span style="background:#e8f5e9; color:#2e7d32; border:1px solid #a5d6a7; padding:1px 8px; border-radius:8px; white-space:nowrap;">🏁 Terminado</span>';
  return '<span style="background:#fff3e0; color:#e65100; border:1px solid #ffb74d; padding:1px 8px; border-radius:8px; white-space:nowrap;">🚩 En edición</span>';
}
// Número visible del despiece (correlativo en la obra) y su ubicación sector · ciclo · eje.
function _ac2NumLote(l){ return (l.num_obra||l.id); }
function _ac2UbicLote(l){ return ac2Esc(l.sector||'—')+' · '+ac2Esc(l.ciclo||'—')+' · '+ac2Esc(l.eje||'—'); }
function _ac2SpanDuplicar(l){
  return '<span onclick="event.stopPropagation(); ac2DuplicarLotePrompt('+l.id+','+_ac2NumLote(l)+')" title="Duplicar este despiece en otro ciclo/eje" style="color:#1565c0; cursor:pointer; margin-right:10px;">⎘ duplicar</span>';
}
// LÁPIDA (eliminado): fila en gris, CLICKEABLE para VER su contenido en solo-lectura (desde el
// snapshot congelado). Muestra quién/cuándo lo eliminó.
function _ac2FilaLoteEliminado(l, estado, fecha, kpis){
  var elim=(l.eliminado_fecha||'').slice(0,10);
  return '<tr class="ac2loterow" onclick="ac2RetomarLote('+l.id+')" title="Ver el contenido de este despiece eliminado (solo lectura)" style="border-top:1px solid #f0f0f0; color:#9e9e9e; background:#fafafa; cursor:pointer;">'+
    '<td style="padding:6px 8px; font-weight:600;">#'+_ac2NumLote(l)+'</td>'+
    '<td style="padding:6px 8px;">'+_ac2UbicLote(l)+'</td>'+
    '<td style="padding:6px 8px; white-space:nowrap;">'+estado+'</td>'+
    ac2PisosTd(l,'6px 8px')+
    '<td style="padding:6px 4px; text-align:right;" title="Items que tenía al eliminarse">'+(l.n_items||0)+'</td>'+
    '<td style="padding:6px 4px; text-align:right;" title="Barras que tenía al eliminarse">'+ac2Num(l.n_barras||0)+'</td>'+
    '<td style="padding:6px 4px; text-align:right;" title="Kg que tenía al eliminarse">'+ac2Num(l.kg,1)+'</td>'+
    kpis+
    '<td style="padding:6px 8px;">'+ac2Esc(fecha)+'</td>'+
    '<td style="padding:6px 8px; text-align:right; white-space:nowrap; font-size:10px;">'+
      _ac2SpanDuplicar(l)+
      (_ac2EsAdmin() ? '<span onclick="event.stopPropagation(); ac2PurgarLote('+l.id+','+_ac2NumLote(l)+')" title="ADMIN: borrar DEFINITIVAMENTE este despiece del histórico (no deja rastro)" style="color:#c62828; cursor:pointer; margin-right:10px;">🗑 borrar del histórico</span>' : '')+
      '<span title="Eliminado por '+ac2Esc(l.eliminado_por||'?')+' el '+ac2Esc(elim)+'">👁 ver · por '+ac2Esc((l.eliminado_por||'').split('@')[0])+'</span>'+
    '</td></tr>';
}
// Fila COMPLETA como hiperlink: hover la resalta, click retoma el lote.
function _ac2FilaLoteVigente(l, estado, fecha, kpis){
  var esta=(l.id===AC2.loteId);
  return '<tr class="ac2loterow" onclick="ac2RetomarLote('+l.id+')" title="Abrir este despiece para verlo/seguir editándolo" style="border-top:1px solid #f0f0f0; cursor:pointer;'+(esta?' background:#f1f8e9;':'')+'">'+
    '<td style="padding:6px 8px; font-weight:600; color:#4E7F16;">#'+_ac2NumLote(l)+(esta?' •':'')+'</td>'+
    '<td style="padding:6px 8px;">'+_ac2UbicLote(l)+'</td>'+
    '<td style="padding:6px 8px; white-space:nowrap;">'+estado+'</td>'+
    ac2PisosTd(l,'6px 8px')+
    '<td style="padding:6px 4px; text-align:right;">'+(l.n_items||0)+'</td>'+
    '<td style="padding:6px 4px; text-align:right;">'+ac2Num(l.n_barras||0)+'</td>'+
    '<td style="padding:6px 4px; text-align:right;">'+ac2Num(l.kg,1)+'</td>'+
    kpis+
    '<td style="padding:6px 8px; color:#888;">'+ac2Esc(fecha)+'</td>'+
    '<td style="padding:6px 8px; text-align:right; white-space:nowrap; font-size:11px;">'+
      _ac2SpanDuplicar(l)+
      '<span style="color:#4E7F16;">'+(l.estado==='terminada'?'🔒 ver':'✎ abrir')+'</span>'+
    '</td></tr>';
}

// PISOS de un despiece en una celda: 'P1, P2, P10, SUB1'. Orden NATURAL (P2 antes que
// P10, y los subterráneos primero), no alfabético — con sort() a secas 'P10' iba antes
// que 'P2'. Vacío = '—' (un despiece recién creado sin barras).
function ac2PisosTd(l, pad){
  var ps=(l.pisos||[]).slice().filter(Boolean);
  var clave=function(p){
    var m=/^(SUB|S|Z|-)\s*-?\s*(\d+)/i.exec(p); if(m) return [-1, -Number(m[2]), p];   // subterráneos, del más profundo
    var n=/(\d+)/.exec(p); return [n?0:1, n?Number(n[1]):0, p];                      // P1, P2… luego los sin número
  };
  ps.sort(function(a,b){ var ka=clave(a), kb=clave(b); return (ka[0]-kb[0]) || (ka[1]-kb[1]) || ka[2].localeCompare(kb[2]); });
  var txt=ps.length?ps.map(ac2Esc).join(', '):'—';
  return '<td style="padding:'+pad+'; color:'+(ps.length?'#37474f':'#b0bec5')+'; white-space:normal;" title="'+(ps.length?ps.length+' piso(s) con barras':'Sin barras todavía')+'">'+txt+'</td>';
}

// DUPLICAR LOTE: abre un mini-popup para elegir Ciclo y Eje del NUEVO lote (el resto de la data se
// copia tal cual). Con datalists de los ciclos/ejes de la obra (texto libre igual que en el form).
window.ac2DuplicarLotePrompt=function(loteId, numObra){
  var ov=document.getElementById('ac2_dupModal');
  if (!ov){
    ov=document.createElement('div'); ov.id='ac2_dupModal';
    ov.style.cssText='display:none; position:fixed; inset:0; z-index:300; background:rgba(0,0,0,.35);';
    ov.innerHTML='<div style="max-width:420px; margin:80px auto; background:#fff; border-radius:10px; box-shadow:0 10px 40px rgba(0,0,0,.25); padding:18px;">'+
      '<h3 style="margin:0 0 4px; color:#1565c0; font-size:16px;">⎘ Duplicar despiece <span id="ac2_dupNum"></span></h3>'+
      '<p style="margin:0 0 14px; font-size:12px; color:#607d8b;">Se copia toda la data del despiece (pisos, tipologías, medidas, cant/mult). Elige el <b>Ciclo</b> y <b>Eje</b> del nuevo despiece:</p>'+
      '<div style="display:flex; gap:10px; margin-bottom:14px;">'+
        '<div style="flex:1;"><label style="font-size:11px; color:#4E7F16; font-weight:700;">Ciclo *</label><input id="ac2_dupCiclo" list="ac2_dupCiclosDL" style="width:100%; height:32px; box-sizing:border-box; font-size:13px;" placeholder="ciclo…"/><datalist id="ac2_dupCiclosDL"></datalist></div>'+
        '<div style="flex:1;"><label style="font-size:11px; color:#4E7F16; font-weight:700;">Eje / Losa *</label><input id="ac2_dupEje" list="ac2_dupEjesDL" style="width:100%; height:32px; box-sizing:border-box; font-size:13px;" placeholder="eje…"/><datalist id="ac2_dupEjesDL"></datalist></div>'+
      '</div>'+
      '<div style="display:flex; justify-content:flex-end; gap:8px;">'+
        '<button onclick="ac2CerrarDup()" style="font-size:12px; padding:6px 14px; background:#fff; color:#607d8b; border:1px solid #cfd8dc; border-radius:4px; cursor:pointer;">Cancelar</button>'+
        '<button id="ac2_dupOk" style="font-size:12px; padding:6px 16px; background:#1565c0; color:#fff; border:none; border-radius:4px; cursor:pointer;">Duplicar</button>'+
      '</div></div>';
    document.body.appendChild(ov);
  }
  document.getElementById('ac2_dupNum').textContent='#'+numObra;
  // Poblar datalists con ciclos/ejes de la obra (ya cargados en el contexto).
  var dlc=document.getElementById('ac2_dupCiclosDL'), dle=document.getElementById('ac2_dupEjesDL');
  if (dlc) dlc.innerHTML=(_ac2CiclosObra||[]).map(function(c){return '<option value="'+ac2Esc(c.id)+'">';}).join('');
  if (dle) dle.innerHTML=(_ac2EjesObra||[]).map(function(e){return '<option value="'+ac2Esc(e.id)+'">';}).join('');
  document.getElementById('ac2_dupCiclo').value=''; document.getElementById('ac2_dupEje').value='';
  document.getElementById('ac2_dupOk').onclick=function(){ ac2DuplicarLote(loteId); };
  ov.style.display='block';
  setTimeout(function(){ document.getElementById('ac2_dupCiclo').focus(); }, 50);
};
window.ac2CerrarDup=function(){ var m=document.getElementById('ac2_dupModal'); if(m) m.style.display='none'; };
window.ac2DuplicarLote=async function(loteId){
  var ciclo=(document.getElementById('ac2_dupCiclo').value||'').trim();
  var eje=(document.getElementById('ac2_dupEje').value||'').trim();
  if (!ciclo || !eje){ alert('Completa Ciclo y Eje para duplicar.'); return; }
  var r=await _ac2Post('/lotes/'+loteId+'/duplicar', { ciclo:ciclo, eje:eje });
  if (!r.ok){ alert('No se pudo duplicar'+_ac2DetalleTxt(r)+'.'); return; }
  ac2CerrarDup();
  await ac2CargarLotes();
  alert('⎘ Despiece duplicado como #'+(r.data&&r.data.num_obra)+' ('+(r.data&&r.data.barras)+' barras) en Ciclo '+ciclo+' · Eje '+eje+'.\nÁbrelo desde el repositorio para revisarlo.');
};

// ── ENFIERRADOR = TEMPLATE EDITOR CON CONTEXTO DE OBRA ──────────────────────────
// No hay dos editores ni un modal paralelo: es el MISMO Template Editor, al que se le
// pasa el contexto del despiece por la puerta (templateEditorAbrirEnObra). Sin ese
// contexto el editor se comporta igual que en el Catálogo.
window.ac2CtxEditor3D=function(){
  return { loteId:AC2.loteId, id_proyecto:AC2.proyecto||null, sector:AC2.sector||null,
           ciclo:AC2.ciclo||null, eje:AC2.eje||null, nombre_plano:AC2.plano||null,
           estructura:AC2.estructura||null };
};

// Sin argumento crea una estructura NUEVA; con instanciaId REABRE una ya cargada (su
// receta, su piso y su nombre), y al volver a cargarla el backend actualiza en vez de
// duplicar — cada barra conserva su id, su historia y su revisión.
window.ac2AbrirEditor3D=async function(instanciaId){
  if (!AC2.loteId){ alert('Crea primero el despiece (Obra + Ciclo + Eje).'); return; }
  // Despiece TERMINADO: no se puede cargar nada nuevo (el backend responde 409), pero SÍ se
  // puede mirar una estructura que ya está adentro. Antes se bloqueaban las dos cosas con el
  // mismo alert y "ver cómo quedó el muro" era imposible después de banderar.
  var soloVista = (AC2.loteEstado==='terminada' && instanciaId!=null);
  if (!_ac2PuedeAbrir3D(soloVista)) return;
  var opts={};
  if (instanciaId!=null){
    opts=await _ac2OpcionesInstancia3D(instanciaId, soloVista);
    if (!opts) return;
  }
  window.templateEditorAbrirEnObra(ac2CtxEditor3D(), opts);
};
// ¿Se puede abrir el editor 3D sobre este despiece? Si no, ya avisó por qué.
function _ac2PuedeAbrir3D(soloVista){
  if (AC2.loteEstado!=='borrador' && !soloVista){
    // Se dice ANTES, no después de que el usuario modele la estructura completa.
    alert(AC2.loteEstado==='eliminado'
      ? 'Este despiece está eliminado: su contenido es histórico y no se puede modelar.'
      : 'Este despiece ya está terminado: sus barras se corrigen en el Bar Manager.');
    return false;
  }
  if (typeof window.templateEditorAbrirEnObra!=='function'){
    alert('El editor aún se está cargando. Reintenta en un momento.'); return false;
  }
  // UBICACIÓN COMPLETA ANTES DE MODELAR (25-ago). Cada barra que salga del 3D se
  // estampa con sector/ciclo/eje y el backend las exige; sin ellos el "Cargar al
  // despiece" falla — y falla al FINAL, con el elemento ya modelado. Se dice acá,
  // que es la única puerta donde el usuario todavía no ha invertido nada.
  // Con el lote devolviendo su propia ubicación esto no debería saltar nunca; queda
  // para el despiece antiguo que la tenga en null, y para que si vuelve a faltar se
  // sepa DÓNDE falta en vez de descubrirlo con un rechazo del servidor.
  var faltaUbic=[['sector',AC2.sector],['ciclo',AC2.ciclo],['eje',AC2.eje]]
    .filter(function(p){ return !String(p[1]||'').trim(); }).map(function(p){ return p[0]; });
  if (faltaUbic.length && !soloVista){
    alert('A este despiece le falta '+faltaUbic.join(', ')+'.\n\nCada barra del 3D se guarda con esa '+
          'ubicación, así que el despiece la rechazaría al cargar. Complétala arriba y vuelve a entrar.');
    return false;
  }
  return true;
}
// Opciones para REABRIR una estructura ya cargada (su receta, piso y nombre). null si su
// receta no está disponible (ya avisó).
async function _ac2OpcionesInstancia3D(instanciaId, soloVista){
  var d=await _ac2Get('/elementos/instancia/'+instanciaId);
  if (!d || !d.params || !d.params.geometria){
    alert('No se pudo abrir esa estructura (su receta no está disponible).'); return null;
  }
  return { receta:d.params, piso:d.piso||'', nombre:d.nombre||'', instanciaId:d.id,
           elemento:(d.elemento||'').toUpperCase()||null, tplOrigen:d.template_id,
           soloVista:soloVista };
}

// ── ESTRUCTURAS DEL DESPIECE (listado compacto) ──────────────────────────────────
// Para qué existe: en la grilla se ven BARRAS, y un muro son 30 barras repartidas entre
// las demás; no había forma de preguntar "¿cómo quedó ese muro?" sin cazar una de sus
// filas. Esta lista es el índice de las estructuras que hay dentro del despiece.
// Acciones: ABRIR el 3D y —sólo si quedó VACÍA— eliminarla. No mueve ni reordena los
// listados de barras.

// ETIQUETA de la estructura: OBRA · CICLO · PISO · EJE, con el NOMBRE de la obra y no
// su código. Se DERIVA de los campos (el backend los manda, cayendo a los del lote
// cuando la instancia no los trae) en vez de recortar el `nombre` guardado: ese nombre
// es la traza persistida —lo que leerá el element manager— y lleva el id_proyecto
// porque un id no cambia; el que se muestra es para LEER. Sin partes se cae al nombre
// guardado, que siempre dice algo.
function ac2NombreEstructura(e){
  var obra=AC2._nombreObra || e.id_proyecto || '';
  var partes=[obra, e.ciclo, e.piso, e.eje].filter(function(x){ return !!String(x==null?'':x).trim(); });
  return partes.length ? partes.join(' · ') : (e.nombre || ('#'+e.id));
}

window.ac2PintarEstructuras=function(lista){
  var wrap=document.getElementById('ac2_estructurasWrap'); if(!wrap) return;
  var cuerpo=document.getElementById('ac2_estructurasBody');
  var cnt=document.getElementById('ac2_estructurasCnt');
  lista=lista||[];
  // Sin estructuras el bloque se esconde entero: un despiece cubicado a mano no tiene por qué
  // cargar con una tabla vacía.
  wrap.style.display = lista.length ? '' : 'none';
  if (cnt) cnt.textContent = lista.length ? ('('+lista.length+')') : '';
  if (!cuerpo) return;
  // El botón 3D abre editable o en solo-vista según el estado del lote: esa decisión ya vive
  // en ac2AbrirEditor3D (un solo lugar), aquí solo se nombra. En un despiece ELIMINADO el 3D no
  // se abre, así que no se ofrece el botón: un control que solo puede responder con un alert
  // es un control muerto (se deja el texto explicando por qué, no se esconde la fila).
  // La insignia va en TEXTO (.b3d) y no en emoji: un glifo que la fuente del sistema no
  // dibuja deja el control mudo, y eso ya costó tres rondas.
  var ctx = { eliminado:(AC2.loteEstado==='eliminado'), terminado:(AC2.loteEstado==='terminada'),
              verTxt:(AC2.loteEstado==='borrador') ? '<span class="b3d">3D</span> Abrir' : '<span class="b3d">3D</span> Ver' };
  cuerpo.innerHTML = lista.map(function(e){ return _ac2FilaEstructura(e, ctx); }).join('');
};
function _ac2FilaEstructura(e, ctx){
  var retirada = (e.estado==='retirada');
  var sinBarras = !(Number(e.n_barras)>0) && !(Number(e.n_items)>0);
  // AVISO ÁMBAR "sin barras". Sólo pueden serlo las que quedaron de cuando la carga se
  // hacía en dos transacciones (la estructura entraba y sus barras no): 0 items y 0 kg.
  // Ya no se pueden crear —nacen junto con sus barras—, pero las que existen NO son
  // basura: guardan la receta del elemento que se modeló, y la fila sigue ofreciendo
  // ABRIRLA (reabrir + "Actualizar en el despiece" recupera el trabajo y esta vez las
  // barras entran). El aviso se queda porque es información, no porque sea la única
  // que se puede borrar — eso dejó de ser cierto.
  var vacia = !retirada && !ctx.eliminado && sinBarras;
  var accion=_ac2AccionEstructura(e, ctx, retirada, sinBarras, vacia);
  return '<tr style="border-top:1px solid #f0f0f0;'+(retirada?' color:#9e9e9e;':(vacia?' background:#fff8e1;':''))+'">'+
    '<td style="padding:5px 8px; font-weight:600;'+(retirada?'':' color:#0277bd;')+'" title="'+ac2Esc(e.nombre||'')+'">'+ac2Esc(ac2NombreEstructura(e))+'</td>'+
    _ac2CeldasDatosEstructura(e)+
    '<td style="padding:5px 8px; text-align:right; white-space:nowrap;">'+accion+'</td></tr>';
}
function _ac2CeldasDatosEstructura(e){
  return '<td style="padding:5px 8px;">'+ac2Esc(e.elemento||'—')+'</td>'+
    '<td style="padding:5px 8px;">'+ac2Esc(e.piso||'—')+'</td>'+
    '<td style="padding:5px 8px; text-align:right;">'+(e.n_items||0)+'</td>'+
    '<td style="padding:5px 8px; text-align:right;">'+ac2Num(e.n_barras||0)+'</td>'+
    '<td style="padding:5px 8px; text-align:right;">'+ac2Num(e.kg,1)+'</td>'+
    ac2KpisTd(e,'5px 8px');
}
function _ac2AccionEstructura(e, ctx, retirada, sinBarras, vacia){
  // ELIMINAR: CUALQUIER estructura, no sólo la vacía. El elemento es la RECETA y sus
  // barras son el RESULTADO (por eso están bloqueadas en la grilla y con la papelera
  // apagada), así que borrar el elemento se lleva sus barras en la misma transacción y
  // ése es el único camino. El control se ofrece SÓLO donde el backend lo va a aceptar
  // —un control que sólo puede responder con un alert es un control muerto—:
  //   · despiece ELIMINADO: nunca (lápida, su contenido es histórico);
  //   · despiece TERMINADO: sólo la que no tiene barras que quitar, porque quitar
  //     barras de un terminado es cosa del Bar Manager (misma regla que la papelera).
  var puedeBorrar = !ctx.eliminado && (!ctx.terminado || sinBarras);
  var accion;
  if (ctx.eliminado) accion='<span style="color:#9e9e9e; font-size:10px;" title="Despiece eliminado: su contenido es histórico y no se abre en 3D.">— histórico</span>';
  else if (retirada) accion='<span style="color:#9e9e9e; font-size:10px;" title="Estructura retirada: sus barras ya no están en el despiece.">— retirada</span>';
  else accion='<span onclick="ac2AbrirEditor3D('+e.id+')" title="Ver esta estructura en 3D" style="color:#0277bd; cursor:pointer; font-weight:600;">'+ctx.verTxt+'</span>';
  if (vacia){
    accion='<span title="Una carga que no llegó a entrar: la estructura quedó sin barras. Su diseño SÍ está guardado — ábrela y vuelve a cargarla, o elimínala." style="color:#ef6c00; font-size:10px; margin-right:10px;">⚠ sin barras</span>'+accion;
  }
  if (puedeBorrar){
    // El título DICE LOS NÚMEROS de esta fila, igual que la confirmación: "eliminar"
    // significa cosas muy distintas con 0 barras y con 148. Y va en TEXTO, no en un
    // emoji de papelera: un glifo que la fuente no dibuja deja el control mudo.
    var tit = sinBarras
      ? 'Eliminar del despiece esta estructura sin barras (se pierde su diseño; el despiece no cambia)'
      : ('Eliminar esta estructura y las '+ac2Num(e.n_barras||0)+' barra(s) que generó ('+ac2Num(e.kg,1)+' kg salen del despiece)');
    accion+='<span onclick="ac2EliminarEstructura('+e.id+')" title="'+ac2Esc(tit)+'" style="color:#c62828; cursor:pointer; font-weight:700; margin-left:10px; text-decoration:underline;">Eliminar</span>';
  }
  return accion;
}

// ELIMINAR una estructura del despiece — CON o SIN barras. El backend borra el elemento
// y las barras que generó en la MISMA transacción (las copia antes a barras_eliminadas,
// el mismo registro histórico del Bar Manager), así que aquí no hay nada que encadenar:
// una llamada, o entra todo o no entra nada.
//
// LA CONFIRMACIÓN DICE EL NÚMERO REAL, no una advertencia genérica: "N barras y NN,N kg"
// sale de la MISMA fila que el usuario está mirando (AC2._estructuras, lo que devolvió
// GET /lotes/{id}/elementos). Un aviso que no dice cuánto se pierde no es un aviso.
window.ac2EliminarEstructura=async function(instanciaId){
  var e=(AC2._estructuras||[]).filter(function(x){ return x.id===instanciaId; })[0];
  // Sin la fila no hay números que mostrar, y preguntar "¿seguro?" a ciegas sobre algo
  // que puede llevarse 148 barras no es preguntar. Se recarga el listado y no se borra.
  if (!e){ _ac2CargarEstructuras(AC2.loteId); return; }
  if (!confirm(_ac2MsgEliminarEstructura(e))) return;
  var r=await _ac2Delete('/elementos/instancia/'+instanciaId);
  _ac2TrasEliminarEstructura(r);
};
function _ac2TrasEliminarEstructura(r){
  if (!r.ok){
    var d=r.data&&r.data.detail;
    alert('No se pudo eliminar: '+((d && (d.msg||d)) || ('error '+r.status))+'.');
    // Falló: nada se borró, pero los números de la fila pueden estar viejos (por eso
    // falló). Se recarga la lista para que se vea lo que hay de verdad en la BD.
    _ac2CargarEstructuras(AC2.loteId);
    return;
  }
  // SALIÓ BIEN. Si se llevó barras, la GRILLA también cambió: recargar el despiece
  // entero (ac2CargarLote recarga barras y, al final, el listado de estructuras). Si no
  // se llevó ninguna, la grilla es la misma y basta con el listado — recargar el lote de
  // más dispararía el aviso de "despiece terminado", que es justo el caso sin barras.
  if (Number((r.data&&r.data.barras_eliminadas)||0)>0) window.ac2CargarLote(AC2.loteId);
  else _ac2CargarEstructuras(AC2.loteId);
}
function _ac2MsgEliminarEstructura(e){
  var conBarras=(Number(e.n_barras)>0)||(Number(e.n_items)>0);
  var msg='Se eliminará «'+ac2NombreEstructura(e)+'» de este despiece.\n\n';
  msg += conBarras
    ? ('Se eliminarán '+ac2Num(e.n_barras||0)+' barras ('+(e.n_items||0)+' ítem(s)) y '+
       ac2Num(e.kg,1)+' kg de este despiece.\n\n')
    : 'No tiene barras, así que el despiece no cambia de kilos.\n\n';
  msg+='También se pierde su DISEÑO guardado: si quieres conservar el elemento, ábrelo '+
       'con el botón 3D y edítalo en vez de borrarlo.\n\n¿Eliminar igual?';
  return msg;
}
// Trae las estructuras del despiece y las pinta. Falla en SILENCIO VISIBLE: si el GET no
// responde, la lista queda vacía (el bloque se esconde) y el error real sale por consola —
// no se inventa contenido ni se bloquea la carga del despiece, que es lo importante.
// GUARDA la lista en AC2._estructuras: es el dato con el que la confirmación de borrado
// dice cuántas barras y cuántos kilos se van. Se guarda AQUÍ y no en ac2PintarEstructuras
// porque un render no muta estado.
async function _ac2CargarEstructuras(loteId){
  if (loteId==null){ AC2._estructuras=[]; window.ac2PintarEstructuras([]); return; }
  var d=await _ac2Get('/lotes/'+loteId+'/elementos');
  if (!d){ console.error('[AC2] No se pudieron cargar las estructuras del despiece '+loteId); }
  AC2._estructuras=(d && d.elementos) || [];
  window.ac2PintarEstructuras(AC2._estructuras);
}

// RECARGAR el despiece abierto. El editor 3D llama a esto tras cargar barras. NO
// existía (sólo ac2CargarLotes, que es el REPOSITORIO de despieces de la obra): por eso
// al volver del enfierrador la grilla seguía mostrando lo de antes.
window.ac2CargarLote=function(id){
  var lid=(id!=null)?id:AC2.loteId;
  if (lid==null) return;
  return window.ac2RetomarLote(lid, true);
};

// RETOMAR un lote: carga sus barras (GET /lotes/{id}) y reconstruye el formulario. Un lote
// TERMINADO se abre en solo-lectura (sus barras se corrigen en Bar Manager). Uno en borrador
// se puede seguir editando. Advierte si hay cambios sin guardar en el form actual.
window.ac2RetomarLote=async function(id, forzar){
  if (!_ac2PuedeAbrirLote(id, forzar)) return;
  var d=await _ac2Get('/lotes/'+id);
  if (!d || !d.lote){ alert('No se pudo abrir el despiece.'); return; }
  var L=d.lote, bs=d.barras||[];
  // Cada despiece que se abre parte con el contexto COMPRIMIDO: lo normal es cubicar, no
  // corregir la ubicación. Si el usuario lo dejó abierto en el anterior, no se arrastra.
  _ac2CtxAbierto=false;
  _ac2AplicarCabeceraLote(L);
  _ac2AplicarUbicacionLote(L, bs[0]||{});
  // Reconstruir las barras (todas ya guardadas → _guardada=true).
  _ac2Seq=1; ac2LimpiarSeleccion();
  AC2.barras=bs.map(_ac2BarraDesdeBD);
  // Sincronizar tipologías de la estructura + reflejar contexto en los comboboxes/chips.
  if (AC2.estructura) _ac2FijarTiposDeEstructura(AC2.estructura);
  _ac2ReflejarCicloEjeEnCombos();
  AC2.tipo='TODOS';
  ac2PintarSectorEstructura(); ac2PintarSubtabs(); ac2PintarEstado(); ac2ActualizarCabecera();
  // Cargar los pisos de la obra ANTES de pintar la grilla: _ac2CargarPisos es async y si no se
  // espera, ac2SetTipo renderiza los <select> de piso con _ac2Pisos aún vacío → el desplegable
  // salía sin pisos al retomar un despiece (carrera). Con await, la grilla se pinta con los pisos ya
  // disponibles. Si falla la carga, igual se renderiza (los pisos existentes de las barras aparecen).
  try { await _ac2CargarPisos(); } catch(e) {}
  ac2SetTipo('TODOS'); ac2CargarLotes();
  // Índice de estructuras del despiece: se pide DESPUÉS de tener el lote fijado en AC2, porque
  // el texto del botón (abrir vs ver) depende de AC2.loteEstado. Sin await, igual que el
  // repositorio: la grilla no tiene por qué esperar a esta lista.
  _ac2CargarEstructuras(L.id);
  _ac2AvisarLoteSoloLectura(L);
};
// ¿Se puede abrir el lote `id`? Pide confirmación si hay barras sin guardar y suelta el
// despiece actual si estaba vacío.
function _ac2PuedeAbrirLote(id, forzar){
  // forzar = RECARGAR el mismo lote (lo usa ac2CargarLote tras cargar barras desde el
  // editor 3D): sin esto la grilla se quedaba mostrando lo de antes.
  if (id===AC2.loteId && !forzar) return false;   // ya está abierto
  var pend=AC2.barras.filter(function(b){return !b._guardada;}).length;
  if (pend && !confirm('Tienes '+pend+' barra(s) sin guardar en el formulario. Si abres otro despiece se descartarán.\n\n¿Continuar?')) return false;
  // Al RECARGAR el lote abierto no hay nada que soltar: descartar aquí borraría el
  // propio despiece que se está releyendo (AC2.barras aún es el de antes de la carga).
  if (!forzar) _ac2DescartarLoteVacioSiCorresponde();   // si el despiece actual estaba vacío, borrarlo antes de abrir otro
  return true;
}
function _ac2AplicarCabeceraLote(L){
  AC2.loteId=L.id; AC2.loteNum=L.num_obra||null; AC2.loteEstado=L.estado;
  AC2.plano=L.plano||'';   // M1.10: recuperar el plano del lote
  // Reponer el nombre de la obra si se perdió (título/cabecera): del input visible o del nombre guardado.
  if (!AC2._nombreObra){
    var _io2=document.getElementById('ac2_obra');
    AC2._nombreObra=(_io2 && _io2.value || '').trim() || AC2._nombreObra;
  }
}
// CONTEXTO DEL LOTE — manda EL LOTE, no su primera barra (fix 25-ago).
// Sector/ciclo/eje se estampan en CADA barra y el backend los exige, así que este
// dato no es decorativo: es lo que hace válida una barra. Antes salía de bs[0], la
// primera barra guardada, y por eso un despiece VACÍO —recién creado, o reabierto
// antes de guardar nada— dejaba el contexto en blanco. En la grilla no se notaba
// (el alta pide Sector y Estructura antes de dejar agregar), pero el editor 3D sí
// abría: el usuario modelaba un muro completo y al "Cargar al despiece" el backend
// lo rechazaba con 400 por ubicación faltante. El lote GUARDA su ubicación desde que
// se crea (columnas de la migración 101, con los viejos ya rellenados desde sus
// barras); la primera barra (b0) queda sólo como respaldo por si algún lote antiguo
// llegara con las columnas en null.
function _ac2AplicarUbicacionLote(L, b0){
  AC2.sector=_ac2PrimeroOVacio(L.sector, b0.sector); AC2.ciclo=_ac2PrimeroOVacio(L.ciclo, b0.ciclo); AC2.eje=_ac2PrimeroOVacio(L.eje, b0.eje);
  AC2.estructura=L.estructura||ac2EstructuraDeMarca(b0.marca)||AC2.estructura;
  // La OBRA del despiece también sale del lote: hasta ahora sólo la ponía el selector
  // de obra, así que cualquier camino que llegue a un lote sin pasar por él dejaba
  // AC2.proyecto en null — y ese campo viaja en el contexto del editor 3D igual que
  // sector/ciclo/eje. Es el mismo error de fondo: leer el dato de quien lo trajo en
  // vez de leerlo del registro que lo tiene.
  if (!AC2.proyecto && L.id_proyecto) AC2.proyecto=L.id_proyecto;
}
function _ac2PrimeroOVacio(a, b){ return a||b||''; }
// Barra del formulario reconstruida desde una barra guardada en la BD.
function _ac2BarraDesdeBD(x){
  var nb=ac2NuevaBarra({ piso:x.piso||'', marca:x.marca||'', diam:x.diam, cant:x.cant, mult:x.mult,
    figura:x.figura||'', radio:x.radio, rev:!!x.revisada, suf_tipo:x.suf_tipo||'' });
  AC2_DIMKEYS.forEach(function(k){ nb[k]=x[k]; });
  ['ang1','ang2','ang3','ang4'].forEach(function(a){ nb[a]=x[a]; });
  nb._guardada=true; nb._dbid=x.id;   // id de BD para sincronizar revisada (/revisar) al terminar
  nb._sync=_ac2Snapshot(nb);          // FOTO del estado guardado: contra ella se detectan ediciones (PATCH al 💾)
  // ORIGEN de la barra: 'csv' | 'manual' | 'template' (las nacidas del editor 3D).
  // Un despiece puede tener de varias clases y el front tiene que distinguirlas.
  nb._origen=x.origen||''; nb._instanciaId=(x.template_instancia_id!=null?x.template_instancia_id:null);
  return nb;
}
// Tipologías (subtabs) de la estructura `e` y su orden.
function _ac2FijarTiposDeEstructura(e){
  AC2_TIPOS=(AC2_TIPOS_MAP[e]||[]).map(function(t){return t.codigo;});
  AC2_ORD_TIPO={}; AC2_TIPOS.forEach(function(t,i){ AC2_ORD_TIPO[t]=i; });
}
function _ac2ReflejarCicloEjeEnCombos(){
  if (_ac2CbCiclo) _ac2CbCiclo.setValor({id:AC2.ciclo,label:AC2.ciclo});
  if (_ac2CbEje)   _ac2CbEje.setValor({id:AC2.eje,label:AC2.eje});
}
function _ac2AvisarLoteSoloLectura(L){
  if (L.estado==='eliminado') alert('Despiece #'+(L.num_obra||L.id)+' ELIMINADO — solo lectura (histórico).\nSe conserva su contenido para consulta; no se puede editar. Usa la ✕ para volver.');
  else if (L.estado==='terminada') alert('Despiece #'+(L.num_obra||L.id)+' TERMINADO — solo lectura.\nDesde aquí solo puedes ELIMINARLO. Para corregir una barra, usa Bar Manager.');
}
// Deduce la estructura a partir de un código de marca/tipología (busca en el mapa).
function ac2EstructuraDeMarca(m){
  if (!m) return '';
  for (var es in AC2_TIPOS_MAP){ if (AC2_TIPOS_MAP[es].some(function(t){return t.codigo===m;})) return es; }
  return '';
}

// ─────────────────────────────────────────────────────────────────────────────
// CONTEXTO REAL (5N.20 sub-paso 1) — Obra·Ciclo·Eje desde /filters.
// El estado vive en AC2.{proyecto,ciclo,eje}; los comboboxes solo lo escriben.
// ─────────────────────────────────────────────────────────────────────────────
var _ac2CiclosObra = [];    // [{id, label}] ciclos de la obra elegida (texto libre)
var _ac2EjesObra = [];      // [{id, label}] ejes de la obra elegida (texto libre)
var _ac2CbObra=null, _ac2CbCiclo=null, _ac2CbEje=null;

// Carga la lista de obras (GET /api/v1/filters → {proyectos:[{id,nombre}]}) y la pasa al
// COMPONENTE buscador de obra (el mismo del Bar Manager).
async function _ac2CargarObras(){
  var proyectos = [];
  try {
    var d = await apiGet('/filters');
    proyectos = (d && d.proyectos) || [];
  } catch(e){ proyectos = []; }
  if (_ac2CbObra) _ac2CbObra.setProyectos(proyectos);
}

// Carga el contexto de la obra (GET /api/v1/filters?proyecto=X → {ciclos:[str], ejes:[str]}).
async function _ac2CargarContexto(idProyecto){
  try {
    var d = await apiGet('/filters?proyecto=' + encodeURIComponent(idProyecto));
    _ac2CiclosObra = ((d && d.ciclos) || []).map(function(v){ return { id:String(v), label:String(v) }; });
    _ac2EjesObra   = ((d && d.ejes)   || []).map(function(v){ return { id:String(v), label:String(v) }; });
  } catch(e){ _ac2CiclosObra = []; _ac2EjesObra = []; }
  if (_ac2CbCiclo) _ac2CbCiclo.refrescar();
  if (_ac2CbEje)   _ac2CbEje.refrescar();
}

function _ac2InitComboboxes(){
  var iC=document.getElementById('ac2_ciclo'),
      iE=document.getElementById('ac2_eje');
  // Obra: MISMO componente que el Bar Manager (shared/buscador_obra.js). Al elegir → guarda
  // el id en el estado y dispara la carga de contexto (ciclos/ejes de esa obra).
  if (document.getElementById('ac2_obra') && !_ac2CbObra && window.BuscadorObra){
    _ac2CbObra = window.BuscadorObra.crear({
      inputId:'ac2_obra', datalistId:'ac2_obraDatalist', selectId:'ac2_obraSel',
      onElegir: function(idProyecto){
        // Antes de soltar el lote de la obra anterior: si estaba vacío (nunca se guardó), borrarlo.
        _ac2DescartarLoteVacioSiCorresponde();
        AC2.proyecto = idProyecto || null;
        // Nombre de la obra para el título del flujo por etapas (del texto visible del buscador).
        var _io = document.getElementById('ac2_obra'); AC2._nombreObra = (_io && _io.value || '').trim();
        AC2.creando = false;   // al elegir obra, arrancamos en etapa 1 (elegir/crear despiece)
        // Al cambiar de obra: se descarta la tanda en curso (ciclo/eje/lote/barras son de la
        // obra anterior). El lote guardado no se pierde (vive en BD); solo se limpia el form.
        AC2.ciclo=''; AC2.eje=''; AC2.sector=''; AC2.estructura='';
        AC2.loteId=null; AC2.loteEstado=''; AC2.barras=[]; AC2.tipo='TODOS'; ac2LimpiarSeleccion();
        if (_ac2CbCiclo) _ac2CbCiclo.limpiar();
        if (_ac2CbEje)   _ac2CbEje.limpiar();
        _ac2CiclosObra=[]; _ac2EjesObra=[];
        ac2PintarEstado(); ac2PintarSectorEstructura(); ac2PintarSubtabs();
        ac2ActualizarBotonesCrear(); ac2ActualizarCabecera(); ac2Render(); ac2CargarLotes();
        window.ac2PintarEstructuras([]);   // el índice visible era del despiece de la obra anterior
        _ac2Pisos=[]; ac2PintarMenuPisos();
        if (AC2.proyecto){ _ac2CargarContexto(AC2.proyecto); _ac2CargarPisos(); }
        if (typeof ac2CargarGrafico==='function') ac2CargarGrafico();   // gráfico → esta obra (o todas si se deseleccionó)
      }
    });
  }
  if (!window.Combobox) return;   // combobox.js aún no cargó (ciclo/eje lo usan)
  // Ciclo: texto libre (se puede escribir uno nuevo o elegir uno existente de la obra). onInput
  // pinta el botón Crear lote mientras se escribe; onSelect fija el valor final.
  if (iC && !_ac2CbCiclo){
    _ac2CbCiclo = Combobox.crear(iC, {
      items: function(){ return _ac2CiclosObra; },
      textoLibre: true,
      placeholder: '🔍 buscar o escribir ciclo…',
      onInput: function(v){ AC2.ciclo=String(v||'').trim(); ac2ActualizarCabecera(); },
      onSelect: function(it){ AC2.ciclo = it ? it.id : (_ac2CbCiclo ? _ac2CbCiclo.getTexto().trim() : ''); ac2ActualizarCabecera(); }
    });
  }
  // Eje/Losa: texto libre (el cubicador puede crear un eje nuevo).
  if (iE && !_ac2CbEje){
    _ac2CbEje = Combobox.crear(iE, {
      items: function(){ return _ac2EjesObra; },
      textoLibre: true,
      placeholder: '🔍 buscar o escribir eje…',
      onInput: function(v){ AC2.eje=String(v||'').trim(); ac2ActualizarCabecera(); },
      onSelect: function(it){ AC2.eje = it ? it.id : (_ac2CbEje ? _ac2CbEje.getTexto().trim() : ''); ac2ActualizarCabecera(); }
    });
  }
  // RESPALDO robusto del pintado: escuchar `input` NATIVO en obra/ciclo/eje. Así el botón Crear
  // lote se repinta en CADA tecla, sin depender del wiring interno del combobox/buscador (evita
  // el caso "escribí ciclo y eje y el botón no se pintó"). ac2ActualizarCabecera relee los 3
  // valores del DOM, así que es idempotente. Marcamos el input para no duplicar el listener.
  ['ac2_obra','ac2_ciclo','ac2_eje'].forEach(function(id){
    var el=document.getElementById(id);
    if (el && !el._ac2CabHook){ el._ac2CabHook=true; el.addEventListener('input', ac2ActualizarCabecera); el.addEventListener('change', ac2ActualizarCabecera); }
  });
}

// Puebla el <datalist id=ac2_figDatalist> de la grilla desde el catálogo YA cargado (_ac2Figuras).
// Se llama en CADA montaje del tab: el datalist es un elemento del DOM que se re-inyecta al
// re-entrar, así que hay que repoblarlo aunque los datos ya estén cacheados (antes el guard de
// _ac2CargarFiguras retornaba temprano y dejaba el datalist vacío tras un re-montaje → el filtro
// de figuras no ofrecía opciones, sobre todo visible en obras sin barras que lo enmascaren).
function _ac2PoblarDatalistFiguras(){
  var dl=document.getElementById('ac2_figDatalist'); if(!dl) return;
  var codigos=Object.keys(_ac2Figuras);
  dl.innerHTML=codigos.map(function(c){ return '<option value="'+ac2Esc(c)+'"></option>'; }).join('');
}
// Catálogo de figuras (GET /figuras-catalogo). Cachea _ac2Figuras[codigo] = {parciales, angulos,
// radio, geometria}. La descarga se hace UNA vez; el datalist se (re)puebla SIEMPRE.
async function _ac2CargarFiguras(){
  if (!Object.keys(_ac2Figuras).length){   // descargar solo si no está en caché
    var figs=[];
    try { var d=await apiGet('/figuras-catalogo'); figs=(d && d.figuras)||[]; } catch(e){ figs=[]; }
    figs.forEach(function(f){ if(f && f.codigo) _ac2Figuras[f.codigo]=f; });
  }
  _ac2PoblarDatalistFiguras();   // repoblar el datalist del DOM actual (aunque venga de caché)
}

// Pisos disponibles de la obra (GET /proyectos/{id}/pisos-combinados): plantilla ∪ existentes,
// ordenados (subterráneos → P1..Pn → SM). Alimenta el <select> de piso de la grilla y el menú
// "＋barras M". Se llama al elegir obra y tras guardar la config.
async function _ac2CargarPisos(){
  _ac2Pisos=[];
  if (!AC2.proyecto) { ac2PintarMenuPisos(); return; }
  try { var d=await _ac2Get('/proyectos/'+encodeURIComponent(AC2.proyecto)+'/pisos-combinados');
        _ac2Pisos=((d&&d.pisos)||[]).map(function(p){ return p.valor; }); } catch(e){ _ac2Pisos=[]; }
  ac2PintarMenuPisos();
}
// Piso por defecto = el MÁS BAJO configurado (primero de la lista ya ordenada: S2 antes que P1).
function _ac2PisoMasBajo(){ return _ac2Pisos.length ? _ac2Pisos[0] : ''; }
// Puebla el menú "＋barras M" con checkboxes de los pisos reales de la obra.
function ac2PintarMenuPisos(){
  var cont=document.getElementById('ac2_pisosLista'); if(!cont) return;
  if (!_ac2Pisos.length){ cont.innerHTML='<span style="color:#90a4ae; font-style:italic;">No hay pisos configurados. Ábrelos en ⚙ Configuración de obra.</span>'; return; }
  // Check MAESTRO (marca/desmarca todos) arriba, separado de la lista de pisos.
  var maestro='<label style="display:block; font-size:12px; font-weight:700; padding:2px 0; cursor:pointer; color:#546e7a;"><input type="checkbox" id="ac2_pisoAll" onclick="ac2PisosTodos(this)"/> Todos</label>'+
    '<div style="border-top:1px solid #eee; margin:4px 0;"></div>';
  cont.innerHTML=maestro+_ac2Pisos.map(function(p){
    return '<label style="display:block; font-size:12px; padding:2px 0; cursor:pointer;"><input type="checkbox" class="ac2piso" value="'+ac2Esc(p)+'" onclick="ac2PisosSync()"/> '+ac2Esc(p)+'</label>';
  }).join('');
}
// Check maestro: marca/desmarca todos los pisos.
window.ac2PisosTodos=function(el){
  document.querySelectorAll('.ac2piso').forEach(function(c){ c.checked=el.checked; });
  el.indeterminate=false;
};
// Al marcar un piso individual: sincroniza el maestro (todos / ninguno / indeterminado).
window.ac2PisosSync=function(){
  var todos=[].slice.call(document.querySelectorAll('.ac2piso'));
  var marc=todos.filter(function(c){return c.checked;}).length;
  var all=document.getElementById('ac2_pisoAll'); if(!all) return;
  all.checked=(marc>0 && marc===todos.length);
  all.indeterminate=(marc>0 && marc<todos.length);
};

// Tipologías reales por estructura (GET /tipologias, con figuras embebidas). La API ordena por
// código (ALFABÉTICO), pero el orden CORRECTO es el funcional del catálogo (MH,MV,TR,EC,TC,CB…),
// que está en el fallback AC2_TIPOS_MAP. Estrategia: conservar el ORDEN del fallback y solo
// enriquecer cada tipología con {nombre, figuras} de la API. Códigos de la API que no estén en
// el fallback se agregan al final (por si el catálogo creció).
async function _ac2CargarTipologias(){
  var tips=[];
  try { var d=await apiGet('/tipologias'); tips=(d && d.tipologias)||[]; } catch(e){ tips=[]; }
  if (!tips.length) return;   // deja el fallback (orden correcto)
  // Index por estructura+código para buscar rápido lo que trajo la API.
  var api={}; tips.forEach(function(t){ var es=t.estructura||'GEN'; api[es+'|'+t.codigo]={nombre:t.nombre, figuras:t.figuras||[]}; });
  var map={};
  // 1) Recorrer el fallback EN SU ORDEN, enriqueciendo con la API.
  Object.keys(AC2_TIPOS_MAP).forEach(function(es){
    map[es]=AC2_TIPOS_MAP[es].map(function(t){
      var extra=api[es+'|'+t.codigo]; return { codigo:t.codigo, nombre:(extra&&extra.nombre)||t.nombre, figuras:(extra&&extra.figuras)||[] };
    });
  });
  // 2) Códigos de la API que NO estaban en el fallback → al final de su estructura.
  tips.forEach(function(t){ var es=t.estructura||'GEN'; map[es]=map[es]||[];
    if (!map[es].some(function(x){return x.codigo===t.codigo;})) map[es].push({codigo:t.codigo, nombre:t.nombre, figuras:t.figuras||[]});
  });
  AC2_TIPOS_MAP=map;
}

// Loader del tab (registrado en shell.js tabLoaders['agregar2']): se llama al ACTIVAR el
// tab (clic o restauración tras F5). Refresca la lista de obras real. Idempotente.
async function loadAgregarCubicacion2(){
  if(!document.getElementById('ac2_grid')) return;
  _ac2InitComboboxes();
  await _ac2CargarFiguras();
  await _ac2CargarTipologias();
  await _ac2CargarObras();
  // PARTIR LIMPIO al (re)entrar al tab: si venías de otra sección con un despiece a medias, se
  // resetea el formulario. Si ese despiece estaba VACÍO (nunca se guardó), se descarta en la BD
  // (no ensucia el histórico). Si tenía barras guardadas, quedan en su lote del repositorio; el
  // formulario igual parte limpio (se retoma desde el repositorio si hace falta).
  var pendSinGuardar=AC2.barras.some(function(b){ return !b._guardada; });
  if (AC2.loteId || AC2.barras.length || AC2.ciclo || AC2.eje || pendSinGuardar){
    _ac2ResetTanda();   // limpia estado + descarta lote vacío + reinicia la cabecera
  } else {
    ac2PintarSectorEstructura(); ac2PintarSubtabs(); ac2ActualizarCabecera();
    ac2SetTipo(AC2.tipo || 'TODOS');
  }
  // Flujo por etapas: al entrar (etapa 0), poblar la landing de obras + el gráfico (todas las obras).
  if (typeof ac2CargarLandingObras==='function') ac2CargarLandingObras();
  if (typeof ac2CargarGrafico==='function') ac2CargarGrafico();
}
window.loadAgregarCubicacion2 = loadAgregarCubicacion2;

// ═════════════════════════════════════════════════════════════════════════════
// PANEL "⚙ Configuración de obra" (5N.26): modal con pisos/ciclos (plantilla + derivados),
// factor de peso y valores por defecto. GET/PUT /proyectos/{id}/config. No sale del creador.
// La config es PLANTILLA de opciones (no compite con lo derivado de barras). Los pisos/ciclos
// que YA tienen barras se muestran bloqueados (no borrables: para eso se limpia la data).
// ═════════════════════════════════════════════════════════════════════════════
var AC2_CFG = { pisos:[], ciclos:[], factor_peso:0, factor_extremo:10, largo_intermedio:100, existP:{}, existC:{} };

window.ac2AbrirConfig=async function(){
  if (!AC2.proyecto){ alert('Elige primero una obra.'); return; }
  document.getElementById('ac2_cfgObra').textContent='Obra '+ac2Esc(AC2.proyecto);
  document.getElementById('ac2_cfgModal').style.display='block';
  document.getElementById('ac2_cfgBody').innerHTML='<div style="color:#90a4ae; text-align:center; padding:20px;">Cargando…</div>';
  var d=await _ac2Get('/proyectos/'+encodeURIComponent(AC2.proyecto)+'/config');
  if (!d){ document.getElementById('ac2_cfgBody').innerHTML='<div style="color:#c62828; text-align:center; padding:20px;">No se pudo cargar la configuración.</div>'; return; }
  _ac2CfgListas(d);
  AC2_CFG.factor_peso=Number(d.factor_peso)||0;
  AC2_CFG.factor_extremo=Number(d.factor_extremo)||10;
  AC2_CFG.largo_intermedio=Number(d.largo_intermedio)||100;
  ac2CfgRender();
};
function _ac2CfgListas(d){
  // Pisos/ciclos a mostrar = plantilla ∪ existentes. Marcar cuáles tienen barras (no borrables).
  AC2_CFG.existP={}; (d.pisos_existentes||[]).forEach(function(x){ AC2_CFG.existP[x.valor]=!!x.tiene_barras; });
  AC2_CFG.existC={}; (d.ciclos_existentes||[]).forEach(function(x){ AC2_CFG.existC[x.valor]=!!x.tiene_barras; });
  // Lista combinada: existentes primero (en su orden), luego los de plantilla que no estén.
  AC2_CFG.pisos = _ac2CfgUnir((d.pisos_existentes||[]).map(function(x){return x.valor;}), d.pisos_plantilla||[]);
  AC2_CFG.ciclos= _ac2CfgUnir((d.ciclos_existentes||[]).map(function(x){return x.valor;}), d.ciclos_plantilla||[]);
  // Si la obra está LIMPIA (sin pisos existentes ni plantilla) → default.
  if (!AC2_CFG.pisos.length) AC2_CFG.pisos=['S2','S1','P1','P2','P3','P4','P5','P6','P7','P8','P9','P10','SM'];
}
function _ac2CfgUnir(a,b){ var out=a.slice(); b.forEach(function(v){ if(out.indexOf(v)<0) out.push(v); }); return out; }
window.ac2CerrarConfig=function(){ document.getElementById('ac2_cfgModal').style.display='none'; };

function ac2CfgRender(){
  var body=document.getElementById('ac2_cfgBody'); if(!body) return;
  body.innerHTML =
    ac2CfgSeccionLista('Pisos', 'piso', AC2_CFG.pisos, AC2_CFG.existP,
      'Los pisos disponibles para elegir al crear barras. Los que ya tienen barras no se pueden quitar.') +
    ac2CfgSeccionLista('Ciclos', 'ciclo', AC2_CFG.ciclos, AC2_CFG.existC,
      'Ciclos de la obra. Deja listos los que uses.') +
    '<div style="margin:16px 0 8px; border-top:1px solid #eee; padding-top:12px;">'+
      '<div style="font-weight:700; color:#37474f; font-size:13px; margin-bottom:8px;">Factores</div>'+
      ac2CfgCampoNum('Factor de peso (%)', 'factor_peso', AC2_CFG.factor_peso, 'Se suma al peso teórico. 0 = sin ajuste.')+
      ac2CfgCampoNum('Largo por defecto de extremos (× φ)', 'factor_extremo', AC2_CFG.factor_extremo, 'Los lados extremos nacen con este factor × diámetro (en cm).')+
      ac2CfgCampoNum('Largo por defecto de lados intermedios (cm)', 'largo_intermedio', AC2_CFG.largo_intermedio, '')+
    '</div>'+
    // Restricciones: solo placeholder (diseño futuro, 5N.29).
    '<div style="margin:16px 0 0; border-top:1px solid #eee; padding-top:12px;">'+
      '<div style="font-weight:700; color:#37474f; font-size:13px; margin-bottom:4px;">Restricciones <span style="font-weight:400; color:#b0bec5; font-size:11px;">(próximamente)</span></div>'+
      '<div style="font-size:11px; color:#90a4ae; font-style:italic;">Normativa · Fabricación · Particulares de barras — generarán bloqueos en la grilla. En diseño.</div>'+
    '</div>';
}

// Sección de lista editable (pisos/ciclos): chips con los valores; los que tienen barras van
// bloqueados (🔒, no se pueden quitar); botón para agregar uno nuevo.
function ac2CfgSeccionLista(titulo, tipo, lista, exist, ayuda){
  var chips=lista.map(function(v){
    var bloq=!!exist[v];
    return '<span style="display:inline-flex; align-items:center; gap:4px; font-size:12px; padding:3px 8px; margin:2px; border-radius:12px; border:1px solid #cfd8dc; background:'+(bloq?'#eceff1':'#f1f8e9')+'; color:#37474f;">'+
      ac2Esc(v)+ (bloq?' <span title="Tiene barras — no se puede quitar">🔒</span>'
        // `v` lo escribió el usuario (nombre de piso/ciclo): va en data-val, no dentro del
        // onclick — un apóstrofe ahí dejaba la ✕ muerta. `tipo` es constante del código.
        : ' <span data-val="'+ac2Esc(v)+'" onclick="ac2CfgQuitar(\''+tipo+'\',this.dataset.val)" title="Quitar" style="cursor:pointer; color:#c62828; font-weight:700;">✕</span>')+'</span>';
  }).join(' ');
  return '<div style="margin-bottom:12px;">'+
    '<div style="font-weight:700; color:#37474f; font-size:13px;">'+titulo+'</div>'+
    (ayuda?'<div style="font-size:10.5px; color:#90a4ae; margin:2px 0 6px;">'+ayuda+'</div>':'')+
    '<div style="margin-bottom:6px;">'+(chips||'<span style="color:#b0bec5; font-size:11px; font-style:italic;">— ninguno —</span>')+'</div>'+
    '<input id="ac2cfg_new_'+tipo+'" type="text" placeholder="agregar '+tipo+'…" style="font-size:12px; padding:3px 8px; border:1px solid #cfd8dc; border-radius:4px; width:140px;" onkeydown="if(event.key===\'Enter\'){ac2CfgAgregar(\''+tipo+'\');event.preventDefault();}"/>'+
    '<button onclick="ac2CfgAgregar(\''+tipo+'\')" style="font-size:11px; padding:4px 10px; margin-left:4px; background:#7EBA27; color:#172408; border:none; border-radius:4px; cursor:pointer;">＋ agregar</button>'+
    '</div>';
}
function ac2CfgCampoNum(label, campo, val, ayuda){
  return '<div style="display:flex; align-items:center; gap:8px; margin-bottom:6px;">'+
    '<label style="font-size:12px; color:#546e7a; min-width:260px;">'+label+'</label>'+
    '<input id="ac2cfg_'+campo+'" type="number" value="'+ac2Esc(val)+'" style="font-size:12px; width:90px; padding:2px 6px; border:1px solid #cfd8dc; border-radius:4px; text-align:right;"/>'+
    (ayuda?'<span style="font-size:10.5px; color:#b0bec5;">'+ayuda+'</span>':'')+'</div>';
}

window.ac2CfgAgregar=function(tipo){
  var inp=document.getElementById('ac2cfg_new_'+tipo); if(!inp) return;
  var v=(inp.value||'').trim(); if(!v) return;
  var lista=(tipo==='piso')?AC2_CFG.pisos:AC2_CFG.ciclos;
  if (lista.indexOf(v)<0) lista.push(v);
  inp.value=''; ac2CfgRender();
  var again=document.getElementById('ac2cfg_new_'+tipo); if(again) again.focus();
};
window.ac2CfgQuitar=function(tipo, v){
  var exist=(tipo==='piso')?AC2_CFG.existP:AC2_CFG.existC;
  if (exist[v]){ alert('"'+v+'" tiene barras; no se puede quitar. Para eliminarlo, primero limpia sus barras.'); return; }
  var lista=(tipo==='piso')?AC2_CFG.pisos:AC2_CFG.ciclos;
  var i=lista.indexOf(v); if(i>=0) lista.splice(i,1);
  ac2CfgRender();
};

window.ac2GuardarConfig=async function(){
  // Leer los factores de sus inputs (las listas ya están en AC2_CFG).
  var fp=parseFloat(document.getElementById('ac2cfg_factor_peso').value); if(isNaN(fp)) fp=0;
  var fe=parseFloat(document.getElementById('ac2cfg_factor_extremo').value); if(isNaN(fe)) fe=10;
  var li=parseFloat(document.getElementById('ac2cfg_largo_intermedio').value); if(isNaN(li)) li=100;
  var body={ pisos_plantilla:AC2_CFG.pisos, ciclos_plantilla:AC2_CFG.ciclos,
             factor_peso:fp, factor_extremo:fe, largo_intermedio:li };
  var r=await _ac2Put('/proyectos/'+encodeURIComponent(AC2.proyecto)+'/config', body);
  if (!r || !r.ok){ alert('No se pudo guardar la configuración.'); return; }
  // Reflejar en el creador: factores por defecto vigentes + pisos combinados para la grilla.
  AC2_FACTOR_EXTREMO=fe; AC2_LARGO_INTERMEDIO=li; AC2_CFG.factor_peso=fp;
  await _ac2CargarPisos();
  ac2CerrarConfig();
  alert('✅ Configuración de la obra guardada.');
};

// M1.4: PUT por la misma convención /api/v1 + auth compartida (shape histórico).
async function _ac2Put(url, body){
  var r = await _ac2Req('PUT', url, body||{});
  return r.ok ? Object.assign({ok:true}, r.data) : { ok:false, status:r.status, data:r.data };
}

// Init al cargar el módulo (el markup ya está en el DOM por el {% include %}). El loader
// del tab vuelve a correr al activarlo; ambas rutas son idempotentes. Carga también el catálogo
// de figuras y las tipologías (poblar el datalist de figuras aquí evita que quede vacío si el
// tab se monta por esta ruta y no por loadAgregarCubicacion2).
function _ac2Init(){
  if(!document.getElementById('ac2_grid')) return;
  // Las preferencias de vista ANTES de la primera pintada: así el editor abre ya con el
  // orden y el tamaño que dejó el usuario, sin un parpadeo al valor por defecto.
  _ac2CargarPrefs();
  _ac2InitComboboxes(); ac2PintarSectorEstructura(); ac2PintarSubtabs(); ac2ActualizarCabecera(); ac2SetTipo('TODOS');
  // FILA ACTIVA = la del FOCO (26-sep). Un solo listener delegado sobre la grilla: entrar a
  // una celda (Tab, clic, flechas) o clicar cualquier parte de la fila la vuelve activa, y la
  // anterior deja de serlo. Nada depende del hover. ac2Fila ya pinta la clase al re-renderizar,
  // así que la marca sobrevive a los repintados granulares.
  var _grid=document.getElementById('ac2_grid');
  var _activar=function(ev){
    var tr=ev.target && ev.target.closest ? ev.target.closest('tr[id^="ac2row_"]') : null;
    if (!tr) return;
    var id=Number(tr.id.slice(7)); if (id===_ac2FilaActiva) return;
    var ant=document.getElementById('ac2row_'+_ac2FilaActiva); if (ant) ant.classList.remove('ac2activa');
    _ac2FilaActiva=id; tr.classList.add('ac2activa');
  };
  _grid.addEventListener('focusin', _activar);
  _grid.addEventListener('click', _activar);
  _ac2CargarFiguras(); _ac2CargarTipologias(); _ac2CargarObras();
}
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', _ac2Init);
else _ac2Init();
