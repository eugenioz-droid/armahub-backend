# -*- coding: utf-8 -*-
"""
PROGRAMA C&D › PEDIDOS (2-dic, SPECS §18.4) — darle fecha a un pedido nuevo y llevar el registro.

«Buscar fecha»: con los kilos por grupo, ArmaHub recorre el programa desde la fecha pedida y
propone los primeros días donde el pedido cabe entero; Planificación elige y lo registra. El
registro reemplaza la hoja «+ 10 días» de la planilla: los días hábiles entre el correo y la
fecha programada se calculan solos, y los de más de DIAS_LIMITE quedan marcados.
"""
import json
from datetime import date, timedelta

from . import programa_cyd as P

DIAS_LIMITE = 10
CANDIDATOS = 5
# Hasta dónde se busca: dos meses de programa.
DIAS_BUSQUEDA = 62


def _fecha(v, nombre: str, obligatoria: bool = False):
    if not v:
        if obligatoria:
            raise P.ErrorPrograma("Falta la %s." % nombre)
        return None
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        raise P.ErrorPrograma("%s inválida." % nombre.capitalize())


def _kilos(kg: dict) -> dict:
    out = {g: P._kg_valido((kg or {}).get(g)) for g in P.GRUPOS}
    if not any(out.values()):
        raise P.ErrorPrograma("Escribe los kilos del pedido.")
    return out


def buscar(cur, kg: dict, desde: str, correo: str = None, hoy: date = None) -> dict:
    """Los primeros días donde el pedido cabe entero, desde la fecha pedida (o mañana)."""
    hoy = hoy or date.today()
    pedido = _kilos(kg)
    inicio = max(_fecha(desde, "fecha solicitada") or hoy, hoy + timedelta(days=1))
    base_correo = _fecha(correo, "fecha del correo") or hoy
    fer = P.feriados(cur)
    dias = P.dias_de(cur, inicio, inicio + timedelta(days=DIAS_BUSQUEDA))
    aptos = [d for d in dias if P.cabe(d, pedido)][:CANDIDATOS]
    for d in aptos:
        d["habiles"] = P.habiles_entre(base_correo, date.fromisoformat(d["fecha"]), fer)
    return {"pedido": pedido, "desde": inicio.isoformat(), "candidatos": aptos, "limite": DIAS_LIMITE}


def _diametros(kg: dict) -> str:
    fino = any(kg.get(g) for g in P.FINO)
    if fino and kg.get("g"):
        return "Fino y grueso"
    return "Fino" if fino else "Grueso"


def registrar(cur, datos: dict, email: str) -> int:
    kg = _kilos(datos.get("kg"))
    programada = _fecha(datos.get("fecha_programada"), "fecha programada", True)
    cliente = (datos.get("cliente") or "").strip()[:160]
    if not cliente:
        raise P.ErrorPrograma("Falta el cliente u obra.")
    cur.execute("""INSERT INTO cyd_pedidos (fecha_correo, cliente, kg, kg_total, fecha_solicitada, fecha_programada,
                                            diametros, comentario, origen, creado_por)
                   VALUES (%s, %s, %s::jsonb, %s, %s, %s, %s, %s, 'armahub', %s) RETURNING id""",
                (_fecha(datos.get("fecha_correo"), "fecha del correo") or date.today(), cliente,
                 json.dumps(kg), sum(kg.values()), _fecha(datos.get("fecha_solicitada"), "fecha solicitada"),
                 programada, _diametros(kg), (datos.get("comentario") or "").strip()[:300] or None, email))
    return cur.fetchone()[0]


def listar(cur, solo_limite: bool = False) -> dict:
    fer = P.feriados(cur)
    cur.execute("""SELECT id, fecha_correo, cliente, kg_total, fecha_solicitada, fecha_programada, diametros,
                          comentario, origen, creado_por, creado_el
                     FROM cyd_pedidos ORDER BY fecha_correo DESC NULLS LAST, id DESC LIMIT 2000""")
    filas = []
    for r in cur.fetchall():
        habiles = P.habiles_entre(r[1], r[5], fer)
        if solo_limite and habiles <= DIAS_LIMITE:
            continue
        filas.append({"id": r[0], "fecha_correo": _iso(r[1]), "cliente": r[2], "kg": float(r[3] or 0),
                      "fecha_solicitada": _iso(r[4]), "fecha_programada": _iso(r[5]), "diametros": r[6] or "",
                      "comentario": r[7] or "", "origen": r[8], "creado_por": r[9] or "",
                      "habiles": habiles, "sobre_limite": habiles > DIAS_LIMITE})
    return {"pedidos": filas, "limite": DIAS_LIMITE}


def quitar(cur, pedido_id: int, user: dict) -> None:
    cur.execute("SELECT creado_por, origen FROM cyd_pedidos WHERE id = %s", (pedido_id,))
    r = cur.fetchone()
    if not r:
        raise P.ErrorPrograma("Ese pedido no existe.")
    if user.get("role") not in P.ROLES_SIEMPRE and r[0] != user.get("email"):
        raise P.ErrorPrograma("Sólo quien lo registró puede quitarlo.")
    cur.execute("DELETE FROM cyd_pedidos WHERE id = %s", (pedido_id,))


def _iso(d):
    return d.isoformat() if d else None
