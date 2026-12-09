# -*- coding: utf-8 -*-
"""PROTOCOLO DE CUBICACIÓN (3-dic, programa filas 8.1 y 8.2; escrito el 21-nov en la rama `protocolo`).

Sin base de datos: (1) las reglas puras de armahub/protocolo.py; (2) la carga inicial, que es
el Excel «Protocolo 2025» pasado a datos; (3) las rutas enteras (protocolo_api.py) contra una
base simulada que lee cada sentencia (columnas, marcadores y parámetros en su orden) y guarda en
memoria; (4) el PDF, el correo y el registro de envíos (7-dic, programa fila 8.4); (5) el cableado en la
caluga Obras (pestaña Protocolos: la lista, cada protocolo en formato Cursos y la base, antes «Plantilla»; modo
reunión; usuario 7-dic).

Correr con: python tests/test_protocolo.py
"""
import datetime
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("DATABASE_URL", "postgresql://x:x@localhost/x")
os.environ.setdefault("JWT_SECRET", "test-local-secret-que-no-vale-en-produccion")
if hasattr(sys.stdout, "reconfigure"):   # la consola de Windows no sabe escribir «→»
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from fastapi import HTTPException  # noqa: E402

from armahub import protocolo as P  # noqa: E402
from armahub import protocolo_api as API  # noqa: E402

fallos = 0


def check(nombre, cond, detalle=""):
    global fallos
    print(("  OK  " if cond else "  XX  ") + nombre + (("  -- " + str(detalle)[:200]) if not cond else ""))
    if not cond:
        fallos += 1


def codigo(f, *a, **k):
    """El código HTTP con que una ruta rechaza (0 si no rechaza)."""
    try:
        f(*a, **k)
    except HTTPException as e:
        return e.status_code
    return 0


# ───────────────────────── 1. Reglas ─────────────────────────
print("TEST: plantilla (lo que manda la pestaña Plantilla)")
check("identificador estable: sin tildes, con guion bajo", P.slug("Mallas horizontales: muro simple") == "mallas_horizontales_muro_simple")
usados = set()
check("no repite identificadores", [P.slug("Tipo", usados), P.slug("Tipo", usados), P.slug("tipo", usados)] == ["tipo", "tipo_2", "tipo_3"])
check("un texto sin letras igual recibe identificador", P.slug("φ") == "item")

CRUDA = {"nombre": "  Protocolo   2025 ", "campo_raro": 1, "secciones": [
    {"titulo": "Muros", "criterios": [
        {"clave": "mh", "texto": "MH muro simple", "tipo": "opcion", "unidad": "cm", "croquis_url": "http://x",
         "opciones": [{"id": "tipo_1", "texto": "Tipo 1", "croquis": "protocolo/croquis/a.png", "croquis_url": "http://x"},
                      {"id": "", "texto": "Tipo 2", "croquis": "reclamos/registro/1/foto.png"}]},
        {"clave": "", "texto": "Empalme de  mallas", "tipo": "numero", "unidad": "cm"},
        {"clave": "", "texto": "Empalme de mallas", "tipo": "si_no"},
        {"clave": "trabas", "texto": "Trabas", "tipo": "tabla",
         "columnas": [{"id": "", "titulo": "Espesor", "unidad": "cm"}, {"id": "", "titulo": "φ"}, {"id": "", "titulo": "α"}],
         "filas": ["Losas", "Losas", " ", "Vigas"]},
        {"clave": "elementos", "texto": "Elementos", "tipo": "opciones",
         "opciones": [{"texto": "Piscina"}, {"texto": "PEAS"}, {"texto": "Otros"}]},
        {"clave": "notas", "texto": "Notas", "tipo": "texto"},
    ]}]}
L, errores = P.normalizar_plantilla(CRUDA)
C = P.criterios_de(L)
check("plantilla válida: sin errores", errores == [], errores)
check("sólo quedan los campos conocidos", "campo_raro" not in L and "croquis_url" not in C["mh"] and "croquis_url" not in C["mh"]["opciones"][0])
check("el nombre queda limpio", L["nombre"] == "Protocolo 2025")
check("la clave existente no cambia; la nueva sale del texto y no se repite",
      list(C) == ["mh", "empalme_de_mallas", "empalme_de_mallas_2", "trabas", "elementos", "notas"], list(C))
check("la opción nueva recibe id; la existente lo conserva", [o["id"] for o in C["mh"]["opciones"]] == ["tipo_1", "tipo_2"])
check("un croquis sólo puede vivir en la carpeta de croquis",
      C["mh"]["opciones"][0]["croquis"] == "protocolo/croquis/a.png" and C["mh"]["opciones"][1]["croquis"] == "")
check("clave de croquis: ni rutas raras ni salir de la carpeta",
      P.clave_croquis("protocolo/croquis/../x.png") == "" and P.clave_croquis("protocolo/croquis/inicial/mh__tipo_1.png") != ""
      and P.clave_croquis(None) == "")
check("la unidad es sólo del número", C["mh"]["unidad"] == "" and C["empalme_de_mallas"]["unidad"] == "cm")
check("columnas con id propio aunque el título no tenga letras latinas",
      [k["id"] for k in C["trabas"]["columnas"]] == ["espesor", "item", "item_2"], C["trabas"]["columnas"])
check("filas fijas: sin vacías ni repetidas", C["trabas"]["filas"] == ["Losas", "Vigas"])
check("normalizar dos veces da lo mismo (guardar no altera lo guardado)", P.normalizar_plantilla(L) == (L, []))
F, e = P.normalizar_plantilla({"secciones": [{"titulo": "Muros", "criterios": [
    {"clave": "trabas", "texto": "Trabas", "tipo": "texto", "figura": " 103b "},
    {"clave": "mh", "texto": "MH", "tipo": "opcion", "opciones": [{"id": "t1", "texto": "Tipo 1", "figura": "104B"},
                                                                  {"id": "t2", "texto": "Tipo 2"}]}]}]})
CF = P.criterios_de(F)
check("figura (7-dic): opcional, en el criterio y en cada opción, en mayúsculas",
      e == [] and CF["trabas"]["figura"] == "103B" and [o["figura"] for o in CF["mh"]["opciones"]] == ["104B", ""]
      and P.figuras_de(F) == ["103B", "104B"], (e, CF))
check("la figura que no estaba queda vacía: los protocolos que ya existen se leen igual",
      P.criterios_de(L)["mh"]["figura"] == "" and P.figuras_de(L) == [])
_, e = P.normalizar_plantilla({"secciones": [{"titulo": "A", "criterios": [
    {"texto": "X", "tipo": "texto", "figura": "103A~1"}, {"texto": "Y", "tipo": "texto", "figura": "dos palabras"}]}]})
check("un código de figura raro no se guarda (ni la marca «~» de las retiradas del catálogo)",
      len(e) == 2 and all("no es un código de figura" in x for x in e) and P.codigo_figura("103a") == "103A"
      and P.codigo_figura("<svg>") == "", e)

_, e = P.normalizar_plantilla({"secciones": [{"titulo": "", "criterios": [
    {"texto": "", "tipo": "opcion", "opciones": [{"texto": "Única"}, {"texto": ""}]},
    {"texto": "Tabla", "tipo": "tabla"}, {"texto": "Raro", "tipo": "hora"}]}]})
check("dice qué falta: título, texto, opciones, columnas, tipo",
      len(e) == 6 and "falta el título" in e[0] and any("al menos dos opciones" in x for x in e)
      and any("al menos una columna" in x for x in e) and any("tipo de respuesta desconocido" in x for x in e), e)
check("plantilla sin criterios: no se guarda", P.normalizar_plantilla({"secciones": [{"titulo": "A", "criterios": []}]})[1] != [])
check("lo que no es una plantilla: error, no excepción", P.normalizar_plantilla(None)[1] != [] and P.normalizar_plantilla({"secciones": "x"})[1] != [])

print("\nTEST: respuestas")
n = P.leer_numero
check("número a la chilena", (n("1.250,5"), n("15.000"), n("12,5"), n("12.5"), n("0.125"), n("1.250.000"), n(" 7 "), n(8), n(2.50))
      == (1250.5, 15000, 12.5, 12.5, 0.125, 1250000, 7, 8, 2.5))
check("número vacío = sin responder", n("") is None and n("   ") is None)
for malo in ("doce", "1,2,3", True, float("inf")):
    try:
        n(malo)
        check("no es número: %r" % (malo,), False)
    except (ValueError, TypeError):
        pass
lv = P.limpiar_valor
check("una opción: sólo las de la plantilla", lv(C["mh"], "tipo_2") == ("tipo_2", None) and lv(C["mh"], "tipo_9")[1] and lv(C["mh"], ["tipo_1"])[1])
check("varias opciones: en el orden de la plantilla, sin repetir",
      lv(C["elementos"], ["otros", "piscina", "piscina"]) == (["piscina", "otros"], None) and lv(C["elementos"], ["x"])[1]
      and lv(C["elementos"], []) == (None, None))
check("sí / no", lv(C["empalme_de_mallas_2"], "si") == ("si", None) and lv(C["empalme_de_mallas_2"], "quizás")[1])
check("número", lv(C["empalme_de_mallas"], "60,5") == (60.5, None) and lv(C["empalme_de_mallas"], "sesenta")[1])
check("texto: sin espacios de sobra; vacío = sin responder", lv(C["notas"], "  hola\nchao ") == ("hola\nchao", None) and lv(C["notas"], "  ") == (None, None))
FECHA = {"clave": "entrega", "texto": "Entrega", "tipo": "fecha"}
check("fecha (8-dic): AAAA-MM-DD, la del control del navegador; se lee 15-03-2027",
      lv(FECHA, "2027-03-15") == ("2027-03-15", None) and lv(FECHA, "") == (None, None) and lv(FECHA, "15 de marzo")[1]
      and lv(FECHA, "2027-02-30")[1] and P.valor_en_texto(FECHA, "2027-03-15") == "15-03-2027"
      and P.normalizar_plantilla({"secciones": [{"titulo": "A", "criterios": [FECHA]}]})[1] == [])
LIBRE = dict(C["trabas"], filas=[])
check("tabla libre: celdas conocidas, sin filas vacías",
      lv(LIBRE, [{"espesor": " 15 ", "item": "8", "otra": "x"}, {}, {"espesor": ""}, "basura"]) == ([{"espesor": "15", "item": "8"}], None))
check("tabla con filas fijas: una por nombre, en el orden de la plantilla, sin filas ajenas",
      lv(C["trabas"], [{"_fila": "Vigas", "espesor": "3"}, {"_fila": "Losas", "espesor": "2"}, {"_fila": "Otra", "espesor": "9"},
                       {"_fila": "Losas", "espesor": "7"}, {"_fila": "Vigas"}])
      == ([{"espesor": "2", "_fila": "Losas"}, {"espesor": "3", "_fila": "Vigas"}], None))
check("tabla: sin nada escrito = sin responder", lv(C["trabas"], [{"_fila": "Losas"}]) == (None, None) and lv(C["trabas"], "x")[1])

R0 = {"mh": {"valor": "tipo_1", "obs": ""}, "notas": {"valor": "a", "obs": "b"}, "borrado_de_la_plantilla": {"valor": 1, "obs": ""}}
R1, e = P.aplicar_respuestas(L, R0, {"empalme_de_mallas": {"valor": "60"}, "notas": {"obs": ""}, "mh": {"obs": "Lo pide la ITO"}})
check("guardar sólo toca lo enviado: el valor sin la observación y la observación sin el valor",
      e == [] and R1["mh"] == {"valor": "tipo_1", "obs": "Lo pide la ITO"} and R1["notas"] == {"valor": "a", "obs": ""}
      and R1["empalme_de_mallas"] == {"valor": 60, "obs": ""}, R1)
check("lo que no se envió se conserva y lo que no es de la plantilla se va", set(R1) == {"mh", "notas", "empalme_de_mallas"})
R2, e = P.aplicar_respuestas(L, R1, {"notas": {"valor": ""}, "mh": {"valor": None, "obs": ""}})
check("sin valor ni observación, el criterio deja de estar respondido", e == [] and set(R2) == {"empalme_de_mallas"}, R2)
R3, e = P.aplicar_respuestas(L, R1, {"mh": {"valor": "tipo_9"}, "inventado": {"valor": 1}, "empalme_de_mallas": {"valor": "x"}})
check("un valor imposible se rechaza y dice en qué criterio",
      len(e) == 3 and "MH muro simple" in e[0] and "Criterio desconocido" in e[1] and R3["mh"]["valor"] == "tipo_1", e)

