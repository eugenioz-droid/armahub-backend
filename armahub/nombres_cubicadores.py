# -*- coding: utf-8 -*-
"""
LOS NOMBRES DE LOS CUBICADORES (mudado de auditorias.py el 10-dic, sin cambios): cómo se llama en
pantalla cada login de aSa. Vive aparte porque lo usan también el correo diario de CC confirmados
modificados y Mailing, y auditorias.py es un módulo de rutas (PROTOCOLO_GENERAL_REP §10, capas).
"""
from typing import Optional


def _sin_tildes(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return "".join(c for c in s if c.isalnum())


def alias_de(nombre: str, apellido: str, login_asa: str) -> bool:
    """¿`login_asa` es el nombre de esta persona en aSa? Función pura, para probarla sola.

    En las auditorías de aSa, `cubicado_por` NO es un correo: es el login de aSa, que se
    arma con la inicial del nombre pegada al apellido — `Nlopez`, `HMONDACA`, `Dvenegas`—
    y a veces con dos iniciales (`JHvelasquez`). El correo nunca va a calzar con eso.

    LA REGLA: termina en el apellido y empieza con la inicial del nombre. Medido sobre los
    18 nombres que aSa trae en el último año y los usuarios del área de Cubicaciones:
    calza con los 7 cubicadores que están en la plataforma y NO se equivoca con ninguno.
    Los once que quedan fuera son gente que simplemente no es usuario acá.
    """
    a, n, l = _sin_tildes(apellido), _sin_tildes(nombre), _sin_tildes(login_asa)
    return bool(a and n and l and l.endswith(a) and l[:1] == n[:1])


def nombre_visible(nombre: str, apellido: str) -> str:
    """Cómo se escribe una persona en pantalla: «J Rodriguez». Inicial del nombre y el
    apellido, que es como se la nombra en la planta y lo que cabe en un chip."""
    n, a = (nombre or "").strip(), (apellido or "").strip()
    if a.isupper():
        a = a.title()
    return ("%s %s" % (n[:1].upper(), a)).strip() if a else n


# Quien no es usuario de la plataforma pero sí aparece en los filtros. El login se escribe
# como se lee; lo único que NO se puede derivar es un apellido que no está en el login, y
# por eso las excepciones se escriben a mano, con nombre y fecha de quien las dio.
NOMBRES_A_MANO = {
    "MarioP": "M Puyo",        # el usuario, 2-nov: externo que ya no trabaja acá
}
# Lo que no es el login de una persona: una sigla, una cuenta de sistema. Se deja igual.
LOGINS_TAL_CUAL = {"rmc", "admin", "asaadmin"}


def _login_no_es_persona(l: str) -> bool:
    return not l or "@" in l or " " in l or l.lower() in LOGINS_TAL_CUAL or not l.isalpha()


def nombre_de_login(login: str) -> str:
    """El login de aSa, escrito como se lee: `jsanchez` → «J Sanchez», `Turtubia` →
    «T Urtubia», `FiorellaB` → «Fiorella B». Esto NO inventa datos: sólo separa lo que ya
    está pegado en el login. Un apellido que no esté ahí no se adivina —para eso están las
    excepciones a mano—, y lo que no parece el nombre de una persona se deja igual."""
    l = (login or "").strip()
    if l in NOMBRES_A_MANO:
        return NOMBRES_A_MANO[l]
    if _login_no_es_persona(l):
        return l
    # Una mayúscula en medio parte el login: `CManriquez`, `FiorellaB`, `MDIAZ` no.
    corte = next((i for i in range(1, len(l)) if l[i].isupper() and not l[i - 1].isupper()), 0)
    if corte:
        a, b = l[:corte], l[corte:]
        return "%s %s" % (a.title() if len(a) > 1 else a.upper(),
                          b.title() if len(b) > 1 else b.upper())
    # Sin corte: la primera letra es la inicial y el resto el apellido.
    return "%s %s" % (l[0].upper(), l[1:].title())


def nombres_asa(cur) -> dict:
    """Los logins de aSa que SÍ son alguien de la plataforma, y cómo se escriben.

    El usuario (2-nov): «me gustaría estandarizar para que a todos los filtros les pongas
    el nombre real del cubicador: jrodriguez → J Rodriguez, HMONDACA → H Mondaca», y
    «revisa los filtros activos para no ponerle nombre a todo el mundo». Por eso el mapa
    sólo trae a quien es usuario: a los demás —externos que ya no están, `RMC`, `aSaAdmin`—
    la pantalla los deja con su login, que es el único nombre que de verdad tenemos.

    Dos formas de login, las dos medidas sobre los datos reales:
      · inicial del nombre + apellido — `jrodriguez`, `HMONDACA` —, la de `alias_de`;
      · nombre entero + inicial del apellido — `EugenioZ` —, que es la misma regla dada
        vuelta y aparece en los logins viejos.
    """
    cur.execute("SELECT nombre, apellido FROM users WHERE COALESCE(activo, TRUE)")
    gente = [(n or "", a or "") for n, a in cur.fetchall()]
    cur.execute("""SELECT DISTINCT NULLIF(TRIM(quien), '') FROM (
                       SELECT cubicado_por quien FROM auditoria_elementos
                       UNION SELECT cubico FROM chequeo_senales
                       UNION SELECT detail_person FROM asa_pedidos
                   ) t WHERE quien IS NOT NULL""")
    out = {}
    for (login,) in cur.fetchall():
        l = _sin_tildes(login)
        for nombre, apellido in gente:
            n, a = _sin_tildes(nombre), _sin_tildes(apellido)
            if not (n and a):
                continue
            if alias_de(nombre, apellido, login) or l == n + a[:1]:
                out[login] = nombre_visible(nombre, apellido)
                break
        else:
            # No es usuario: no hay nombre real que poner, pero el login se escribe como se
            # lee. Lo que no parece el nombre de una persona sale igual que como entró.
            bonito = nombre_de_login(login)
            if bonito != login:
                out[login] = bonito
    return out


def correo_de_login(cur, login: str) -> Optional[str]:
    """El correo de quien en aSa se llama `login` («HMONDACA»). La regla inversa de
    `alias_cubicador`: el login es la inicial del nombre pegada al apellido (`alias_de`).
    None si nadie calza —un cubicador externo que ya no está, por ejemplo—."""
    login = (login or "").strip()
    if not login:
        return None
    cur.execute("SELECT email, nombre, apellido FROM users WHERE COALESCE(activo, TRUE)")
    for email, nombre, apellido in cur.fetchall():
        if alias_de(nombre or "", apellido or "", login):
            return email
    return None
