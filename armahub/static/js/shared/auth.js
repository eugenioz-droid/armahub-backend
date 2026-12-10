(function(global) {
  var currentRole = 'usc';
  var currentUserEmail = '';
  var currentUserName = '';
  var currentAreas = [];

  function syncSessionState(me) {
    var displayName = ((me.nombre || '') + ' ' + (me.apellido || '')).trim();
    currentRole = me.role || 'usc';
    currentUserEmail = me.email || '';
    currentUserName = displayName || me.email || '';
    currentAreas = Array.isArray(me.areas) ? me.areas : [];
    localStorage.setItem('armahub_email', currentUserEmail);
    // Herramientas con licencia vigente: abren su caluga aunque el rol no (registry.js).
    global.currentLicencias = Array.isArray(me.licencias) ? me.licencias : [];
    global.currentRole = currentRole;
    global.currentUserEmail = currentUserEmail;
    global.currentUserName = currentUserName;
    global.currentAreas = currentAreas;
    return {
      role: currentRole,
      email: currentUserEmail,
      displayName: currentUserName,
      areas: currentAreas,
      raw: me
    };
  }

  // Administración (10-dic): no es caluga del Hub, es un botón del banner y sólo lo ve el rol admin.
  function mostrarBotonAdministracion() {
    var btn = document.getElementById('btnAdministracion');
    if (btn) btn.style.display = currentRole === 'admin' ? '' : 'none';
  }

  function renderSessionIdentity(me) {
    var whoEmail = document.getElementById('whoEmail');
    var whoRole = document.getElementById('whoRole');
    if (whoEmail) whoEmail.textContent = currentUserName || me.email || '—';
    if (whoRole) whoRole.textContent = 'Rol: ' + (currentRole || '—');
    mostrarBotonAdministracion();
    // La última carga de aSa, en la barra. Si pasó más de un día se pinta: no es un error,
    // pero quien mira un número tiene que saber que puede estar viejo.
    var whoAsa = document.getElementById('whoAsa');
    if (whoAsa) {
      if (!me.asa_ultima_carga) { whoAsa.style.display = 'none'; }
      else {
        var d = new Date(me.asa_ultima_carga);
        var horas = (Date.now() - d.getTime()) / 3600000;
        whoAsa.style.display = '';
        whoAsa.textContent = 'aSa: ' + ('0' + d.getDate()).slice(-2) + '-' +
          ('0' + (d.getMonth() + 1)).slice(-2) + ' ' + ('0' + d.getHours()).slice(-2) + ':' +
          ('0' + d.getMinutes()).slice(-2);
        whoAsa.style.background = horas > 24 ? '#c62828' : '';
        whoAsa.title = 'Última carga de datos desde aSa (' + Math.round(horas) + ' h). ' +
          'Todo lo que ves en la plataforma es a esa fecha.';
      }
    }
  }

  async function loadCurrentSession() {
    var me = await apiGet('/me');
    if (!me) return null;
    syncSessionState(me);
    renderSessionIdentity(me);
    return me;
  }

  function ensureAuthenticatedSession() {
    if (!token()) {
      window.location.href = '/ui/login';
      return false;
    }
    return true;
  }

  function getSessionState() {
    return {
      role: currentRole,
      email: currentUserEmail,
      displayName: currentUserName
    };
  }

  async function cambiarMiClave() {
    var currentPass = prompt('Contraseña actual:');
    if (!currentPass) return;
    var newPass = prompt('Nueva contraseña (mín. 8 caracteres):');
    if (!newPass) return;
    if (newPass.length < 8) {
      alert('La contraseña debe tener al menos 8 caracteres');
      return;
    }
    var confirmPass = prompt('Confirmar nueva contraseña:');
    if (confirmPass !== newPass) {
      alert('Las contraseñas no coinciden');
      return;
    }
    var res = await fetch(apiUrl('/me/password'), { method: 'POST',
      headers: Object.assign({ 'Content-Type': 'application/json' }, authHeaders()),
      body: JSON.stringify({ current_password: currentPass, new_password: newPass }) });
    if (res.status === 401) {
      alert('Contraseña actual incorrecta');
      return;
    }
    var data = await res.json();
    if (data.ok) {
      alert('Contraseña actualizada correctamente');
    } else {
      alert('Error: ' + (data.detail || 'desconocido'));
    }
  }

  global.currentRole = currentRole;
  global.currentUserEmail = currentUserEmail;
  global.currentUserName = currentUserName;
  global.currentAreas = currentAreas;
  global.loadCurrentSession = loadCurrentSession;
  global.ensureAuthenticatedSession = ensureAuthenticatedSession;
  global.getSessionState = getSessionState;
  global.cambiarMiClave = cambiarMiClave;
  global.ArmaHubAuth = {
    loadCurrentSession: loadCurrentSession,
    ensureAuthenticatedSession: ensureAuthenticatedSession,
    getSessionState: getSessionState,
    cambiarMiClave: cambiarMiClave,
    syncSessionState: syncSessionState,
    renderSessionIdentity: renderSessionIdentity
  };
})(window);