a = P.avance(L, R1)
check("avance: respondidos, pendientes y con observación", a == {"total": 6, "respondidos": 3, "pendientes": 3, "observaciones": 1,
                                                                   "obligatorios_faltan": 0}, a)
check("avance sin respuestas ni plantilla", P.avance(L, None)["respondidos"] == 0 and P.avance(None, {})["total"] == 0)

NUEVA, _ = P.normalizar_plantilla({"secciones": [{"titulo": "Muros", "criterios": [
    {"clave": "mh", "texto": "MH", "tipo": "opcion", "opciones": [{"id": "tipo_2", "texto": "Tipo 2"}, {"id": "tipo_3", "texto": "Tipo 3"}]},
    {"clave": "notas", "texto": "Notas", "tipo": "texto"},
    {"clave": "empalme_de_mallas", "texto": "Empalme", "tipo": "si_no"}]}]})
H, perdidas = P.heredar_respuestas(NUEVA, {"mh": {"valor": "tipo_1", "obs": "Lo pide la ITO"}, "notas": {"valor": "a", "obs": ""},
                                           "empalme_de_mallas": {"valor": 60, "obs": ""}, "trabas": {"valor": [{"espesor": "1"}], "obs": ""}})
check("versión nueva: hereda lo que sigue valiendo; la observación sobrevive a su opción",
      H == {"mh": {"valor": None, "obs": "Lo pide la ITO"}, "notas": {"valor": "a", "obs": ""}} and perdidas == 3, (H, perdidas))

print("\nTEST: estados y permisos")
check("camino: borrador → revisado → cerrado, y de revisado se vuelve a borrador",
      P.TRANSICIONES == {("borrador", "revisado"), ("revisado", "borrador"), ("revisado", "cerrado")})
check("cerrado no vuelve atrás y de borrador no se salta a cerrado",
      not any(de == "cerrado" for de, _ in P.TRANSICIONES) and ("borrador", "cerrado") not in P.TRANSICIONES)
check("ven y editan todos los usuarios internos, sin filtrar por rol de oficio (usuario 3-dic)",
      all(P.es_interno(r) for r in ("admin", "admin_calidad", "jefe_servicio", "miembro", "usc", "cubicador", "externo")))
check("el cliente no (todavía), ni una sesión sin rol", not P.es_interno("cliente") and not P.es_interno("") and not P.es_interno(None))

print("\nTEST: lo que lee ArmaScanner")
V = P.criterios_vigentes(L, {"mh": {"valor": "tipo_2", "obs": "x"}, "empalme_de_mallas": {"valor": 60.5, "obs": ""},
                             "empalme_de_mallas_2": {"valor": "no", "obs": ""}, "elementos": {"valor": ["piscina", "otros"], "obs": ""},
                             "trabas": {"valor": [{"_fila": "Losas", "espesor": "2"}], "obs": ""}})
porc = {c["clave"]: c for c in V}
check("lista plana, todos los criterios, en el orden de la plantilla", [c["clave"] for c in V] == list(C) and V[0]["seccion"] == "Muros")
check("cada valor también en texto", (porc["mh"]["valor"], porc["mh"]["valor_texto"], porc["mh"]["observacion"]) == ("tipo_2", "Tipo 2", "x")
      and porc["empalme_de_mallas"]["valor_texto"] == "60,5 cm" and porc["empalme_de_mallas_2"]["valor_texto"] == "No"
      and porc["elementos"]["valor_texto"] == "Piscina, Otros" and porc["trabas"]["valor_texto"] == "Losas: Espesor 2"
      and porc["notas"]["valor"] is None and porc["notas"]["valor_texto"] == "", porc)

print("\nTEST: croquis")
check("el tipo se lee del archivo, no del nombre",
      P.tipo_de_imagen(b"\x89PNG\r\n\x1a\n....") == "image/png" and P.tipo_de_imagen(b"\xff\xd8\xff\xe0..") == "image/jpeg"
      and P.tipo_de_imagen(b"RIFF\x00\x00\x00\x00WEBPVP8 ") == "image/webp" and P.tipo_de_imagen(b"<svg onload=alert(1)>") is None)
U = P.con_urls(L, lambda k: "https://r2/" + k)
check("las direcciones de lectura van en una copia, junto a cada croquis",
      P.criterios_de(U)["mh"]["opciones"][0]["croquis_url"] == "https://r2/protocolo/croquis/a.png"
      and P.criterios_de(U)["mh"]["opciones"][1]["croquis_url"] == "" and "croquis_url" not in C["mh"]["opciones"][0])

# ───────────────────────── 2. Carga inicial ─────────────────────────
print("\nTEST: carga inicial (el Excel «Protocolo 2025» como datos)")
subidos = {}
INI = P.plantilla_inicial(lambda clave, contenido, tipo: subidos.__setitem__(clave, (len(contenido), tipo)))
LI, errores = P.normalizar_plantilla(INI)
CI = P.criterios_de(LI)
check("es una plantilla válida tal como viene", errores == [], errores)
check("6 secciones y 48 criterios, con clave única",
      [s["titulo"] for s in LI["secciones"]] == ["Datos de la obra", "Losas", "Muros", "Lista de chequeo", "Notas", "Firmas"]
      and len(CI) == 48 and sum(len(s["criterios"]) for s in LI["secciones"]) == 48, len(CI))
check("las claves del archivo se conservan (son las que leerá ArmaScanner)",
      [c["clave"] for s in INI["secciones"] for c in s["criterios"]] == list(CI))
check("los 8 detalles de muro: 26 opciones, cada una con su croquis",
      sum(len(c["opciones"]) for c in CI.values() if c["opciones"] and c["opciones"][0]["croquis"]) == 26
      and [len(CI[k]["opciones"]) for k in ("mh_muro_simple", "mh_encuentro_l", "mh_encuentro_t", "mv_remate_superior",
                                              "mv_remate_inferior_perimetral", "mv_remate_inferior_interior",
                                              "muro_espesor_concentrico", "muro_espesor_excentrico")] == [2, 4, 4, 4, 3, 3, 3, 3])
check("28 croquis subidos (26 opciones + trabas + soportes), todos PNG y en su carpeta",
      len(subidos) == 28 and len(P.claves_de_croquis(LI)) == 28 and set(P.claves_de_croquis(LI)) == set(subidos)
      and all(k.startswith("protocolo/croquis/inicial/") and t == "image/png" and n > 500 for k, (n, t) in subidos.items()))
check("la lista de chequeo son las 15 líneas del Excel", len(LI["secciones"][3]["criterios"]) == 15)
check("tablas: trabas, soportes y recubrimientos (con sus 6 elementos fijos)",
      [c["clave"] for c in CI.values() if c["tipo"] == "tabla"] == ["trabas_muro", "soportes_losa", "recubrimientos"]
      and len(CI["recubrimientos"]["filas"]) == 6 and [k["id"] for k in CI["trabas_muro"]["columnas"]] == ["espesor", "diametro", "alfa", "beta", "b"])
check("ningún tipo fuera de los de la base", {c["tipo"] for c in CI.values()} <= set(P.TIPOS))
FUENTE = open(os.path.join(ROOT, "armahub", "protocolo.py"), encoding="utf-8").read()
check("nada del contenido vive en el código: ni criterios ni opciones del Excel en protocolo.py",
      not any(t in FUENTE for t in ("Mallas horizontales", "Remates", "Trabas de muro", "In situ", "Tipo 1", "mh_muro_simple")))

print("\nTEST: destinatarios y secciones como se leen (PDF y pantalla)")
check("destinatarios: coma, punto y coma o espacio; sin repetir y en minúsculas",
      P.destinatarios(" Ana@Cliente.cl; jose@obra.cl,ana@cliente.cl  otro@x.com ") == ["ana@cliente.cl", "jose@obra.cl", "otro@x.com"])
for malo, dice in (("ana@cliente", "ana@cliente"), ("", "Falta"), ("a@b.cl, <c@d.cl>", "<c@d.cl>"),
                   (",".join("u%d@x.cl" % i for i in range(11)), "A lo más 10")):
    try:
        P.destinatarios(malo)
        rechazo = None
    except P.ErrorProtocolo as e:
        rechazo = e
    check("destinatarios: «%s» se rechaza y dice por qué" % malo[:30], rechazo is not None and rechazo.codigo == 400 and dice in str(rechazo),
          rechazo)
PARTES = P.partes_del_protocolo({"secciones": [{"titulo": "DATOS DE LA OBRA", "criterios": [{"clave": "a"}]},
                                               {"titulo": "Muros", "criterios": [{"clave": "b"}]}]})
check("«Datos de la obra» primero, junto con la sección de la base que se llama así (como protocolo.js)",
      [(x["titulo"], [c["clave"] for c in x["criterios"]], x["sistema"]) for x in PARTES]
      == [("Datos de la obra", ["a"], True), ("Muros", ["b"], False)], PARTES)
PARTES = P.partes_del_protocolo({"secciones": [{"titulo": "Muros", "criterios": [{"clave": "b"}]}]})
check("si la base no la tiene, «Datos de la obra» va sólo con lo del sistema",
      [(x["titulo"], len(x["criterios"]), x["sistema"]) for x in PARTES] == [("Datos de la obra", 0, True), ("Muros", 1, False)])


def lados(criterios):
    a = P.acta_de_la_obra(criterios)
    return {k: [[(c["clave"], rotulo) for c, rotulo in fila] for fila in v] for k, v in a.items()}


DATOS = LI["secciones"][0]["criterios"]
ACTA = lados(DATOS)
check("«Datos de la obra» como el acta del Excel (8-dic): los textos a la izquierda y las cifras a la derecha",
      [f[0][0] for f in ACTA["izquierda"]] == ["ubicacion", "administrador_obra", "profesional_terreno", "jefe_oficina_tecnica"]
      and [f[0][0] for f in ACTA["derecha"]] == ["subterraneos", "pisos_torre", "metros_construidos", "toneladas_proyectadas"], ACTA)
check("debajo, cada ciclo constructivo con su fecha de entrega al lado, rotulada «Fecha de entrega»",
      ACTA["abajo"] == [[("ciclos_subterraneo", "Ciclos constructivos subterráneo"), ("ciclos_subterraneo_entrega", "Fecha de entrega")],
                        [("ciclos_torre", "Ciclos constructivos torre"), ("ciclos_torre_entrega", "Fecha de entrega")]], ACTA["abajo"])
check("la base vigente (las fechas como texto) se ordena igual: la regla no mira la clave ni el tipo del complemento",
      lados([dict(c, tipo="texto") if c["clave"].endswith("_entrega") else c for c in DATOS]) == ACTA)
OTRA = lados([{"clave": "a", "texto": "Obra: nombre", "tipo": "texto"}, {"clave": "b", "texto": "Obra: cargo", "tipo": "texto"},
              {"clave": "c", "texto": "Plazo", "tipo": "numero"}, {"clave": "d", "texto": "Grúa", "tipo": "si_no"},
              {"clave": "e", "texto": "Trabas", "tipo": "texto", "croquis": "protocolo/croquis/t.png"},
              {"clave": "f", "texto": "Trabas: detalle", "tipo": "texto"}])
check("sin complemento cada uno va solo; un sí / no suelto y lo que lleva croquis, debajo (y lo que sigue a un croquis no se le pega)",
      OTRA == {"izquierda": [[("a", "Obra: nombre")], [("b", "Obra: cargo")], [("f", "Trabas: detalle")]],
               "derecha": [[("c", "Plazo")]], "abajo": [[("d", "Grúa")], [("e", "Trabas")]]}, OTRA)

# ───────────────────────── 3. Rutas contra una base simulada ─────────────────────────
AHORA = datetime.datetime(2026, 11, 21, 15, 30, tzinfo=datetime.timezone.utc)


