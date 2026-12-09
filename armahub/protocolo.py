"""
protocolo.py
------------
Protocolo de cubicación (programa filas 8.1 y 8.2; SPECS §5.3): el acuerdo de criterios entre Armacero y
la obra, que hasta hoy se llenaba en el Excel «Protocolo 2025». Es la lógica: reglas puras y lo que se lee
y escribe en la base con un cursor. Las rutas están en protocolo_api.py (patrón cursos.py / cursos_api.py).

DOS COSAS:

  La PLANTILLA de la empresa (`protocolo_plantillas`): secciones → criterios → opciones con su croquis.
  Cada fila es una versión y su `contenido` es el documento entero. Nada del contenido vive en el código:
  se edita en la pestaña Protocolos de la caluga Obras, como «Protocolo de cubicación (base)» (administrador;
  usuario 7-dic: «No debe llamarse plantilla»), y el Excel entra una vez, como datos
  (armahub/data/protocolo_2025.json, botón «Cargar base inicial»). Cada criterio y cada opción puede llevar
  una figura del Catálogo Armacero (`figura`, opcional), que la pantalla dibuja con el render de ArmaHub. Un
  criterio de tipo «detalle» es un Detalle de armadura dibujado donde se elige la figura de cada barra
  (protocolo_detalle.py, 9-dic); un criterio `obligatorio` (los casos mínimos de Muros lo son siempre) tiene que
  estar respondido para marcar el protocolo revisado o cerrarlo.
      borrador  lo que el administrador está editando; no lo ve nadie más
      vigente   con la que nacen los protocolos (una sola)
      anterior  lo fue; la conservan los protocolos que nacieron de ella
  Publicar el borrador lo deja vigente. Una plantilla publicada no se vuelve a tocar: por eso un protocolo
  cerrado no cambia aunque la plantilla siga cambiando.

  El PROTOCOLO de cada obra (`protocolos`): una fila por versión, atada a la plantilla de la que salió, con
  sus respuestas {clave del criterio: {valor, obs}}.
      borrador → revisado (con el cliente) → cerrado
  Sólo el borrador se edita. Cerrado, «Nueva versión» abre la siguiente, que hereda las respuestas.

  Cualquier versión sale en PDF (protocolo_pdf.py) y se manda por correo con el PDF adjunto; cada envío queda
  en `protocolo_envios` (quién, a quién, cuándo, qué versión; 7-dic, programa fila 8.4).

Quién (usuario 3-dic): lo ve y lo edita cualquier usuario interno (no hay un rol «cubicador» de oficio: no
se filtra por rol); el cliente, todavía no. La plantilla, sólo administración (protocolo_api.py).

Rescatado por piezas de la rama `protocolo` del 22-nov (nunca fusionada), sobre la caluga Obras del 3-dic.
"""

import copy
import datetime
import json
import math
import os
import re
import secrets
import unicodedata
from typing import Optional

from . import protocolo_detalle as D

TIPOS = ("opcion", "opciones", "si_no", "numero", "texto", "fecha", "tabla", "detalle")
TIPOS_CON_OPCIONES = ("opcion", "opciones")
ESTADOS = ("borrador", "revisado", "cerrado")
# (de, a): el camino es borrador → revisado → cerrado; de revisado se puede volver a editar.
TRANSICIONES = {("borrador", "revisado"), ("revisado", "borrador"), ("revisado", "cerrado")}
MAX_FILAS = 40                                # filas de una respuesta de tipo tabla
CARPETA_CROQUIS = "protocolo/croquis"
CROQUIS_MAX = 3 * 1024 * 1024
CROQUIS_EXT = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}
URL_CROQUIS_SEGUNDOS = 12 * 3600              # una reunión larga con la pantalla abierta

_DATOS = os.path.join(os.path.dirname(__file__), "data")
INICIAL = os.path.join(_DATOS, "protocolo_2025.json")


class ErrorProtocolo(Exception):
    """Un rechazo con su código HTTP (protocolo_api.py lo convierte en HTTPException)."""

    def __init__(self, codigo: int, mensaje: str):
        super().__init__(mensaje)
        self.codigo = codigo


def es_interno(rol) -> bool:
    """Ven y editan el protocolo los usuarios internos; el cliente, todavía no (usuario 3-dic)."""
    return bool(rol) and rol != "cliente"


# ══════ Reglas (funciones puras: tests/test_protocolo.py) ══════

def slug(texto, usados: Optional[set] = None, largo: int = 48) -> str:
    """Identificador estable a partir de un texto: minúsculas, sin tildes, con guion bajo. Con `usados`, no
    repite (agrega _2, _3…) y lo anota."""
    t = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode("ascii").lower()
    t = re.sub(r"[^a-z0-9]+", "_", t).strip("_")[:largo].strip("_") or "item"
    if usados is None:
        return t
    base, n = t, 2
    while t in usados:
        t, n = f"{base}_{n}", n + 1
    usados.add(t)
    return t


def _txt(v, largo: int) -> str:
    """Texto de una línea, sin espacios de sobra."""
    return re.sub(r"\s+", " ", str(v or "")).strip()[:largo]


def clave_croquis(v) -> str:
    """Una clave de croquis sólo vale dentro de su carpeta de R2: la plantilla no puede apuntar a otro
    archivo del almacenamiento."""
    v = str(v or "").strip()
    return v if re.fullmatch(CARPETA_CROQUIS + r"/[A-Za-z0-9_.\-/]{1,200}", v) and ".." not in v else ""


def codigo_figura(v) -> str:
    """El código de una figura del Catálogo Armacero («103A»), en mayúsculas; vacío si no parece un código.
    Nunca uno con «~»: es la marca de las figuras retiradas (catalogo.py)."""
    v = str(v or "").strip().upper()
    return v if re.fullmatch(r"[A-Z0-9][A-Z0-9_\-]{0,19}", v) else ""


def _norm_figura(item: dict, donde: str, errores: list) -> str:
    """La figura (opcional) de un criterio o de una opción: la barra dibujada con el render de ArmaHub."""
    crudo, codigo = str(item.get("figura") or "").strip(), codigo_figura(item.get("figura"))
    if crudo and not codigo:
        errores.append(f"{donde}: «{crudo[:20]}» no es un código de figura.")
    return codigo


def _dicts(lista) -> list:
    return [x for x in (lista or []) if isinstance(x, dict)]


def _norm_opciones(c: dict, donde: str, errores: list) -> list:
    ids, out = set(), []
    for o in _dicts(c.get("opciones")):
        t = _txt(o.get("texto"), 200)
        if not t:
            errores.append(f"{donde}: hay una opción sin texto.")
            continue
        out.append({"id": slug(o.get("id") or t, ids), "texto": t, "croquis": clave_croquis(o.get("croquis")),
                    "figura": _norm_figura(o, f"{donde}, {t}", errores)})
    if len(out) < 2:
        errores.append(f"{donde}: requiere al menos dos opciones.")
    return out


