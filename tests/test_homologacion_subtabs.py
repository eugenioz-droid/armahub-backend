# Homologación al Sistema de Diseño Armacero, paso 3 (30-nov): las sub-tabs de nivel 2 se ven
# igual en toda la app. Una clase (.subtab / .activa en app.css) y los switch de cada módulo sólo
# ponen o quitan .activa; antes cada módulo pintaba su color a mano (rojo, azul, café, teal...).
# Excepción decidida por el usuario: Auditorías sigue en azul de marca (no entra acá).
import io, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
A = os.path.join(ROOT, "armahub")
fallos = 0


def check(nombre, cond):
    global fallos
    print(("  OK  " if cond else "  XX  ") + nombre)
    if not cond:
        fallos += 1


def leer(*p):
    return io.open(os.path.join(A, *p), encoding="utf-8").read()


CSS = leer("static", "css", "app.css")
check("app.css define .subtab con los tokens (gris apagado; verde en la activa)",
      ".subtab.activa { color: var(--arm-green-ink); border-bottom-color: var(--arm-green); }" in CSS
      and "color: var(--arm-text-muted);" in CSS)
check("...y el hover de la sub-tab no toma el fondo verde de button:hover",
      ".subtab:hover { color: var(--arm-text); background: none; }" in CSS)

SWITCH = r"(switchRecSubTab|switchDashSubTab|prgSubTab|switchCatSubTab|switchAdminSubTab|switchRecSettingsTab|switchCliSubTab)\("
PANTALLAS = ["admin", "catalogo", "clientes", "programacion", "reclamos", "rec_dashboards", "rec_settings"]
for t in PANTALLAS:
    html = leer("templates", "tabs", t + ".html")
    botones = [b for b in re.findall(r"<button[^>]*>", html) if re.search(SWITCH, b)]
    sin_clase = [b for b in botones if 'subtab' not in b or 'style=' in b]
    activas = [b for b in botones if 'activa' in b]
    check("%s: %d sub-tabs con la clase y sin estilo a mano, una sola activa al cargar"
          % (t, len(botones)), botones and not sin_clase and len(activas) == 1)

JS = {
    "admin/index.js": "btn.classList.toggle('activa'",
    "catalogo/index.js": "b.classList.toggle('activa', k === sub)",
    "clientes/index.js": "b.classList.toggle('activa', k === sub)",
    "reclamos/dashboards.js": "btn.classList.toggle('activa', key === sub)",
    "reclamos/settings.js": "b.classList.toggle('activa', key === sub)",
    "programacion/index.js": "b.classList.toggle('activa', on)",
}
for f, marca in JS.items():
    js = leer("static", "js", "features", *f.split("/"))
    check("%s cambia de sub-tab poniendo .activa, sin colores a mano" % f,
          marca in js and not re.search(r"\.style\.borderBottomColor\s*=", js))

print("\nFALLOS: %d" % fallos if fallos else "\nTODO OK")
sys.exit(1 if fallos else 0)