class Base:
    """Tablas en memoria. Lee cada sentencia: columnas del INSERT y del UPDATE una a una con su
    marcador, y las condiciones del WHERE. Una sentencia que no entiende hace fallar la prueba."""

    def __init__(self):
        self.t = {"protocolo_plantillas": [], "protocolos": [], "protocolo_envios": [], "figuras_catalogo": [{"codigo": c} for c in ("102A", "103A", "103B")],
                  "tareas_programacion": [
            {"id_proyecto": "O1", "piso": "P10", "ciclo": "C2", "fecha_despacho": datetime.date(2027, 2, 1)},
            {"id_proyecto": "O1", "piso": "P2", "ciclo": "C1", "fecha_despacho": datetime.date(2027, 1, 20)},
            {"id_proyecto": "O1", "piso": "P2", "ciclo": "C1", "fecha_despacho": datetime.date(2027, 1, 12)},
            {"id_proyecto": "O1", "piso": "", "ciclo": "C3", "fecha_despacho": None}]}
        self.obras = [("O1", "Obra antigua", "2013160", "INGEVEC - EDIFICIO LOS LILENES", "INGEVEC S.A.", None, None),
                      ("O2", "Edificio Sin aSa", None, None, None, "Constructora Dos", "Empresa Dos")]
        self.asignados = [("O1", "cubi@x.cl", "cubicador"), ("O1", "usc@x.cl", "usc"), ("O2", "ext@x.cl", "externo")]
        self.usuarios = [("admin@x.cl", "Eugenio", "Zalazar"), ("cubi@x.cl", "Emilio", None)]
        self.filas, self.sentencias = [], []

    # psycopg
    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def fetchone(self):
        return self.filas[0] if self.filas else None

    def fetchall(self):
        return list(self.filas)

    def _valor(self, expr, params):
        expr = expr.strip()
        if expr.startswith("%s"):
            v = params.pop(0)
            return json.loads(v) if expr.endswith("::jsonb") else v
        if expr.upper() == "NOW()":
            return AHORA
        if expr.upper() == "NULL":
            return None
        if expr.startswith("'"):
            v = expr.split("'")[1]
            return json.loads(v) if expr.endswith("::jsonb") else v
        if expr.isdigit():
            return int(expr)
        raise AssertionError("expresión no simulada: " + expr)

    def _donde(self, tabla, donde, params):
        filas = list(self.t[tabla])
        for cond in [c for c in re.split(r"\s+AND\s+", donde or "") if c.strip()]:
            m = re.fullmatch(r"(\w+) = ANY\(%s\)", cond.strip())
            if m:
                lista = params.pop(0)
                filas = [f for f in filas if f[m.group(1)] in lista]
                continue
            col, expr = [x.strip() for x in cond.split("=", 1)]
            v = self._valor(expr, params)
            filas = [f for f in filas if f[col] == v]
        return filas

    def execute(self, sql, params=()):
        marcadores = len(re.findall(r"(?<!%)%s", sql))
        assert marcadores == len(params), "marcadores %d vs parámetros %d en: %s" % (marcadores, len(params), sql[:90])
        s, params = " ".join(sql.split()), list(params)
        self.sentencias.append(s)
        self.filas = []
        if "FROM users WHERE email = ANY(%s)" in s:
            lista = params.pop(0)
            self.filas = [u for u in self.usuarios if u[0] in lista]
        elif s.startswith("SELECT p.id_proyecto, p.nombre_proyecto, p.asa_job_id, ao.nombre, ao.cliente, co.nombre, p.empresa FROM proyectos p"):
            if s.endswith("WHERE p.id_proyecto = ANY(%s)"):
                lista = params.pop(0)
                self.filas = [o for o in self.obras if o[0] in lista]
            else:
                self.filas = [o for o in self.obras if not params or o[0] == params[0]]
                assert ("WHERE p.id_proyecto = %s" in s) == bool(params)
                params = []
        elif s.startswith("SELECT pu.rol FROM proyecto_usuarios pu JOIN users u ON u.id = pu.user_id WHERE pu.id_proyecto = %s AND u.email = %s"):
            self.filas = [(r,) for o, e, r in self.asignados if (o, e) == tuple(params)]
            params = []
        elif s.startswith("SELECT pu.id_proyecto FROM proyecto_usuarios pu JOIN users u ON u.id = pu.user_id WHERE u.email = %s"):
            email = params.pop(0)
            self.filas = [(o,) for o, e, r in self.asignados if e == email]
        elif s.startswith("SELECT COUNT(*) FROM protocolo_plantillas"):
            self.filas = [(len(self.t["protocolo_plantillas"]),)]
        elif s.startswith("SELECT COALESCE(MAX(version), 0) FROM protocolo_plantillas"):
            self.filas = [(max([f["version"] for f in self.t["protocolo_plantillas"]] or [0]),)]
        elif s.startswith("SELECT DISTINCT ON (id_proyecto) id_proyecto, version, estado, plantilla_id, respuestas, creado_el, "
                          "guardado_el, revisado_el, cerrado_el FROM protocolos ORDER BY id_proyecto, version DESC"):
            ultimos = {}
            for f in sorted(self.t["protocolos"], key=lambda f: f["version"]):
                ultimos[f["id_proyecto"]] = f
            self.filas = [(f["id_proyecto"], f["version"], f["estado"], f["plantilla_id"], f["respuestas"], f["creado_el"],
                           f["guardado_el"], f["revisado_el"], f["cerrado_el"]) for f in ultimos.values()]
        elif s.startswith("SELECT"):
            m = re.fullmatch(r"SELECT (.+?) FROM (\w+)(?: WHERE (.+?))?(?: ORDER BY (\w+)( DESC)?)?( LIMIT 1)?( FOR UPDATE)?", s)
            assert m, "consulta no simulada: " + s
            cols, tabla, donde, orden, desc, limite, _ = m.groups()
            filas = self._donde(tabla, donde, params)
            if orden:
                filas.sort(key=lambda f: f[orden], reverse=bool(desc))
            if limite:
                filas = filas[:1]
            self.filas = [tuple(json.loads(json.dumps(f[c.strip()])) if isinstance(f[c.strip()], (dict, list)) else f[c.strip()]
                                for c in cols.split(",")) for f in filas]
        elif s.startswith("INSERT INTO"):
            m = re.fullmatch(r"INSERT INTO (\w+) \((.+?)\) VALUES \((.+?)\)( ON CONFLICT \(id_proyecto, version\) DO NOTHING)?", s)
            assert m, "inserción no simulada: " + s
            tabla, cols, vals = m.group(1), [c.strip() for c in m.group(2).split(",")], m.group(3).split(",")
            assert len(cols) == len(vals), "columnas %d vs valores %d: %s" % (len(cols), len(vals), s[:90])
            base = ({"revision": 1, "guardada_por": None, "guardada_el": None, "publicada_por": None, "publicada_el": None}
                    if tabla == "protocolo_plantillas" else
                    {"guardado_por": None, "guardado_el": None, "revisado_por": None, "revisado_el": None, "cerrado_por": None,
                     "cerrado_el": None, "creado_el": AHORA})
            fila = dict(base, id=len(self.t[tabla]) + 1, **{c: self._valor(v, params) for c, v in zip(cols, vals)})
            if tabla == "protocolos" and any((f["id_proyecto"], f["version"]) == (fila["id_proyecto"], fila["version"]) for f in self.t[tabla]):
                assert m.group(4), "versión repetida sin ON CONFLICT"
                return
            if tabla == "protocolo_plantillas":
                assert not any(f["estado"] == fila["estado"] != "anterior" for f in self.t[tabla]), "dos plantillas " + fila["estado"]
            self.t[tabla].append(fila)
        elif s.startswith("UPDATE"):
            m = re.fullmatch(r"UPDATE (\w+) SET (.+?) WHERE (.+)", s)
            assert m, "actualización no simulada: " + s
            cambios = {}
            for par in m.group(2).split(","):
                col, expr = [x.strip() for x in par.split("=", 1)]
                cambios[col] = expr if expr == "revision + 1" else self._valor(expr, params)
            for f in self._donde(m.group(1), m.group(3), params):
                for col, v in cambios.items():
                    assert col in f, "columna desconocida: " + col
                    f[col] = f[col] + 1 if v == "revision + 1" else v
            if m.group(1) == "protocolo_plantillas":
                assert sum(1 for f in self.t["protocolo_plantillas"] if f["estado"] == "vigente") <= 1, "dos plantillas vigentes"
        elif s == "DELETE FROM protocolo_plantillas WHERE estado = 'borrador'":
            self.t["protocolo_plantillas"] = [f for f in self.t["protocolo_plantillas"] if f["estado"] != "borrador"]
        else:
            raise AssertionError("sentencia no simulada: " + s)
        assert not params, "sobran parámetros en: " + s[:90]


B = Base()
API.get_conn = lambda: B
bitacora = []
API.audit = lambda *a: bitacora.append(a)
API.storage.is_configured = lambda: True
API.storage.upload_file = lambda clave, contenido, tipo="": clave
API.storage.public_url = lambda clave: "https://r2.test/" + clave

ADMIN, CUBI, USC = {"email": "admin@x.cl", "role": "admin"}, {"email": "cubi@x.cl", "role": "miembro"}, {"email": "usc@x.cl", "role": "usc"}
EXT, OTRO, CLI = {"email": "ext@x.cl", "role": "externo"}, {"email": "otro@x.cl", "role": "miembro"}, {"email": "c@x.cl", "role": "cliente"}

print("\nTEST: plantilla en la base (administrador)")
r = API.leer_plantilla(admin=ADMIN)
check("sin plantilla: se ofrece la carga inicial", r == {"plantilla": None, "vigente": None, "hay_inicial": True,
                                                       "minimos": list(P.D.CASOS_MINIMOS)}, r)
check("sin plantilla publicada no se abre un protocolo", codigo(API.crear_protocolo, "O1", user=ADMIN) == 409)
r = API.cargar_plantilla_inicial(admin=ADMIN)
check("carga inicial: versión 1, vigente, con sus 48 criterios y sus croquis con dirección",
      r["ok"] and r["vigente"] == 1 and r["plantilla"]["estado"] == "vigente" and r["plantilla"]["version"] == 1
      and len(P.criterios_de(r["plantilla"]["contenido"])) == 48
      and P.criterios_de(r["plantilla"]["contenido"])["mh_muro_simple"]["opciones"][0]["croquis_url"].startswith("https://r2.test/protocolo/croquis/inicial/"))
check("queda quién y cuándo la publicó", r["plantilla"]["publicada"] == "21-11-2026 12:30 · Eugenio Zalazar", r["plantilla"]["publicada"])
check("la carga inicial es una sola vez", codigo(API.cargar_plantilla_inicial, admin=ADMIN) == 409)
check("publicar sin borrador: nada que publicar", codigo(API.publicar_plantilla, admin=ADMIN) == 409)

editada = json.loads(json.dumps(r["plantilla"]["contenido"]))
editada["secciones"][2]["criterios"][0]["opciones"].append({"id": "", "texto": "Tipo 3", "croquis": ""})
editada["secciones"][3]["criterios"].append({"clave": "", "texto": "Criterio nuevo", "tipo": "si_no"})
del editada["secciones"][0]["criterios"][0]   # sale «Ubicación»
r = API.guardar_plantilla(API.GuardarPlantilla(contenido=editada, revision=None), admin=ADMIN)
check("guardar sobre la vigente abre el borrador v2; la vigente sigue siendo la 1",
      r["plantilla"]["estado"] == "borrador" and r["plantilla"]["version"] == 2 and r["vigente"] == 1
      and [f["estado"] for f in B.t["protocolo_plantillas"]] == ["vigente", "borrador"])
check("el guardado no manda las direcciones de lectura a la base",
      "croquis_url" not in json.dumps(B.t["protocolo_plantillas"][1]["contenido"]))
rev = r["plantilla"]["revision"]
r = API.guardar_plantilla(API.GuardarPlantilla(contenido=r["plantilla"]["contenido"], revision=rev), admin=ADMIN)
check("guardar de nuevo: mismo borrador, revisión siguiente", r["plantilla"]["version"] == 2 and r["plantilla"]["revision"] == rev + 1
      and len(B.t["protocolo_plantillas"]) == 2)
check("guardar con una revisión vieja: no pisa el cambio del otro",
      codigo(API.guardar_plantilla, API.GuardarPlantilla(contenido=editada, revision=rev), admin=ADMIN) == 409)
check("una plantilla incompleta no se guarda, y dice por qué",
      codigo(API.guardar_plantilla, API.GuardarPlantilla(contenido={"secciones": [{"titulo": "", "criterios": []}]}), admin=ADMIN) == 400)
