# 30-nov: en aSa Data › Programación los avisos del reloj (apagado, horarios) y de fallos nunca se
# veían: el bloque del espejo vacío iba al final de pintarTodo y siempre pisaba el texto. Orden
# correcto: primero espejo vacío o reloj; después, encima, los fallos.
import io, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JS = io.open(os.path.join(ROOT, "armahub", "static", "js", "features", "programacion", "dashboards.js"),
             encoding="utf-8").read()
fallos = 0


def check(n, c):
    global fallos
    print(("  OK  " if c else "  XX  ") + n)
    if not c:
        fallos += 1


i = JS.index("function pintarTodo()")
cuerpo = JS[i:JS.index("\n  }\n", i)]
pos = {k: cuerpo.find(k) for k in ("esp.filas_anio", "avisoReloj(", "avisoFallosReloj(esp)", "avisoIntentoFallido(esp")}
check("pintarTodo llama a los cuatro avisos", all(v >= 0 for v in pos.values()))
check("el espejo vacío y el reloj van antes que los fallos (los fallos no se pisan)",
      pos["esp.filas_anio"] < pos["avisoFallosReloj(esp)"] and pos["avisoReloj("] < pos["avisoFallosReloj(esp)"]
      and pos["avisoFallosReloj(esp)"] < pos["avisoIntentoFallido(esp"])
check("ya no se borra el aviso después de pintarlo",
      not re.search(r"avisoIntentoFallido\(esp, intento\);[\s\S]*dshAviso'\)\.innerHTML = ''", cuerpo))

print("\nFALLOS: %d" % fallos if fallos else "\nTODO OK")
sys.exit(1 if fallos else 0)
