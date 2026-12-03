# -*- coding: utf-8 -*-
"""ESTILOS DE CADA PESTAÑA, SIN FUGAS (3-dic).

Todas las pestañas viven en la misma página (app.html las incluye), así que una regla de
<style> de una pestaña vale en todas. El 3-dic la regla «.cur» de Cursos (contenedor
flexible) apiló las columnas Detectados / No aplican / Aplican de Revisión de barras,
que usaban la clase «cur» con otro sentido.

Regla: la clase con la que parte una regla de la pestaña X (su «raíz») no se usa como
clase en el código de otro módulo. Lo compartido que hoy vive en una pestaña queda en
CONOCIDOS (base, como el medidor de calidad): no puede crecer; un componente nuevo
compartido va a una hoja común, no al <style> de una pestaña.

Correr con: python tests/test_estilos_pestanas.py
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TABS = os.path.join(ROOT, "armahub", "templates", "tabs")
fallos = 0


def check(nombre, cond):
    global fallos
    print(("  OK  " if cond else "  XX  ") + nombre)
    if not cond:
        fallos += 1


# (pestaña, clase raíz) que hoy se usan desde otro módulo a propósito.
CONOCIDOS = {
    ("agregar_cubicacion2", c) for c in ("ac2cell", "ac2loterow", "ac2tab")
} | {
    ("asa_data", c) for c in ("atrg", "consbar", "consfila", "conslargo", "consnom", "consnum", "conspct",
                              "dshbar", "dshbarra", "dshbl", "dshchips", "dshres", "dshsep", "dsht",
                              "dshvacio", "menskpi", "mensq", "stk")
} | {
    ("auditorias", "header"),  # sólo al imprimir: esconde la cabecera de la app
    ("catalogo", "tplChip"), ("catalogo", "tplChipGrupo"), ("catalogo", "tplChipLbl"),
    ("programacion", "prgaviso"),
    ("reclamos", "dshchips"),
} | {
    ("rec_dashboards", c) for c in ("cavacio", "dshchips", "imprimiendo-indicadores", "inbar", "inkpi",
                                    "rhbarra", "rhcurso")
}


def _leer(ruta):
    with open(ruta, encoding="utf-8", errors="ignore") as f:
        return f.read()


def raices(html):
    """Primera clase del primer tramo de cada selector del <style> de la pestaña."""
    css = "\n".join(re.findall(r"<style[^>]*>(.*?)</style>", html, re.S))
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    out = set()
    for sel in re.findall(r"([^{}]+)\{", css):
        for s in sel.split(","):
            s = s.strip()
            if not s or s.startswith("@"):
                continue
            primero = re.split(r"[\s>+~]+", s)[0]
            if primero.startswith("#"):
                continue
            clases = re.findall(r"\.([A-Za-z_][\w-]*)", primero)
            if clases:
                out.add(clases[0])
    return out


def clases_usadas(txt):
    usadas = set()
    for grupo in re.findall(r"class(?:Name)?\s*=\s*\\?[\"']([^\"'\\]*)", txt):
        usadas.update(grupo.split())
    usadas.update(re.findall(r"classList\.(?:add|toggle|remove|contains)\(\s*['\"]([\w-]+)", txt))
    return usadas


def _archivos():
    for base, ext in (("armahub/static/js", ".js"), ("armahub/templates", ".html")):
        for d, _, fs in os.walk(os.path.join(ROOT, base)):
            for f in fs:
                if f.endswith(ext):
                    ruta = os.path.join(d, f)
                    yield os.path.relpath(ruta, ROOT).replace("\\", "/"), _leer(ruta)


def _es_suyo(tab, ruta):
    return ruta == "armahub/templates/tabs/%s.html" % tab or ("/features/%s/" % tab) in ruta


USOS = {}
for ruta, txt in _archivos():
    for c in clases_usadas(txt):
        USOS.setdefault(c, set()).add(ruta)

DEFS = {f[:-5]: raices(_leer(os.path.join(TABS, f))) for f in os.listdir(TABS) if f.endswith(".html")}

print("\nLA RAÍZ DE LOS ESTILOS DE UNA PESTAÑA NO SE USA EN OTRO MÓDULO")
nuevos = sorted("%s: .%s en %s" % (tab, c, ", ".join(sorted(r for r in USOS.get(c, ()) if not _es_suyo(tab, r))))
                for tab, cs in DEFS.items() for c in cs
                if (tab, c) not in CONOCIDOS and any(not _es_suyo(tab, r) for r in USOS.get(c, ())))
for n in nuevos:
    print("        " + n)
check("ninguna clase raíz nueva compartida entre pestañas", not nuevos)
check("la base no se queda con pares que ya no existen (si uno se arregló, se saca de CONOCIDOS)",
      all(c in DEFS.get(tab, ()) for tab, c in CONOCIDOS))

print("\nEL CASO DEL 3-DIC")
CURSOS = _leer(os.path.join(TABS, "cursos.html"))
REV = _leer(os.path.join(ROOT, "armahub", "static", "js", "features", "auditorias", "revision.js"))
check("Cursos cuelga sus estilos de su propio contenedor (.cursos), no de «.cur»",
      '<div class="arm-ds cursos">' in CURSOS and "cur" not in raices(CURSOS))
check("las columnas de hallazgos de Revisión de barras usan su clase propia (hal)",
      REV.count('class="num hal ') == 6 and 'class="num cur ' not in REV)

print("\nFALLOS: %d" % fallos if fallos else "\nTODO OK")
sys.exit(1 if fallos else 0)