con_figura = json.loads(json.dumps(r["plantilla"]["contenido"]))
P.criterios_de(con_figura)["mh_muro_simple"]["opciones"][0]["figura"] = "999Z"
try:
    API.guardar_plantilla(API.GuardarPlantilla(contenido=con_figura, revision=rev + 1), admin=ADMIN)
    rechazo = None
except API.HTTPException as ex:
    rechazo = ex
check("una figura que no está en el Catálogo Armacero no se guarda, y dice cuál",
      rechazo is not None and rechazo.status_code == 400 and "999Z" in rechazo.detail and B.t["protocolo_plantillas"][1]["revision"] == rev + 1)
P.criterios_de(con_figura)["mh_muro_simple"]["opciones"][0]["figura"] = "103b"
P.criterios_de(con_figura)["trabas_muro"]["figura"] = "103B"
r = API.guardar_plantilla(API.GuardarPlantilla(contenido=con_figura, revision=rev + 1), admin=ADMIN)
CB = P.criterios_de(r["plantilla"]["contenido"])
check("con figuras del catálogo, se guarda (en mayúsculas) y vuelve a la pantalla",
      (CB["mh_muro_simple"]["opciones"][0]["figura"], CB["trabas_muro"]["figura"]) == ("103B", "103B"), CB["trabas_muro"])
P.criterios_de(con_figura)["mh_muro_simple"]["opciones"][0]["figura"] = ""
P.criterios_de(con_figura)["trabas_muro"]["figura"] = ""
API.guardar_plantilla(API.GuardarPlantilla(contenido=con_figura, revision=r["plantilla"]["revision"]), admin=ADMIN)

print("\nTEST: protocolo de la obra")
r = API.obras(user=USC)
check("estado por obra: sin protocolos, vacío; con plantilla publicada", r == {"obras": {}, "hay_plantilla": True}, r)
check("el cliente no ve las obras ni su protocolo",
      codigo(API.obras, user=CLI) == 403 and codigo(API.protocolo_de_obra, "O1", user=CLI) == 403
      and codigo(API.crear_protocolo, "O1", user=CLI) == 403)
v = API.protocolo_de_obra("O1", user=OTRO)
o = v["obra"]
check("obra sin protocolo: lo que el sistema ya sabe (aSa manda; si no, lo de ArmaHub) y se puede abrir",
      v["protocolo"] is None and v["versiones"] == [] and v["puede_editar"] and v["plantilla_vigente"] == 1
      and (o["nombre"], o["codigo"], o["cliente"]) == ("INGEVEC - EDIFICIO LOS LILENES", "2013160", "INGEVEC S.A."), v)
check("del programa: pisos sin repetir en orden natural; ciclos con su primer despacho",
      o["pisos"] == ["P2", "P10"] and o["ciclos"] == [{"ciclo": "C1", "despacho": "12-01-2027"},
                                                       {"ciclo": "C2", "despacho": "01-02-2027"},
                                                       {"ciclo": "C3", "despacho": ""}], o)
o2 = API.protocolo_de_obra("O2", user=USC)["obra"]
check("obra sin aSa: nombre de ArmaHub, sin código inventado, y sin programa", (o2["nombre"], o2["codigo"], o2["cliente"],
      o2["pisos"], o2["ciclos"]) == ("Edificio Sin aSa", "", "Constructora Dos", [], []), o2)
check("obra que no existe", codigo(API.protocolo_de_obra, "NO", user=ADMIN) == 404)
v = API.crear_protocolo("O1", user=CUBI)
p = v["protocolo"]
check("lo abre cualquier usuario interno: v1, borrador, con la plantilla vigente (no con el borrador del administrador)",
      v["ok"] and v["puede_editar"] and (p["version"], p["estado"], p["plantilla_version"], p["ultima"], p["plantilla_al_dia"])
      == (1, "borrador", 1, True, True) and p["avance"]["total"] == 48 and p["creado"] == "21-11-2026 12:30 · Emilio", p)
check("una obra, un protocolo: no se abre dos veces", codigo(API.crear_protocolo, "O1", user=ADMIN) == 409 and len(B.t["protocolos"]) == 1)

G = API.GuardarRespuestas
v = API.guardar_respuestas("O1", G(version=1, respuestas={
    "ubicacion": {"valor": "Av. Uno 123"}, "metros_construidos": {"valor": "15.000"}, "mh_muro_simple": {"valor": "tipo_2"},
    "elementos_adicionales": {"valor": ["peas", "piscina"]}, "empalme_cambio_diametro": {"valor": "si", "obs": "Según EETT 5.3"},
    "recubrimientos": {"valor": [{"_fila": "Losas", "recubrimiento": "2"}]}}), user=CUBI)
R = v["protocolo"]["respuestas"]
check("guardar: cada valor queda limpio y con su tipo",
      R["metros_construidos"]["valor"] == 15000 and R["elementos_adicionales"]["valor"] == ["piscina", "peas"]
      and R["recubrimientos"]["valor"] == [{"recubrimiento": "2", "_fila": "Losas"}] and R["empalme_cambio_diametro"]["obs"] == "Según EETT 5.3", R)
check("el avance sale de lo guardado", v["protocolo"]["avance"] == {"total": 48, "respondidos": 6, "pendientes": 42, "observaciones": 1,
                                                                    "obligatorios_faltan": 0})
v = API.guardar_respuestas("O1", G(version=1, respuestas={"ubicacion": {"valor": ""}, "pisos_torre": {"valor": 12}}), user=ADMIN)
check("otro usuario guarda otros criterios: lo anterior se conserva",
      set(v["protocolo"]["respuestas"]) == {"metros_construidos", "mh_muro_simple", "elementos_adicionales", "empalme_cambio_diametro",
                                            "recubrimientos", "pisos_torre"} and v["protocolo"]["guardado"].endswith("Eugenio Zalazar"))
check("un valor imposible no se guarda (400) y no cambia nada",
      codigo(API.guardar_respuestas, "O1", G(version=1, respuestas={"mh_muro_simple": {"valor": "tipo_9"}}), user=CUBI) == 400
      and B.t["protocolos"][0]["respuestas"]["mh_muro_simple"]["valor"] == "tipo_2")
check("el cliente no guarda", codigo(API.guardar_respuestas, "O1", G(version=1, respuestas={}), user=CLI) == 403)
v = API.guardar_respuestas("O1", G(version=1, respuestas={"notas": {"obs": "Lo vio el USC"}}), user=USC)
check("guarda también el USC (sin rol de oficio): sólo su criterio", v["protocolo"]["respuestas"]["notas"] == {"valor": None, "obs": "Lo vio el USC"}
      and v["protocolo"]["respuestas"]["pisos_torre"]["valor"] == 12)
API.guardar_respuestas("O1", G(version=1, respuestas={"notas": {"obs": ""}}), user=USC)
check("la lista de obras trae estado, avance, la obra (aSa manda) y cuándo se tocó (la lista de Protocolos)",
      API.obras(user=ADMIN)["obras"] == {"O1": {"version": 1, "estado": "borrador", "respondidos": 6, "total": 48,
                                                "nombre": "INGEVEC - EDIFICIO LOS LILENES", "cliente": "INGEVEC S.A.",
                                                "codigo": "2013160", "actualizado": "21-11-2026 12:30"}}, API.obras(user=ADMIN))

E = API.CambioEstado
check("de borrador no se cierra directo", codigo(API.cambiar_estado, "O1", E(version=1, estado="cerrado"), user=CUBI) == 409)
check("un estado que no existe", codigo(API.cambiar_estado, "O1", E(version=1, estado="aprobado"), user=CUBI) == 409)
v = API.cambiar_estado("O1", E(version=1, estado="revisado"), user=CUBI)
check("revisado con el cliente: queda quién y cuándo", v["protocolo"]["estado"] == "revisado" and v["protocolo"]["revisado"] == "21-11-2026 12:30 · Emilio")
check("revisado no se edita", codigo(API.guardar_respuestas, "O1", G(version=1, respuestas={"pisos_torre": {"valor": 3}}), user=CUBI) == 409)
v = API.cambiar_estado("O1", E(version=1, estado="borrador"), user=CUBI)
check("de revisado se vuelve a borrador (y se borra la marca de revisión)", v["protocolo"]["estado"] == "borrador" and v["protocolo"]["revisado"] == "")
check("nueva versión sólo desde un cerrado", codigo(API.nueva_version, "O1", user=CUBI) == 409)
API.cambiar_estado("O1", E(version=1, estado="revisado"), user=CUBI)
v = API.cambiar_estado("O1", E(version=1, estado="cerrado"), user=ADMIN)
check("cerrado: queda quién y cuándo", v["protocolo"]["estado"] == "cerrado" and v["protocolo"]["cerrado"].endswith("Eugenio Zalazar"))
check("cerrado no se edita ni cambia de estado",
      codigo(API.guardar_respuestas, "O1", G(version=1, respuestas={"pisos_torre": {"valor": 3}}), user=ADMIN) == 409
      and codigo(API.cambiar_estado, "O1", E(version=1, estado="borrador"), user=ADMIN) == 409
      and codigo(API.cambiar_estado, "O1", E(version=1, estado="revisado"), user=ADMIN) == 409)

print("\nTEST: versiones de la plantilla y del protocolo")
r = API.publicar_plantilla(admin=ADMIN)
check("publicar: el borrador v2 queda vigente y la v1 pasa a anterior",
      r["vigente"] == 2 and r["plantilla"]["estado"] == "vigente" and [f["estado"] for f in B.t["protocolo_plantillas"]] == ["anterior", "vigente"])
v = API.protocolo_de_obra("O1", user=USC)
check("el protocolo cerrado conserva su plantilla: no cambió con la publicación",
      v["protocolo"]["plantilla_version"] == 1 and v["protocolo"]["avance"]["total"] == 48 and not v["protocolo"]["plantilla_al_dia"]
      and "ubicacion" in P.criterios_de(v["protocolo"]["contenido"]) and v["plantilla_vigente"] == 2)
v = API.nueva_version("O1", user=CUBI)
p2 = v["protocolo"]
check("nueva versión: v2 en borrador con la plantilla vigente y las respuestas que siguen valiendo",
      (p2["version"], p2["estado"], p2["plantilla_version"], p2["ultima"]) == (2, "borrador", 2, True) and v["perdidas"] == 0
      and p2["respuestas"]["mh_muro_simple"]["valor"] == "tipo_2" and p2["avance"]["total"] == 48
      and "criterio_nuevo" in P.criterios_de(p2["contenido"]) and "ubicacion" not in P.criterios_de(p2["contenido"])
      and [x["version"] for x in v["versiones"]] == [1, 2], p2["avance"])
v1 = API.protocolo_de_obra("O1", version=1, user=USC)["protocolo"]
check("la versión 1 se sigue leyendo, cerrada, tal como quedó", v1["estado"] == "cerrado" and not v1["ultima"] and v1["respuestas"]["pisos_torre"]["valor"] == 12)
check("una versión que no existe", codigo(API.protocolo_de_obra, "O1", version=9, user=USC) == 404)
check("no se guarda sobre la versión cerrada aunque exista una nueva",
      codigo(API.guardar_respuestas, "O1", G(version=1, respuestas={"pisos_torre": {"valor": 3}}), user=ADMIN) == 409)

otra = json.loads(json.dumps(r["plantilla"]["contenido"]))
otra["secciones"][2]["criterios"][0]["opciones"] = otra["secciones"][2]["criterios"][0]["opciones"][:1] + \
    [{"id": "", "texto": "Tipo nuevo", "croquis": ""}]   # sale «Tipo 2», que es lo respondido
API.guardar_plantilla(API.GuardarPlantilla(contenido=otra), admin=ADMIN)
check("descartar el borrador: vuelve la vigente", API.descartar_plantilla(admin=ADMIN)["plantilla"]["version"] == 2 and len(B.t["protocolo_plantillas"]) == 2)
API.guardar_plantilla(API.GuardarPlantilla(contenido=otra), admin=ADMIN)
API.publicar_plantilla(admin=ADMIN)
v = API.protocolo_de_obra("O1", user=CUBI)
check("se publicó la v3: el borrador de la obra lo sabe", not v["protocolo"]["plantilla_al_dia"] and v["plantilla_vigente"] == 3)
v = API.actualizar_plantilla("O1", user=CUBI)
check("actualizar plantilla: pasa a la v3 y dice cuántas respuestas se perdieron",
      v["protocolo"]["plantilla_version"] == 3 and v["protocolo"]["plantilla_al_dia"] and v["perdidas"] == 1
      and "mh_muro_simple" not in v["protocolo"]["respuestas"] and v["protocolo"]["respuestas"]["pisos_torre"]["valor"] == 12)

