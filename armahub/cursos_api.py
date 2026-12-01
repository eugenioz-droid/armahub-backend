# -*- coding: utf-8 -*-
"""
CURSOS (28-nov, SPECS §17) — las rutas. La lógica vive en cursos.py; acá el permiso y la conexión.

Entra todo el personal interno; el rol cliente no (ni ve la caluga). Cada uno ve y guarda lo suyo.
"""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import cursos
from .auth import get_current_user, require_admin
from .db import get_conn

router = APIRouter(tags=["cursos"])


def _hacer(user, funcion, *args):
    if user.get("role") == "cliente":
        raise HTTPException(status_code=403, detail="Los cursos son para el personal interno.")
    with get_conn() as conn:
        with conn.cursor() as cur:
            try:
                return funcion(cur, user.get("email", ""), *args)
            except cursos.ErrorCurso as e:
                raise HTTPException(status_code=400, detail=str(e))


class VistaBody(BaseModel):
    lamina: str


class RendirBody(BaseModel):
    respuestas: dict = {}
    nota: Optional[str] = None


@router.get("/cursos")
def cursos_catalogo(user=Depends(get_current_user)):
    """Los cursos en su orden, con el avance de quien mira."""
    return {"cursos": _hacer(user, cursos.catalogo)}


@router.get("/cursos-seguimiento")
def cursos_seguimiento(user=Depends(require_admin)):
    """Sólo admin: quién avanzó cuánto en cada curso (láminas vistas y evaluaciones rendidas)."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            return {"filas": cursos.seguimiento(cur)}


@router.get("/cursos/{curso_id}")
def cursos_detalle(curso_id: str, user=Depends(get_current_user)):
    """Un curso para estudiarlo, sin las respuestas, con lo visto y lo rendido."""
    return _hacer(user, cursos.detalle, curso_id)


@router.post("/cursos/{curso_id}/vistas")
def cursos_vista(curso_id: str, body: VistaBody, user=Depends(get_current_user)):
    _hacer(user, cursos.marcar_vista, curso_id, body.lamina)
    return {"ok": True}


@router.post("/cursos/{curso_id}/evaluaciones/{ev_id}")
def cursos_rendir(curso_id: str, ev_id: str, body: RendirBody, user=Depends(get_current_user)):
    """Corrige y guarda el intento; devuelve el detalle con las explicaciones."""
    return _hacer(user, cursos.rendir, curso_id, ev_id, body.respuestas)