def _norm_columnas(c: dict, donde: str, errores: list) -> list:
    ids, out = set(), []
    for col in _dicts(c.get("columnas")):
        t = _txt(col.get("titulo"), 60)
        if not t:
            errores.append(f"{donde}: hay una columna sin título.")
            continue
        out.append({"id": slug(col.get("id") or t, ids), "titulo": t, "unidad": _txt(col.get("unidad"), 20)})
        out[-1].update(D.lados_de(col))
    if not out:
        errores.append(f"{donde}: requiere al menos una columna.")
    return out


def _norm_filas(c: dict) -> list:
    out = []
    for f in c.get("filas") or []:
        f = _txt(f, 80)
        if f and f not in out:
            out.append(f)
    return out


def _norm_criterio(c: dict, donde: str, claves: set, errores: list) -> dict:
    texto, tipo = _txt(c.get("texto"), 600), c.get("tipo")
    if not texto:
        errores.append(f"{donde}: falta el texto.")
    if tipo not in TIPOS:
        errores.append(f"{donde}: tipo de respuesta desconocido.")
        tipo = "texto"
    clave = slug(c.get("clave") or texto, claves)
    crit = {"clave": clave, "texto": texto, "tipo": tipo,
            "unidad": _txt(c.get("unidad"), 20) if tipo == "numero" else "",
            "ayuda": _txt(c.get("ayuda"), 300), "croquis": clave_croquis(c.get("croquis")),
            "figura": _norm_figura(c, donde, errores), "obligatorio": D.obligatorio(c, clave),
            "opciones": [], "columnas": [], "filas": []}
    if tipo in TIPOS_CON_OPCIONES:
        crit["opciones"] = _norm_opciones(c, donde, errores)
    if tipo == "tabla":
        crit["columnas"], crit["filas"] = _norm_columnas(c, donde, errores), _norm_filas(c)
    if tipo == "detalle":
        crit["detalle"], crit["referencias"] = D.norm_detalle(c, donde, errores), D.referencias(c, clave_croquis)
    return crit


def _norm_seccion(i: int, s: dict, claves: set, errores: list) -> dict:
    titulo = _txt(s.get("titulo"), 120)
    if not titulo:
        errores.append(f"Sección {i}: falta el título.")
    donde = titulo or f"Sección {i}"
    criterios = [_norm_criterio(c, f"{donde}, criterio {j}", claves, errores)
                 for j, c in enumerate(_dicts(s.get("criterios")), 1)]
    return {"titulo": titulo, "criterios": criterios}


def normalizar_plantilla(contenido) -> tuple:
    """(contenido limpio, [errores]) de lo que manda la pestaña Plantilla. Deja sólo los campos conocidos, da
    clave a los criterios nuevos (y un id a opciones y columnas) sin cambiar las que ya existen, y dice qué
    falta para poder guardar."""
    crudas = contenido.get("secciones") if isinstance(contenido, dict) else None
    if not isinstance(crudas, list):
        return {"nombre": "", "secciones": []}, ["La base no tiene secciones."]
    errores, claves = [], set()
    secciones = [_norm_seccion(i, s, claves, errores) for i, s in enumerate(_dicts(crudas), 1)]
    if not any(s["criterios"] for s in secciones):
        errores.append("La base no tiene criterios.")
    return {"nombre": _txt(contenido.get("nombre"), 80), "secciones": secciones}, errores


def criterios_de(contenido) -> dict:
    """{clave: criterio}, en el orden de la plantilla."""
    return {c["clave"]: c for s in (contenido or {}).get("secciones", []) for c in s.get("criterios", [])}


def _numero_de_texto(t: str) -> float:
    if "," in t:
        return float(t.replace(".", "").replace(",", "."))
    if re.fullmatch(r"-?[1-9]\d{0,2}(\.\d{3})+", t):
        return float(t.replace(".", ""))
    return float(t)


def leer_numero(v) -> Optional[float]:
    """El número que escribió el usuario, a la chilena: «1.250,5» = 1250.5 y «15.000» = 15000; «12.5» y
    «0.125» siguen siendo decimales. None si viene vacío; ValueError si no es un número."""
    if isinstance(v, bool):
        raise ValueError(v)
    if isinstance(v, (int, float)):
        n = float(v)
    else:
        t = str(v).strip().replace(" ", "")
        if not t:
            return None
        n = _numero_de_texto(t)
    if not math.isfinite(n) or abs(n) > 1e12:
        raise ValueError(v)
    return int(n) if n == int(n) else round(n, 6)


def _limpiar_opcion(c, valor):
    return (valor, None) if valor in [o["id"] for o in c["opciones"]] else (None, "opción desconocida")


def _limpiar_opciones(c, valor):
    ids = [o["id"] for o in c["opciones"]]
    if not isinstance(valor, list) or any(v not in ids for v in valor):
        return None, "opción desconocida"
    return [i for i in ids if i in valor] or None, None


def _limpiar_si_no(c, valor):
    return (valor, None) if valor in ("si", "no") else (None, "se responde sí o no")


def _limpiar_numero(c, valor):
    try:
        return leer_numero(valor), None
    except (TypeError, ValueError):
        return None, "no es un número"


def _limpiar_texto(c, valor):
    return str(valor).strip()[:4000] or None, None


def _limpiar_fecha(c, valor):
    """AAAA-MM-DD, lo que da el control de fecha del navegador (8-dic)."""
    try:
        return datetime.date.fromisoformat(str(valor).strip()[:10]).isoformat(), None
    except ValueError:
        return None, "no es una fecha"


def _fila_tabla(f, columnas: list, fijas: list) -> Optional[dict]:
    """La fila con sus celdas conocidas, o None si no trae nada (o, con filas fijas, no es de la plantilla)."""
    if not isinstance(f, dict):
        return None
    fila = {c: _txt(f.get(c), 80) for c in columnas if _txt(f.get(c), 80)}
    if not fila or (fijas and f.get("_fila") not in fijas):
        return None
    if fijas:
        fila["_fila"] = f["_fila"]
    return fila


def _limpiar_tabla(c, valor):
    """Filas {id de columna: texto}; con filas fijas, cada una lleva su nombre en «_fila»."""
    if not isinstance(valor, list):
        return None, "se esperaba una tabla"
    columnas, fijas = [k["id"] for k in c["columnas"]], c.get("filas") or []
    filas = [x for x in (_fila_tabla(f, columnas, fijas) for f in valor) if x]
    if fijas:   # una por nombre, en el orden de la plantilla
        filas = [next(f for f in filas if f["_fila"] == n) for n in fijas if any(f["_fila"] == n for f in filas)]
    return filas[:MAX_FILAS] or None, None


_LIMPIAR = {"opcion": _limpiar_opcion, "opciones": _limpiar_opciones, "si_no": _limpiar_si_no,
            "numero": _limpiar_numero, "texto": _limpiar_texto, "fecha": _limpiar_fecha, "tabla": _limpiar_tabla,
            "detalle": D.limpiar}