print("\nTEST: la lectura para ArmaScanner")
r = API.criterios_de_la_obra("O1", user=USC)
porc = {c["clave"]: c for c in r["criterios"]}
check("vigente = la última versión cerrada (la 1), aunque haya un borrador más nuevo",
      r["protocolo"]["version"] == 1 and r["protocolo"]["estado"] == "cerrado" and len(r["criterios"]) == 48
      and porc["mh_muro_simple"]["valor_texto"] == "Tipo 2" and porc["metros_construidos"]["valor_texto"] == "15000 m²"
      and porc["empalme_cambio_diametro"]["observacion"] == "Según EETT 5.3")
r = API.criterios_de_la_obra("O1", en_curso=1, user=USC)
check("con en_curso=1: la versión en trabajo", r["protocolo"]["version"] == 2 and r["protocolo"]["estado"] == "borrador")
r = API.criterios_de_la_obra("O2", user=ADMIN)
check("obra sin protocolo: lista vacía, sin error", r["protocolo"] is None and r["criterios"] == [] and r["en_curso"] is None)
check("queda en la bitácora: carga, publicaciones, creación, guardados, estados, versión",
      {"protocolo_plantilla_inicial", "protocolo_plantilla_publicar", "protocolo_crear", "protocolo_guardar", "protocolo_estado",
       "protocolo_nueva_version", "protocolo_actualizar_plantilla"} == {a[1] for a in bitacora}, {a[1] for a in bitacora})

# ───────────────────────── 4. PDF, correo y registro de envíos ─────────────────────────
print("\nTEST: PDF, correo y registro de envíos (fila 8.4)")
from armahub import protocolo_pdf as PDF  # noqa: E402

PNG = open(os.path.join(ROOT, "armahub", "data", "protocolo_2025", "croquis",
                        sorted(os.listdir(os.path.join(ROOT, "armahub", "data", "protocolo_2025", "croquis")))[0]), "rb").read()
leidos = []


def bajar(clave):
    leidos.append(clave)
    if "no_esta" in clave:
        raise RuntimeError("NoSuchKey")
    return PNG


API.storage.download_file = bajar
check("una obra sin protocolo no tiene PDF ni se envía", codigo(API.pdf_del_protocolo, "O2", user=USC) == 404)
check("el cliente no pide el PDF ni lo manda", codigo(API.pdf_del_protocolo, "O1", user=CLI) == 403
      and codigo(API.enviar_protocolo, "O1", API.EnviarProtocolo(para="a@b.cl"), user=CLI) == 403)
r = API.pdf_del_protocolo("O1", version=1, user=USC)
check("PDF de la versión 1 (cerrada): un PDF, con su nombre (también con tildes) y para verlo en el navegador",
      r.body[:5] == b"%PDF-" and r.media_type == "application/pdf"
      and r.headers["content-disposition"].startswith('inline; filename="Protocolo de cubicaci?n - INGEVEC - EDIFICIO LOS LILENES - v1.pdf"')
      and "filename*=UTF-8''Protocolo%20de%20cubicaci%C3%B3n" in r.headers["content-disposition"], r.headers)
check("el PDF trae el croquis de lo elegido (MH muro simple, tipo 2) desde el almacenamiento",
      any(k.endswith(".png") for k in leidos) and len(r.body) > 5000, leidos)
v1 = API.protocolo_de_obra("O1", version=1, user=USC)
check("el PDF va sección por sección con su respuesta en texto, «Sin respuesta» y la observación",
      [x["titulo"] for x in P.partes_del_protocolo(v1["protocolo"]["contenido"])][:2] == ["Datos de la obra", "Losas"])
v1["protocolo"]["contenido"]["secciones"][2]["criterios"][0]["croquis"] = "protocolo/croquis/no_esta.png"
v1["protocolo"]["contenido"]["secciones"][1]["criterios"][0]["figura"] = "103B"
leidos.clear()
pdf = PDF.InformeProtocolo(v1, API._croquis)
pdf.pdf.set_compression(False)
crudo = pdf.build()
check("en el PDF: la obra, el estado, la respuesta, lo que falta, la observación, la figura y el croquis que no está",
      all(t in crudo for t in (b"Protocolo de cubicaci", b"INGEVEC - EDIFICIO LOS LILENES", b"CERRADO", b"Tipo 2", b"Sin respuesta",
                               b"Seg\xfan EETT 5.3", b"103B", b"Cat\xe1logo Armacero", b"No disponible", b"Datos de la obra"))
      and "protocolo/croquis/no_esta.png" in leidos,
      [t for t in (b"CERRADO", b"Tipo 2", b"103B", b"Cat\xe1logo Armacero", b"No disponible") if t not in crudo])
r = API.pdf_del_protocolo("O1", user=USC)
ultima = PDF.InformeProtocolo(API.protocolo_de_obra("O1", user=USC), API._croquis)
ultima.pdf.set_compression(False)
check("sin versión, el PDF de la última (v2, en borrador)",
      r.body[:5] == b"%PDF-" and "v2.pdf" in r.headers["content-disposition"] and b"BORRADOR" in ultima.build())
acta = API.protocolo_de_obra("O1", user=USC)
acta["protocolo"]["contenido"] = {"secciones": [{"titulo": "Datos de la obra", "criterios": DATOS}]}
acta["protocolo"]["respuestas"] = {"ubicacion": {"valor": "Av. Uno 123, Macul", "obs": "Acceso por calle lateral"},
                                   "pisos_torre": {"valor": 18, "obs": ""}, "ciclos_torre": {"valor": "si", "obs": ""},
                                   "ciclos_torre_entrega": {"valor": "2027-03-15", "obs": ""}}
hoja = PDF.InformeProtocolo(acta, API._croquis)
hoja.pdf.set_compression(False)
crudo = hoja.build()
check("PDF: «Datos de la obra» como el acta, en dos columnas (no línea por línea): lo del sistema, cada respuesta en texto, "
      "su observación y lo que falta",
      all(t in crudo for t in (b"C\xf3digo aSa", b"Av. Uno 123, Macul", b"Observaci\xf3n: Acceso por calle lateral", b"18 un",
                               b"Fecha de entrega", b"15-03-2027", b"Sin respuesta", b"Pisos torre"))
      and b"Respuesta" not in crudo, [t for t in (b"Av. Uno", b"18 un", b"15-03-2027", b"Fecha de entrega") if t not in crudo])

enviados = []
API.mailer.is_configured = lambda: False
EP = API.EnviarProtocolo
check("sin correo configurado: lo dice (503) y no anota nada",
      codigo(API.enviar_protocolo, "O1", EP(version=1, para="ana@cliente.cl"), user=CUBI) == 503 and B.t["protocolo_envios"] == [])
API.mailer.is_configured = lambda: True
API.mailer.send_email = lambda to, subject, html, reply_to=None, attachments=None: enviados.append(
    (to, subject, html, reply_to, attachments)) or {"via": "smtp"}
check("un destinatario que no es correo: 400, sin mandar ni anotar",
      codigo(API.enviar_protocolo, "O1", EP(version=1, para="ana@cliente, jose@obra.cl"), user=CUBI) == 400
      and enviados == [] and B.t["protocolo_envios"] == [])
r = API.enviar_protocolo("O1", EP(version=1, para="Ana@Cliente.cl; jose@obra.cl", mensaje="Hola Ana,\n<b>revisemos</b> el jueves."),
                         user=CUBI)
to, asunto, cuerpo, responder, adjuntos = enviados[0]
check("enviar: a cada destinatario, con el PDF adjunto; la respuesta vuelve a quien lo mandó",
      to == ["ana@cliente.cl", "jose@obra.cl"] and responder == "cubi@x.cl" and len(adjuntos) == 1
      and adjuntos[0]["filename"] == "Protocolo de cubicación - INGEVEC - EDIFICIO LOS LILENES - v1.pdf"
      and adjuntos[0]["content"][:5] == b"%PDF-", (to, responder, adjuntos and adjuntos[0]["filename"]))
check("el correo: asunto con la obra y la versión; el mensaje escapado y con sus saltos; quién lo manda",
      asunto == "Protocolo de cubicación · INGEVEC - EDIFICIO LOS LILENES · versión 1"
      and "Hola Ana,<br>&lt;b&gt;revisemos&lt;/b&gt; el jueves." in cuerpo and "<b>revisemos" not in cuerpo
      and "versión 1 (cerrado)" in cuerpo and "Enviado por Emilio desde ArmaHub" in cuerpo, cuerpo)
check("queda en el registro: quién, a quién, cuándo, qué versión y en qué estado",
      r["ok"] and r["envios"] == [{"cuando": "21-11-2026 12:30", "version": 1, "estado": "cerrado",
                                   "para": "ana@cliente.cl, jose@obra.cl", "por": "Emilio"}]
      and B.t["protocolo_envios"][0]["enviado_por"] == "cubi@x.cl" and B.t["protocolo_envios"][0]["asunto"] == asunto, r)
API.enviar_protocolo("O1", EP(para="otro@x.com"), user=ADMIN)
v = API.protocolo_de_obra("O1", user=USC)
check("sin versión se manda la última; el registro viene con el protocolo, el último primero",
      [(e["version"], e["estado"], e["para"], e["por"]) for e in v["envios"]]
      == [(2, "borrador", "otro@x.com", "Eugenio Zalazar"), (1, "cerrado", "ana@cliente.cl, jose@obra.cl", "Emilio")], v["envios"])
check("una obra sin protocolo no tiene registro", API.protocolo_de_obra("O2", user=USC)["envios"] == [])


def falla(*a, **k):
    raise RuntimeError("SMTP caído")


API.mailer.send_email = falla
antes = len(B.t["protocolo_envios"])
check("si el correo falla: 502 con el motivo y no queda anotado como enviado",
      codigo(API.enviar_protocolo, "O1", EP(para="ana@cliente.cl"), user=CUBI) == 502 and len(B.t["protocolo_envios"]) == antes)
check("queda en la bitácora: PDF y envíos", {"protocolo_pdf", "protocolo_enviar"} <= {a[1] for a in bitacora}
      and [a[2] for a in bitacora if a[1] == "protocolo_enviar"] == ["v1 a ana@cliente.cl, jose@obra.cl", "v2 a otro@x.com"])

# ───────────────────────── 5. Cableado ─────────────────────────
print("\nTEST: cableado de la caluga Obras")


def lee(*partes):
    return open(os.path.join(ROOT, "armahub", *partes), encoding="utf-8").read().replace("\r\n", "\n")


MAIN, REG, SH, APP = lee("main.py"), lee("static", "js", "app", "registry.js"), lee("static", "js", "app", "shell.js"), lee("templates", "app.html")
HTM, AUTH = lee("templates", "tabs", "obras_registro.html"), lee("auth.py")
JS = {n: lee("static", "js", "features", "obras_registro", n)
      for n in ("comun.js", "ficha.js", "protocolo.js", "plantilla.js", "protocolos.js", "figura.js", "formulario.js", "envio.js",
                "index.js")}
API_FUENTE = lee("protocolo_api.py")
rutas = {(sorted(r.methods)[0], r.path) for r in API.router.routes}
check("el router se monta por /api/v1, que es por donde habla el front (como Cursos y Material)",
      "from .protocolo_api import router as protocolo_router" in MAIN and "        protocolo_router," in MAIN.split("_api_routers = [")[1])
check("las rutas que usa la pantalla existen",
      {("GET", "/protocolo/plantilla"), ("POST", "/protocolo/plantilla"), ("POST", "/protocolo/plantilla/publicar"),
       ("POST", "/protocolo/plantilla/descartar"), ("POST", "/protocolo/plantilla/inicial"), ("POST", "/protocolo/plantilla/croquis"),
       ("GET", "/protocolo/obras"), ("GET", "/protocolo/obra/{id_proyecto}"), ("POST", "/protocolo/obra/{id_proyecto}/crear"),
       ("POST", "/protocolo/obra/{id_proyecto}/guardar"), ("POST", "/protocolo/obra/{id_proyecto}/estado"),
       ("POST", "/protocolo/obra/{id_proyecto}/nueva-version"), ("POST", "/protocolo/obra/{id_proyecto}/actualizar-plantilla"),
       ("GET", "/protocolo/obra/{id_proyecto}/vigente"), ("GET", "/protocolo/obra/{id_proyecto}/pdf"),
       ("POST", "/protocolo/obra/{id_proyecto}/pdf"), ("POST", "/protocolo/obra/{id_proyecto}/enviar")} == rutas, rutas)
