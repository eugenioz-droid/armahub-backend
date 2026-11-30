"""5N-B — Backend de "Agregar Cubicación" (ingreso manual de barras).

Un LOTE agrupa las barras que un cubicador ingresa juntos (provenance, gemelo del
import_id del CSV). Las barras creadas aquí llevan origen='manual', import_id=NULL,
lote_id, y sobreviven a cualquier reimport (invariante de canales, 5N.1).

Endpoints:
  POST /lotes                     -> crea un lote 'borrador' para una obra
  POST /lotes/{id}/terminar       -> cierra el lote ('terminada'); bloquea edición desde acá
  POST /lotes/{id}/barras         -> agrega 1..N barras al lote (transaccional). Con
                                     `instancia` en el cuerpo, crea además la ESTRUCTURA
                                     del modelador en la MISMA transacción y cuelga las
                                     barras de ella (o entran las dos cosas, o ninguna).
  GET  /lotes/{id}                -> estado del lote + sus barras

Reglas:
- Permiso: mismo que editar barras (_puede_editar_barras): miembro del área cubicaciones
  o admin/admin_calidad. Cualquier obra.
- id_unico manual = 'M-' + uuid corto (nunca colisiona con el id_unico del CSV, que es
  ID_PROYECTO/PLANO/ID de ArmaDetailer).
- largo_total AUTOMÁTICO = suma de los lados de la figura (radio no suma). Hook aislado
  para ampliar a barras redondas/estribos a futuro.
- peso = teórico * (1 + factor_peso_obra/100). Factor default 0.
- Al crear barras se marca el sector 'modificado' (evento de sector_estado, 5N.4).
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime, timezone
import uuid

from psycopg.errors import UniqueViolation

from .db import get_conn, audit
from .peso import peso_unitario_kg
from .auth import get_current_user
from . import cache as _cache
from .diametros import DIAM_ESTANDAR as _DIAM_ESTANDAR, cod_prod_de_diam

router = APIRouter()


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


def _peso_teorico(diam, largo):
    """M1.3: delega en peso.py (fórmula única de la plataforma)."""
    return peso_unitario_kg(diam, largo)


def _largo_desde_figura(fuente, figura, dims):
    """largo_total AUTOMÁTICO = suma de los lados (dims) que la figura USA. El radio NO
    suma; sin desarrollo real de dobleces (5N.7). HOOK: aislado para ampliar a barras
    redondas/estribos circulares a futuro sin tocar el resto. Reusa largo_desde_lados
    del catálogo (la fuente de verdad de qué lados usa cada figura).
    `fuente`: cursor o CatalogoFiguras ya leído (ver catalogo.get_figura)."""
    from .catalogo import largo_desde_lados
    if not figura:
        # Sin figura del catálogo: no se puede derivar → 0 (el front puede exigir figura).
        return None
    return largo_desde_lados(fuente, figura, dims)


def _figuras_del_lote(cur, barras):
    """El catálogo que necesita ESTA tanda, en UNA consulta (ver catalogo.CatalogoFiguras).
    El conjunto sale de la MISMA lista que después se valida barra por barra, así que no
    puede faltar ninguno."""
    from .catalogo import cargar_figuras
    return cargar_figuras(cur, {b.figura for b in barras if b.figura})


def _valores_barra(fuente, b, i, factor):
    """Valida UNA barra del payload y devuelve todo lo que se DERIVA de ella
    (dims, largo, peso unitario y total, cantidad total, PROD).

    Es la fuente ÚNICA de esas reglas. Antes vivían escritas dentro del alta de barras;
    el sync de una estructura del modelador necesita EXACTAMENTE las mismas (misma
    validación de ubicación, misma geometría contra el catálogo, mismo largo por suma de
    lados, mismo factor de peso de la obra), y copiarlas habría garantizado que los dos
    caminos se separaran con el tiempo. Lanza las MISMAS HTTPException que antes: el
    mensaje que ve el usuario no cambia.

    `fuente`: DE DÓNDE SALE LA FIGURA — el catálogo ya leído para toda la tanda
    (_figuras_del_lote) o, para una barra suelta, el cursor. No recibe el cursor
    A PROPÓSITO cuando trabaja sobre una tanda: así el bucle por barra no tiene con qué
    consultar la BD, que es exactamente el N+1 que costaba 2 SELECT por barra (ver
    catalogo.CatalogoFiguras). La VALIDACIÓN es idéntica en los dos casos: lo único que
    cambia es de dónde sale la figura.
    """
    from .catalogo import validar_geometria
    # UBICACIÓN OBLIGATORIA (defensa server-side, fuente de verdad): ninguna barra
    # manual se guarda sin ciclo, eje y sector. Antes eran Optional y se insertaba
    # NULL en silencio → lotes "corruptos" sin contexto. Se rechaza TODA la tanda.
    faltan = [n for n, val in (("sector", b.sector), ("piso", b.piso), ("ciclo", b.ciclo), ("eje", b.eje))
              if not (val or "").strip()]
    if faltan:
        raise HTTPException(status_code=400, detail={
            "msg": "Falta ubicación obligatoria (" + ", ".join(faltan) + ") en la barra " + str(i + 1) + ".",
            "barra_idx": i, "faltan": faltan,
        })
    dims = {f"dim_{L}": getattr(b, f"dim_{L}") for L in "abcdefghi"}
    dims.update({a: getattr(b, a) for a in ("ang1", "ang2", "ang3", "ang4")})
    dims["radio"] = b.radio
    # Validar la geometría contra el catálogo (misma regla que el Bar Manager):
    # la figura exige valor en SUS slots y vacío en los demás. Si no cuadra, se
    # rechaza TODA la tanda (transaccional) con detalle de qué barra/slots fallan
    # → no se crean barras con geometría inválida (data siempre buena).
    if b.figura:
        v = validar_geometria(fuente, b.figura, dims)
        if not v.get("ok"):
            raise HTTPException(status_code=400, detail={
                "msg": "Geometría inválida en la barra " + str(i + 1) + " (figura " + str(b.figura) + ").",
                "barra_idx": i, "figura": b.figura,
                "slots_sobran": v.get("slots_sobran", []),
                "slots_faltan": v.get("slots_faltan", []),
                "errores": v.get("errores", []),
            })
    largo, peso_u, peso_t, cant_total = _peso_y_cantidad(fuente, b.figura, dims, b.diam, b.cant, b.mult, factor)
    return {"largo": largo, "peso_u": peso_u, "peso_t": peso_t, "cant_total": cant_total,
            # PROD (cod_proyecto) se DERIVA del diámetro (no lo ingresa el usuario).
            "cod_prod": cod_prod_de_diam(b.diam)}


def _peso_y_cantidad(fuente, figura, dims, diam, cant, mult, factor):
    """(largo, peso unitario, peso total, cantidad total) de una barra: largo por suma de
    lados de la figura, peso teórico con el factor de peso de la obra, cantidad = cant ×
    mult. La MISMA cuenta para el alta, la regeneración y el duplicado."""
    largo = _largo_desde_figura(fuente, figura, dims)
    peso_u = _peso_teorico(diam, largo)
    if peso_u is not None:
        peso_u = peso_u * (1 + factor / 100.0)
    cant_total = (cant or 0) * (mult or 1)
    peso_t = (peso_u * cant_total) if (peso_u is not None) else None
    return largo, peso_u, peso_t, cant_total


def _origen_valido(origen):
    """Sólo se aceptan los orígenes propios de ESTE canal. Cualquier otro cae a
    'manual': no se permite inyectar 'csv'/'pedido' desde aquí (invariante de canales).
    'template' = barra nacida del editor 3D — su clasificación propia, la que permite
    distinguirla en un despiece donde también hay barras del CSV y del ingreso manual.
    'enfierrador' = la etiqueta NUEVA que estampa el Template Editor en modo obra;
    convive con 'template' (histórico, que NO se migra: no se reescribe data del
    usuario). El vínculo de raíz sigue siendo template_instancia_id — el origen es
    solo la etiqueta del canal."""
    o = (origen or "manual").strip().lower()
    return o if o in ("manual", "template", "enfierrador") else "manual"


def _id_unico_manual():
    """id_unico de barra manual: prefijo 'M-' + uuid corto. Nunca colisiona con el
    id_unico del CSV (ID_PROYECTO/PLANO/ID de ArmaDetailer)."""
    return "M-" + uuid.uuid4().hex[:12].upper()


def _factor_peso(cur, id_proyecto):
    """Factor de peso de la obra (%). Default 0 (no altera). peso = teorico*(1+f/100)."""
    try:
        cur.execute("SELECT factor_peso FROM proyectos WHERE id_proyecto = %s", (id_proyecto,))
        r = cur.fetchone()
        return float(r[0]) if (r and r[0] is not None) else 0.0
    except Exception:
        return 0.0


# ---------------------------------------------------------------------------
# Modelos
# ---------------------------------------------------------------------------
class LoteCreate(BaseModel):
    id_proyecto: str
    # Ubicación del despiece (se estampa en el lote para el histórico, aunque aún no tenga barras).
    ciclo: Optional[str] = None
    eje: Optional[str] = None
    sector: Optional[str] = None
    estructura: Optional[str] = None


class BarraManual(BaseModel):
    # Ubicación
    sector: Optional[str] = None
    piso: Optional[str] = None
    ciclo: Optional[str] = None
    eje: Optional[str] = None
    nombre_plano: Optional[str] = None   # texto libre: de qué plano salió (por grupo/elemento)
    # Barra
    diam: float
    figura: Optional[str] = None
    marca: Optional[str] = None
    cant: float = 1
    mult: float = 1
    # Dimensiones (según la figura)
    dim_a: Optional[float] = None
    dim_b: Optional[float] = None
    dim_c: Optional[float] = None
    dim_d: Optional[float] = None
    dim_e: Optional[float] = None
    dim_f: Optional[float] = None
    dim_g: Optional[float] = None
    dim_h: Optional[float] = None
    dim_i: Optional[float] = None
    ang1: Optional[float] = None
    ang2: Optional[float] = None
    ang3: Optional[float] = None
    ang4: Optional[float] = None
    radio: Optional[float] = None
    revisada: bool = False   # el cubicador la marcó revisada en la grilla (5N.19); viaja con la barra
    suf_tipo: Optional[str] = None   # sufijo que se concatena a la tipología SOLO al exportar (5N.42)
    # Modelador 3D (T1.1): origen/traza OPCIONALES. Default = comportamiento actual intacto
    # (barra manual, sin instancia de template). El 3D Template manda origen='template' +
    # el id de la receta (elementos_template) para trazabilidad. No cambia nada más.
    origen: Optional[str] = None
    template_instancia_id: Optional[int] = None
    # IDENTIFICADOR DE ORIGEN (migración 107): de qué componente de la receta y de qué
    # posición de su distribución nació esta barra ('uid#ordinal'). Es la llave con la
    # que el sync cruza una generación con la siguiente. Vacío en el ingreso manual.
    origen_ref: Optional[str] = None
    # IDEMPOTENCIA DEL GUARDADO (bug "guardé de nuevo y se duplicaron las barras"):
    # id_unico OPCIONAL generado por el FRONT (mismo prefijo 'M-' del manual). Si el
    # mismo guardado llega dos veces — doble clic con el primer POST aún en vuelo, o
    # reintento tras perderse la respuesta de un INSERT que SÍ se commiteó — cada
    # barra trae el MISMO id y el índice único (id_unico, id_proyecto) la reconoce:
    # no se inserta de nuevo. Sin id (TE, clientes viejos) el backend lo genera como
    # siempre.
    id_unico: Optional[str] = None


class InstanciaConBarras(BaseModel):
    """La ESTRUCTURA del modelador que nace JUNTO con sus barras (ver BarrasBatch).
    Mismos campos que InstanciaCrear (modelador.py) menos lote_id, que es el de la
    URL: no puede haber dos opiniones sobre a qué despiece entra la carga."""
    params: dict
    template_id: Optional[int] = None
    nombre: Optional[str] = None
    elemento: Optional[str] = None
    piso: Optional[str] = None
    id_proyecto: Optional[str] = None
    sector: Optional[str] = None
    ciclo: Optional[str] = None
    eje: Optional[str] = None


class BarrasBatch(BaseModel):
    barras: List[BarraManual]
    # ESTRUCTURA Y BARRAS, UNA SOLA TRANSACCIÓN (fix de las estructuras huérfanas).
    # El editor 3D creaba la estructura por POST /elementos/instancia y recién después
    # mandaba las barras acá: dos transacciones, y cuando las barras se caían (el 400
    # por ubicación faltante, una figura inválida, la red) la estructura ya estaba
    # escrita — quedaba en el despiece con 0 barras y 0 kg, sin forma de reabrirla ni
    # de saber qué era. Mandándola AQUÍ las dos cosas entran o no entra ninguna: no hay
    # ventana en la que exista una sin la otra, y no hace falta ningún catch que borre
    # a posteriori (un compensador que también puede fallar).
    # OPCIONAL: sin ella este endpoint es exactamente el ingreso manual de siempre.
    instancia: Optional[InstanciaConBarras] = None


class BarrasSync(BaseModel):
    """Regenerar una estructura ya cargada. `barras` es el estado COMPLETO que la
    estructura tiene que tener después: el backend deduce qué actualizar, qué crear y
    qué borrar comparando origen_ref contra lo que hay."""
    instancia_id: int
    barras: List[BarraManual]


def _check_permiso(cur, user):
    from .barras import _puede_editar_barras
    if not _puede_editar_barras(cur, user):
        raise HTTPException(status_code=403,
                            detail="Solo un miembro del área de Cubicaciones puede crear barras.")


def _lote_editable(cur, lote_id):
    """La fila (id_proyecto, estado, plano) del lote al que se le cargan barras. 404 si no
    existe; 409 si está terminado (desde ahí se corrige en el Bar Manager). Misma regla
    para el alta y para la regeneración de una estructura."""
    cur.execute("SELECT id_proyecto, estado, plano FROM lotes WHERE id = %s", (lote_id,))
    r = cur.fetchone()
    if not r:
        raise HTTPException(status_code=404, detail="Lote no encontrado.")
    if r[1] == "terminada":
        raise HTTPException(status_code=409,
                            detail="El lote está terminado; edita las barras desde el Bar Manager.")
    return r


def _recontar_lote(cur, lote_id):
    """n_barras del lote = las barras que tiene de verdad."""
    cur.execute(
        "UPDATE lotes SET n_barras = (SELECT COUNT(*) FROM barras WHERE lote_id = %s) WHERE id = %s",
        (lote_id, lote_id),
    )


def _marcar_sectores(cur, id_proyecto, tocados, email):
    """5N.4: cambiar el contenido de un sector lo marca 'modificado' (es la señal que el
    export ya pinta en rojo; no se pregunta nada al usuario). `tocados` = (sector, piso,
    ciclo). Una falla aquí no tumba la carga: el sector_estado es una señal, no la data."""
    try:
        from .sector_estado import marcar_sector_modificado
        for sec, pis, cic in tocados:
            marcar_sector_modificado(cur, id_proyecto, sec, pis, cic, por=email)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Endpoints de lote
# ---------------------------------------------------------------------------
@router.post("/lotes")
def crear_lote(body: LoteCreate, user=Depends(get_current_user)):
    email = user.get("email", "?")
    with get_conn() as conn:
        with conn.cursor() as cur:
            _check_permiso(cur, user)
            cur.execute("SELECT 1 FROM proyectos WHERE id_proyecto = %s", (body.id_proyecto,))
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Obra no encontrada.")
            # num_obra FIJO: MAX(num_obra de la obra) + 1. Monótono: nunca se reusa ni se recalcula,
            # aunque se eliminen lotes (quedan lápidas). Es una referencia estable (como una factura).
            # M1.8: índice único (migración 102) + reintento con savepoint — dos creaciones
            # simultáneas ya no pueden duplicar num_obra; el perdedor recalcula.
            for _intento in range(3):
                try:
                    with conn.transaction():
                        cur.execute("SELECT COALESCE(MAX(num_obra), 0) + 1 FROM lotes WHERE id_proyecto = %s",
                                    (body.id_proyecto,))
                        num_obra = int(cur.fetchone()[0])
                        cur.execute(
                            """INSERT INTO lotes (id_proyecto, tipo, estado, creado_por, creado_fecha, n_barras,
                                                  num_obra, ciclo, eje, sector, estructura)
                               VALUES (%s, 'manual', 'borrador', %s, %s, 0, %s, %s, %s, %s, %s) RETURNING id""",
                            (body.id_proyecto, email, _now_iso(), num_obra,
                             (body.ciclo or None), (body.eje or None), (body.sector or None), (body.estructura or None)),
                        )
                        lote_id = cur.fetchone()[0]
                    break
                except UniqueViolation:
                    if _intento == 2:
                        raise HTTPException(status_code=409, detail="Conflicto al numerar el despiece. Reintenta.")
    audit(email, "crear_lote", f"obra {body.id_proyecto} · {body.sector}/{body.ciclo}/{body.eje}", "lote", str(lote_id))
    return {"ok": True, "lote_id": lote_id, "estado": "borrador", "num_obra": num_obra}


@router.delete("/lotes/{lote_id}/vacio")
def descartar_lote_vacio(lote_id: int, user=Depends(get_current_user)):
    """Borra FÍSICAMENTE un lote SOLO si está vacío (0 barras en BD, estado borrador). Se llama al
    abandonar el creador sin guardar (X, cambiar de obra, crear otro). Así un lote creado y nunca
    usado no ensucia el histórico y LIBERA su num_obra (el próximo lo reusa vía MAX+1). Si el lote
    tiene barras o no es borrador, NO se toca (para eso está la eliminación con lápida). Idempotente:
    si ya no existe, responde ok sin error."""
    email = user.get("email", "?")
    with get_conn() as conn:
        with conn.cursor() as cur:
            _check_permiso(cur, user)
            cur.execute("SELECT estado FROM lotes WHERE id = %s", (lote_id,))
            r = cur.fetchone()
            if not r:
                return {"ok": True, "borrado": False, "motivo": "no_existe"}
            if r[0] != "borrador":
                return {"ok": True, "borrado": False, "motivo": "no_borrador"}
            cur.execute("SELECT COUNT(*) FROM barras WHERE lote_id = %s", (lote_id,))
            if int(cur.fetchone()[0]) > 0:
                return {"ok": True, "borrado": False, "motivo": "tiene_barras"}
            cur.execute("DELETE FROM lotes WHERE id = %s AND estado = 'borrador'", (lote_id,))
            borrado = cur.rowcount > 0
    if borrado:
        audit(email, "descartar_lote_vacio", f"lote {lote_id}", "lote", str(lote_id))
    return {"ok": True, "borrado": borrado}


class LoteContexto(BaseModel):
    ciclo: str          # nuevo ciclo del despiece
    eje: str            # nuevo eje del despiece


@router.patch("/lotes/{lote_id}/contexto")
def reasignar_contexto(lote_id: int, body: LoteContexto, user=Depends(get_current_user)):
    """Reasigna el CICLO y EJE de TODAS las barras de un despiece en BORRADOR (aún no terminado).
    Permite corregir un eje/ciclo mal escrito sin dejar el registro sucio: mientras el despiece está
    abierto (sin bandera) el nombre es editable. Un despiece TERMINADO ya no se puede reasignar."""
    email = user.get("email", "?")
    ciclo = (body.ciclo or "").strip()
    eje = (body.eje or "").strip()
    if not ciclo or not eje:
        raise HTTPException(status_code=400, detail="Ciclo y Eje son obligatorios.")
    with get_conn() as conn:
        with conn.cursor() as cur:
            _check_permiso(cur, user)
            cur.execute("SELECT id_proyecto, estado FROM lotes WHERE id = %s", (lote_id,))
            r = cur.fetchone()
            if not r:
                raise HTTPException(status_code=404, detail="Despiece no encontrado.")
            id_proyecto, estado = r[0], r[1]
            if estado != "borrador":
                raise HTTPException(status_code=409,
                                    detail="Solo se puede reasignar ciclo/eje mientras el despiece está en edición (no terminado ni eliminado).")
            # Sectores tocados (antes y con el nuevo ciclo) para marcar 'modificado'.
            cur.execute("SELECT DISTINCT sector, piso, ciclo FROM barras WHERE lote_id = %s", (lote_id,))
            sectores = cur.fetchall()
            cur.execute(
                "UPDATE barras SET ciclo=%s, eje=%s, editado_por=%s, editado_fecha=%s "
                "WHERE lote_id=%s",
                (ciclo, eje, email, _now_iso(), lote_id))
            n = cur.rowcount
            # Sincronizar la ubicación del LOTE (para el histórico, aunque no tenga barras).
            cur.execute("UPDATE lotes SET ciclo=%s, eje=%s WHERE id=%s", (ciclo, eje, lote_id))
            try:
                from .sector_estado import marcar_sector_modificado
                for sec, pis, cic in sectores:
                    marcar_sector_modificado(cur, id_proyecto, sec, pis, cic, por=email)
                    marcar_sector_modificado(cur, id_proyecto, sec, pis, ciclo, por=email)
            except Exception:
                pass
    _cache.invalidate("stats:", "landing:")
    audit(email, "reasignar_contexto_lote", f"lote {lote_id} → ciclo {ciclo} · eje {eje} ({n} barras)", "lote", str(lote_id))
    return {"ok": True, "lote_id": lote_id, "ciclo": ciclo, "eje": eje, "barras": n}


class LotePlano(BaseModel):
    plano: str = ""


@router.patch("/lotes/{lote_id}/plano")
def fijar_plano(lote_id: int, body: LotePlano, user=Depends(get_current_user)):
    """M1.10 — Fija el PLANO del despiece (edificio = un plano por lote). Editable mientras el
    despiece está en BORRADOR; se estampa a nombre_plano de sus barras manuales.
    NOTA: se usa nombre_plano (el NOMBRE legible del plano, mismo campo que trae el header del
    CSV: 'PLANO: UID|Nombre'), NO plano_code (que es el código interno UID de ADetailer)."""
    email = user.get("email", "?")
    plano = (body.plano or "").strip()[:120]
    with get_conn() as conn:
        with conn.cursor() as cur:
            _check_permiso(cur, user)
            cur.execute("SELECT estado FROM lotes WHERE id = %s", (lote_id,))
            r = cur.fetchone()
            if not r:
                raise HTTPException(status_code=404, detail="Despiece no encontrado.")
            if r[0] != "borrador":
                raise HTTPException(status_code=409, detail="El plano solo se edita mientras el despiece está en edición.")
            cur.execute("UPDATE lotes SET plano=%s WHERE id=%s", (plano or None, lote_id))
            cur.execute(
                "UPDATE barras SET nombre_plano=%s, editado_por=%s, editado_fecha=%s "
                "WHERE lote_id=%s",
                (plano or None, email, _now_iso(), lote_id))
            n = cur.rowcount
    audit(email, "fijar_plano_lote", f"lote {lote_id} → {plano or '(vacío)'} ({n} barras)", "lote", str(lote_id))
    return {"ok": True, "lote_id": lote_id, "plano": plano, "barras": n}


class LoteDuplicar(BaseModel):
    ciclo: str          # ciclo del NUEVO lote (obligatorio)
    eje: str            # eje del NUEVO lote (obligatorio)


# nombre_plano/origen/template_instancia_id TAMBIÉN viajan (hallazgo de auditoría: el
# duplicado los perdía → columna PLANO del export en blanco y trazabilidad de template
# cortada — "algunas cosas no quedaron bien guardadas").
# origen_ref viaja también: es la llave con la que el sync de una estructura cruza
# generaciones — sin él, la primera regeneración de una estructura duplicada borraba y
# recreaba todas sus barras (perdiendo id y revisión).
_CAMPOS_DUPLICAR = ["sector", "piso", "marca", "figura", "diam", "cant", "mult",
                    "dim_a", "dim_b", "dim_c", "dim_d", "dim_e", "dim_f", "dim_g", "dim_h", "dim_i",
                    "ang1", "ang2", "ang3", "ang4", "radio", "suf_tipo",
                    "nombre_plano", "origen", "template_instancia_id", "origen_ref"]


def _ciclo_eje_del_duplicado(body):
    """Ciclo y eje del lote NUEVO: los elige el usuario y son obligatorios."""
    ciclo = (body.ciclo or "").strip()
    eje = (body.eje or "").strip()
    if not ciclo or not eje:
        raise HTTPException(status_code=400, detail="Ciclo y Eje son obligatorios para duplicar.")
    return ciclo, eje


def _barras_a_duplicar(cur, lote_id, estado_o, snap):
    """Las barras del lote origen, como dicts de _CAMPOS_DUPLICAR: de su snapshot si es
    una lápida (eliminado), si no de la tabla `barras`."""
    if estado_o == "eliminado":
        import json as _json
        return snap if isinstance(snap, list) else (_json.loads(snap) if snap else [])
    # TODAS las barras del despiece. ANTES se filtraba `AND origen = 'manual'` y eso
    # PERDÍA barras en silencio: `origen` admite NULL (por eso el resto del código lo lee
    # como COALESCE(origen,'csv')), y en SQL `NULL = 'manual'` NO es verdadero → esas
    # barras quedaban fuera del duplicado. El usuario veía "duplicado (N barras)" con
    # menos barras que el original, o un 400 "no tiene barras que duplicar" en un
    # despiece que sí las tenía. El filtro además era redundante: `lote_id` YA acota al
    # despiece (las barras de CSV y de pedidos no pertenecen a ningún lote).
    cur.execute("SELECT " + ", ".join(_CAMPOS_DUPLICAR) +
                " FROM barras WHERE lote_id = %s ORDER BY id", (lote_id,))
    return [dict(zip(_CAMPOS_DUPLICAR, row)) for row in cur.fetchall()]


def _crear_lote_duplicado(conn, cur, id_proyecto, email, ciclo, eje, sector_o, estructura_o):
    """Crea el lote nuevo (num_obra fijo) y devuelve (id, num_obra). M1.8: reintento
    sobre el índice único del num_obra."""
    for _intento in range(3):
        try:
            with conn.transaction():
                cur.execute("SELECT COALESCE(MAX(num_obra), 0) + 1 FROM lotes WHERE id_proyecto = %s", (id_proyecto,))
                num_obra = int(cur.fetchone()[0])
                # El lote nuevo nace con su CONTEXTO completo, igual que
                # crear_lote: sector/estructura heredados del origen y el
                # ciclo/eje elegidos. Antes quedaban NULL y el despiece
                # duplicado nacía sin contexto propio (el histórico lo
                # disimulaba con COALESCE(l.ciclo, MIN(b.ciclo))).
                cur.execute(
                    """INSERT INTO lotes (id_proyecto, tipo, estado, creado_por, creado_fecha,
                                          n_barras, num_obra, ciclo, eje, sector, estructura)
                       VALUES (%s, 'manual', 'borrador', %s, %s, 0, %s, %s, %s, %s, %s) RETURNING id""",
                    (id_proyecto, email, _now_iso(), num_obra,
                     ciclo, eje, sector_o, estructura_o))
                nuevo_id = cur.fetchone()[0]
            return nuevo_id, num_obra
        except UniqueViolation:
            if _intento == 2:
                raise HTTPException(status_code=409, detail="Conflicto al numerar el despiece. Reintenta.")


def _copiar_instancias(cur, origen, nuevo_id, email, now, ciclo, eje):
    """LAS ESTRUCTURAS DEL MODELADOR SE DUPLICAN CON EL LOTE (bug "dupliqué un despiece y
    las modificaciones no se guardan"): antes las barras copiadas conservaban
    template_instancia_id apuntando a la instancia del lote ORIGEN. En el duplicado,
    reabrir la estructura (🧱) y "Actualizar en el despiece" hacía PUT + sync: el PUT
    editaba la receta compartida (¡la del lote original!) y el sync respondía 404 "esa
    estructura no pertenece a este despiece" (elementos_template.lote_id = lote origen) —
    los cambios sobre las barras no se guardaban NUNCA. Ahora cada instancia referenciada
    se copia a una fila PROPIA del lote nuevo (con el ciclo/eje elegidos) y las barras
    duplicadas apuntan a esa copia. Devuelve {id instancia origen: id copia | None}."""
    mapa_inst = {}
    iids = sorted({b.get("template_instancia_id") for b in origen
                   if b.get("template_instancia_id") is not None})
    for iid in iids:
        mapa_inst[iid] = _copiar_instancia(cur, iid, nuevo_id, email, now, ciclo, eje)
    return mapa_inst


def _copiar_instancia(cur, iid, nuevo_id, email, now, ciclo, eje):
    import json as _json2
    cur.execute(
        "SELECT template_id, params, nombre, elemento, piso, id_proyecto, sector "
        "FROM elementos_template WHERE id = %s", (iid,))
    ei = cur.fetchone()
    if not ei:
        # La instancia origen ya no existe (data anterior a la 107 o purgada): la barra
        # duplicada queda SIN instancia en vez de heredar una referencia rota que no se
        # puede reabrir.
        return None
    # params es JSONB: psycopg lo entrega como dict → re-serializar para el INSERT
    # (mismo trato que modelador.py con json.dumps).
    params_txt = ei[1] if isinstance(ei[1], str) else _json2.dumps(ei[1])
    cur.execute(
        """INSERT INTO elementos_template
             (template_id, lote_id, params, creado_por, fecha, nombre, elemento,
              piso, estado, id_proyecto, sector, ciclo, eje, updated_at, editado_por)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'activa',%s,%s,%s,%s,%s,%s)
           RETURNING id""",
        (ei[0], nuevo_id, params_txt, email, now, ei[2], ei[3], ei[4],
         ei[5], ei[6], ciclo, eje, now, email))
    return cur.fetchone()[0]


def _fila_duplicada(b, figuras, mapa_inst, d):
    """Los parámetros del INSERT de UNA barra duplicada. `d` = destino (id_proyecto,
    ciclo, eje, lote_id, now, email, factor del lote nuevo)."""
    dims = {f"dim_{L}": b.get(f"dim_{L}") for L in "abcdefghi"}
    dims.update({a: b.get(a) for a in ("ang1", "ang2", "ang3", "ang4")})
    dims["radio"] = b.get("radio")
    largo, peso_u, peso_t, cant_total = _peso_y_cantidad(
        figuras, b.get("figura"), dims, b.get("diam"), b.get("cant"), b.get("mult"), d["factor"])
    idu = _id_unico_manual()
    cod_prod = cod_prod_de_diam(b.get("diam"))
    # nombre_plano viaja (antes se perdía → columna PLANO del export en blanco); origen
    # se HEREDA (antes 'manual' fijo: una barra de template duplicada perdía su clase);
    # template_instancia_id apunta a la COPIA de la instancia hecha arriba (nunca a la
    # del lote origen) y origen_ref viaja para que el sync pueda cruzar generaciones.
    iid_nuevo = mapa_inst.get(b.get("template_instancia_id"))
    return (idu, d["id_proyecto"], b.get("sector"), b.get("piso"), d["ciclo"], d["eje"], b.get("diam"), largo,
            b.get("mult"), b.get("cant"), cant_total, peso_u, peso_t, b.get("marca"), b.get("figura"), cod_prod,
            b.get("dim_a"), b.get("dim_b"), b.get("dim_c"), b.get("dim_d"), b.get("dim_e"),
            b.get("dim_f"), b.get("dim_g"), b.get("dim_h"), b.get("dim_i"),
            b.get("ang1"), b.get("ang2"), b.get("ang3"), b.get("ang4"), b.get("radio"),
            _limpio(b.get("suf_tipo")),
            _limpio(b.get("nombre_plano")),
            (b.get("origen") or "manual"),
            iid_nuevo,
            (b.get("origen_ref") or None),
            d["lote_id"], d["now"], d["email"], d["email"], d["now"])   # creado_por = quien duplica


def _sectores_del_duplicado(origen, ciclo):
    """(sector, piso, ciclo) que toca el duplicado. Generador: se recorre DENTRO de
    _marcar_sectores, igual que antes se armaba dentro de su try."""
    for sec, pis in {(b.get("sector"), b.get("piso")) for b in origen}:
        yield sec, pis, ciclo


@router.post("/lotes/{lote_id}/duplicar")
def duplicar_lote(lote_id: int, body: LoteDuplicar, user=Depends(get_current_user)):
    """Crea un lote NUEVO con TODA la data del lote origen (piso, sector, tipología, figura, dims,
    ángulos, cant, mult, sufijo), cambiando SOLO el ciclo y el eje por los que elige el usuario. El
    nuevo lote nace en 'borrador' con su propio num_obra. Sirve el origen desde la tabla `barras` o,
    si el origen es una lápida (eliminado), desde su snapshot congelado."""
    email = user.get("email", "?")
    ciclo, eje = _ciclo_eje_del_duplicado(body)
    with get_conn() as conn:
        with conn.cursor() as cur:
            _check_permiso(cur, user)
            cur.execute("SELECT id_proyecto, estado, snap_barras, sector, estructura FROM lotes WHERE id = %s",
                        (lote_id,))
            r = cur.fetchone()
            if not r:
                raise HTTPException(status_code=404, detail="Lote origen no encontrado.")
            id_proyecto, estado_o, snap = r[0], r[1], r[2]
            sector_o, estructura_o = r[3], r[4]
            origen = _barras_a_duplicar(cur, lote_id, estado_o, snap)
            if not origen:
                raise HTTPException(status_code=400, detail="El lote origen no tiene barras que duplicar.")
            nuevo_id, num_obra = _crear_lote_duplicado(conn, cur, id_proyecto, email, ciclo, eje,
                                                       sector_o, estructura_o)
            factor = _factor_peso(cur, id_proyecto)
            now = _now_iso()
            mapa_inst = _copiar_instancias(cur, origen, nuevo_id, email, now, ciclo, eje)
            # El catálogo de figuras, UNA vez para todo el duplicado: aquí también era
            # un SELECT por barra (vía _largo_desde_figura). Ver catalogo.CatalogoFiguras.
            from .catalogo import cargar_figuras as _cargar_figuras
            figuras = _cargar_figuras(cur, {b.get("figura") for b in origen if b.get("figura")})
            destino = {"id_proyecto": id_proyecto, "ciclo": ciclo, "eje": eje, "lote_id": nuevo_id,
                       "now": now, "email": email, "factor": factor}
            n = 0
            params_dup = []
            for b in origen:
                params_dup.append(_fila_duplicada(b, figuras, mapa_inst, destino))
                n += 1
            # Las barras del duplicado, EN BLOQUE (antes: un execute por barra → un
            # round-trip a Supabase por barra). Todas nacen con id_unico nuevo, así que
            # ninguna choca con otra: agruparlas no cambia el resultado. Misma transacción.
            if params_dup:
                cur.executemany(
                    """INSERT INTO barras
                       (id_unico, id_proyecto, sector, piso, ciclo, eje, diam, largo_total,
                        mult, cant, cant_total, peso_unitario, peso_total, marca, figura, cod_proyecto,
                        dim_a, dim_b, dim_c, dim_d, dim_e, dim_f, dim_g, dim_h, dim_i,
                        ang1, ang2, ang3, ang4, radio, suf_tipo, nombre_plano,
                        origen, template_instancia_id, origen_ref,
                        import_id, lote_id, estado, fecha_carga, creado_por, editado_por, editado_fecha)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s, %s,%s,%s,%s,%s,%s,%s,%s,
                               %s,%s,%s,%s,%s,%s,%s,%s,%s, %s,%s,%s,%s,%s,%s,%s,
                               %s, %s, %s,
                               NULL, %s, 'borrador', %s, %s, %s, %s)""",
                    params_dup)
            cur.execute("UPDATE lotes SET n_barras = %s WHERE id = %s", (n, nuevo_id))
            _marcar_sectores(cur, id_proyecto, _sectores_del_duplicado(origen, ciclo), email)
    _cache.invalidate("stats:", "landing:")
    # El detalle lleva el nº POR OBRA (#N, el que ve el usuario en el histórico)
    # además del id global: sin él, un registro de auditoría no era rastreable
    # contra la pantalla de despieces.
    audit(email, "duplicar_lote",
          f"origen {lote_id} → {nuevo_id} (#{num_obra} en la obra) · {n} barras",
          "lote", str(nuevo_id))
    return {"ok": True, "lote_id": nuevo_id, "num_obra": num_obra, "barras": n}


@router.post("/lotes/{lote_id}/terminar")
def terminar_lote(lote_id: int, user=Depends(get_current_user)):
    email = user.get("email", "?")
    with get_conn() as conn:
        with conn.cursor() as cur:
            _check_permiso(cur, user)
            cur.execute("SELECT estado FROM lotes WHERE id = %s", (lote_id,))
            r = cur.fetchone()
            if not r:
                raise HTTPException(status_code=404, detail="Lote no encontrado.")
            # 5N.19 — REGLA DURA: no se termina un lote VACÍO ni uno con barras SIN revisar.
            # La revisión es el filtro de calidad del cubicador; cerrar bloquea la edición.
            cur.execute("SELECT COUNT(*) FROM barras WHERE lote_id = %s", (lote_id,))
            total = cur.fetchone()[0]
            if total == 0:
                raise HTTPException(status_code=409, detail={"msg": "El lote no tiene barras; no se puede terminar."})
            cur.execute(
                "SELECT COUNT(*) FROM barras WHERE lote_id = %s AND COALESCE(revisada, FALSE) = FALSE",
                (lote_id,),
            )
            sin_revisar = cur.fetchone()[0]
            if sin_revisar:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "msg": f"No se puede terminar: {sin_revisar} barra(s) sin revisar. "
                               "Marca todas como revisadas antes de cerrar el lote.",
                        "sin_revisar": sin_revisar,
                    },
                )
            cur.execute(
                "UPDATE lotes SET estado = 'terminada', terminado_fecha = %s WHERE id = %s",
                (_now_iso(), lote_id),
            )
            # Las barras del lote pasan a 'terminada' (se editan solo desde Bar Manager).
            cur.execute("UPDATE barras SET estado = 'terminada' WHERE lote_id = %s", (lote_id,))
    audit(email, "terminar_lote", "", "lote", str(lote_id))
    return {"ok": True, "lote_id": lote_id, "estado": "terminada"}


class RevisadaBody(BaseModel):
    barra_ids: List[int]        # barras a marcar (por id numérico)
    revisada: bool = True       # True = marcar revisada; False = desmarcar


@router.post("/lotes/{lote_id}/revisar")
def marcar_revisadas(lote_id: int, body: RevisadaBody, user=Depends(get_current_user)):
    """5N.19 — Marca/desmarca barras como REVISADAS, con trazabilidad (quién + cuándo).
    La revisión es de a una (proceso real); el front puede enviar 1..N ids de un golpe.
    Solo afecta barras de ESTE lote (no se puede revisar barras de otro lote por error).
    """
    email = user.get("email", "?")
    if not body.barra_ids:
        raise HTTPException(status_code=400, detail="No hay barras para revisar.")
    with get_conn() as conn:
        with conn.cursor() as cur:
            _check_permiso(cur, user)
            cur.execute("SELECT estado FROM lotes WHERE id = %s", (lote_id,))
            r = cur.fetchone()
            if not r:
                raise HTTPException(status_code=404, detail="Lote no encontrado.")
            if r[0] == "terminada":
                raise HTTPException(status_code=409, detail="El lote está terminado; no se puede cambiar la revisión.")
            if body.revisada:
                cur.execute(
                    "UPDATE barras SET revisada = TRUE, revisada_por = %s, revisada_fecha = %s "
                    "WHERE lote_id = %s AND id = ANY(%s)",
                    (email, _now_iso(), lote_id, body.barra_ids),
                )
            else:
                # Desmarcar: limpia también la trazabilidad (ya no está revisada).
                cur.execute(
                    "UPDATE barras SET revisada = FALSE, revisada_por = NULL, revisada_fecha = NULL "
                    "WHERE lote_id = %s AND id = ANY(%s)",
                    (lote_id, body.barra_ids),
                )
            afectadas = cur.rowcount
    audit(email, "revisar_barras", str(body.revisada), "lote", str(lote_id))
    return {"ok": True, "lote_id": lote_id, "revisada": body.revisada, "afectadas": afectadas}


@router.post("/lotes/{lote_id}/barras")
def agregar_barras(lote_id: int, body: BarrasBatch, user=Depends(get_current_user)):
    """Agrega 1..N barras al lote. Transaccional: o entran todas o ninguna.

    Con `instancia` en el cuerpo, la ESTRUCTURA del modelador entra en esa misma
    transacción y todas las barras salen estampadas con su id (ver InstanciaConBarras).
    """
    email = user.get("email", "?")
    if not body.barras:
        raise HTTPException(status_code=400, detail="No hay barras para crear.")
    creadas = []   # [{id, id_unico}] por barra, en el orden del payload (se llena al escribir)
    instancia_id = None
    with get_conn() as conn:
        with conn.cursor() as cur:
            _check_permiso(cur, user)
            r = _lote_editable(cur, lote_id)
            id_proyecto = r[0]
            if body.instancia is not None:
                instancia_id = _insertar_instancia_del_alta(cur, email, lote_id, body.instancia, id_proyecto)
            # PLANO DEL DESPIECE = dato del LOTE (fuente única). El front no lo manda
            # por barra, así que toda barra agregada DESPUÉS de fijar el plano entraba
            # con nombre_plano NULL y la columna PLANO del export salía en blanco
            # (fijar_plano solo estampa las barras que YA existen). Ahora se hereda.
            plano_lote = _limpio(r[2])
            factor = _factor_peso(cur, id_proyecto)
            now = _now_iso()
            sectores_tocados = set()
            # EL CATÁLOGO DE FIGURAS, UNA VEZ POR CARGA (no dos por barra). Ver
            # _figuras_del_lote / catalogo.CatalogoFiguras: con el muro de 825 barras del
            # usuario esto solo sacó 1.650 SELECT del request (2.483 → 833); las 825
            # restantes las saca la escritura en bloque de más abajo.
            figuras = _figuras_del_lote(cur, body.barras)
            # UPSERT sobre (id_unico, id_proyecto): la barra que YA entró en un
            # intento anterior (respuesta perdida / doble clic) no se duplica — se
            # RE-ESCRIBE con el contenido de ESTE envío (el usuario pudo haberla
            # editado entre el intento perdido y el reintento) y devuelve su id de
            # siempre. El WHERE acota el upsert al MISMO lote: un conflicto con una
            # barra de otro lote NO se pisa (cae al manejo de colisión de abajo).
            # RETURNING trae también el id_unico: es la llave con la que se cruza cada
            # fila devuelta con la barra que la pidió (ver la escritura en bloque).
            sql_ins = """INSERT INTO barras
                   (id_unico, id_proyecto, sector, piso, ciclo, eje, nombre_plano, diam, largo_total,
                    mult, cant, cant_total, peso_unitario, peso_total, marca, figura, cod_proyecto,
                    dim_a, dim_b, dim_c, dim_d, dim_e, dim_f, dim_g, dim_h, dim_i,
                    ang1, ang2, ang3, ang4, radio,
                    revisada, revisada_por, revisada_fecha, suf_tipo,
                    origen, template_instancia_id, origen_ref, import_id, lote_id, estado, fecha_carga, creado_por, editado_por, editado_fecha)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s, %s,%s,%s,%s,%s,%s,%s,%s,
                           %s,%s,%s,%s,%s,%s,%s,%s,%s, %s,%s,%s,%s,%s,
                           %s,%s,%s,%s,
                           %s, %s, %s, NULL, %s, 'borrador', %s, %s, %s, %s)
                   ON CONFLICT (id_unico, id_proyecto) DO UPDATE SET
                     sector=EXCLUDED.sector, piso=EXCLUDED.piso, ciclo=EXCLUDED.ciclo,
                     eje=EXCLUDED.eje, nombre_plano=EXCLUDED.nombre_plano,
                     diam=EXCLUDED.diam, largo_total=EXCLUDED.largo_total,
                     mult=EXCLUDED.mult, cant=EXCLUDED.cant, cant_total=EXCLUDED.cant_total,
                     peso_unitario=EXCLUDED.peso_unitario, peso_total=EXCLUDED.peso_total,
                     marca=EXCLUDED.marca, figura=EXCLUDED.figura, cod_proyecto=EXCLUDED.cod_proyecto,
                     dim_a=EXCLUDED.dim_a, dim_b=EXCLUDED.dim_b, dim_c=EXCLUDED.dim_c,
                     dim_d=EXCLUDED.dim_d, dim_e=EXCLUDED.dim_e, dim_f=EXCLUDED.dim_f,
                     dim_g=EXCLUDED.dim_g, dim_h=EXCLUDED.dim_h, dim_i=EXCLUDED.dim_i,
                     ang1=EXCLUDED.ang1, ang2=EXCLUDED.ang2, ang3=EXCLUDED.ang3,
                     ang4=EXCLUDED.ang4, radio=EXCLUDED.radio,
                     revisada=EXCLUDED.revisada, revisada_por=EXCLUDED.revisada_por,
                     revisada_fecha=EXCLUDED.revisada_fecha, suf_tipo=EXCLUDED.suf_tipo,
                     origen=EXCLUDED.origen, template_instancia_id=EXCLUDED.template_instancia_id,
                     origen_ref=EXCLUDED.origen_ref,
                     editado_por=EXCLUDED.editado_por, editado_fecha=EXCLUDED.editado_fecha
                   WHERE barras.lote_id = EXCLUDED.lote_id
                   RETURNING id, id_unico"""
            # PRIMERO se valida y se arma TODO (sin escribir nada), y recién después se
            # escribe en bloque. La validación es la misma de siempre y sigue rechazando
            # la tanda ENTERA en la primera barra mala, con el mismo `detail` de objeto.
            filas = []   # [id_unico, params] por barra, EN EL ORDEN DEL PAYLOAD
            for i, b in enumerate(body.barras):
                # Validación + derivados: MISMA función que usa el sync del modelador.
                v = _valores_barra(figuras, b, i, factor)
                largo, peso_u, peso_t = v["largo"], v["peso_u"], v["peso_t"]
                cant_total, cod_prod = v["cant_total"], v["cod_prod"]
                idu = _id_unico_del_alta(b)
                rev_por, rev_fecha = _revision_del_alta(b, email, now)
                # Modelador 3D (T1.1): origen OPCIONAL (default 'manual' → intacto) + template_instancia_id.
                origen_barra = _origen_valido(b.origen)
                # La estructura recién creada MANDA sobre lo que traiga la barra: su id
                # no existía cuando el front armó el payload, así que llegan en null. Y
                # si alguien mandara otro, sería una barra colgada de una estructura
                # ajena — el dueño de estas barras es la instancia de ESTE mismo POST.
                inst_barra = instancia_id if instancia_id is not None else b.template_instancia_id
                nombre_plano, suf_tipo, origen_ref = _textos_del_alta(b, plano_lote)
                filas.append([idu, [
                    idu, id_proyecto, b.sector, b.piso, b.ciclo, b.eje,
                    nombre_plano, b.diam, largo,
                    b.mult, b.cant, cant_total, peso_u, peso_t, b.marca, b.figura, cod_prod,
                    b.dim_a, b.dim_b, b.dim_c, b.dim_d, b.dim_e, b.dim_f, b.dim_g, b.dim_h, b.dim_i,
                    b.ang1, b.ang2, b.ang3, b.ang4, b.radio,
                    bool(b.revisada), rev_por, rev_fecha, suf_tipo,
                    origen_barra, inst_barra, origen_ref,
                    lote_id, now, email, email, now,   # creado_por = editado_por = quien cubica
                ]])
                sectores_tocados.add((b.sector, b.piso, b.ciclo))

            ids = _escribir_alta_en_bloque(cur, sql_ins, filas)
            # id numérico + id_unico, EN EL ORDEN DEL PAYLOAD (el front asocia por posición).
            creadas = [{"id": ids[k], "id_unico": filas[k][0]} for k in range(len(filas))]
            # Actualizar contador del lote.
            _recontar_lote(cur, lote_id)
            # 5N.4: crear barras cambia el contenido de sus sectores → 'modificado'.
            _marcar_sectores(cur, id_proyecto, sectores_tocados, email)
    _cache.invalidate("stats:", "landing:")
    audit(email, "crear_barras_manual", f"{len(creadas)} barras · lote {lote_id}", "lote", str(lote_id))
    if instancia_id is not None:
        audit(email, "crear_instancia_template", f"lote {lote_id} · {len(creadas)} barras",
              "elemento_template", str(instancia_id))
    # Devolvemos id numérico + id_unico de cada barra creada (en orden), para que el front asocie
    # cada barra del formulario con su id de BD y pueda luego marcarla revisada (/revisar) sin re-insertar.
    # instancia_id: el id de la estructura que se creó con ellas (null si no venía).
    return {"ok": True, "lote_id": lote_id, "creadas": len(creadas),
            "instancia_id": instancia_id,
            "ids": [c["id"] for c in creadas], "id_unicos": [c["id_unico"] for c in creadas]}


def _insertar_instancia_del_alta(cur, email, lote_id, inst, id_proyecto):
    """La estructura, ANTES que las barras y en el MISMO cursor: su id es lo que cada
    barra necesita para colgar de ella. El INSERT lo escribe modelador.py, que es el
    dueño de elementos_template — aquí sólo se le presta la transacción. Si cualquier
    barra de más abajo revienta, esta fila se va con ella (rollback) y el despiece no se
    entera."""
    from .modelador import insertar_instancia
    return insertar_instancia(
        cur, email, lote_id, inst.params, template_id=inst.template_id,
        nombre=inst.nombre, elemento=inst.elemento, piso=inst.piso,
        id_proyecto=(inst.id_proyecto or id_proyecto), sector=inst.sector,
        ciclo=inst.ciclo, eje=inst.eje)


def _id_unico_del_alta(b):
    """IDEMPOTENCIA (ver BarraManual.id_unico): si el front mandó su id 'M-…' se respeta —
    un reintento del MISMO guardado trae los MISMOS ids y el índice único (id_unico,
    id_proyecto) evita insertar dos veces. Un id que no respete el formato manual se
    ignora (protege el espacio de nombres del CSV, cuyo id_unico es ID_PROYECTO/PLANO/ID)."""
    idu_cliente = (b.id_unico or "").strip()
    if idu_cliente.startswith("M-") and 3 <= len(idu_cliente) <= 40:
        return idu_cliente
    return _id_unico_manual()


def _revision_del_alta(b, email, now):
    """Revisada viaja con la barra: si el cubicador la marcó en la grilla, se guarda
    revisada=true + trazabilidad (quién/cuándo). Habilita terminar el lote (5N.19)."""
    rev_por = email if b.revisada else None
    rev_fecha = now if b.revisada else None
    return rev_por, rev_fecha


def _textos_del_alta(b, plano_lote):
    """nombre_plano (el de la barra o, si no trae, el del lote), sufijo y origen_ref,
    sin espacios y vacío → NULL."""
    return ((b.nombre_plano or "").strip() or plano_lote), _limpio(b.suf_tipo), _limpio(b.origen_ref)


def _escribir_alta_en_bloque(cur, sql_ins, filas):
    """ESCRITURA EN BLOQUE. Antes esto era un cur.execute() POR BARRA: 825 barras = 825
    idas y vueltas a Supabase, cada una pagando la latencia de red entera (Render y la
    base son dos servicios distintos, no hay socket local que valga). psycopg manda el
    executemany en modo pipeline —todas las sentencias en un solo viaje— cuando el
    servidor y libpq son ≥14; Supabase lo es. El ON CONFLICT se sigue evaluando POR FILA
    (executemany ejecuta una sentencia por juego de parámetros, no una sentencia
    multi-VALUES), así que la idempotencia sobre (id_unico, id_proyecto) es EXACTAMENTE
    la de antes: una barra que ya entró se re-escribe y devuelve su id de siempre, no se
    duplica. Medido: cargar 825 barras pasó de 2.483 idas a la BD a 10.
    Devuelve el id de cada fila, en el orden de `filas` (cuyo id_unico puede cambiar
    aquí si choca con otro lote)."""
    ids = [None] * len(filas)
    pendientes = list(range(len(filas)))
    for _rein in range(2):
        cur.executemany(sql_ins, [filas[k][1] for k in pendientes], returning=True)
        pendientes = _cruzar_devueltos(_filas_devueltas(cur), filas, pendientes, ids)
        if not pendientes:
            break
        # Sin fila devuelta = conflicto con una barra de OTRO lote (el upsert de arriba
        # ya resolvió el caso "mismo lote"). Es una colisión real de ids — p. ej. una
        # fila clonada en el front que arrastró el id de su original —: id nuevo del
        # servidor e insertar de verdad, y sólo esas filas vuelven a intentarse.
        for k in pendientes:
            nuevo_idu = _id_unico_manual()
            filas[k][0] = nuevo_idu
            filas[k][1][0] = nuevo_idu
    if pendientes:
        # Dos colisiones seguidas con uuid nuevo: prácticamente imposible; mejor abortar
        # (transacción completa) que responder a medias.
        raise HTTPException(status_code=409, detail="Conflicto de ids al guardar. Reintenta.")
    return ids


def _filas_devueltas(cur):
    """{id_unico: id} de lo que devolvió el executemany. Las filas se cruzan POR
    id_unico, no por posición: así el cruce no depende de que el driver emita un result
    set vacío por cada fila que no devolvió nada (las que chocan con otro lote)."""
    devueltos = {}
    while True:
        for fila in cur.fetchall():
            devueltos[fila[1]] = fila[0]
        if not cur.nextset():
            break
    return devueltos


def _cruzar_devueltos(devueltos, filas, pendientes, ids):
    """Anota en `ids` el id de cada fila pendiente que volvió; devuelve las que no."""
    faltan = []
    for k in pendientes:
        bid = devueltos.get(filas[k][0])
        if bid is None:
            faltan.append(k)
        else:
            ids[k] = bid
    return faltan


@router.post("/lotes/{lote_id}/barras/sync")
def sincronizar_barras_estructura(lote_id: int, body: BarrasSync, user=Depends(get_current_user)):
    """REGENERAR una estructura ya cargada: ACTUALIZA, no reemplaza.

    El usuario reabre una estructura en el editor, la modifica y vuelve a cargarla. Lo
    fácil sería borrar todas sus barras y crearlas de nuevo — y sería destructivo: cada
    barra perdería su id, su historia de edición y su marca de revisión, y el cubicador
    tendría que revisar de cero un despiece del que sólo cambió un lado.

    El cruce entre generaciones se hace con `origen_ref` (de qué componente y de qué
    posición de su distribución nació la barra), que se estampa al crearla. Tres
    operaciones, en este orden:
      · ACTUALIZAR lo que sigue existiendo   → conserva id, revisión e historia.
      · CREAR lo nuevo                        → nace con su origen_ref.
      · BORRAR de verdad lo que dejó de existir (sin barras fantasma), copiándolo antes
        a `barras_eliminadas` — el MISMO registro histórico que usa el Bar Manager, para
        que el borrado no quede sin rastro.

    Transaccional: o entra todo o no entra nada. Un lote TERMINADO no se sincroniza
    (409, misma regla que agregar barras: desde ahí se corrige en el Bar Manager).
    """
    email = user.get("email", "?")
    if body.instancia_id is None:
        raise HTTPException(status_code=400, detail="Falta la estructura a sincronizar.")
    actualizadas = creadas = eliminadas = 0
    with get_conn() as conn:
        with conn.cursor() as cur:
            _check_permiso(cur, user)
            r = _lote_editable(cur, lote_id)
            id_proyecto = r[0]
            cur.execute("SELECT id FROM elementos_template WHERE id = %s AND lote_id = %s",
                        (body.instancia_id, lote_id))
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Esa estructura no pertenece a este despiece.")
            plano_lote = _limpio(r[2])
            factor = _factor_peso(cur, id_proyecto)
            now = _now_iso()
            sectores_tocados = set()

            # Lo que HAY hoy, indexado por su identificador de origen. Una barra sin
            # origen_ref (cargada antes de la migración 107) no se puede cruzar: se trata
            # como sobrante y se borra, que es lo que el usuario pidió — la generación
            # nueva la reemplaza con su equivalente ya trazada.
            cur.execute(
                "SELECT id, origen_ref, sector, piso, ciclo FROM barras "
                "WHERE lote_id = %s AND template_instancia_id = %s",
                (lote_id, body.instancia_id))
            existentes, sobrantes = _indexar_existentes(cur.fetchall(), sectores_tocados)

            # El catálogo de figuras, UNA vez para toda la regeneración (ver
            # _figuras_del_lote): antes eran 2 SELECT por barra, 1.650 en un muro de 825.
            figuras = _figuras_del_lote(cur, body.barras)
            # Las dos sentencias que escribe esta regeneración (_SQL_SYNC_UPD e
            # _SQL_SYNC_INS) se ejecutan EN BLOQUE al final del recorrido (executemany):
            # antes era un execute por barra — 825 idas y vueltas a Supabase por un muro.
            # Cada sentencia toca UNA fila distinta (el UPDATE va por id, el INSERT nace
            # con id_unico nuevo), así que agruparlas no cambia el resultado; y todo
            # sigue dentro de la MISMA transacción, o entra todo o no entra nada.
            params_upd, params_ins = [], []
            destino = {"id_proyecto": id_proyecto, "lote_id": lote_id, "instancia_id": body.instancia_id,
                       "now": now, "email": email}
            cruce = {"existentes": existentes, "vistas": set(), "ids_actualizados": set()}
            for i, b in enumerate(body.barras):
                v = _valores_barra(figuras, b, i, factor)
                sectores_tocados.add((b.sector, b.piso, b.ciclo))
                _ubicar_en_la_regeneracion(b, v, plano_lote, cruce, params_upd, params_ins, destino)
            actualizadas, creadas = _escribir_la_regeneracion(cur, params_upd, params_ins)
            eliminadas = _borrar_sobrantes(cur, sobrantes, existentes, cruce["ids_actualizados"], email, now)

            _recontar_lote(cur, lote_id)
            _retirar_si_vacia(cur, body.instancia_id, now, email)
            _marcar_sectores(cur, id_proyecto, sectores_tocados, email)
    _cache.invalidate("stats:", "landing:")
    audit(email, "sincronizar_estructura",
          f"estructura {body.instancia_id} · {actualizadas} act · {creadas} nuevas · {eliminadas} borradas",
          "lote", str(lote_id))
    return {"ok": True, "lote_id": lote_id, "instancia_id": body.instancia_id,
            "actualizadas": actualizadas, "creadas": creadas, "eliminadas": eliminadas}


_SQL_SYNC_UPD = """UPDATE barras SET sector=%s, piso=%s, ciclo=%s, eje=%s, nombre_plano=%s,
                   diam=%s, largo_total=%s, mult=%s, cant=%s, cant_total=%s,
                   peso_unitario=%s, peso_total=%s, marca=%s, figura=%s, cod_proyecto=%s,
                   dim_a=%s, dim_b=%s, dim_c=%s, dim_d=%s, dim_e=%s, dim_f=%s,
                   dim_g=%s, dim_h=%s, dim_i=%s,
                   ang1=%s, ang2=%s, ang3=%s, ang4=%s, radio=%s, suf_tipo=%s,
                   editado_por=%s, editado_fecha=%s
                 WHERE id = %s"""
_SQL_SYNC_INS = """INSERT INTO barras
               (id_unico, id_proyecto, sector, piso, ciclo, eje, nombre_plano, diam, largo_total,
                mult, cant, cant_total, peso_unitario, peso_total, marca, figura, cod_proyecto,
                dim_a, dim_b, dim_c, dim_d, dim_e, dim_f, dim_g, dim_h, dim_i,
                ang1, ang2, ang3, ang4, radio,
                revisada, suf_tipo,
                origen, template_instancia_id, origen_ref, import_id, lote_id, estado,
                fecha_carga, creado_por, editado_por, editado_fecha)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s, %s,%s,%s,%s,%s,%s,%s,%s,
                       %s,%s,%s,%s,%s,%s,%s,%s,%s, %s,%s,%s,%s,%s,
                       FALSE,%s,
                       %s, %s, %s, NULL, %s, 'borrador', %s, %s, %s, %s)"""


def _limpio(texto):
    """Texto sin espacios en los extremos; vacío → None (NULL)."""
    return (texto or "").strip() or None


def _partes_ref(ref):
    """Los orígenes de un origen_ref ('u0#3;u1#3' → ['u0#3', 'u1#3']), sin vacíos."""
    return [p for p in (ref or "").split(";") if p.strip()]


def _indexar_existentes(filas, sectores_tocados):
    """UN ITEM PUEDE TRAER VARIOS ORÍGENES (21-sep): desde que el generador fusiona los
    componentes que producen la misma barra, el origen_ref es 'u0#3;u1#3'. Se indexa por
    CADA origen, así una barra guardada con un solo origen (cargada antes de la fusión)
    la encuentra el item nuevo que lo contiene, y un item fusionado la encuentra por
    cualquiera de los suyos. Lo que no cruce con nada sigue siendo sobrante y se borra,
    como siempre. Devuelve ({origen: id}, [ids sobrantes]) y anota sus sectores."""
    existentes, sobrantes, ids_vistos = {}, [], set()
    for bid, ref, sec, pis, cic in filas:
        sectores_tocados.add((sec, pis, cic))
        nuevos = [p for p in _partes_ref(ref) if p not in existentes]
        if nuevos and bid not in ids_vistos:
            for p in nuevos:
                existentes[p] = bid
            ids_vistos.add(bid)
        elif bid not in ids_vistos:
            sobrantes.append(bid)
    return existentes, sobrantes


def _barra_que_cruza(ref, existentes, vistas):
    """El item cruza por CUALQUIERA de sus orígenes; se toma la primera barra existente
    que responda. Si varias responden (dos barras viejas que ahora son un item), una se
    actualiza y las demás quedan sobrantes: se borran copiadas a barras_eliminadas, que es
    exactamente la reconciliación."""
    for p in _partes_ref(ref):
        if existentes.get(p) is not None and p not in vistas:
            return existentes[p]
    return None


def _columnas_de_la_regeneracion(b, v, plano_lote):
    """Lo que el UPDATE y el INSERT de la regeneración escriben igual: ubicación,
    plano, diámetro, largo, cantidades, pesos, marca, figura, PROD, lados y ángulos."""
    np_val = (b.nombre_plano or "").strip() or plano_lote
    dim_vals = tuple(getattr(b, f"dim_{L}") for L in "abcdefghi")
    ang_vals = (b.ang1, b.ang2, b.ang3, b.ang4, b.radio)
    return ((b.sector, b.piso, b.ciclo, b.eje, np_val,
             b.diam, v["largo"], b.mult, b.cant, v["cant_total"],
             v["peso_u"], v["peso_t"], b.marca, b.figura, v["cod_prod"]) +
            dim_vals + ang_vals)


def _fila_nueva_de_la_regeneracion(b, ref, comunes, d):
    """Parámetros del INSERT de una barra que la regeneración CREA. `d` = destino
    (id_proyecto, lote_id, instancia_id, now, email)."""
    return ((_id_unico_manual(), d["id_proyecto"]) + comunes +
            (_limpio(b.suf_tipo),
             _origen_valido(b.origen), d["instancia_id"], ref,
             d["lote_id"], d["now"], d["email"], d["email"], d["now"]))


def _ubicar_en_la_regeneracion(b, v, plano_lote, cruce, params_upd, params_ins, d):
    """Decide si la barra `b` ACTUALIZA una existente (cruza por origen_ref) o se CREA, y
    agrega sus parámetros a la lista que corresponde. `cruce` = existentes por origen,
    orígenes ya vistos e ids ya actualizados; `d` = destino (ver
    _fila_nueva_de_la_regeneracion)."""
    ref = _limpio(b.origen_ref)
    comunes = _columnas_de_la_regeneracion(b, v, plano_lote)
    barra_id = _barra_que_cruza(ref, cruce["existentes"], cruce["vistas"])
    if barra_id is not None and barra_id not in cruce["ids_actualizados"]:
        cruce["ids_actualizados"].add(barra_id)
        # ACTUALIZAR. NO se tocan: id, id_unico, creado_por, fecha_carga ni `revisada` —
        # la marca del cubicador es SUYA, y una regeneración no es motivo para borrarle
        # el trabajo de revisión.
        params_upd.append(comunes + (_limpio(b.suf_tipo), d["email"], d["now"], barra_id))
    else:
        # CREAR. Nace igual que por el alta normal (mismo origen, mismo estado).
        params_ins.append(_fila_nueva_de_la_regeneracion(b, ref, comunes, d))
    cruce["vistas"].update(_partes_ref(ref))


def _escribir_la_regeneracion(cur, params_upd, params_ins):
    """Las dos sentencias de la regeneración, EN BLOQUE (executemany). Devuelve
    (actualizadas, creadas)."""
    actualizadas = creadas = 0
    if params_upd:
        cur.executemany(_SQL_SYNC_UPD, params_upd)
        actualizadas = len(params_upd)
    if params_ins:
        cur.executemany(_SQL_SYNC_INS, params_ins)
        creadas = len(params_ins)
    return actualizadas, creadas


def _borrar_sobrantes(cur, sobrantes, existentes, ids_actualizados, email, now):
    """SE BORRA TODA BARRA QUE NO FUE ACTUALIZADA. No se mira por origen: cuando dos
    barras viejas (u0#0 y u1#0, separadas) pasan a ser UN item fusionado, el item
    actualiza a una y la otra tiene que irse -- pero su origen quedo "visto" en el mismo
    item, asi que filtrar por origenes la dejaba como fantasma duplicada. (Lo cazo la
    simulacion del caso 1 antes de tocar la BD.) La lista es unica porque varios origenes
    pueden apuntar a la misma barra. Devuelve cuántas borró."""
    a_borrar = list(dict.fromkeys(
        sobrantes + [bid for bid in existentes.values() if bid not in ids_actualizados]))
    if not a_borrar:
        return 0
    return _borrar_con_rastro(cur, a_borrar, email, now)


def _borrar_con_rastro(cur, a_borrar, email, now):
    """BORRAR lo que dejó de existir. Borrado REAL (sin barras fantasma), pero NO sin
    rastro: antes se copia a `barras_eliminadas` con quién y cuándo, igual que el borrado
    del Bar Manager. Devuelve cuántas borró."""
    from .barras import _SNAP_COLS_BARRA, _SNAP_COLS_DEST
    cols_src = ", ".join(_SNAP_COLS_BARRA)
    cols_dst = ", ".join(_SNAP_COLS_DEST)
    cur.execute(
        f"""INSERT INTO barras_eliminadas (eliminada_por, eliminada_fecha, {cols_dst})
            SELECT %s, %s, {cols_src} FROM barras WHERE id = ANY(%s)""",
        (email, now, a_borrar),
    )
    cur.execute("DELETE FROM barras WHERE id = ANY(%s)", (a_borrar,))
    return cur.rowcount


def _retirar_si_vacia(cur, instancia_id, now, email):
    """La estructura sin barras vivas queda RETIRADA: la fila no se borra para no perder
    la traza de quién la creó y con qué receta."""
    cur.execute("SELECT COUNT(*) FROM barras WHERE template_instancia_id = %s", (instancia_id,))
    vivas = int(cur.fetchone()[0] or 0)
    cur.execute("UPDATE elementos_template SET estado = %s, updated_at = %s, editado_por = %s WHERE id = %s",
                ("activa" if vivas else "retirada", now, email, instancia_id))


@router.delete("/lotes/{lote_id}/barras/{barra_id}")
def eliminar_barra_lote(lote_id: int, barra_id: int, user=Depends(get_current_user)):
    """Borra UNA barra ya guardada de un lote (cuando el usuario la quita de la grilla). Sin esto,
    quitar una barra guardada solo la sacaba del front y quedaba huérfana en BD → 'terminar' la
    contaba como no revisada. Barras de CUALQUIER origen del lote (manual o template:
    las del enfierrador daban 404 con el filtro viejo origen='manual') de un lote NO terminado."""
    email = user.get("email", "?")
    with get_conn() as conn:
        with conn.cursor() as cur:
            _check_permiso(cur, user)
            cur.execute("SELECT estado FROM lotes WHERE id = %s", (lote_id,))
            r = cur.fetchone()
            if not r:
                raise HTTPException(status_code=404, detail="Lote no encontrado.")
            if r[0] == "terminada":
                raise HTTPException(status_code=409, detail="El lote está terminado; edita las barras desde el Bar Manager.")
            cur.execute(
                "SELECT sector, piso, ciclo, origen, template_instancia_id FROM barras "
                "WHERE id = %s AND lote_id = %s",
                (barra_id, lote_id))
            b = cur.fetchone()
            if not b:
                raise HTTPException(status_code=404, detail="Barra no encontrada en este lote.")
            # Las barras de una ESTRUCTURA del modelador no se editan sueltas: son el
            # resultado de una receta, y sacarle una por fuera dejaría la estructura
            # diciendo una cosa y el despiece otra. Se cambian reabriendo la estructura
            # (el sync borra de verdad las que dejaron de existir).
            if b[3] == "template" and b[4] is not None:
                raise HTTPException(status_code=409, detail={
                    "msg": "Esta barra viene de una estructura del modelador. Ábrela con el "
                           "Enfierrador para cambiarla o quitarla.",
                    "template_instancia_id": b[4],
                })
            cur.execute("DELETE FROM barras WHERE id = %s AND lote_id = %s", (barra_id, lote_id))
            cur.execute("UPDATE lotes SET n_barras = (SELECT COUNT(*) FROM barras WHERE lote_id = %s) WHERE id = %s",
                        (lote_id, lote_id))
            cur.execute("SELECT id_proyecto FROM lotes WHERE id = %s", (lote_id,))
            id_proyecto = cur.fetchone()[0]
            try:
                from .sector_estado import marcar_sector_modificado
                marcar_sector_modificado(cur, id_proyecto, b[0], b[1], b[2], por=email)
            except Exception:
                pass
    _cache.invalidate("stats:", "landing:")
    audit(email, "eliminar_barra_lote", f"barra {barra_id} · lote {lote_id}", "lote", str(lote_id))
    return {"ok": True, "lote_id": lote_id, "barra_id": barra_id}


@router.delete("/lotes/{lote_id}")
def eliminar_lote(lote_id: int, user=Depends(get_current_user)):
    """Elimina un lote: borra TODAS sus barras, pero el LOTE queda como LÁPIDA (estado='eliminado'
    + snapshot del resumen + quién/cuándo) para trazabilidad en el histórico de la obra. El número
    de lote (num_obra) NO se reusa. Aplica a cualquier estado, INCLUSO terminado
    (diseno_editor_cubicacion.md §150-168). Confirmación (escribir ELIMINAR) se valida en el front.
    Toca TODAS las barras de ESTE lote (manual y template; el filtro viejo origen='manual'
    dejaba las barras del enfierrador HUERFANAS apuntando a la lapida). Las de CSV no
    pertenecen a lotes, asi que siguen intactas por construccion."""
    email = user.get("email", "?")
    with get_conn() as conn:
        with conn.cursor() as cur:
            _check_permiso(cur, user)
            cur.execute("SELECT id_proyecto, estado FROM lotes WHERE id = %s", (lote_id,))
            r = cur.fetchone()
            if not r:
                raise HTTPException(status_code=404, detail="Lote no encontrado.")
            id_proyecto = r[0]
            if r[1] == "eliminado":
                raise HTTPException(status_code=409, detail="El lote ya fue eliminado.")
            # Sectores afectados ANTES de borrar (para marcarlos 'modificado' tras el borrado).
            cur.execute(
                "SELECT DISTINCT sector, piso, ciclo FROM barras WHERE lote_id = %s",
                (lote_id,),
            )
            sectores_tocados = cur.fetchall()
            # Snapshot del resumen ANTES de borrar las barras (para la lápida del histórico).
            cur.execute(
                """SELECT COUNT(*), COALESCE(SUM(peso_total),0), MIN(sector), MIN(ciclo), MIN(eje)
                   FROM barras WHERE lote_id = %s""", (lote_id,))
            s = cur.fetchone()
            snap_n, snap_kg, snap_sec, snap_cic, snap_eje = int(s[0]), float(s[1] or 0), s[2], s[3], s[4]
            # DESPIECE VACÍO (0 barras): NO se lapida (no hay data que preservar → sería una lápida
            # basura). Se borra FÍSICAMENTE y libera su número. La lápida solo tiene sentido si había
            # data real. Esto evita lápidas en cero en el histórico. El return se hace FUERA del `with`
            # (patrón de descartar_lote_vacio) para no saltar el commit del context manager.
            vacio = (snap_n == 0)
            n_barras = 0
            if vacio:
                cur.execute("DELETE FROM lotes WHERE id = %s", (lote_id,))
            else:
                # Snapshot del DETALLE completo de las barras (para poder VERLAS luego en solo-lectura).
                # Mismos campos que ver_lote, así el front reconstruye la grilla igual.
                # nombre_plano/origen/template_instancia_id también al snapshot: sin
                # ellos, duplicar DESDE una lápida los perdía aunque el duplicado
                # normal ya los copie (misma auditoría del incidente del export).
                # origen_ref también al snapshot: duplicar DESDE una lápida debe poder
                # reconstruir la llave de cruce del sync igual que un duplicado normal.
                _snap_campos = ["id", "sector", "piso", "ciclo", "eje", "marca", "figura", "diam", "cant", "mult",
                                "dim_a", "dim_b", "dim_c", "dim_d", "dim_e", "dim_f", "dim_g", "dim_h", "dim_i",
                                "ang1", "ang2", "ang3", "ang4", "radio", "revisada", "suf_tipo",
                                "nombre_plano", "origen", "template_instancia_id", "origen_ref"]
                cur.execute("SELECT " + ", ".join(_snap_campos) +
                            " FROM barras WHERE lote_id = %s ORDER BY id", (lote_id,))
                snap_barras = [dict(zip(_snap_campos, row)) for row in cur.fetchall()]
                import json as _json
                snap_barras_json = _json.dumps(snap_barras, default=str)
                # Borrar las barras (solo manuales — invariante de canales) y dejar el lote como LÁPIDA.
                cur.execute("DELETE FROM barras WHERE lote_id = %s", (lote_id,))
                n_barras = cur.rowcount
                cur.execute(
                    """UPDATE lotes SET estado='eliminado', n_barras=0,
                           eliminado_por=%s, eliminado_fecha=%s,
                           snap_n_barras=%s, snap_kg=%s, snap_sector=%s, snap_ciclo=%s, snap_eje=%s,
                           snap_barras=%s
                       WHERE id=%s""",
                    (email, _now_iso(), snap_n, snap_kg, snap_sec, snap_cic, snap_eje, snap_barras_json, lote_id),
                )
                # Los sectores que quedaron sin esas barras cambian de contenido → 'modificado'.
                try:
                    from .sector_estado import marcar_sector_modificado
                    for sec, pis, cic in sectores_tocados:
                        marcar_sector_modificado(cur, id_proyecto, sec, pis, cic, por=email)
                except Exception:
                    pass
    _cache.invalidate("stats:", "landing:")
    if vacio:
        audit(email, "eliminar_lote_vacio", f"lote {lote_id} (sin barras) · obra {id_proyecto}", "lote", str(lote_id))
        return {"ok": True, "lote_id": lote_id, "barras_eliminadas": 0, "purgado": True}
    audit(email, "eliminar_lote", f"lote {lote_id} · {n_barras} barras · obra {id_proyecto}", "lote", str(lote_id))
    return {"ok": True, "lote_id": lote_id, "barras_eliminadas": n_barras}


@router.delete("/lotes/{lote_id}/purgar")
def purgar_lote(lote_id: int, user=Depends(get_current_user)):
    """PURGA FÍSICA de un despiece del histórico. SOLO ADMIN. Borra la fila del lote y cualquier
    barra manual residual — para limpiar registros mal asignados por usuarios nuevos. Es
    IRREVERSIBLE y no deja lápida. Distinto de 'eliminar' (que deja lápida con snapshot)."""
    role = (user.get("role") or "").lower()
    if role not in ("admin", "admin_calidad"):
        raise HTTPException(status_code=403, detail="Solo un administrador puede purgar despieces del histórico.")
    email = user.get("email", "?")
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id_proyecto, num_obra FROM lotes WHERE id = %s", (lote_id,))
            r = cur.fetchone()
            if not r:
                raise HTTPException(status_code=404, detail="Despiece no encontrado.")
            id_proyecto, num_purgado = r[0], r[1]
            # Sectores tocados (por si quedaban barras) para marcarlos modificados tras purgar.
            cur.execute("SELECT DISTINCT sector, piso, ciclo FROM barras WHERE lote_id = %s", (lote_id,))
            sectores = cur.fetchall()
            cur.execute("DELETE FROM barras WHERE lote_id = %s", (lote_id,))
            n = cur.rowcount
            cur.execute("DELETE FROM lotes WHERE id = %s", (lote_id,))
            # RENUMERAR EN CASCADA (solo en la purga admin, acción muy eventual): todos los despieces
            # de la MISMA obra con num_obra mayor al purgado bajan en 1, para no dejar hueco y mantener
            # el correlativo en orden. La eliminación con lápida NO renumera (el número queda estable);
            # esto es exclusivo del borrado físico del histórico.
            renumerados = 0
            if num_purgado is not None:
                cur.execute(
                    "UPDATE lotes SET num_obra = num_obra - 1 "
                    "WHERE id_proyecto = %s AND num_obra > %s",
                    (id_proyecto, num_purgado),
                )
                renumerados = cur.rowcount
            try:
                from .sector_estado import marcar_sector_modificado
                for sec, pis, cic in sectores:
                    marcar_sector_modificado(cur, id_proyecto, sec, pis, cic, por=email)
            except Exception:
                pass
    _cache.invalidate("stats:", "landing:")
    audit(email, "purgar_lote", f"lote {lote_id} · {n} barras · obra {id_proyecto} · #{num_purgado} (PURGA ADMIN, {renumerados} renumerados)", "lote", str(lote_id))
    return {"ok": True, "lote_id": lote_id, "barras_purgadas": n, "renumerados": renumerados}


@router.get("/lotes")
def listar_lotes(proyecto: str, user=Depends(get_current_user)):
    """Lista los lotes de una obra (para el repositorio del creador: retomar/ver lotes).
    Cada lote trae conteo de barras y kg REALES (desde la tabla barras) + sector/ciclo/eje
    representativos de la tanda (para mostrar de qué es el lote)."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            _check_permiso(cur, user)
            # num_obra: correlativo FIJO del lote en la obra (columna, asignado al crear; nunca se
            # recalcula). Para lotes ELIMINADOS (lápidas) las barras ya no existen → se usa el
            # snapshot (snap_*) guardado al eliminar. Se incluyen las lápidas en el histórico.
            # n_items = nº de ENTRADAS/filas (COUNT). n_barras = BARRAS FÍSICAS = SUM(cant_total).
            # Nomenclatura estandarizada: "items"=filas, "barras"=físicas. Para lápidas se usa el
            # snapshot (snap_n_barras era el COUNT histórico; las físicas se derivan del snap_barras).
            cur.execute(
                """
                SELECT l.id, l.estado, l.creado_por, l.creado_fecha, l.terminado_fecha,
                       CASE WHEN l.estado='eliminado' THEN COALESCE(l.snap_n_barras,0) ELSE COUNT(b.id_unico) END AS n_items,
                       CASE WHEN l.estado='eliminado' THEN 0 ELSE COALESCE(SUM(b.cant_total),0) END AS n_barras,
                       CASE WHEN l.estado='eliminado' THEN COALESCE(l.snap_kg,0)       ELSE COALESCE(SUM(b.peso_total),0) END AS kg,
                       CASE WHEN l.estado='eliminado' THEN l.snap_sector ELSE COALESCE(l.sector, MIN(b.sector)) END AS sector,
                       CASE WHEN l.estado='eliminado' THEN l.snap_ciclo  ELSE COALESCE(l.ciclo,  MIN(b.ciclo))  END AS ciclo,
                       CASE WHEN l.estado='eliminado' THEN l.snap_eje    ELSE COALESCE(l.eje,    MIN(b.eje))    END AS eje,
                       l.num_obra, l.eliminado_por, l.eliminado_fecha, l.snap_barras,
                       -- Ø PROMEDIO PONDERADO POR PESO (mismo criterio que el KPI de
                       -- obra en barras.py): Σ(diam·peso)/Σ(peso). No es el promedio
                       -- simple de diámetros — pondera por cuánto acero aporta cada uno.
                       COALESCE(ROUND(CAST(SUM(b.diam * b.peso_total) /
                                NULLIF(SUM(b.peso_total), 0) AS NUMERIC), 1), 0) AS diam_prom,
                       -- PISOS con barras en el despiece (columna del listado, 21-sep):
                       -- distintos, sin vacios. El orden lo pone el front, que sabe
                       -- leer 'P1 / P2 / SUB1'; aca solo se recogen.
                       ARRAY_REMOVE(ARRAY_AGG(DISTINCT NULLIF(TRIM(b.piso), '')), NULL) AS pisos
                FROM lotes l
                LEFT JOIN barras b ON b.lote_id = l.id
                WHERE l.id_proyecto = %s
                GROUP BY l.id, l.estado, l.creado_por, l.creado_fecha, l.terminado_fecha,
                         l.snap_n_barras, l.snap_kg, l.snap_sector, l.snap_ciclo, l.snap_eje,
                         l.sector, l.ciclo, l.eje,
                         l.num_obra, l.eliminado_por, l.eliminado_fecha, l.snap_barras
                ORDER BY l.num_obra DESC NULLS LAST, l.id DESC
                """,
                (proyecto,),
            )
            # Columnas: 0 id, 1 estado, 2 creado_por, 3 creado_fecha, 4 terminado_fecha, 5 n_items,
            # 6 n_barras(físicas), 7 kg, 8 sector, 9 ciclo, 10 eje, 11 num_obra, 12 eliminado_por,
            # 13 eliminado_fecha, 14 snap_barras, 15 diam_prom, 16 pisos.
            lotes = [_lote_del_listado(r) for r in cur.fetchall()]
    return {"ok": True, "lotes": lotes}


def _lote_del_listado(r):
    """Una fila del SELECT de listar_lotes → el dict que ve el front."""
    n_items = int(r[5] or 0)
    n_barras = float(r[6] or 0)
    kg = float(r[7] or 0)
    snap = None
    if r[1] == "eliminado":
        snap, n_items, n_barras = _resumen_de_lapida(r[14], n_items, n_barras)
    return {
        "id": r[0], "estado": r[1], "creado_por": r[2], "creado_fecha": r[3],
        "terminado_fecha": r[4], "n_items": n_items, "n_barras": n_barras,
        "kg": kg, "sector": r[8], "ciclo": r[9], "eje": r[10],
        "num_obra": r[11], "eliminado_por": r[12], "eliminado_fecha": r[13],
        # KPIs del despiece. PPB/PPI se derivan en el front (kg/barras,
        # kg/items); el Ø prom viene ponderado por peso desde el SQL.
        "diam_prom": float(r[15] or 0),
        "pisos": _pisos_del_listado(r, snap),
    }


def _resumen_de_lapida(snap, n_items, n_barras):
    """Lápida: si el snapshot de resumen (snap_n_barras/snap_kg) quedó vacío pero hay
    detalle (snap_barras), derivar items/barras del detalle. Barras físicas = Σ cant×mult;
    items = nº de filas. Devuelve (snap leído, n_items, n_barras)."""
    import json as _json
    if isinstance(snap, str):
        try: snap = _json.loads(snap)
        except Exception: snap = []
    if snap:
        n_barras = sum((x.get("cant") or 0) * (x.get("mult") or 1) for x in snap)
        if not n_items:
            n_items = len(snap)
    return snap, n_items, n_barras


def _pisos_del_listado(r, snap):
    """Un despiece eliminado ya no tiene barras vivas: sus pisos salen del snapshot,
    igual que su n_items."""
    if r[1] != "eliminado":
        return list(r[16] or [])
    return sorted({str(x.get("piso") or "").strip() for x in (snap or []) if x.get("piso")})


@router.get("/lotes/{lote_id}")
def ver_lote(lote_id: int, user=Depends(get_current_user)):
    """Estado del lote + SUS barras (para RETOMAR un lote en el creador). Trae los campos que el
    formulario necesita para reconstruir cada barra (ubicación, diám, figura, dims, áng, revisada)."""
    from .barras import BARRAS_COLUMNS
    # Incluimos `id` (id de BD) para que el front lo asocie a cada barra (_dbid) y pueda sincronizar
    # su estado "revisada" (/revisar) al terminar un lote retomado.
    campos = ["id", "sector", "piso", "ciclo", "eje", "marca", "figura", "diam", "cant", "mult",
              "dim_a", "dim_b", "dim_c", "dim_d", "dim_e", "dim_f", "dim_g", "dim_h", "dim_i",
              "ang1", "ang2", "ang3", "ang4", "radio", "revisada", "suf_tipo",
              # ORIGEN de la barra: el front necesita distinguir las nacidas del editor
              # 3D ('template') de las del CSV y las del ingreso manual, que conviven en
              # el mismo despiece. template_instancia_id dice de QUÉ estructura salió.
              "origen", "template_instancia_id"]
    with get_conn() as conn:
        with conn.cursor() as cur:
            _check_permiso(cur, user)
            # UBICACIÓN DEL LOTE (ciclo/eje/sector/estructura) — se devuelve desde la
            # PROPIA fila del lote (columnas de la migración 101, que además rellenó
            # las de los lotes viejos desde sus barras). Antes no viajaba, y el front
            # la deducía de la PRIMERA BARRA: en un despiece VACÍO no había primera
            # barra y el contexto quedaba en blanco. Eso rompía el editor 3D — abría
            # igual, dejaba modelar el muro entero y recién al cargar el backend
            # rechazaba las barras por "falta ubicación obligatoria" (25-ago, 400 con
            # el muro ya hecho). El dato existe desde que se crea el despiece; lo que
            # faltaba era mandarlo.
            cur.execute(
                "SELECT id, id_proyecto, estado, creado_por, creado_fecha, terminado_fecha, n_barras, num_obra, snap_barras, plano, "
                "ciclo, eje, sector, estructura "
                "FROM lotes WHERE id = %s", (lote_id,))
            r = cur.fetchone()
            if not r:
                raise HTTPException(status_code=404, detail="Lote no encontrado.")
            num_obra = r[7]   # correlativo FIJO por obra (columna)
            estado = r[2]
            lote = {"id": r[0], "id_proyecto": r[1], "estado": estado, "creado_por": r[3],
                    "creado_fecha": r[4], "terminado_fecha": r[5], "n_barras": r[6], "num_obra": num_obra,
                    "plano": r[9],
                    "ciclo": r[10], "eje": r[11], "sector": r[12], "estructura": r[13]}
            if estado == "eliminado":
                # Lote ELIMINADO: sus barras ya no están en la tabla; se leen del snapshot congelado
                # (solo lectura). El front las muestra bloqueadas/en gris.
                import json as _json
                snap = r[8]
                if isinstance(snap, str):
                    try: snap = _json.loads(snap)
                    except Exception: snap = []
                barras = snap or []
            else:
                cur.execute(
                    "SELECT " + ", ".join(campos) + " FROM barras WHERE lote_id = %s ORDER BY id",
                    (lote_id,))
                barras = [dict(zip(campos, row)) for row in cur.fetchall()]
    return {"ok": True, "lote": lote, "barras": barras}


@router.get("/diametros-estandar")
def diametros_estandar(user=Depends(get_current_user)):
    """Lista fija de diámetros estándar (5N.12)."""
    return {"diametros": _DIAM_ESTANDAR}


@router.get("/despieces/obras-activas")
def obras_con_despieces(user=Depends(get_current_user)):
    """Obras que TIENEN despieces (cualquier estado, salvo lápidas eliminadas) — para la landing del
    editor: es el punto de entrada para RETOMAR/ver trabajo. Distinto del buscador, que encuentra
    CUALQUIER obra del sistema (única forma de crear el primer despiece a una obra sin ninguno).
    Por obra: nombre, nº de despieces EN EDICIÓN (borrador), total de despieces, KPIs de lo LISTO
    (barras terminadas: items/barras/kg) y último movimiento."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            # Obras con al menos un despiece NO eliminado + conteo total, en edición, y último mov.
            cur.execute("""
                SELECT l.id_proyecto,
                       COALESCE(p.nombre_proyecto, l.id_proyecto) AS nombre,
                       COUNT(*) FILTER (WHERE l.estado = 'borrador')  AS en_edicion,
                       COUNT(*)                                        AS total,
                       MAX(COALESCE(l.terminado_fecha, l.creado_fecha)) AS ult
                FROM lotes l
                LEFT JOIN proyectos p ON p.id_proyecto = l.id_proyecto
                WHERE l.estado IS DISTINCT FROM 'eliminado'
                GROUP BY l.id_proyecto, p.nombre_proyecto
            """)
            obras = [{"id_proyecto": r[0], "nombre": r[1], "en_edicion": int(r[2] or 0),
                      "total": int(r[3] or 0), "ultimo": (r[4] or "")[:10]}
                     for r in cur.fetchall()]
            if not obras:
                return {"obras": []}
            ids = [o["id_proyecto"] for o in obras]
            # KPIs de lo LISTO por obra (barras terminadas: no borrador, no eliminadas físicamente).
            # items = filas; barras = Σ cant_total; kg = Σ peso_total. Excluye borrador.
            cur.execute("""
                SELECT id_proyecto,
                       COUNT(*) AS items,
                       COALESCE(SUM(cant_total), 0) AS barras,
                       COALESCE(SUM(peso_total), 0) AS kg
                FROM barras
                WHERE id_proyecto = ANY(%s) AND estado = 'terminada'
                GROUP BY id_proyecto
            """, (ids,))
            kpi = {r[0]: {"items": int(r[1]), "barras": float(r[2] or 0), "kg": round(float(r[3] or 0), 1)}
                   for r in cur.fetchall()}
    for o in obras:
        k = kpi.get(o["id_proyecto"], {"items": 0, "barras": 0, "kg": 0})
        o.update(k)
    obras.sort(key=lambda o: o["ultimo"], reverse=True)   # más reciente arriba
    return {"obras": obras}