def limpiar_valor(criterio: dict, valor) -> tuple:
    """(valor limpio, error). El valor limpio es None cuando el criterio queda sin responder."""
    if valor is None or valor == "":
        return None, None
    return _LIMPIAR[criterio["tipo"]](criterio, valor)


def _aplicar_uno(c: dict, actual: dict, r: dict) -> tuple:
    """(respuesta nueva o None si queda vacía, error) de un criterio: sólo cambia lo enviado."""
    valor, obs = actual.get("valor"), actual.get("obs") or ""
    if "valor" in r:
        valor, error = limpiar_valor(c, r["valor"])
        if error:
            return actual or None, f"{c['texto'][:60]}: {error}."
    if "obs" in r:
        obs = str(r["obs"] or "").strip()[:1000]
    return ({"valor": valor, "obs": obs} if valor is not None or obs else None), None


def aplicar_respuestas(contenido, actuales, cambios) -> tuple:
    """(respuestas nuevas, [errores]). Sólo toca los criterios que vienen en `cambios` ({clave: {valor?,
    obs?}}) y, de cada uno, sólo lo enviado. Un criterio sin valor ni observación deja de estar en las
    respuestas (guardado no destructivo, como el PATCH de reclamos)."""
    criterios = criterios_de(contenido)
    nuevas = {k: v for k, v in (actuales or {}).items() if k in criterios and isinstance(v, dict)}
    errores = [e for e in (_aplicar_cambio(criterios, nuevas, clave, r) for clave, r in (cambios or {}).items()) if e]
    return nuevas, errores


def _aplicar_cambio(criterios: dict, nuevas: dict, clave: str, r) -> Optional[str]:
    """Aplica el cambio de un criterio sobre `nuevas`; devuelve el error, si lo hay."""
    c = criterios.get(clave)
    if not c or not isinstance(r, dict):
        return f"Criterio desconocido: {clave}."
    nueva, error = _aplicar_uno(c, nuevas.get(clave) or {}, r)
    if error:
        return error
    if nueva:
        nuevas[clave] = nueva
    else:
        nuevas.pop(clave, None)
    return None


def heredar_respuestas(contenido_nuevo, respuestas) -> tuple:
    """(respuestas que valen en la plantilla nueva, cuántas se pierden). Vale la que conserva su clave y cuyo
    valor sigue siendo posible (la opción existe, el tipo no cambió)."""
    criterios, nuevas, perdidas = criterios_de(contenido_nuevo), {}, 0
    for clave, r in (respuestas or {}).items():
        heredada, perdida = _heredar_una(criterios.get(clave), r)
        perdidas += perdida
        if heredada:
            nuevas[clave] = heredada
    return nuevas, perdidas


def _heredar_una(c: Optional[dict], r) -> tuple:
    """(la respuesta en la plantilla nueva o None, 1 si su valor se pierde)."""
    if not c or not isinstance(r, dict):
        return None, 1
    valor, error = limpiar_valor(c, r.get("valor"))
    obs = str(r.get("obs") or "").strip()[:1000]
    perdida = 1 if error or (valor is None and r.get("valor") is not None) else 0
    return ({"valor": valor, "obs": obs} if valor is not None or obs else None), perdida


def avance(contenido, respuestas) -> dict:
    """Cuántos criterios tienen respuesta, cuántos faltan, cuántos llevan observación y cuántos obligatorios
    faltan."""
    respuestas = respuestas or {}
    claves = list(criterios_de(contenido))
    respondidos = sum(1 for k in claves if (respuestas.get(k) or {}).get("valor") is not None)
    return {"total": len(claves), "respondidos": respondidos, "pendientes": len(claves) - respondidos,
            "observaciones": sum(1 for k in claves if (respuestas.get(k) or {}).get("obs")),
            "obligatorios_faltan": len(D.faltan_obligatorios(contenido, respuestas))}


def _texto_opciones(c, valor):
    elegidas = valor if isinstance(valor, list) else [valor]
    return ", ".join(o["texto"] for o in c["opciones"] if o["id"] in elegidas)


def _texto_tabla(c, valor):
    titulos = {k["id"]: k["titulo"] for k in c["columnas"]}
    return " · ".join(((f.get("_fila") + ": ") if f.get("_fila") else "") +
                      ", ".join(f"{titulos[k]} {v}" for k, v in f.items() if k in titulos) for f in valor)


_EN_TEXTO = {"opcion": _texto_opciones, "opciones": _texto_opciones,
             "si_no": lambda c, v: "Sí" if v == "si" else "No",
             "numero": lambda c, v: (str(v).replace(".", ",") + " " + c.get("unidad", "")).strip(),
             "fecha": lambda c, v: "-".join(reversed(str(v).split("-"))),
             "tabla": _texto_tabla, "texto": lambda c, v: str(v), "detalle": D.en_texto}


def valor_en_texto(criterio: dict, valor) -> str:
    """El valor como se lee: el texto de la opción, «Sí», el número con su unidad, la fecha como 15-03-2027."""
    return "" if valor is None else _EN_TEXTO[criterio["tipo"]](criterio, valor)


def criterios_vigentes(contenido, respuestas) -> list:
    """Los criterios de un protocolo en una lista plana, cada uno con su clave estable, su valor y el valor
    en texto: lo que leerá ArmaScanner (programa fila 8.5)."""
    respuestas, out = respuestas or {}, []
    for s in (contenido or {}).get("secciones", []):
        for c in s.get("criterios", []):
            r = respuestas.get(c["clave"]) or {}
            out.append({"clave": c["clave"], "seccion": s["titulo"], "texto": c["texto"], "tipo": c["tipo"],
                        "unidad": c.get("unidad", ""), "valor": r.get("valor"),
                        "valor_texto": valor_en_texto(c, r.get("valor")), "observacion": r.get("obs") or ""})
    return out