todo_js = "\n".join(JS.values()) + lee("static", "js", "features", "obras_registro", "lista.js")
directas = set(re.findall(r"'(/protocolo/[a-z/\-]+)'", todo_js)) - {"/protocolo/obra/"}
de_obra = {"/protocolo/obra/{id_proyecto}" + x for x in re.findall(r"(?:ruta|pedir)\('(/[a-z\-]+)'", todo_js)}
check("cada ruta que pide el front está en el router",
      directas | de_obra <= {q for _, q in rutas} and len(directas) == 6 and len(de_obra) == 7, (directas, de_obra))
check("la plantilla es sólo del administrador, en cada ruta",
      API_FUENTE.count("admin=Depends(require_admin_or_admin_calidad)") == 6 and API_FUENTE.count('@router.post("/protocolo/plantilla') == 5)
check("cada ruta de la obra pasa por el permiso de usuario interno",
      API_FUENTE.count("    _interno(user)\n") == API_FUENTE.count("user=Depends(get_current_user)") == 11)
check("la lógica no sabe de HTTP (capas, PROTOCOLO_GENERAL_REP §10)", "from fastapi" not in FUENTE and "import fastapi" not in FUENTE)
check("el cliente sigue sin entrar: ninguna ruta del protocolo está en su lista", "protocolo" not in AUTH.split("CLIENTE_PUEDE = (")[1].split(")\n_CLIENTE")[0])
check("la pestaña Protocolos (7-dic) en lugar de Plantilla, para todos los usuarios internos; su cargador en index.js",
      "obr_protocolos: 'obrCargarProtocolos'" in SH and "obr_protocolos: 'Protocolos'" in SH and "obr_plantilla" not in SH + APP + HTM
      and "ajustarVisibilidadObras" not in SH
      and """<button class="tab-btn mod-obras" onclick="switchTab('obr_protocolos')" style="display:none;">Protocolos</button>""" in APP
      and "global.obrCargarProtocolos = A.protocolos.cargar;" in JS["index.js"] and 'id="tab-obr_protocolos"' in HTM)
VIEJOS = ("Actualizar a plantilla", "Plantilla v", "Sin plantilla", "Abrir Plantilla", "Cargar plantilla inicial", ">Crear plantilla<",
          "Plantilla guardada", "Publicar la plantilla", "plantilla vigente.", "Plantilla actualizada", ">Plantilla</button>")
check("no se llama «plantilla» en pantalla: es la base (usuario 7-dic), ni en los avisos del servidor",
      ">Protocolo de cubicación (base)</button>" in HTM and not [v for v in VIEJOS if v in todo_js + HTM + APP]
      and not re.findall(r'(?:ErrorProtocolo\(\d+,|errores\.append\()\s*f?"[^"]*plantilla', FUENTE)
      and "La plantilla no tiene" not in FUENTE
      and "plantilla" not in " ".join(re.findall(r'detail="([^"]*)"', API_FUENTE)), [v for v in VIEJOS if v in todo_js + HTM + APP])
check("el protocolo vive en un solo lugar: la ventana de la obra ya no lo edita; «Ver protocolo» lleva a Protocolos",
      'data-sec="protocolo"' not in HTM and HTM.index('id="obrProtocolo"') > HTM.index('id="tab-obr_protocolos"')
      and "A.protocolo." not in JS["ficha.js"] and "A.protocolos.ir(id);" in JS["ficha.js"])
check("la lista: sólo las obras con protocolo; «Agregar protocolo» busca entre las de Obras que no lo tienen",
      "return est.obras.filter(function (o) { return o.id && !est.protocolos[o.id]; });" in JS["protocolos.js"]
      and 'id="obrPrAgregarBuscar"' in HTM and "await A.leerObras();" in JS["protocolos.js"]
      and "Object.keys(est.protocolos)" in JS["protocolos.js"])
check("en Obras, «Llenar protocolo» en la obra sin protocolo",
      "data-llenar=" in lee("static", "js", "features", "obras_registro", "lista.js")
      and "A.protocolos.ir(llenar.getAttribute('data-llenar'))" in lee("static", "js", "features", "obras_registro", "lista.js"))
check("formato Cursos: índice de secciones, una a la vez, Anterior / Siguiente y flechas; «Datos de la obra» primero",
      'id="obrProtIndice"' in JS["protocolo.js"] and 'data-accion="paso"' in JS["protocolo.js"] and "ArrowRight" in JS["protocolo.js"]
      and "var DATOS_DE_LA_OBRA = 'Datos de la obra';" in JS["formulario.js"] and "datosDelSistema(est.vista)" in JS["protocolo.js"])
check("«Datos de la obra» es un formulario compacto como el acta del Excel: formulario.js decide dónde va cada campo, para el "
      "protocolo y para la vista previa de la base (8-dic)",
      "F.html(p.criterios, function (x) { return campo(x, ed); }, datosDelSistema(est.vista))" in JS["protocolo.js"]
      and "F.html(s.criterios, function (x) {" in JS["plantilla.js"] and "['fecha', 'Fecha']" in JS["plantilla.js"]
      and "<input type=\"date\"" in JS["protocolo.js"] and ".obr .obr-acta { --obr-rot: 160px;" in HTM
      and ".obr .is-reunion .obr-acta { --obr-rot: 220px;" in HTM
      and APP.index("features/obras_registro/figura.js") < APP.index("features/obras_registro/formulario.js")
      < APP.index("features/obras_registro/protocolo.js"))
check("la figura se dibuja con el render de ArmaHub (no con imágenes)",
      "global._bmFiguraSvg({ figura: codigo }, tam || 'm')" in JS["figura.js"] and "A.figura.html(o.figura" in JS["protocolo.js"]
      and "A.figura.html(c.figura" in JS["protocolo.js"] and "campoFigura(o, 'item-figura')" in JS["plantilla.js"])
check("los scripts del protocolo están incluidos después de la ventana de la obra, figura.js antes de quien la usa",
      APP.index("features/obras_registro/ficha.js") < APP.index("features/obras_registro/figura.js")
      < APP.index("features/obras_registro/protocolo.js") < APP.index("features/obras_registro/plantilla.js")
      < APP.index("features/obras_registro/protocolos.js") < APP.index("features/obras_registro/index.js"))
check("los contenedores que usa el JS están en la plantilla HTML (o los pinta el propio JS)",
      all('id="%s"' % i in HTM for i in set(re.findall(r"el\('(obr[A-Za-z]+)'\)", JS["protocolo.js"] + JS["plantilla.js"] + JS["protocolos.js"]))
          - set(re.findall(r'id="(obr[A-Za-z]+)"', JS["protocolo.js"] + JS["plantilla.js"]))),
      sorted(i for i in set(re.findall(r"el\('(obr[A-Za-z]+)'\)", JS["protocolo.js"] + JS["plantilla.js"] + JS["protocolos.js"]))
             if 'id="%s"' % i not in HTM))
check("las opciones con croquis se eligen con un clic sobre el croquis, y la elegida se marca",
      'class="obr-opcion' in JS["protocolo.js"] and "data-accion=\"opcion\"" in JS["protocolo.js"]
      and ">Elegida</span>" in JS["protocolo.js"])
check("modo reunión: pantalla completa, sin índice, letra grande; sale con el botón, con Esc o al dejar el protocolo",
      'data-accion="reunion"' in JS["protocolo.js"] and "raiz.requestFullscreen()" in JS["protocolo.js"]
      and "document.addEventListener('fullscreenchange', alCambiarPantalla);" in JS["protocolo.js"]
      and "if (ev.key === 'Escape' && est.reunion && !global.isModalOpen('obrPrEnviarModal')) { reunion(false); return; }" in JS["protocolo.js"]
      and "if (est.reunion) reunion(false);\n    return true;" in JS["protocolo.js"]
      and ".obr .obr-vista.is-reunion { position: fixed;" in HTM and ".obr .is-reunion .obr-pcab > .arm-button, .obr .is-reunion .obr-indice { display: none; }" in HTM)
check("PDF y Enviar desde la barra del protocolo; guardan antes; la ventana con el registro de envíos",
      'data-accion="pdf"' in JS["protocolo.js"] and 'data-accion="enviar"' in JS["protocolo.js"]
      and "if (await guardar()) hacer({ vista: est.vista, ruta: ruta });" in JS["protocolo.js"]
      and all('id="%s"' % i in HTM for i in ("obrPrEnviarModal", "obrPrEnviarPara", "obrPrEnviarMensaje", "obrPrEnviarBoton",
                                             "obrPrEnvios", "obrPrEnviosTabla", "obrPrEnviosVacio", "obrPrEnviarQue", "obrPrEnviarCerrar"))
      and "<th>Fecha</th><th class=\"num\">Versión</th><th>Para</th><th>Envió</th>" in HTM
      and APP.index("features/obras_registro/envio.js") < APP.index("features/obras_registro/protocolo.js"))
check("nada del contenido del Excel en el front", not any(t in todo_js + HTM for t in ("Mallas horizontales", "Remates", "Trabas de muro", "In situ")))

MIG = lee("migrations", "176_protocolo.sql")
from armahub import db as DB  # noqa: E402
sentencias = [m for m in DB._load_file_migrations() if m[0] == 176][0][2]
check("migración 176: cuatro sentencias, todas repetibles", len(sentencias) == 4
      and all(s.startswith(("CREATE TABLE IF NOT EXISTS", "CREATE UNIQUE INDEX IF NOT EXISTS")) for s in sentencias), sentencias)
check("la migración no borra ni altera nada existente", not re.search(r"\b(DROP|DELETE|ALTER|UPDATE|TRUNCATE)\b", "\n".join(sentencias)))
for tabla, cols in (("protocolo_plantillas", P._COLS_PLANTILLA), ("protocolos", P._COLS_PROTOCOLO)):
    cuerpo = [s for s in sentencias if s.startswith("CREATE TABLE IF NOT EXISTS %s " % tabla)][0]
    usadas = {c.strip() for c in cols.split(",")} | set(re.findall(r"(\w+) = ", " ".join(
        x for x in re.findall(r"UPDATE %s\s+SET (.+?) WHERE" % tabla, " ".join(FUENTE.split())))))
    for bloque in re.findall(r"INSERT INTO %s\s*\((.+?)\)" % tabla, " ".join(FUENTE.split())):
        usadas |= {c.strip() for c in bloque.split(",")}
    check("%s: cada columna que usa el código existe en la migración" % tabla,
          all(re.search(r"\n\s+%s\s" % c, cuerpo) for c in usadas), sorted(c for c in usadas if not re.search(r"\n\s+%s\s" % c, cuerpo)))

sentencias = [m for m in DB._load_file_migrations() if m[0] == 193][0][2]
check("migración 193 (registro de envíos): sólo crea, repetible, y no toca nada de lo que existe",
      len(sentencias) == 2 and all(s.startswith(("CREATE TABLE IF NOT EXISTS protocolo_envios", "CREATE INDEX IF NOT EXISTS"))
                                   for s in sentencias)
      and not re.search(r"\b(DROP|DELETE|ALTER|UPDATE|TRUNCATE)\b", "\n".join(sentencias)), sentencias)
usadas = set()
for bloque in re.findall(r"INSERT INTO protocolo_envios\s*\((.+?)\)", " ".join(FUENTE.split())):
    usadas |= {c.strip() for c in bloque.split(",")}
for bloque in re.findall(r"SELECT ([a-z_, ]+?) FROM protocolo_envios", " ".join(FUENTE.split())):
    usadas |= {c.strip() for c in bloque.split(",")}
check("protocolo_envios: cada columna que usa el código existe en la migración",
      len(usadas) >= 7 and all(re.search(r"\n\s+%s\s" % c, sentencias[0]) for c in usadas),
      sorted(c for c in usadas if not re.search(r"\n\s+%s\s" % c, sentencias[0])))

