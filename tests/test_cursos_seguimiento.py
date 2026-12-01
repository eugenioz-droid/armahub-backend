# 30-nov: Cursos › Seguimiento (sólo admin). Una fila por persona y curso que haya empezado:
# láminas vistas de las del curso, evaluaciones rendidas, promedio de mejores y última actividad.
import os, sys, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("ARMAHUB_INIT_DB", "0")
os.environ.setdefault("JWT_SECRET", "prueba-local-cursos-xxxxxxxxxxxxxxxxxxxxxxxxxxxx")
fallos = 0


def check(n, c):
    global fallos
    print(("  OK  " if c else "  XX  ") + n)
    if not c:
        fallos += 1


from armahub import cursos

curso = next(c for c in cursos.todos() if c["id"] == "bim-hormigon-armado")
lams = cursos.laminas_de(curso)
t1, t2 = dt.datetime(2026, 11, 29, 10), dt.datetime(2026, 11, 30, 9)


class Cur:
    def execute(self, sql, params=None):
        self.sql = sql

    def fetchall(self):
        if "FROM curso_vista" in self.sql:
            return [("ana@x.cl", "bim-hormigon-armado", lams[0], t1), ("ana@x.cl", "bim-hormigon-armado", lams[1], t2),
                    ("ana@x.cl", "bim-hormigon-armado", "lamina-que-ya-no-existe", t1),
                    ("beto@x.cl", "curso-borrado", "x", t2)]
        if "FROM curso_intento" in self.sql:
            return [("ana@x.cl", "bim-hormigon-armado", "e1", 80, t1), ("ana@x.cl", "bim-hormigon-armado", "e2", 60, t1)]
        if "FROM users" in self.sql:
            return [("ana@x.cl", "Ana", "Pérez")]
        return []


filas = cursos.seguimiento(Cur())
check("una fila por persona y curso existente (el curso borrado no aparece)", len(filas) == 1)
f = filas[0]
check("cuenta sólo las láminas que siguen en el curso", f["vistas"] == 2 and f["laminas"] == len(lams))
check("evaluaciones rendidas y promedio de mejores", f["rendidas"] == 2 and f["mejor"] == 70)
check("nombre de la persona y última actividad", f["persona"] == "Ana Pérez" and f["ultima"].startswith("2026-11-30"))

from fastapi.testclient import TestClient
from armahub.main import create_app
from armahub import auth
app = create_app()
c = TestClient(app)
check("sin sesión no entra", c.get("/api/v1/cursos-seguimiento").status_code in (401, 403))
app.dependency_overrides[auth.get_current_user] = lambda: {"email": "otro@x.cl", "role": "miembro"}
check("un usuario que no es admin no entra", c.get("/api/v1/cursos-seguimiento").status_code == 403)

print("\nFALLOS: %d" % fallos if fallos else "\nTODO OK")
sys.exit(1 if fallos else 0)