def tipo_de_imagen(contenido: bytes) -> Optional[str]:
    """El tipo real del archivo por sus primeros bytes (no por su nombre): PNG, JPG o WEBP."""
    if contenido[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if contenido[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if contenido[:4] == b"RIFF" and contenido[8:12] == b"WEBP":
        return "image/webp"
    return None


def claves_de_croquis(contenido) -> list:
    """Todas las claves de croquis de una plantilla (criterios, opciones y referencias de los detalles)."""
    out = []
    for c in criterios_de(contenido).values():
        out += [c.get("croquis")] + [o.get("croquis") for o in c.get("opciones", [])] + list(c.get("referencias") or [])
    return [k for k in out if k]


def figuras_de(contenido) -> list:
    """Los códigos de figura que usa la base (criterios y opciones), sin repetir."""
    out = set()
    for c in criterios_de(contenido).values():
        out |= {x.get("figura") for x in [c] + c.get("opciones", []) if x.get("figura")}
        out |= D.figuras_de(c) if c.get("tipo") == "detalle" else set()
    return sorted(out)


def con_urls(contenido, url_de) -> dict:
    """Copia de la plantilla con `croquis_url` junto a cada `croquis` (enlace de lectura)."""
    copia = copy.deepcopy(contenido or {"secciones": []})
    for c in criterios_de(copia).values():
        for item in [c] + c.get("opciones", []):
            item["croquis_url"] = url_de(item.get("croquis")) if item.get("croquis") else ""
        if c.get("referencias"):
            c["referencias_url"] = [url_de(k) for k in c["referencias"]]
    return copia


def plantilla_inicial(subir) -> dict:
    """El contenido de la carga inicial (el Excel «Protocolo 2025» pasado a datos por
    scripts/generar_protocolo_inicial.py), con cada croquis subido por `subir(clave, bytes, tipo)` y su clave
    de R2 en el lugar del nombre de archivo."""
    with open(INICIAL, encoding="utf-8") as f:
        datos = json.load(f)
    carpeta = os.path.join(_DATOS, *str(datos.get("croquis") or "").split("/"))

    def subido(archivo):
        if not archivo:
            return ""
        nombre = os.path.basename(archivo)
        with open(os.path.join(carpeta, nombre), "rb") as f:
            contenido = f.read()
        clave = f"{CARPETA_CROQUIS}/inicial/{nombre}"
        subir(clave, contenido, tipo_de_imagen(contenido) or "application/octet-stream")
        return clave

    for s in datos["secciones"]:
        for c in s["criterios"]:
            c["croquis"] = subido(c.get("croquis"))
            for o in c.get("opciones", []):
                o["croquis"] = subido(o.get("croquis"))
    return datos


def base_v2(contenido) -> dict:
    """La base v2 (9-dic; protocolo_detalle.base_v2) con los casos mínimos normalizados: lo mismo que deja la migración
    194 en producción."""
    claves, errores = set(), []
    casos = [_norm_criterio(c, c["texto"], claves, errores) for c in D.casos()]
    if errores:
        raise ErrorProtocolo(500, "Los casos de Muros no son válidos: " + errores[0])
    return D.base_v2(contenido, casos)


def _orden_natural(t: str) -> list:
    return [int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", str(t))]


def ficha_del_programa(filas) -> dict:
    """Lo que el programa ya sabe de la obra (tareas_programacion: filas (piso, ciclo, fecha de despacho)):
    los pisos y los ciclos con su primera fecha de despacho. Se muestra en el protocolo y no se pide."""
    pisos, ciclos = set(), {}
    for piso, ciclo, fecha in filas or []:
        if piso:
            pisos.add(piso)
        if ciclo and (ciclo not in ciclos or (fecha and (not ciclos[ciclo] or fecha < ciclos[ciclo]))):
            ciclos[ciclo] = fecha
    return {"pisos": sorted(pisos, key=_orden_natural),
            "ciclos": [{"ciclo": c, "despacho": _fecha(ciclos[c])} for c in sorted(ciclos, key=_orden_natural)]}


# ══════ Base ══════

def _fecha(d) -> str:
    return d.strftime("%d-%m-%Y") if d else ""


def _cuando(ts) -> str:
    """«21-11-2026 10:30», en la hora de Chile."""
    if not ts:
        return ""
    try:
        from zoneinfo import ZoneInfo
        ts = ts.astimezone(ZoneInfo("America/Santiago"))
    except Exception:
        pass
    return ts.strftime("%d-%m-%Y %H:%M")


def _nombres(cur, emails) -> dict:
    """{correo: «Nombre Apellido»} (el correo, si el usuario no tiene nombre)."""
    emails = sorted({e for e in emails if e})
    if not emails:
        return {}
    cur.execute("SELECT email, nombre, apellido FROM users WHERE email = ANY(%s)", (emails,))
    return {e: ((n or "") + " " + (a or "")).strip() or e for e, n, a in cur.fetchall()}


def url_croquis(clave: str) -> str:
    """Enlace de lectura del croquis en R2 (vacío si no hay almacenamiento)."""
    from . import storage
    if not clave or not storage.is_configured():
        return ""
    try:
        return storage.public_url(clave) or storage.generate_presigned_url(clave, expires=URL_CROQUIS_SEGUNDOS)
    except Exception:
        return ""


def subir_croquis(contenido: bytes) -> dict:
    """Sube el croquis de una opción (o de un criterio) y devuelve su clave. Queda en la plantilla al
    guardarla. Nunca se borra un croquis: lo pueden estar usando versiones anteriores."""
    from . import storage
    if len(contenido) > CROQUIS_MAX:
        raise ErrorProtocolo(413, "El croquis pesa más de 3 MB.")
    tipo = tipo_de_imagen(contenido)
    if not tipo:
        raise ErrorProtocolo(400, "El croquis debe ser una imagen PNG, JPG o WEBP.")
    if not storage.is_configured():
        raise ErrorProtocolo(503, "El almacenamiento de archivos no está configurado.")
    clave = f"{CARPETA_CROQUIS}/{secrets.token_hex(8)}{CROQUIS_EXT[tipo]}"
    storage.upload_file(clave, contenido, tipo)
    return {"croquis": clave, "croquis_url": url_croquis(clave)}


_COLS_PLANTILLA = "id, version, estado, contenido, revision, guardada_por, guardada_el, publicada_por, publicada_el"


def _plantilla_dict(f) -> Optional[dict]:
    if not f:
        return None
    return {"id": f[0], "version": f[1], "estado": f[2], "contenido": f[3] or {"secciones": []}, "revision": f[4],
            "guardada_por": f[5], "guardada_el": f[6], "publicada_por": f[7], "publicada_el": f[8]}


def plantilla(cur, estado: str) -> Optional[dict]:
    """La plantilla en ese estado (hay a lo más una vigente y un borrador)."""
    cur.execute(f"SELECT {_COLS_PLANTILLA} FROM protocolo_plantillas WHERE estado = %s ORDER BY version DESC LIMIT 1",
                (estado,))
    return _plantilla_dict(cur.fetchone())


def _plantilla_por_id(cur, plantilla_id: int) -> dict:
    cur.execute(f"SELECT {_COLS_PLANTILLA} FROM protocolo_plantillas WHERE id = %s", (plantilla_id,))
    p = _plantilla_dict(cur.fetchone())
    if not p:
        raise ErrorProtocolo(500, "El protocolo apunta a una base que ya no existe.")
    return p


def _sello(cuando, quien, nombres: dict) -> str:
    return " · ".join(x for x in (_cuando(cuando), nombres.get(quien, "")) if x)


def _plantilla_a_la_vista(p: Optional[dict], nombres: dict) -> Optional[dict]:
    if not p:
        return None
    return {"version": p["version"], "estado": p["estado"], "revision": p["revision"],
            "contenido": con_urls(p["contenido"], url_croquis),
            "guardada": _sello(p["guardada_el"], p["guardada_por"], nombres),
            "publicada": _sello(p["publicada_el"], p["publicada_por"], nombres)}


# ── Plantilla de la empresa (administrador) ──

def leer_plantilla(cur) -> dict:
    """La plantilla que edita el administrador: el borrador si hay uno; si no, la vigente."""
    borrador, vigente = plantilla(cur, "borrador"), plantilla(cur, "vigente")
    actual = borrador or vigente
    nombres = _nombres(cur, [actual["guardada_por"], actual["publicada_por"]]) if actual else {}
    return {"plantilla": _plantilla_a_la_vista(actual, nombres),
            "vigente": vigente["version"] if vigente else None,
            "hay_inicial": os.path.exists(INICIAL), "minimos": list(D.CASOS_MINIMOS)}


def guardar_plantilla(cur, email: str, contenido, revision: Optional[int]) -> dict:
    """Guarda el borrador (lo crea, como versión siguiente, si se estaba mirando la vigente). No cambia nada
    para las obras hasta «Publicar»."""
    limpio, errores = normalizar_plantilla(contenido)
    if errores:
        raise ErrorProtocolo(400, errores[0] + (f" (y {len(errores) - 1} más)" if len(errores) > 1 else ""))
    _figuras_en_catalogo(cur, limpio)
    borrador = plantilla(cur, "borrador")
    _sin_quitar_minimos((borrador or plantilla(cur, "vigente") or {}).get("contenido"), limpio)
    if borrador:
        if revision is not None and revision != borrador["revision"]:
            raise ErrorProtocolo(409, "Otro usuario guardó la base. Recarga la página.")
        cur.execute("""UPDATE protocolo_plantillas
                          SET contenido = %s::jsonb, revision = revision + 1, guardada_por = %s, guardada_el = NOW()
                        WHERE id = %s""", (json.dumps(limpio), email, borrador["id"]))
    else:
        cur.execute("SELECT COALESCE(MAX(version), 0) FROM protocolo_plantillas")
        version = cur.fetchone()[0] + 1
        cur.execute("""INSERT INTO protocolo_plantillas (version, estado, contenido, creada_por, guardada_por, guardada_el)
                       VALUES (%s, 'borrador', %s::jsonb, %s, %s, NOW())""",
                    (version, json.dumps(limpio), email, email))
    return leer_plantilla(cur)


def _sin_quitar_minimos(antes, despues) -> None:
    """Los casos mínimos de Muros no se quitan de la base (usuario 9-dic)."""
    quitados = D.minimos_quitados(antes, despues)
    if quitados:
        textos = {c["clave"]: c["texto"] for c in criterios_de(antes).values()}
        raise ErrorProtocolo(400, f"«{textos[quitados[0]]}» es un caso mínimo: no se quita de la base.")


def _figuras_en_catalogo(cur, contenido) -> None:
    """Cada figura de la base tiene que existir en el Catálogo Armacero (si no, no habría qué dibujar)."""
    _en_catalogo(cur, figuras_de(contenido))


def _en_catalogo(cur, codigos) -> None:
    """Las figuras tienen que existir en el Catálogo Armacero."""
    if not codigos:
        return
    cur.execute("SELECT codigo FROM figuras_catalogo WHERE codigo = ANY(%s)", (codigos,))
    faltan = sorted(set(codigos) - {r[0] for r in cur.fetchall()})
    if faltan:
        raise ErrorProtocolo(400, "No están en el Catálogo Armacero: " + ", ".join(faltan) + ".")


def publicar_plantilla(cur, email: str) -> tuple:
    """El borrador pasa a ser la plantilla vigente; la que lo era queda como anterior (la siguen usando los
    protocolos que nacieron de ella). Devuelve (vista, versión publicada)."""
    borrador = plantilla(cur, "borrador")
    if not borrador:
        raise ErrorProtocolo(409, "No hay cambios que publicar.")
    _, errores = normalizar_plantilla(borrador["contenido"])
    if errores:
        raise ErrorProtocolo(400, errores[0])
    cur.execute("UPDATE protocolo_plantillas SET estado = 'anterior' WHERE estado = 'vigente'")
    cur.execute("""UPDATE protocolo_plantillas SET estado = 'vigente', publicada_por = %s, publicada_el = NOW()
                    WHERE id = %s""", (email, borrador["id"]))
    return leer_plantilla(cur), borrador["version"]


def descartar_plantilla(cur) -> dict:
    """Borra el borrador: la pestaña vuelve a mostrar la plantilla vigente."""
    cur.execute("DELETE FROM protocolo_plantillas WHERE estado = 'borrador'")
    return leer_plantilla(cur)


def hay_plantilla(cur) -> bool:
    cur.execute("SELECT COUNT(*) FROM protocolo_plantillas")
    return bool(cur.fetchone()[0])


def contenido_inicial(subir) -> dict:
    """El Excel «Protocolo 2025» listo para guardar, con sus croquis ya subidos por `subir`."""
    if not os.path.exists(INICIAL):
        raise ErrorProtocolo(404, "Falta el archivo de la carga inicial.")
    try:
        inicial = plantilla_inicial(subir)
    except Exception:
        raise ErrorProtocolo(502, "No se pudieron subir los croquis. Vuelve a intentar.")
    limpio, errores = normalizar_plantilla(inicial)
    if errores:
        raise ErrorProtocolo(500, "La carga inicial no es válida: " + errores[0])
    return limpio


def guardar_inicial(cur, email: str, limpio: dict) -> dict:
    """La carga inicial entra como versión 1, vigente. Sólo si todavía no hay ninguna plantilla."""
    if hay_plantilla(cur):
        raise ErrorProtocolo(409, "Ya hay una base: se edita en pantalla.")
    cur.execute("""INSERT INTO protocolo_plantillas
                          (version, estado, contenido, creada_por, guardada_por, guardada_el, publicada_por, publicada_el)
                   VALUES (1, 'vigente', %s::jsonb, %s, %s, NOW(), %s, NOW())""",
                (json.dumps(limpio), email, email, email))
    return leer_plantilla(cur)


# ── Protocolo de la obra ──

_SQL_OBRAS = """
    SELECT p.id_proyecto, p.nombre_proyecto, p.asa_job_id, ao.nombre, ao.cliente, co.nombre, p.empresa
      FROM proyectos p
      LEFT JOIN asa_obras ao ON ao.asa_job_id = p.asa_job_id
      LEFT JOIN constructoras co ON co.id = p.constructora_id
"""


def _obra_dict(f) -> dict:
    """La obra como la conoce el sistema: nombre y cliente de aSa cuando está enlazada."""
    return {"id": f[0], "nombre": f[3] or f[1] or f[0], "codigo": f[2] or "", "cliente": f[4] or f[5] or f[6] or "",
            "constructora": f[5] or ""}


def obra(cur, id_proyecto: str) -> dict:
    cur.execute(_SQL_OBRAS + " WHERE p.id_proyecto = %s", (id_proyecto,))
    f = cur.fetchone()
    if not f:
        raise ErrorProtocolo(404, "La obra no existe.")
    return _obra_dict(f)


def _ficha(cur, id_proyecto: str) -> dict:
    """La obra (de aSa) y lo que el programa ya sabe de ella: no se pide en el protocolo."""
    o = obra(cur, id_proyecto)
    cur.execute("SELECT piso, ciclo, fecha_despacho FROM tareas_programacion WHERE id_proyecto = %s", (id_proyecto,))
    return dict(o, **ficha_del_programa(cur.fetchall()))


_COLS_PROTOCOLO = ("id, version, estado, plantilla_id, respuestas, creado_por, creado_el, guardado_por, guardado_el, "
                   "revisado_por, revisado_el, cerrado_por, cerrado_el")


def _protocolo_dict(f) -> Optional[dict]:
    if not f:
        return None
    d = dict(zip([c.strip() for c in _COLS_PROTOCOLO.split(",")], f))
    d["respuestas"] = d["respuestas"] or {}
    return d


def _protocolo(cur, id_proyecto: str, version: int = 0, bloquear: bool = False) -> Optional[dict]:
    """La versión pedida del protocolo de la obra, o la última. `bloquear`: la fila queda tomada hasta el fin
    de la transacción (dos guardados a la vez no se pisan)."""
    sql, params = f"SELECT {_COLS_PROTOCOLO} FROM protocolos WHERE id_proyecto = %s", [id_proyecto]
    if version:
        sql += " AND version = %s"
        params.append(version)
    sql += " ORDER BY version DESC LIMIT 1" + (" FOR UPDATE" if bloquear else "")
    cur.execute(sql, params)
    return _protocolo_dict(cur.fetchone())


def _existente(cur, id_proyecto: str, version: int = 0) -> dict:
    p = _protocolo(cur, id_proyecto, version, bloquear=True)
    if not p:
        raise ErrorProtocolo(404, "Esa versión del protocolo no existe." if version else "La obra no tiene protocolo.")
    return p


def _en_borrador(p: dict) -> None:
    if p["estado"] != "borrador":
        raise ErrorProtocolo(409, "El protocolo no está en borrador: no se edita.")


def estados_por_obra(cur) -> dict:
    """{obra: {versión, estado, respondidos, total, nombre, cliente, codigo, actualizado}} de la última versión
    del protocolo de cada obra (la columna Protocolo de Obras y la lista de Protocolos), y si hay base
    publicada."""
    cur.execute("""SELECT DISTINCT ON (id_proyecto) id_proyecto, version, estado, plantilla_id, respuestas,
                          creado_el, guardado_el, revisado_el, cerrado_el
                     FROM protocolos ORDER BY id_proyecto, version DESC""")
    ultimos = {r[0]: r for r in cur.fetchall()}
    contenidos, obras = {}, {}
    if ultimos:
        cur.execute("SELECT id, contenido FROM protocolo_plantillas WHERE id = ANY(%s)",
                    (sorted({r[3] for r in ultimos.values()}),))
        contenidos = dict(cur.fetchall())
        cur.execute(_SQL_OBRAS + " WHERE p.id_proyecto = ANY(%s)", (sorted(ultimos),))
        obras = {f[0]: _obra_dict(f) for f in cur.fetchall()}
    return {"obras": {o: _estado_de(u, contenidos.get(u[3]), obras.get(o)) for o, u in ultimos.items()},
            "hay_plantilla": plantilla(cur, "vigente") is not None}


def _estado_de(u, contenido, o: Optional[dict]) -> dict:
    """El renglón de una obra en la lista: su última versión, su avance y cuándo se tocó por última vez."""
    a, o = avance(contenido, u[4]), o or {"nombre": u[0], "cliente": "", "codigo": ""}
    ultimo = max((t for t in u[5:9] if t), default=None)
    return {"version": u[1], "estado": u[2], "respondidos": a["respondidos"], "total": a["total"],
            "nombre": o["nombre"], "cliente": o["cliente"], "codigo": o["codigo"], "actualizado": _cuando(ultimo)}


def _protocolo_a_la_vista(cur, p: dict, ultima: int, vigente: Optional[dict]) -> dict:
    pl = _plantilla_por_id(cur, p["plantilla_id"])
    nombres = _nombres(cur, [p["creado_por"], p["guardado_por"], p["revisado_por"], p["cerrado_por"]])
    return {"version": p["version"], "estado": p["estado"], "ultima": p["version"] == ultima,
            "plantilla_version": pl["version"],
            "plantilla_al_dia": not vigente or vigente["id"] == pl["id"],
            "contenido": con_urls(pl["contenido"], url_croquis),
            "respuestas": p["respuestas"], "avance": avance(pl["contenido"], p["respuestas"]),
            "creado": _sello(p["creado_el"], p["creado_por"], nombres),
            "guardado": _sello(p["guardado_el"], p["guardado_por"], nombres),
            "revisado": _sello(p["revisado_el"], p["revisado_por"], nombres),
            "cerrado": _sello(p["cerrado_el"], p["cerrado_por"], nombres)}


def vista_obra(cur, id_proyecto: str, version: int = 0) -> dict:
    """El protocolo de la obra: lo que el sistema ya sabe de ella (ficha), sus versiones y la versión pedida
    (la última, si no se pide) con su plantilla, sus respuestas y su avance."""
    ficha = _ficha(cur, id_proyecto)
    cur.execute("SELECT version, estado FROM protocolos WHERE id_proyecto = %s ORDER BY version", (id_proyecto,))
    versiones = [{"version": v, "estado": e} for v, e in cur.fetchall()]
    vigente = plantilla(cur, "vigente")
    p = _protocolo(cur, id_proyecto, version) if versiones else None
    if version and not p:
        raise ErrorProtocolo(404, "Esa versión del protocolo no existe.")
    return {"obra": ficha, "puede_editar": True, "versiones": versiones,
            "plantilla_vigente": vigente["version"] if vigente else None,
            "protocolo": _protocolo_a_la_vista(cur, p, versiones[-1]["version"], vigente) if p else None,
            "envios": envios(cur, id_proyecto) if p else []}


def crear(cur, id_proyecto: str, email: str) -> dict:
    """Abre el protocolo de la obra: versión 1, en borrador, con la plantilla vigente."""
    obra(cur, id_proyecto)
    vigente = plantilla(cur, "vigente")
    if not vigente:
        raise ErrorProtocolo(409, "No hay base publicada.")
    if _protocolo(cur, id_proyecto):
        raise ErrorProtocolo(409, "La obra ya tiene protocolo.")
    cur.execute("""INSERT INTO protocolos (id_proyecto, version, estado, plantilla_id, respuestas, creado_por)
                   VALUES (%s, 1, 'borrador', %s, '{}'::jsonb, %s)
                   ON CONFLICT (id_proyecto, version) DO NOTHING""", (id_proyecto, vigente["id"], email))
    return vista_obra(cur, id_proyecto)


def guardar_respuestas(cur, id_proyecto: str, email: str, version: int, respuestas: dict) -> dict:
    """Guarda respuestas del borrador. Sólo toca los criterios enviados: lo que otro usuario respondió en
    otros criterios se conserva."""
    obra(cur, id_proyecto)
    p = _existente(cur, id_proyecto, version)
    _en_borrador(p)
    pl = _plantilla_por_id(cur, p["plantilla_id"])
    nuevas, errores = aplicar_respuestas(pl["contenido"], p["respuestas"], respuestas)
    if errores:
        raise ErrorProtocolo(400, errores[0])
    _en_catalogo(cur, D.figuras_de_respuestas(criterios_de(pl["contenido"]), nuevas))   # las de «Especial»
    cur.execute("UPDATE protocolos SET respuestas = %s::jsonb, guardado_por = %s, guardado_el = NOW() WHERE id = %s",
                (json.dumps(nuevas), email, p["id"]))
    return vista_obra(cur, id_proyecto, version)


_SQL_ESTADO = {
    "revisado": "UPDATE protocolos SET estado = 'revisado', revisado_por = %s, revisado_el = NOW() WHERE id = %s",
    "cerrado": "UPDATE protocolos SET estado = 'cerrado', cerrado_por = %s, cerrado_el = NOW() WHERE id = %s",
    "borrador": "UPDATE protocolos SET estado = 'borrador', revisado_por = NULL, revisado_el = NULL WHERE id = %s",
}


def cambiar_estado(cur, id_proyecto: str, email: str, version: int, estado: str) -> tuple:
    """borrador → revisado (con el cliente) → cerrado; de revisado se puede volver a borrador. Queda quién y
    cuándo. Cerrado no vuelve atrás: se abre una versión nueva. Devuelve (vista, estado anterior)."""
    obra(cur, id_proyecto)
    p = _existente(cur, id_proyecto, version)
    if (p["estado"], estado) not in TRANSICIONES:
        raise ErrorProtocolo(409, "Ese cambio de estado no corresponde: el protocolo está "
                             + ("revisado con el cliente." if p["estado"] == "revisado" else f"{p['estado']}."))
    faltan = D.faltan_obligatorios(_plantilla_por_id(cur, p["plantilla_id"])["contenido"], p["respuestas"]) \
        if estado != "borrador" else []
    if faltan:
        raise ErrorProtocolo(409, f"Falta responder «{faltan[0]}»" + (f" y {len(faltan) - 1} obligatorios más" if len(faltan) > 1
                                                                       else "") + ": es obligatorio.")
    cur.execute(_SQL_ESTADO[estado], (p["id"],) if estado == "borrador" else (email, p["id"]))
    return vista_obra(cur, id_proyecto, version), p["estado"]


def nueva_version(cur, id_proyecto: str, email: str) -> tuple:
    """Desde un protocolo cerrado: versión siguiente, en borrador, con la plantilla vigente y las respuestas
    de la anterior que sigan valiendo. Devuelve (vista, versión nueva, respuestas perdidas)."""
    obra(cur, id_proyecto)
    ultima = _existente(cur, id_proyecto)
    if ultima["estado"] != "cerrado":
        raise ErrorProtocolo(409, "La última versión no está cerrada.")
    pl = plantilla(cur, "vigente") or _plantilla_por_id(cur, ultima["plantilla_id"])
    respuestas, perdidas = heredar_respuestas(pl["contenido"], ultima["respuestas"])
    version = ultima["version"] + 1
    cur.execute("""INSERT INTO protocolos (id_proyecto, version, estado, plantilla_id, respuestas, creado_por)
                   VALUES (%s, %s, 'borrador', %s, %s::jsonb, %s)
                   ON CONFLICT (id_proyecto, version) DO NOTHING""",
                (id_proyecto, version, pl["id"], json.dumps(respuestas), email))
    return vista_obra(cur, id_proyecto), version, perdidas


def actualizar_plantilla(cur, id_proyecto: str, email: str) -> tuple:
    """Pasa el borrador a la plantilla vigente (se publicó una después de abrirlo). Conserva las respuestas
    que sigan valiendo. Devuelve (vista, versión del protocolo, versión de la plantilla, perdidas)."""
    obra(cur, id_proyecto)
    p = _existente(cur, id_proyecto)
    vigente = plantilla(cur, "vigente")
    if not vigente:
        raise ErrorProtocolo(404, "No hay base publicada.")
    _en_borrador(p)
    respuestas, perdidas = heredar_respuestas(vigente["contenido"], p["respuestas"])
    cur.execute("""UPDATE protocolos SET plantilla_id = %s, respuestas = %s::jsonb, guardado_por = %s, guardado_el = NOW()
                    WHERE id = %s""", (vigente["id"], json.dumps(respuestas), email, p["id"]))
    return vista_obra(cur, id_proyecto), p["version"], vigente["version"], perdidas


def vigente_de_obra(cur, id_proyecto: str, en_curso: bool) -> dict:
    """Los criterios ACORDADOS de la obra, en una lista plana: la última versión cerrada del protocolo. Con
    `en_curso`, la última versión en el estado que esté (para probar antes de cerrar). Es la lectura que
    usará ArmaScanner (programa fila 8.5)."""
    o = obra(cur, id_proyecto)
    cur.execute("SELECT version, estado, plantilla_id, respuestas, cerrado_el FROM protocolos "
                "WHERE id_proyecto = %s ORDER BY version DESC", (id_proyecto,))
    filas = cur.fetchall()
    elegida = next((f for f in filas if en_curso or f[1] == "cerrado"), None)
    if not elegida:
        return {"obra": o, "protocolo": None, "criterios": [],
                "en_curso": {"version": filas[0][0], "estado": filas[0][1]} if filas else None}
    contenido = _plantilla_por_id(cur, elegida[2])["contenido"]
    return {"obra": o, "protocolo": {"version": elegida[0], "estado": elegida[1], "cerrado_el": _cuando(elegida[4])},
            "criterios": criterios_vigentes(contenido, elegida[3] or {}), "en_curso": None}


# ══════ PDF y correo (7-dic, programa fila 8.4) ══════

DATOS_DE_LA_OBRA = "Datos de la obra"
ESTADO_EN_TEXTO = {"borrador": "Borrador", "revisado": "Revisado con el cliente", "cerrado": "Cerrado"}
MAX_DESTINATARIOS = 10
_CORREO = re.compile(r"[^@\s,;<>\"']+@[^@\s,;<>\"']+\.[A-Za-z]{2,}")


def partes_del_protocolo(contenido) -> list:
    """Las secciones como se leen, en pantalla y en el PDF: «Datos de la obra» primero (con la sección de la base
    que se llame así, si la tiene) y después las demás, en su orden. La primera lleva `sistema`: va con lo que
    ArmaHub y aSa ya saben de la obra. Lo mismo que protocolo.js (partesDe)."""
    secs = (contenido or {}).get("secciones", [])
    junta = bool(secs) and slug(secs[0].get("titulo")) == slug(DATOS_DE_LA_OBRA)
    return ([{"titulo": DATOS_DE_LA_OBRA, "criterios": secs[0]["criterios"] if junta else [], "sistema": True}]
            + [{"titulo": s["titulo"], "criterios": s["criterios"], "sistema": False} for s in secs[1 if junta else 0:]])


_CORTOS = ("texto", "numero", "si_no", "fecha")
_LADOS = {"texto": "izquierda", "numero": "derecha"}


def _sin_tildes(t) -> str:
    t = unicodedata.normalize("NFD", str(t or ""))
    return "".join(ch for ch in t if not unicodedata.combining(ch)).lower().strip()


def es_campo(c: dict) -> bool:
    """Un dato corto de «Datos de la obra» (texto, número, sí / no, fecha, pocas opciones), sin croquis ni figura."""
    if c.get("croquis") or c.get("figura"):
        return False
    opciones = c.get("opciones") or []
    if c["tipo"] in TIPOS_CON_OPCIONES:
        return not any(o.get("croquis") or o.get("figura") for o in opciones) and len("".join(o["texto"] for o in opciones)) <= 40
    return c["tipo"] in _CORTOS


def _complemento(anterior: dict, c: dict) -> str:
    """Lo que sigue a «<texto del anterior>:», con mayúscula; vacío si no lo completa."""
    base, t = _sin_tildes(anterior["texto"]), _sin_tildes(c["texto"])
    if not base or not t.startswith(base + ":"):
        return ""
    resto = re.sub(r"^\s*:\s*", "", c["texto"].strip()[len(anterior["texto"].strip()):])
    return resto[:1].upper() + resto[1:]


def _filas_del_acta(criterios) -> list:
    """Los criterios en filas [(criterio, rótulo)], o dos si el segundo completa al primero."""
    filas = []
    for c in criterios or []:
        anterior = filas[-1][0][0] if filas and len(filas[-1]) == 1 else None
        resto = _complemento(anterior, c) if anterior and es_campo(anterior) and es_campo(c) else ""
        if resto:
            filas[-1].append((c, resto))
        else:
            filas.append([(c, c["texto"])])
    return filas


def acta_de_la_obra(criterios) -> dict:
    """«Datos de la obra» como el acta del Excel (8-dic): {izquierda, derecha, abajo}, cada uno una lista de filas
    [(criterio, rótulo)]. Los textos a la izquierda, los números a la derecha y debajo lo demás, cada campo con su
    complemento al lado (el criterio que repite el texto del anterior seguido de dos puntos: «Ciclos constructivos
    torre: fecha de entrega», rotulado «Fecha de entrega»). Nada por clave. Lo mismo que formulario.js."""
    out = {"izquierda": [], "derecha": [], "abajo": []}
    for fila in _filas_del_acta(criterios):
        solo = len(fila) == 1 and es_campo(fila[0][0])
        out[(_LADOS.get(fila[0][0]["tipo"]) if solo else None) or "abajo"].append(fila)
    return out


def destinatarios(texto) -> list:
    """Los correos de «Para» (separados por coma, punto y coma o espacio), sin repetir y en minúsculas. Uno que
    no es un correo se rechaza diciendo cuál."""
    partes = [x for x in re.split(r"[,;\s]+", str(texto or "")) if x]
    malos = [x for x in partes if not _CORREO.fullmatch(x)]
    if malos:
        raise ErrorProtocolo(400, "No es un correo: " + ", ".join(malos[:3]) + ".")
    out = list(dict.fromkeys(x.lower() for x in partes))
    if not out:
        raise ErrorProtocolo(400, "Falta a quién enviarlo.")
    if len(out) > MAX_DESTINATARIOS:
        raise ErrorProtocolo(400, f"A lo más {MAX_DESTINATARIOS} destinatarios por envío.")
    return out


def asunto_envio(vista: dict) -> str:
    return f"Protocolo de cubicación · {vista['obra']['nombre']} · versión {vista['protocolo']['version']}"


def html_envio(vista: dict, mensaje: str, quien: str) -> str:
    """El correo que lleva el PDF: la obra, el mensaje de quien lo manda (escapado, con sus saltos de línea) y
    qué versión va adjunta. Los colores son los tokens de Armacero."""
    import html
    o, p = vista["obra"], vista["protocolo"]
    linea = " · ".join(x for x in (o.get("cliente"), ("aSa " + o["codigo"]) if o.get("codigo") else "") if x)
    obra = html.escape(" · ".join(x for x in (o["nombre"], linea) if x))
    texto = html.escape(str(mensaje or "").strip()).replace("\n", "<br>")
    parrafo = "<p style='margin:0 0 12px'>%s</p>" % texto if texto else ""
    return ("<div style=\"font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;font-size:14px;color:#292D32;"
            "max-width:620px\"><h2 style='color:#104F9E;margin:0 0 4px;font-size:18px'>Protocolo de cubicación</h2>"
            f"<p style='margin:0 0 14px;color:#687582'>{obra}</p>{parrafo}"
            f"<p style='margin:0 0 8px'>Se adjunta el protocolo de cubicación de la obra, versión {p['version']} "
            f"({ESTADO_EN_TEXTO[p['estado']].lower()}), en PDF.</p>"
            f"<p style='margin-top:18px;font-size:12px;color:#687582'>Enviado por {html.escape(quien)} desde ArmaHub · "
            "Armacero</p></div>")


def para_enviar(cur, id_proyecto: str, version: int, email: str) -> tuple:
    """La versión que va en el PDF (la pedida o la última) y el nombre de quien la manda."""
    vista = vista_obra(cur, id_proyecto, version)
    if not vista["protocolo"]:
        raise ErrorProtocolo(404, "La obra no tiene protocolo.")
    return vista, _nombres(cur, [email]).get(email, email)


def envios(cur, id_proyecto: str) -> list:
    """El registro de envíos de la obra, el último primero: cuándo, qué versión (y su estado), a quién y quién."""
    cur.execute("SELECT version, estado, para, enviado_por, enviado_el FROM protocolo_envios WHERE id_proyecto = %s "
                "ORDER BY id DESC", (id_proyecto,))
    filas = cur.fetchall()
    nombres = _nombres(cur, [f[3] for f in filas])
    return [{"cuando": _cuando(f[4]), "version": f[0], "estado": f[1], "para": f[2], "por": nombres.get(f[3], f[3] or "")}
            for f in filas]


def registrar_envio(cur, id_proyecto: str, p: dict, para: list, asunto: str, email: str) -> list:
    """Anota un correo enviado (quién, a quién, cuándo, qué versión) y devuelve el registro de la obra."""
    cur.execute("""INSERT INTO protocolo_envios (id_proyecto, version, estado, para, asunto, enviado_por, enviado_el)
                   VALUES (%s, %s, %s, %s, %s, %s, NOW())""",
                (id_proyecto, p["version"], p["estado"], ", ".join(para), asunto, email))
    return envios(cur, id_proyecto)