# ───────────────────────── 6. Detalle de armadura (9-dic) ─────────────────────────
print("\nTEST: Detalle de armadura: tipo «detalle», obligatorios, base v2 y migración 194")
from armahub import protocolo_detalle as PD  # noqa: E402

CASOS = PD.casos()
claves_d, err_d = set(), []
NC = [P._norm_criterio(c, c["texto"], claves_d, err_d) for c in CASOS]
check("los 6 casos mínimos, en su orden, válidos y obligatorios",
      err_d == [] and [c["clave"] for c in NC] == list(PD.CASOS_MINIMOS) and all(c["obligatorio"] and c["tipo"] == "detalle" for c in NC)
      and [c["texto"] for c in NC] == ["Figuras para MH", "Figuras para MH – Cruce en L", "Figuras para MH – Cruce en T",
                                       "Figuras para MV", "Figuras para MV con cambio de espesor (excéntrico)",
                                       "Figuras para MV con cambio de espesor (concéntrico)"], err_d)
check("el hormigón por piezas, las barras y los sugeridos llegan tal cual (MH: 2 × 104B o 2 × 105B)",
      NC[0]["detalle"]["piezas"] == [[0, 0, 200, 20]] and [b["id"] for b in NC[0]["detalle"]["barras"]] == ["a", "b"]
      and [s["texto"] for s in NC[0]["detalle"]["sugeridos"]] == ["2 × 104B", "2 × 105B"]
      and NC[1]["detalle"]["sugeridos"][1]["ajustes"] == {"a": {"caja": [-100, 0, 100, 20]}, "c": {"caja": [80, 1.2, 98.8, 200]}})
e = []
malo = P._norm_criterio({"texto": "Caso", "tipo": "detalle", "detalle": {"ventana": [0, 0, 10], "piezas": [[0, 0, -1, 5]],
                         "barras": [{"id": "a", "caja": [0, 0, 10, 10]}], "sugeridos": [{"texto": "x", "figuras": {}}]}}, "Muros", set(), e)
check("un detalle incompleto no se guarda y dice qué falta (ventana, piezas, sugerido sin figura para cada barra)",
      len(e) >= 3 and any("ventana" in x for x in e) and any("rectángulos" in x for x in e) and any("sugerido" in x for x in e), e)
check("un criterio cualquiera puede ser obligatorio; los mínimos lo son siempre",
      P._norm_criterio({"texto": "X", "tipo": "texto", "obligatorio": True}, "", set(), [])["obligatorio"]
      and not P._norm_criterio({"texto": "Y", "tipo": "texto"}, "", set(), [])["obligatorio"]
      and P._norm_criterio(dict(CASOS[0], obligatorio=False), "", set(), [])["obligatorio"])

MH = NC[0]
check("respuesta sugerida: guarda también las figuras de cada barra (las copia de la base)",
      P.limpiar_valor(MH, {"modo": "sugerido", "sugerido": "s2", "figuras": {"a": "999Z"}})
      == ({"modo": "sugerido", "sugerido": "s2", "figuras": {"a": "105B", "b": "105B"}}, None))
check("respuesta especial: una figura para cada barra, en mayúsculas",
      P.limpiar_valor(MH, {"modo": "especial", "figuras": {"a": "104b", "b": "103A", "z": "1"}})
      == ({"modo": "especial", "figuras": {"a": "104B", "b": "103A"}}, None))
check("lo que no vale: solución que no existe, especial a medias, sin modo",
      P.limpiar_valor(MH, {"modo": "sugerido", "sugerido": "s9"})[1] and P.limpiar_valor(MH, {"modo": "especial", "figuras": {"a": "104B"}})[1]
      and P.limpiar_valor(MH, "s1")[1] and P.limpiar_valor(MH, {"modo": "otro"})[1])
check("en texto: el sugerido por su nombre; el especial, barra por barra",
      P.valor_en_texto(MH, {"modo": "sugerido", "sugerido": "s1", "figuras": {}}) == "2 × 104B"
      and P.valor_en_texto(MH, {"modo": "especial", "figuras": {"a": "104B", "b": "103A"}}) == "Especial: 1 104B · 2 103A")
check("figuras de la base: también las de los sugeridos de los detalles",
      {"101A", "102A", "104B", "105B"} <= set(P.figuras_de({"secciones": [{"titulo": "M", "criterios": NC}]})))

# La v1 de producción: la carga inicial del 3-dic (las fechas de entrega eran texto).
V1, _ = P.normalizar_plantilla(P.plantilla_inicial(lambda *a: None))
for c in V1["secciones"][0]["criterios"]:
    if c["clave"] in PD.FECHAS_V1:
        c["tipo"] = "texto"
V2 = P.base_v2(V1)
V2N, err_v2 = P.normalizar_plantilla(V2)
mur = V2["secciones"][2]["criterios"]
check("base v2: en Muros los 6 casos dibujados y después α y β; las otras secciones, igual",
      [c["clave"] for c in mur] == list(PD.CASOS_MINIMOS) + ["mh_gancho_alfa", "mh_gancho_beta"]
      and [s["titulo"] for s in V2["secciones"]] == [s["titulo"] for s in V1["secciones"]]
      and V2["secciones"][3:] == V1["secciones"][3:] and err_v2 == [] and V2N == V2, err_v2)
check("base v2: los croquis del Excel quedan como referencia de cada caso (MV junta remates superiores e inferiores)",
      [len(c["referencias"]) for c in mur[:6]] == [2, 4, 4, 10, 3, 3]
      and mur[0]["referencias"][0] == "protocolo/croquis/inicial/mh_muro_simple__tipo_1.png"
      and mur[5]["referencias"][0].endswith("muro_espesor_concentrico__tipo_1.png"))
CV2 = P.criterios_de(V2)
check("base v2: fechas de entrega de tipo fecha; trabas y soportes con su figura",
      [CV2[k]["tipo"] for k in PD.FECHAS_V1] == ["fecha", "fecha"]
      and (CV2["trabas_muro"]["figura"], CV2["soportes_losa"]["figura"]) == ("103B", "105A"))

# La migración 194 hace lo mismo con jsonb_set: se lee el SQL y se aplica a la v1.
MIG = open(os.path.join(ROOT, "armahub", "migrations", "194_protocolo_base_v2.sql"), encoding="utf-8").read()


def migrar(v1, sql):
    """Lo que hace la migración 194 sobre el contenido de la vigente (sólo lo que el SQL dice, leído del SQL)."""
    out = json.loads(json.dumps(v1))
    for i in re.findall(r"'\{secciones,0,criterios,(\d+),tipo\}', '\"fecha\"'", sql):
        out["secciones"][0]["criterios"][int(i)]["tipo"] = "fecha"
    for i, f in re.findall(r"'\{secciones,1,criterios,(\d+),figura\}', '\"(\w+)\"'", sql):
        out["secciones"][1]["criterios"][int(i)]["figura"] = f
    muros = v1["secciones"][2]["criterios"]
    nuevos = []
    for lit, a, b in re.findall(r"jsonb_set\('(\{.+?\})'::jsonb, '\{referencias\}',\s*jsonb_path_query_array\(v\.contenido, "
                                r"'\$\.secciones\[2\]\.criterios\[(\d+)(?: to (\d+))?\]\.opciones\[\*\]\.croquis \? \(@ != \"\"\)'\)\)", sql):
        refs = [o["croquis"] for c in muros[int(a):int(b or a) + 1] for o in c["opciones"] if o["croquis"]]
        nuevos.append(dict(json.loads(lit), referencias=refs))
    nuevos += [muros[int(i)] for i in re.findall(r"v\.contenido #> '\{secciones,2,criterios,(\d+)\}'", sql)]
    out["secciones"][2]["criterios"] = nuevos
    return out


# La 195 agrega a las tablas de trabas y soportes qué lado de la figura mide cada columna (para dibujar cada fila).
MIG195 = open(os.path.join(ROOT, "armahub", "migrations", "195_protocolo_lados_tablas.sql"), encoding="utf-8").read()


def migrar195(contenido, sql):
    """Lo que hace la migración 195 (leído del SQL), si sus guardas se cumplen."""
    out = json.loads(json.dumps(contenido))
    losas = out["secciones"][1]["criterios"]
    guardas = re.findall(r"contenido #>> '\{secciones,1,criterios,(\d),columnas,(\d),id\}' = '(\w)'", sql)
    if any(losas[int(i)]["columnas"][int(k)]["id"] != col for i, k, col in guardas):
        return out
    for i, k, lados in re.findall(r"'\{secciones,1,criterios,(\d),columnas,(\d),lados\}', '(\[[^']*\])'", sql):
        losas[int(i)]["columnas"][int(k)]["lados"] = json.loads(lados)
    return out


guardias = re.findall(r"'\{secciones,(\d),criterios,(\d+),clave\}' = '(\w+)'", MIG)
check("migraciones 194 y 195: dejan lo mismo que base_v2 (los casos tal cual, normalizados, con sus referencias; las "
      "tablas de Losas con el lado que mide cada columna)",
      migrar195(migrar(V1, MIG), MIG195) == V2, [c["clave"] for c in migrar(V1, MIG)["secciones"][2]["criterios"]])
check("base_v2: la traba mide b en B; el soporte, a en A y E, b en B y D, c en C; las demás columnas, nada",
      [k.get("lados") for k in CV2["trabas_muro"]["columnas"]] == [None, None, None, None, ["B"]]
      and [k.get("lados") for k in CV2["soportes_losa"]["columnas"]] == [None, None, ["A", "E"], ["B", "D"], ["C"]])
CAMBIADA = json.loads(json.dumps(V1).replace('"id": "b"', '"id": "bb"'))
check("migración 195: con las columnas en otro lugar, no hace nada", migrar195(CAMBIADA, MIG195) == CAMBIADA)
check("migración 194: sólo si cada clave está donde la v1 la tiene (si no, no hace nada)",
      len(guardias) == 14 and all(V1["secciones"][int(s)]["criterios"][int(i)]["clave"] == k for s, i, k in guardias)
      and "estado = 'vigente'" in MIG and "b.estado = 'borrador'" in MIG and '@.tipo == "detalle"' in MIG)
from armahub.db import _split_sql_statements  # noqa: E402  (el mismo divisor que aplica las migraciones)
sql_partes = _split_sql_statements(MIG)
check("migración 194: una sola sentencia que inserta el borrador; no publica, no borra ni toca protocolos",
      len(sql_partes) == 1 and sql_partes[0].startswith("INSERT INTO protocolo_plantillas") and "'borrador'" in sql_partes[0]
      and not re.search(r"\b(DELETE|UPDATE|DROP|ALTER|TRUNCATE)\b|INSERT INTO protocolos\b|'vigente',", MIG) and "$$" not in MIG)
partes195 = _split_sql_statements(MIG195)
check("migración 195: una sola sentencia, sólo sobre la base de la 194; sube la revisión y no toca estados ni protocolos",
      len(partes195) == 1 and partes195[0].startswith("UPDATE protocolo_plantillas") and "creada_por = 'migracion_194'" in MIG195
      and "revision = revision + 1" in partes195[0] and "estado" not in partes195[0] and "protocolos " not in MIG195
      and not re.search(r"\b(DELETE|INSERT|DROP|ALTER|TRUNCATE)\b", partes195[0]) and "$$" not in MIG195)

# Producción: la v1 vigente, un protocolo en borrador sobre ella y la v2 que dejó la migración.
B2 = Base()
B2.t["figuras_catalogo"] = [{"codigo": c} for c in ("101A", "102A", "103A", "103B", "104B", "105A", "105B")]
API.get_conn = lambda: B2
B2.t["protocolo_plantillas"] = [
    {"id": 1, "version": 1, "estado": "vigente", "contenido": V1, "revision": 1, "guardada_por": "admin@x.cl", "guardada_el": AHORA,
     "publicada_por": "admin@x.cl", "publicada_el": AHORA},
    {"id": 2, "version": 2, "estado": "borrador", "contenido": migrar195(migrar(V1, MIG), MIG195), "revision": 2, "guardada_por": "migracion_194",
     "guardada_el": AHORA, "publicada_por": None, "publicada_el": None}]
