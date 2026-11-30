# 30-nov: «Editar» en la ficha de una obra no abría nada. openEditObraModal limpiaba el formulario
# de «nueva constructora» (editObraNewConst*), que salió de app.html al centralizar Clientes (5L.11),
# y se caía con TypeError antes de mostrar la ventana. Regla: todo id editObra* que lee obras.js
# tiene que existir en la página.
import io, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JS = io.open(os.path.join(ROOT, "armahub", "static", "js", "features", "cubicacion", "obras.js"), encoding="utf-8").read()
HTM = "".join(io.open(os.path.join(r, f), encoding="utf-8").read()
              for r, _, fs in os.walk(os.path.join(ROOT, "armahub", "templates")) for f in fs if f.endswith(".html"))
fallos = 0


def check(nombre, cond):
    global fallos
    print(("  OK  " if cond else "  XX  ") + nombre)
    if not cond:
        fallos += 1


usados = sorted(set(re.findall(r"getElementById\('(editObra[A-Za-z]*)'\)", JS)))
faltan = [i for i in usados if 'id="%s"' % i not in HTM]
check("los %d ids editObra* que usa obras.js existen en las plantillas%s"
      % (len(usados), "" if not faltan else " (faltan: %s)" % ", ".join(faltan)), usados and not faltan)
check("ya no queda el formulario de «nueva constructora» dentro de Editar obra", "NewConst" not in JS)

print("\nFALLOS: %d" % fallos if fallos else "\nTODO OK")
sys.exit(1 if fallos else 0)
