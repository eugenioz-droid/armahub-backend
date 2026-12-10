(function initArmaHubRegistry() {
  if (window.ArmaHubRegistry) {
    return;
  }

  var modules = {};
  var requiredKeys = ['id', 'title', 'css', 'defaultTab', 'allowedRoles', 'hubCardId'];

  function cloneModule(definition) {
    return {
      id: definition.id,
      title: definition.title,
      css: definition.css,
      defaultTab: definition.defaultTab,
      allowedRoles: definition.allowedRoles.slice(),
      loaderFunction: definition.loaderFunction || '',
      hubCardId: definition.hubCardId,
      hubOrder: definition.hubOrder || 0,
      hubDescription: definition.hubDescription || '',
      hubAccent: definition.hubAccent || '',
      hubIcon: definition.hubIcon || '🧩',
      licencia: definition.licencia || '',
      areas: (definition.areas || []).slice(),
      enHub: definition.enHub !== false
    };
  }

  function validateModule(definition) {
    requiredKeys.forEach(function(key) {
      if (!definition[key]) {
        throw new Error('[ArmaHubRegistry] Falta la propiedad obligatoria "' + key + '" en el modulo');
      }
    });
    if (!Array.isArray(definition.allowedRoles) || definition.allowedRoles.length === 0) {
      throw new Error('[ArmaHubRegistry] allowedRoles debe ser un arreglo no vacio');
    }
  }

  function registerModule(definition) {
    validateModule(definition);
    modules[definition.id] = cloneModule(definition);
    return modules[definition.id];
  }

  function getModule(id) {
    return modules[id] ? cloneModule(modules[id]) : null;
  }

  function getModules() {
    return Object.keys(modules).map(function(id) {
      return cloneModule(modules[id]);
    }).sort(function(left, right) {
      return left.hubOrder - right.hubOrder;
    });
  }

  function _deSusAreas(areas) {
    return areas.length > 0 && (window.currentAreas || []).some(function (a) {
      return areas.indexOf(a.area_nombre) !== -1;
    });
  }

  function canAccessModule(id, role) {
    var definition = modules[id];
    if (!definition) {
      return false;
    }
    // Una caluga con `licencia` la abre también quien tiene esa licencia vigente, sea cual
    // sea su rol (GET /me → licencias). [ArmaScanner, 19-nov]
    if (definition.licencia && (window.currentLicencias || []).indexOf(definition.licencia) !== -1) {
      return true;
    }
    // Una caluga con `areas` la abre también quien integra una de esas áreas (GET /me →
    // areas), sea cual sea su rol. [Material disponible, 25-nov]
    if (_deSusAreas(definition.areas)) {
      return true;
    }
    return definition.allowedRoles.indexOf(role) !== -1;
  }

  window.ArmaHubRegistry = {
    registerModule: registerModule,
    getModule: getModule,
    getModules: getModules,
    canAccessModule: canAccessModule,
    requiredKeys: requiredKeys.slice()
  };

  registerModule({
    id: 'cubicacion',
    title: 'Cubicacion',
    css: 'mod-cubicacion',
    defaultTab: 'obras',
    // 'cliente' salió de acá (9-oct). El usuario lo fijó: la caluga del cliente «debe ser
    // lo único que pueda ver el cliente». Mientras no exista, no ve ningún módulo. El
    // backend niega igual (ver CLIENTE_PUEDE en auth.py): esto sólo evita ofrecerle
    // botones que devuelven 403.
    allowedRoles: ['admin', 'admin_calidad', 'miembro'],
    loaderFunction: 'loadCubicacionModule',
    hubCardId: 'hubCardCubicacion',
    hubOrder: 10,
    hubDescription: 'Obras, metricas, barras, pedidos y exportacion.',
    hubAccent: '#4285f4',
    hubIcon: '🏗️'
  });

  registerModule({
    id: 'reclamos',
    title: 'Calidad / Reclamos',
    css: 'mod-reclamos',
    defaultTab: 'reclamos',
    allowedRoles: ['admin', 'admin_calidad', 'jefe_servicio', 'miembro', 'usc', 'externo'],
    loaderFunction: 'loadReclamosModule',
    hubCardId: 'hubCardReclamos',
    hubOrder: 20,
    hubDescription: 'Reclamos de clientes, reclamos internos, matrices RCA y procedimientos de calidad.',
    hubAccent: '#e53935',
    hubIcon: '🎯'
  });

  registerModule({
    id: 'clientes',
    title: 'Clientes',
    css: 'mod-clientes',
    defaultTab: 'clientes',
    allowedRoles: ['admin', 'admin_calidad', 'usc'],
    loaderFunction: 'loadClientesModule',
    hubCardId: 'hubCardClientes',
    hubOrder: 25,
    hubDescription: 'Obras/tiendas y empresas: completar data, empresa asignada, kilos y reclamos.',
    hubAccent: '#00897b',
    hubIcon: '🏢'
  });

  registerModule({
    id: 'catalogo',
    title: 'Catálogo Armacero',
    css: 'mod-catalogo',
    defaultTab: 'catalogo',
    allowedRoles: ['admin', 'admin_calidad', 'miembro'],
    loaderFunction: 'loadCatalogoModule',
    hubCardId: 'hubCardCatalogo',
    hubOrder: 15,
    hubDescription: 'Catálogo de figuras y tipologías de fierro (data maestra Armacero).',
    hubAccent: '#5d4037',
    hubIcon: '🔧'
  });

  // PROGRAMACIÓN (28-sep). Reemplaza la planilla semanal del área: cinco USC armaban cinco
  // Excel y un cubicador los consolidaba a mano. Hoy sólo la vista USC está implementada;
  // Equipo y Cubicador quedan anunciadas y vacías a propósito (decisión del usuario).
  // El rol 'usc' entra desde ya aunque esos usuarios todavía no existan: cuando se creen,
  // la caluga ya los espera.
  registerModule({
    id: 'programacion',
    title: 'Programacion',
    css: 'mod-programacion',
    defaultTab: 'programacion',
    allowedRoles: ['admin', 'admin_calidad', 'usc', 'miembro'],
    loaderFunction: 'loadProgramacionModule',
    hubCardId: 'hubCardProgramacion',
    hubOrder: 12,
    hubDescription: 'Programa semanal del area: que sector cubica cada quien y para cuando.',
    hubAccent: '#00897b',
    hubIcon: '🗓️'
  });

  // ARMASCANNER (19-nov, SPECS §13). La herramienta de escritorio: mis obras con lo subido (el control
  // de lo que se sube con ArmaScanner), instalar, y para la administración licencias y uso. La ve quien
  // tiene licencia, sea cual sea su rol (`licencia`), y el administrador. [Usuario 4-dic: Mis obras se
  // queda acá; la caluga Obras es otra cosa]
  registerModule({
    id: 'armascanner',
    title: 'ArmaScanner',
    css: 'mod-armascanner',
    defaultTab: 'asc_obras',
    allowedRoles: ['admin', 'admin_calidad'],
    licencia: 'armascanner',
    loaderFunction: 'loadArmaScannerModule',
    hubCardId: 'hubCardArmaScanner',
    hubOrder: 14,
    hubDescription: 'Planos subidos por obra, instalación y licencias.',
    hubAccent: '#7EBA27',
    hubIcon: '🛰️'
  });

  // OBRAS (3-dic y 4-dic, SPECS §5). La obra de suministro (corte y doblado; después pre-armado y mallas):
  // se agrega aquí desde aSa y recién ahí se ve su estado global (lo cubicado por herramienta contra lo
  // que hay en aSa); en su ficha se van habilitando cosas: el protocolo de cubicación, después control
  // documental. La plantilla del protocolo, sólo administración (shell.js). Para los usuarios internos
  // (cubicadores y USC); el cliente, todavía no (el backend lo niega igual).
  registerModule({
    id: 'obras',
    title: 'Obras',
    css: 'mod-obras',
    defaultTab: 'obr_obras',
    allowedRoles: ['admin', 'admin_calidad', 'jefe_servicio', 'miembro', 'cubicador', 'usc', 'externo'],
    loaderFunction: 'loadObrasModule',
    hubCardId: 'hubCardObras',
    hubOrder: 11,
    hubDescription: 'Estado global de cada obra y su protocolo de cubicación.',
    hubAccent: '#7EBA27',
    hubIcon: '📐'
  });

  // MATERIAL DISPONIBLE (25-nov, SPECS §15). Reciclar barras: devoluciones, mal fabricadas,
  // sobrantes e inventario; desde la fase 2, ArmaHub busca en aSa qué ítems por fabricar se
  // hacen con ellas. La abre administración y quien integra una de estas áreas: la misma
  // lista que material.AREAS en el servidor, que es quien de verdad deja pasar.
  registerModule({
    id: 'material',
    title: 'Material disponible',
    css: 'mod-material',
    defaultTab: 'material',
    allowedRoles: ['admin', 'admin_calidad'],
    areas: ['Cubicaciones', 'Calidad', 'Logística', 'USC C&D', 'Producción C&D'],
    loaderFunction: 'loadMaterialModule',
    hubCardId: 'hubCardMaterial',
    hubOrder: 13,
    hubDescription: 'Barras para reutilizar: devoluciones, mal fabricadas, sobrantes e inventario.',
    hubAccent: '#7EBA27',
    hubIcon: '♻️'
  });

  // PROGRAMA C&D (2-dic, SPECS §18). Capacidad de la planta de cortado y doblado contra lo
  // confirmado en aSa, con la bandeja de cambios, pedidos, capacidad y reportes. Reemplaza la
  // planilla de Planificación. La abre administración y el área Planificación: la misma lista
  // que programa_cyd.AREAS en el servidor, que es quien de verdad deja pasar.
  registerModule({
    id: 'programa_cyd',
    title: 'Programa C&D',
    css: 'mod-programa-cyd',
    defaultTab: 'programa_cyd',
    allowedRoles: ['admin', 'admin_calidad'],
    areas: ['Planificación'],
    loaderFunction: 'loadProgramaCydModule',
    hubCardId: 'hubCardProgramaCyd',
    hubOrder: 13,
    hubDescription: 'Capacidad de la planta C&D contra lo programado en aSa, con control de cambios.',
    hubAccent: '#7EBA27',
    hubIcon: '🏭'
  });

  // CURSOS (28-nov, SPECS §17). Capacitación técnica: cursos por materias y láminas, con
  // evaluaciones de práctica. Para todo el personal interno (el cliente no).
  registerModule({
    id: 'cursos',
    title: 'Cursos',
    css: 'mod-cursos',
    defaultTab: 'cursos',
    allowedRoles: ['admin', 'admin_calidad', 'jefe_servicio', 'miembro', 'cubicador', 'usc', 'externo'],
    loaderFunction: 'loadCursosModule',
    hubCardId: 'hubCardCursos',
    hubOrder: 15,
    hubDescription: 'Capacitación técnica: estudia por láminas y practica las evaluaciones.',
    hubAccent: '#104F9E',
    hubIcon: '🎓'
  });

  // ADMINISTRACIÓN. Desde el 10-dic no es caluga del Hub: es el botón «Administración» del banner, sólo para el rol
  // admin. [Usuario 10-dic: «esta caluga debería salir. Debería ser un botón arriba en el banner que solo yo veo».]
  // Adentro, además de Admin, la pestaña Mailing (features/admin/mailing.js).
  registerModule({
    id: 'admin',
    title: 'Administración',
    css: 'mod-admin',
    defaultTab: 'admin',
    allowedRoles: ['admin'],
    enHub: false,
    loaderFunction: 'loadAdminModule',
    hubCardId: 'hubCardAdmin',
    hubOrder: 30,
    hubDescription: 'Usuarios, proyectos, datos y auditoria.',
    hubAccent: '#8b5cf6',
    hubIcon: '⚙️'
  });
})();