API.crear_protocolo("O1", user=CUBI)
v = API.protocolo_de_obra("O1", user=CUBI)
check("el protocolo que nació de la v1 se sigue abriendo igual (la v2 está en borrador)",
      v["protocolo"]["plantilla_version"] == 1 and v["protocolo"]["avance"]["total"] == 48 and v["protocolo"]["plantilla_al_dia"]
      and v["protocolo"]["avance"]["obligatorios_faltan"] == 0 and v["plantilla_vigente"] == 1)
r = API.leer_plantilla(admin=ADMIN)
CL = P.criterios_de(r["plantilla"]["contenido"])
check("la base abre en la v2 (borrador): cada caso con sus referencias y su dirección de lectura",
      r["plantilla"]["version"] == 2 and r["plantilla"]["estado"] == "borrador" and r["vigente"] == 1
      and CL["figuras_mv"]["referencias_url"][0].startswith("https://r2.test/protocolo/croquis/inicial/mv_remate_superior__tipo_1"))
sin_minimo = json.loads(json.dumps(r["plantilla"]["contenido"]))
sin_minimo["secciones"][2]["criterios"] = [c for c in sin_minimo["secciones"][2]["criterios"] if c["clave"] != "figuras_mh_t"]
try:
    API.guardar_plantilla(API.GuardarPlantilla(contenido=sin_minimo, revision=2), admin=ADMIN)
    rechazo = None
except API.HTTPException as ex:
    rechazo = ex
check("un caso mínimo no se quita de la base, y dice cuál",
      rechazo is not None and rechazo.status_code == 400 and "Cruce en T" in rechazo.detail and B2.t["protocolo_plantillas"][1]["revision"] == 2)
con_caso = json.loads(json.dumps(r["plantilla"]["contenido"]))
extra = dict(json.loads(json.dumps(CASOS[0])), clave="", texto="Figuras para MH – Cruce en X", obligatorio=False)
con_caso["secciones"][2]["criterios"].insert(6, extra)
r = API.guardar_plantilla(API.GuardarPlantilla(contenido=con_caso, revision=2), admin=ADMIN)
CX = r["plantilla"]["contenido"]["secciones"][2]["criterios"]
check("se agrega un caso (no obligatorio) y después se quita: los mínimos se quedan",
      CX[6]["clave"] == "figuras_para_mh_cruce_en_x" and not CX[6]["obligatorio"] and CX[6]["tipo"] == "detalle")
del con_caso["secciones"][2]["criterios"][6]
r = API.guardar_plantilla(API.GuardarPlantilla(contenido=con_caso, revision=r["plantilla"]["revision"]), admin=ADMIN)
check("… y se quita sin problema", [c["clave"] for c in r["plantilla"]["contenido"]["secciones"][2]["criterios"]][:6] == list(PD.CASOS_MINIMOS))
API.publicar_plantilla(admin=ADMIN)
API.crear_protocolo("O2", user=CUBI)
v = API.protocolo_de_obra("O2", user=CUBI)
check("un protocolo nuevo nace de la v2: faltan los 6 obligatorios",
      v["protocolo"]["plantilla_version"] == 2 and v["protocolo"]["avance"]["obligatorios_faltan"] == 6)
check("no se marca revisado mientras falte un obligatorio, y dice cuál",
      codigo(API.cambiar_estado, "O2", E(version=1, estado="revisado"), user=CUBI) == 409
      and B2.t["protocolos"][1]["estado"] == "borrador")
respuestas = {k: {"valor": {"modo": "sugerido", "sugerido": "s1"}} for k in PD.CASOS_MINIMOS}
respuestas["figuras_mh"] = {"valor": {"modo": "especial", "figuras": {"a": "104B", "b": "999Z"}}}
check("una figura de «Especial» que no está en el catálogo no se guarda",
      codigo(API.guardar_respuestas, "O2", G(version=1, respuestas=respuestas), user=CUBI) == 400 and B2.t["protocolos"][1]["respuestas"] == {})
respuestas["figuras_mh"] = {"valor": {"modo": "especial", "figuras": {"a": "104B", "b": "105b"}}}
v = API.guardar_respuestas("O2", G(version=1, respuestas=respuestas), user=CUBI)
RD = v["protocolo"]["respuestas"]
check("respondidos los 6: cada respuesta dice qué figura lleva cada barra",
      v["protocolo"]["avance"]["obligatorios_faltan"] == 0 and RD["figuras_mh"]["valor"]["figuras"] == {"a": "104B", "b": "105B"}
      and RD["figuras_mh_l"]["valor"] == {"modo": "sugerido", "sugerido": "s1", "figuras": {"a": "102A", "b": "102A", "c": "102A", "d": "102A"}})
v = API.cambiar_estado("O2", E(version=1, estado="revisado"), user=CUBI)
check("con los obligatorios respondidos, se marca revisado", v["protocolo"]["estado"] == "revisado")
porc = {c["clave"]: c for c in API.criterios_de_la_obra("O2", en_curso=1, user=USC)["criterios"]}
check("la lectura para ArmaScanner trae el detalle en texto y las figuras por barra",
      porc["figuras_mh_t"]["valor_texto"] == "2 × 102A" and porc["figuras_mh"]["valor"]["figuras"]["b"] == "105B")

print("\nTEST: el PDF con lo dibujado (Detalle de armadura y tablas dibujadas)")
from armahub import protocolo_laminas as PL  # noqa: E402
# Como los manda la pantalla: el detalle armado (detalle_armadura.js: svg) y una barra aparte (render de ArmaHub, con
# su flecha, sus arcos y el rótulo de un ángulo).
ARMADO = ('<svg xmlns="http://www.w3.org/2000/svg" class="dar-svg" viewBox="0 0 230 64" width="440" height="122" role="img">'
          '<defs><clipPath id="dar_v1"><rect x="0" y="0" width="230" height="64"/></clipPath><clipPath id="dar_v1_0">'
          '<rect x="0" y="0" width="230" height="64"/></clipPath></defs><g clip-path="url(#dar_v1)"><g fill="#E7E9ED">'
          '<rect x="15" y="22" width="200" height="20"/></g><line x1="15" y1="42" x2="215" y2="42" stroke="#475467" stroke-width="1"/>'
          '<polyline clip-path="url(#dar_v1_0)" points="25.8,36.3 18.7,29.3 212,25 200.7,31.2" fill="none" stroke="#104F9E" '
          'stroke-width="2.1"/></g><circle cx="116.3" cy="10.9" r="7.4" fill="#104F9E"/><text x="116.3" y="14" '
          'text-anchor="middle" font-family="Arial, Helvetica, sans-serif" font-weight="700" font-size="9.3" fill="#FFFFFF">1</text></svg>')
PIEZA = ('<svg xmlns="http://www.w3.org/2000/svg" width="160" height="118" viewBox="0 0 160 118" style="max-width:100%; height:auto;">'
         '<defs><marker id="disArw7E" markerWidth="9" markerHeight="9" refX="7" refY="3" orient="auto"><path d="M0,0 L7,3 L0,6 Z"/>'
         '</marker></defs><path d="M 98.9 93.9 L 121.6 93.9 A 2.06 2.06 0 0 0 123.1 90.4 L 58.1 25.4" fill="none" stroke="#104F9E" '
         'stroke-width="2" marker-end="url(#disArw7E)"/><text x="40" y="40" font-size="9" fill="#c62828">α1</text>'
         '<text x="60" y="60" font-size="8" fill="#999">C 15 · 90°</text></svg>')
svg_a, ancho_a, alto_a = PL.svg_para_pdf(ARMADO)
svg_p = PL.svg_para_pdf(PIEZA)[0].decode("utf-8")
check("un dibujo de la pantalla pasa tal cual (con su tamaño y sus recortes)",
      (ancho_a, alto_a) == (230, 64) and b'clip-path="url(#dar_v1_0)"' in svg_a and svg_a.startswith(b"<svg xmlns=\"http://www.w3.org/2000/svg\""))
check("para la hoja: sin flechas (el PDF no las dibuja) y las letras griegas escritas, como en el resto del PDF",
      "marker" not in svg_p and ">alfa1<" in svg_p and "90°" in svg_p and "A 2.06 2.06" in svg_p, svg_p)
MALOS = {"con DOCTYPE": '<svg xmlns="http://www.w3.org/2000/svg"><!DOCTYPE x [<!ENTITY a "b">]></svg>',
         "con imagen": '<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"><image href="file:///etc/passwd"/></svg>',
         "con enlace": '<svg xmlns="http://www.w3.org/2000/svg" xmlns:x="http://www.w3.org/1999/xlink" width="1" height="1">'
                       '<use x:href="#a"/></svg>',
         "con guion": '<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"><script>1</script></svg>',
         "con url externa": '<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"><rect fill="url(http://x.cl/a)"/></svg>',
         "sin espacio de nombres": '<svg width="1" height="1"><rect/></svg>', "que no es SVG": "<html></html>",
         "sin tamaño": '<svg xmlns="http://www.w3.org/2000/svg"><rect/></svg>',
         "enorme": '<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1">' + "<g/>" * 40000 + "</svg>", "vacío": None}


def rechaza(svg):
    try:
        PL.svg_para_pdf(svg)
        return False
    except PL.LaminaInvalida:
        return True


check("no pasa lo que no es un dibujo: " + ", ".join(MALOS), all(rechaza(s) for s in MALOS.values()),
      [k for k, s in MALOS.items() if not rechaza(s)])
CRIT2 = P.criterios_de(API.protocolo_de_obra("O2", user=USC)["protocolo"]["contenido"])
RESP2 = {"figuras_mh": RD["figuras_mh"], "trabas_muro": {"valor": [{"espesor": "20", "b": "14"}, {"espesor": "25"}]}}


def lamina_mala(laminas):
    try:
        PL.laminas_validas(CRIT2, RESP2, laminas)
        return False
    except PL.LaminaInvalida as e:
        return str(e)


buenas = PL.laminas_validas(CRIT2, RESP2, {"figuras_mh": [ARMADO, PIEZA, ""], "trabas_muro": [PIEZA, ""]})
check("las láminas, revisadas contra lo guardado: el detalle (armado + una por barra) y una por fila; la vacía, sin dibujo",
      [x is None for x in buenas["figuras_mh"]] == [False, False, True] and [x is None for x in buenas["trabas_muro"]] == [False, True])
check("no pasan: un criterio que no se dibuja, uno sin respuesta, ni otra cantidad de dibujos",
      lamina_mala({"ubicacion": [ARMADO]}) and lamina_mala({"figuras_mv_excentrico": [ARMADO] * 5})
      and "Figuras para MH" in (lamina_mala({"figuras_mh": [ARMADO, PIEZA]}) or "") and lamina_mala([ARMADO]))
sin = API.pdf_del_protocolo("O2", version=1, user=USC).body
con = API.pdf_con_dibujos("O2", API.PedirPdf(version=1, laminas={"figuras_mh": [ARMADO, PIEZA, PIEZA]}), user=USC).body
check("POST …/pdf: el mismo PDF con el detalle dibujado (vector, más pesado que sin dibujos); el GET sigue igual",
      sin.startswith(b"%PDF") and con.startswith(b"%PDF") and len(con) > len(sin) + 500, (len(sin), len(con)))
check("con un dibujo que no corresponde, 400 y dice por qué",
      codigo(API.pdf_con_dibujos, "O2", API.PedirPdf(version=1, laminas={"figuras_mh": [ARMADO]}), user=USC) == 400
      and codigo(API.pdf_con_dibujos, "O2", API.PedirPdf(version=1, laminas={"figuras_mh": ["<svg>", PIEZA, PIEZA]}), user=USC) == 400)
vista_tabla = API.protocolo_de_obra("O2", user=USC)
vista_tabla["protocolo"]["respuestas"] = dict(vista_tabla["protocolo"]["respuestas"], **RESP2)
hoja_tabla = PDF.InformeProtocolo(vista_tabla, API._croquis, PL.laminas_validas(CRIT2, RESP2, {
    "figuras_mh": [ARMADO, PIEZA, PIEZA], "trabas_muro": [PIEZA, ""]})).build()
check("la tabla dibujada: la figura de cada fila bajo la tabla (y «Sin dibujo» la que no tiene medidas)",
      hoja_tabla.startswith(b"%PDF") and len(hoja_tabla) > len(sin))
check("«Enviar» lleva los mismos dibujos", "laminas" in API.EnviarProtocolo.model_fields)
API.get_conn = lambda: B

print("\nFALLOS: %d" % fallos if fallos else "\nTODO OK")
sys.exit(1 if fallos else 0)
