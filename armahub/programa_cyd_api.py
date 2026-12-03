# -*- coding: utf-8 -*-
"""
PROGRAMA C&D (2-dic, SPECS §18) — las rutas de la caluga. La lógica vive en programa_cyd*.py;
acá sólo el permiso, la conexión y el registro en audit_log.

Entran administración y el área de programa_cyd.AREAS (Planificación). Un usuario fuera de esa
área recibe 403 aunque conozca la ruta: la caluga ni siquiera le aparece (registry.js, `areas`).
"""
import io
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from . import programa_cyd as P
from . import programa_cyd_cambios as C
from . import programa_cyd_capacidad as CAP
from . import programa_cyd_pedidos as PED
from . import programa_cyd_reportes as R
from .asa import AsaError
from .auth import get_current_user
from .db import audit, get_conn

router = APIRouter(tags=["programa_cyd"])


def _hacer(user, funcion, *args, escribe: bool = False):
    """Abre la conexión, revisa el permiso y traduce lo que el usuario puede corregir (400)."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            if not P.puede(cur, user):
                raise HTTPException(status_code=403, detail="Tu área no tiene acceso al Programa C&D.")
            try:
                r = funcion(cur, *args)
            except P.ErrorPrograma as e:
                raise HTTPException(status_code=400, detail=str(e))
        if escribe:
            conn.commit()
    return r


def _email(user) -> str:
    return user.get("email", "?")


# ---------------------------------------------------------------------------
# Programa
# ---------------------------------------------------------------------------
@router.get("/programa-cyd/programa")
def ver_programa(desde: Optional[str] = None, semanas: Optional[int] = 4, mes: Optional[str] = None,
                 user=Depends(get_current_user)):
    return _hacer(user, P.programa, desde, semanas, None, mes)


@router.get("/programa-cyd/dia/{fecha}")
def ver_dia(fecha: str, user=Depends(get_current_user)):
    return _hacer(user, P.dia, fecha)


@router.post("/programa-cyd/traer")
def traer_de_asa(user=Depends(get_current_user)):
    """El mismo refresco del reloj (pedidos que cambiaron + programación de planta) y, detrás,
    la revisión de cambios. Para no esperar al próximo turno."""
    from . import asa, asa_sync
    _hacer(user, lambda cur: None)
    if not asa.configurado():
        raise HTTPException(status_code=503, detail="aSa no está configurado.")
    try:
        asa_sync.sincronizar_incremental(lanzado_por=_email(user))
        asa_sync.sincronizar_planta(lanzado_por=_email(user))
    except AsaError as e:
        raise HTTPException(status_code=502, detail="aSa no respondió: %s" % e)
    r = _hacer(user, C.revisar, escribe=True)
    audit(_email(user), "programa_cyd_traer", "%d códigos, %d cambios" % (r["codigos"], r["cambios"]))
    return r


# ---------------------------------------------------------------------------
# Cambios
# ---------------------------------------------------------------------------
class MarcarBody(BaseModel):
    ids: list = []
    estado: str
    nota: Optional[str] = None


@router.get("/programa-cyd/cambios")
def ver_cambios(estado: str = "pendiente", tipo: str = "", user=Depends(get_current_user)):
    return _hacer(user, C.listar, estado, tipo)


@router.post("/programa-cyd/cambios/marcar")
def marcar_cambios(body: MarcarBody, user=Depends(get_current_user)):
    n = _hacer(user, C.marcar, body.ids, body.estado, body.nota, _email(user), escribe=True)
    audit(_email(user), "programa_cyd_cambios", "%d → %s" % (n, body.estado))
    return {"ok": True, "n": n}


# ---------------------------------------------------------------------------
# Pedidos
# ---------------------------------------------------------------------------
class BuscarBody(BaseModel):
    kg: dict = {}
    fecha_solicitada: Optional[str] = None
    fecha_correo: Optional[str] = None


class PedidoBody(BaseModel):
    cliente: str = ""
    kg: dict = {}
    fecha_correo: Optional[str] = None
    fecha_solicitada: Optional[str] = None
    fecha_programada: Optional[str] = None
    comentario: Optional[str] = None


@router.post("/programa-cyd/buscar")
def buscar_fecha(body: BuscarBody, user=Depends(get_current_user)):
    return _hacer(user, PED.buscar, body.kg, body.fecha_solicitada, body.fecha_correo)


@router.get("/programa-cyd/pedidos")
def ver_pedidos(sobre_limite: bool = False, user=Depends(get_current_user)):
    return _hacer(user, PED.listar, sobre_limite)


@router.post("/programa-cyd/pedidos")
def registrar_pedido(body: PedidoBody, user=Depends(get_current_user)):
    pid = _hacer(user, PED.registrar, body.dict(), _email(user), escribe=True)
    audit(_email(user), "programa_cyd_pedido", "%s → %s" % (body.cliente, body.fecha_programada), "cyd_pedidos", str(pid))
    return {"ok": True, "id": pid}


@router.delete("/programa-cyd/pedidos/{pedido_id}")
def quitar_pedido(pedido_id: int, user=Depends(get_current_user)):
    _hacer(user, PED.quitar, pedido_id, user, escribe=True)
    audit(_email(user), "programa_cyd_pedido_quitar", None, "cyd_pedidos", str(pedido_id))
    return {"ok": True}


# ---------------------------------------------------------------------------
# Capacidad (la manda la planta; Planificación la escribe o la pega y la valida)
# ---------------------------------------------------------------------------
class CeldaBody(BaseModel):
    fecha: str
    grupo: str
    t: Optional[str] = None


class LoteBody(BaseModel):
    dias: list = []


class ValidarBody(BaseModel):
    fechas: list = []


class ReabrirBody(BaseModel):
    fecha: str


@router.get("/programa-cyd/capacidad")
def ver_capacidad(desde: Optional[str] = None, semanas: Optional[int] = 4, solo_pendientes: bool = False,
                  mes: Optional[str] = None, user=Depends(get_current_user)):
    return _hacer(user, CAP.tabla, desde, semanas, solo_pendientes, None, mes)


@router.post("/programa-cyd/capacidad/celda")
def guardar_celda(body: CeldaBody, user=Depends(get_current_user)):
    return _hacer(user, CAP.guardar_celda, body.fecha, body.grupo, body.t, _email(user), escribe=True)


@router.post("/programa-cyd/capacidad/lote/previa")
def previa_lote(body: LoteBody, user=Depends(get_current_user)):
    return _hacer(user, CAP.previa_lote, body.dias)


@router.post("/programa-cyd/capacidad/lote")
def guardar_lote(body: LoteBody, user=Depends(get_current_user)):
    r = _hacer(user, CAP.guardar_lote, body.dias, _email(user), escribe=True)
    audit(_email(user), "programa_cyd_capacidad", "pegados %d días, %d validados sin tocar" % (r["n"], len(r["bloqueados"])))
    return dict(r, ok=True)


@router.post("/programa-cyd/capacidad/validar")
def validar_capacidad(body: ValidarBody, user=Depends(get_current_user)):
    r = _hacer(user, CAP.validar, body.fechas, _email(user), escribe=True)
    audit(_email(user), "programa_cyd_validar", "%d días: %s" % (r["n"], ", ".join(str(f) for f in body.fechas)[:300]))
    return dict(r, ok=True)


@router.post("/programa-cyd/capacidad/reabrir")
def reabrir_capacidad(body: ReabrirBody, user=Depends(get_current_user)):
    r = _hacer(user, CAP.reabrir, body.fecha, user, escribe=True)
    audit(_email(user), "programa_cyd_reabrir", body.fecha)
    return dict(r, ok=True)


# ---------------------------------------------------------------------------
# Reportes
# ---------------------------------------------------------------------------
@router.get("/programa-cyd/reportes")
def ver_reportes(periodo: str = "proximas4", user=Depends(get_current_user)):
    return _hacer(user, R.reportes, periodo)


@router.get("/programa-cyd/excel")
def descargar_excel(desde: Optional[str] = None, semanas: Optional[int] = 4, user=Depends(get_current_user)):
    from urllib.parse import quote
    d = _hacer(user, P.programa, desde, semanas)
    buf = io.BytesIO()
    R.libro(d["dias"]).save(buf)
    nombre = "Programa C&D %s.xlsx" % d["desde"]
    return Response(content=buf.getvalue(),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": "attachment; filename=\"%s\"; filename*=UTF-8''%s"
                             % (nombre.replace("&", "y"), quote(nombre))})
