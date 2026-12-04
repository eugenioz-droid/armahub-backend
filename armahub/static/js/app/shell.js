(function initArmaHubShell() {
  if (window.__armahubShellLoaded) {
    return;
  }
  window.__armahubShellLoaded = true;

  var modulesLoaded = {};
  var registry = window.ArmaHubRegistry;
  var tabLabels = {
    inicio: 'Metrics',
    obras: 'Obras',
    buscar: 'Bar Manager',
    agregar2: 'Agregar Despiece',
    muros: 'Muros',
    pedidos: 'Pedidos',
    export: 'Exportacion',
    reclamos: 'Reclamos',
    auditorias: 'Auditorías',
    rec_dashboards: 'Dashboards',
    rec_procedimientos: 'Procedimientos',
    rec_settings: 'Mailing',
    asa_data: 'aSa Data',
    clientes: 'Clientes',
    catalogo: 'Catálogo',
    admin: 'Admin',
    obr_obras: 'Obras',
    obr_plantilla: 'Plantilla',
    asc_obras: 'Mis obras',
    asc_instalar: 'Instalar',
    asc_licencias: 'Licencias',
    asc_uso: 'Uso',
    asc_desarrollo: 'Desarrollo',
    asc_versiones: 'Versiones',
    material: 'Material disponible',
    programa_cyd: 'Programa C&D',
    cursos: 'Cursos'
  };

  window.currentModule = 'hub';

  // Persistencia de navegación en el hash de la URL, para que F5 mantenga
  // la posición exacta (módulo + tab + sub-tab) en vez de volver siempre al
  // hub. Solo escribe el hash; quien restaura el estado al cargar la página
  // es app.js (init), que lee este mismo formato.
  function updateNavHash(mod, tab, sub) {
    var parts = [];
    if (mod && mod !== 'hub') parts.push('mod=' + mod);
    if (tab) parts.push('tab=' + tab);
    if (sub) parts.push('sub=' + sub);
    var newHash = parts.length ? '#' + parts.join('&') : '#';
    if (window.location.hash !== newHash) {
      history.replaceState(null, '', newHash);
    }
  }
  window.__armahubUpdateNavHash = updateNavHash;

  function callIfDefined(functionName) {
    if (typeof window[functionName] === 'function') {
      return window[functionName].apply(window, Array.prototype.slice.call(arguments, 1));
    }
    return undefined;
  }

  function createHubCard(moduleDefinition) {
    var accent = moduleDefinition.hubAccent || '#4285f4';
    var card = document.createElement('div');
    card.id = moduleDefinition.hubCardId || ('hubCard-' + moduleDefinition.id);
    card.style.cssText = 'cursor:pointer; background:#fff; border:2px solid #e0e0e0; border-radius:12px; padding:24px 20px; text-align:center; transition:all 0.2s; box-shadow:0 2px 8px rgba(0,0,0,0.06);';
    card.innerHTML =
      '<div style="font-size:36px; margin-bottom:10px;">' + (moduleDefinition.hubIcon || '🧩') + '</div>' +
      '<h3 style="margin:0 0 6px 0; color:#1a1a1a; font-size:16px; font-weight:700;">' + moduleDefinition.title + '</h3>' +
      '<p style="margin:0; color:#666; font-size:12px; line-height:1.4;">' + (moduleDefinition.hubDescription || '') + '</p>';
    card.addEventListener('click', function() {
      window.switchModule(moduleDefinition.id);
    });
    card.addEventListener('mouseover', function() {
      card.style.borderColor = accent;
      card.style.boxShadow = '0 4px 16px ' + accent + '33';
      card.style.transform = 'translateY(-2px)';
    });
    card.addEventListener('mouseout', function() {
      card.style.borderColor = '#e0e0e0';
      card.style.boxShadow = '0 2px 8px rgba(0,0,0,0.06)';
      card.style.transform = 'none';
    });
    return card;
  }

  function renderHubModules() {
    var hubGrid = document.getElementById('hubModulesGrid');
    if (!hubGrid || !registry || typeof registry.getModules !== 'function') {
      return;
    }

    hubGrid.innerHTML = '';
    registry.getModules().forEach(function(moduleDefinition) {
      if (typeof registry.canAccessModule === 'function' && !registry.canAccessModule(moduleDefinition.id, window.currentRole)) {
        return;
      }
      hubGrid.appendChild(createHubCard(moduleDefinition));
    });
    // Un rol sin módulos (hoy, el cliente) veía la grilla en blanco y parecía que la
    // página no cargó. Se dice lo que pasa.
    if (!hubGrid.children.length) {
      var aviso = document.createElement('div');
      aviso.style.cssText = 'padding:28px 20px; color:#607d8b; font-size:13px; text-align:center;';
      aviso.textContent = 'Tu acceso está en preparación: todavía no tienes módulos habilitados. ' +
                          'Cuando esté lista la pantalla de tu obra, la vas a ver acá.';
      hubGrid.appendChild(aviso);
    }
  }

  window.renderHubModules = renderHubModules;

  // Loader de datos por tab: función que se llama al ACTIVAR el tab (no en cada
  // onclick). Centraliza la carga aquí para que activar un tab — por clic O por
  // restauración tras F5 — siempre cargue sus datos. Mecanismo global; los tabs
  // sin datos propios simplemente no aparecen aquí.
  var tabLoaders = {
    rec_dashboards: 'loadRecAdminDashboards',
    auditorias: 'loadAuditorias',           // auditorías de cubicación (Calidad), maqueta
    asa_data: 'loadAsaData',            // reportes sobre la data espejo de aSa
    rec_settings: 'loadRecSettings',
    clientes: 'loadClientesModule',
    catalogo: 'loadCatalogoModule',
    agregar2: 'loadAgregarCubicacion2', // 5N.20: creador de lotes v2 (contexto real)
    muros: 'loadMurosTab',              // muros consolidados de la obra (despiece banderado)
    obr_obras: 'obrCargarObras',        // Obras (4-dic): las obras agregadas y su estado global
    obr_plantilla: 'obrCargarPlantilla',  // Obras: la plantilla del protocolo (administración)
    asc_obras: 'ascCargarObras',        // ArmaScanner (19-nov): cada pestaña carga lo suyo
    asc_instalar: 'ascCargarInstalar',
    asc_licencias: 'ascCargarLicencias',
    asc_uso: 'ascCargarUso',
    asc_desarrollo: 'ascCargarDesarrollo',
    asc_versiones: 'ascCargarVersiones',
    material: 'loadMaterial',           // Material disponible (25-nov, SPECS §15)
    programa_cyd: 'loadProgramaCyd',    // Programa C&D (2-dic, SPECS §18)
    cursos: 'loadCursos'                // Cursos (28-nov, SPECS §17)
  };

  window.switchTab = function switchTab(tabName) {
    document.querySelectorAll('.tab-content').forEach(function(tabContent) {
      tabContent.classList.remove('active');
    });
    document.querySelectorAll('.tab-btn').forEach(function(button) {
      button.classList.remove('active');
    });

    var tab = document.getElementById('tab-' + tabName);
    if (tab) {
      tab.classList.add('active');
    }

    var label = tabLabels[tabName] || tabName;
    document.querySelectorAll('.tab-btn').forEach(function(button) {
      if (button.textContent.indexOf(label) !== -1) {
        button.classList.add('active');
      }
    });

    updateNavHash(window.currentModule, tabName, null);

    // Cargar datos del tab si tiene loader registrado (clic o restauración F5).
    if (tabLoaders[tabName]) {
      callIfDefined(tabLoaders[tabName]);
    }
  };

  function applyModuleVisibility(mod, cfg) {
    document.querySelectorAll('.tab-btn').forEach(function(button) {
      button.style.display = button.classList.contains(cfg.css) ? '' : 'none';
    });

    if (mod === 'cubicacion') {
      ajustarVisibilidadCubicacion();
    }
    if (mod === 'reclamos') {
      ajustarVisibilidadReclamos();
    }
    if (mod === 'armascanner') {
      ajustarVisibilidadArmaScanner();
    }
    if (mod === 'obras') {
      ajustarVisibilidadObras();
    }
    if (mod === 'admin') {
      ajustarVisibilidadAdmin();
    }
  }

  // Muestra u oculta un elemento que puede no existir en la página.
  function mostrarSi(element, visible) {
    if (element) element.style.display = visible ? '' : 'none';
  }

  function ajustarVisibilidadCubicacion() {
    if (window.currentRole === 'cliente') {
      // 'muros' entra acá porque el backend NIEGA la lectura de estructuras a los roles
      // cliente/externo (_ROLES_SIN_LECTURA_TEMPLATES): dejar el botón sería ofrecerle al
      // cliente un tab que solo puede devolverle un 403.
      var hiddenTabs = ['obras', 'buscar', 'pedidos', 'export', 'muros'];
      document.querySelectorAll('.tab-btn.mod-cubicacion').forEach(function(button) {
        var onclick = button.getAttribute('onclick') || '';
        var match = onclick.match(/switchTab\('(\w+)'\)/);
        if (match && hiddenTabs.indexOf(match[1]) !== -1) {
          button.style.display = 'none';
        }
      });
    }

    // Crear obra solo admin/admin_calidad (decisión 2026-06-18). El backend
    // valida igual; aquí solo se muestra/oculta el botón.
    var puedeCrearObra = ['admin', 'admin_calidad'].indexOf(window.currentRole) !== -1;
    mostrarSi(document.getElementById('btnCrearObra'), puedeCrearObra);
  }

  function ajustarVisibilidadReclamos() {
    // Auditorías: administración y cubicadores (decisión del usuario, 2-oct). No hay
    // un rol «cubicador»: son miembros o externos que integran el área de
    // Cubicaciones, y eso lo valida el backend. Acá se muestra el tab a los roles
    // que PUEDEN serlo; al que no integre el área el backend le contesta 403.
    var puedeAuditar = ['admin', 'admin_calidad', 'miembro', 'externo'].indexOf(window.currentRole) !== -1;
    document.querySelectorAll("[onclick=\"switchTab('auditorias')\"]").forEach(function (b) {
      b.style.display = puedeAuditar ? '' : 'none';
    });
    var puedeCrear = ['admin', 'admin_calidad', 'usc'].indexOf(window.currentRole) !== -1;
    mostrarSi(document.getElementById('crearReclamoCard'), puedeCrear);
    var asignadoA = document.getElementById('recAsignadoA');
    mostrarSi(asignadoA && asignadoA.parentElement, window.currentRole === 'admin' || window.currentRole === 'admin_calidad');
    // Dashboards, Procedimientos y Configuración: solo admin/admin_calidad
    var esAdmin = (window.currentRole === 'admin' || window.currentRole === 'admin_calidad');
    mostrarSi(document.getElementById('recShellBtnDash'), esAdmin);
    mostrarSi(document.getElementById('recShellBtnProc'), esAdmin);
    mostrarSi(document.getElementById('recShellBtnSettings'), esAdmin);
  }

  function ajustarVisibilidadArmaScanner() {
    // Licencias y Uso: sólo administración (el backend lo valida igual).
    var adminAsc = ['admin', 'admin_calidad'].indexOf(window.currentRole) !== -1;
    ['asc_licencias', 'asc_uso', 'asc_desarrollo', 'asc_versiones'].forEach(function (t) {
      document.querySelectorAll("[onclick=\"switchTab('" + t + "')\"]").forEach(function (b) {
        b.style.display = adminAsc ? '' : 'none';
      });
    });
  }

  function ajustarVisibilidadObras() {
    // La plantilla del protocolo: sólo administración (el backend lo valida igual).
    var admin = ['admin', 'admin_calidad'].indexOf(window.currentRole) !== -1;
    document.querySelectorAll("[onclick=\"switchTab('obr_plantilla')\"]").forEach(function (b) {
      b.style.display = admin ? '' : 'none';
    });
  }

  function ajustarVisibilidadAdmin() {
    var esAdmin = window.currentRole === 'admin';
    ['adminCalculistasCard', 'adminGestionDatosCard', 'adminEstadoBdCard', 'adminResetBdCard'].forEach(function(id) {
      mostrarSi(document.getElementById(id), esAdmin);
    });
    var roleSelector = document.getElementById('newUserRole');
    if (roleSelector && !esAdmin) {
      roleSelector.innerHTML = '<option value="usc">USC</option>';
    }
  }

  async function loadModuleData(mod) {
    if (modulesLoaded[mod]) {
      return;
    }
    modulesLoaded[mod] = true;

    var definition = registry && typeof registry.getModule === 'function' ? registry.getModule(mod) : null;
    if (!definition || !definition.loaderFunction) {
      return;
    }

    await Promise.resolve(callIfDefined(definition.loaderFunction));
  }

  window.loadModuleData = loadModuleData;

  // switchModule(mod[, tabDestino])
  // tabDestino opcional: si se pasa (p.ej. al restaurar la posición tras F5),
  // se abre directo ese tab en vez del defaultTab — sin pasar primero por el
  // default y "saltar" después. Mecanismo GLOBAL: sirve a cualquier módulo/tab,
  // no hay lógica especial por panel.
  function saliendoDeCubicacion(mod) {
    return window.currentModule === 'cubicacion' && mod !== 'cubicacion';
  }

  function confirmarDescarteCambios(mod) {
    // 5M.9: si salgo del Bar Manager (cubicación) con cambios de edición sin
    // guardar, confirmar el descarte antes de navegar a otra sección.
    if (saliendoDeCubicacion(mod) &&
        typeof window.bmHayCambiosSinGuardar === 'function' && window.bmHayCambiosSinGuardar()) {
      if (!confirm('Tienes cambios sin guardar en las barras.\n\nSi cambias de sección se descartarán. ¿Salir de todas formas?')) {
        return false;
      }
      if (typeof window.bmResetModoEdicion === 'function') window.bmResetModoEdicion();
    }
    return true;
  }

  function confirmarPerderFiltros(mod) {
    // Salir del Bar Manager con filtros de ubicación/foco activos: avisar que se
    // perderán (los filtros no sobreviven a la salida de la pantalla; solo a un F5).
    if (saliendoDeCubicacion(mod) &&
        typeof window.bmHayFiltrosActivos === 'function' && window.bmHayFiltrosActivos()) {
      return !!confirm('Al salir se perderán los filtros aplicados en el Bar Manager.\n\n¿Salir de todas formas?');
    }
    return true;
  }

  // Al salir del Bar Manager: confirma el descarte de cambios y de filtros. Devuelve
  // false si el usuario prefiere quedarse.
  function confirmarSalidaBarManager(mod) {
    if (!confirmarDescarteCambios(mod) || !confirmarPerderFiltros(mod)) {
      return false;
    }
    // Al salir del Bar Manager, limpiar la memoria de filtros (sessionStorage).
    if (saliendoDeCubicacion(mod) && typeof window.clearFiltersStorage === 'function') {
      window.clearFiltersStorage();
    }
    return true;
  }

  function mostrarHub(hub, container) {
    if (container) {
      container.style.display = 'none';
    }
    if (hub) {
      hub.style.display = 'block';
    }
    window.currentModule = 'hub';
    updateNavHash('hub', null, null);
    renderHubModules();
    callIfDefined('loadLandingIndicadores');
    callIfDefined('loadNotifCount');
  }

  // La definición del módulo, o null si no existe o el rol no puede entrar.
  function moduloAccesible(mod) {
    var cfg = registry && typeof registry.getModule === 'function' ? registry.getModule(mod) : null;
    if (!cfg) {
      return null;
    }
    if (registry && typeof registry.canAccessModule === 'function' && !registry.canAccessModule(mod, window.currentRole)) {
      return null;
    }
    return cfg;
  }

  function mostrarModulo(hub, container, title, cfg) {
    if (hub) {
      hub.style.display = 'none';
    }
    if (container) {
      container.style.display = 'block';
    }
    if (title) {
      title.textContent = cfg.title;
    }
  }

  window.switchModule = async function switchModule(mod, tabDestino) {
    if (!confirmarSalidaBarManager(mod)) {
      return;
    }

    var hub = document.getElementById('hubScreen');
    var container = document.getElementById('moduleContainer');
    var title = document.getElementById('moduleTitle');

    if (mod === 'hub') {
      mostrarHub(hub, container);
      return;
    }

    var cfg = moduloAccesible(mod);
    if (!cfg) {
      return;
    }

    mostrarModulo(hub, container, title, cfg);
    window.currentModule = mod;

    applyModuleVisibility(mod, cfg);
    // Tab destino: el pedido (restauración) si es válido, si no el default (un tab que ya no existe,
    // como «Planos» de ArmaScanner desde el 22-nov, abre el default y no una página vacía).
    window.switchTab(tabDestino && document.getElementById('tab-' + tabDestino) ? tabDestino : cfg.defaultTab);
    await loadModuleData(mod);
  };
})();