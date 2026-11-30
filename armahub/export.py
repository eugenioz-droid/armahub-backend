"""
export.py
---------
Exportación de barras a Excel en formato aSa Studio.

Genera un archivo ZIP con un .xlsx por cada combinación SECTOR+PISO+CICLO.
Cada archivo lleva el nombre: "{SECTOR} {PISO} {CICLO}.xlsx"

Endpoint:
- GET /proyectos/{id_proyecto}/exportar
"""

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from io import BytesIO
import zipfile

from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, Border, Side
from openpyxl.utils import get_column_letter

from .db import get_conn, audit
from .auth import get_current_user

router = APIRouter()

# Columnas del formato de exportación aSa Studio.
# NOTA (07-ago-2026): la columna B, que antes era SECTOR (dato visual redundante — el archivo ya
# se nombra por sector+piso+ciclo), ahora lleva el NOMBRE DEL PLANO (nombre_plano). El sector sigue
# en el nombre del archivo y en el header de la fila 2. El resto del formato NO cambia.
EXPORT_COLUMNS = [
    ("EJE",       "eje",          "text"),
    ("PLANO",     "nombre_plano", "text"),   # antes SECTOR (visual); ahora el nombre del plano
    ("PISO",      "piso",         "text"),
    ("CICLO",     "ciclo",        "text"),
    ("CANT",      "cant_total",   "int"),
    ("Ømm",       "diam",         "int"),
    ("FIGURA",    "figura",       "text"),
    ("L/cm",      "largo_total",  "int"),
    ("MARCA",     "marca",        "text"),
    ("PROD",      "cod_proyecto", "text"),
    ("A cm",      "dim_a",        "num"),
    ("B cm",      "dim_b",        "num"),
    ("C cm",      "dim_c",        "num"),
    ("D cm",      "dim_d",        "num"),
    ("E cm",      "dim_e",        "num"),
    ("F cm",      "dim_f",        "num"),
    ("G cm",      "dim_g",        "num"),
    ("H cm",      "dim_h",        "num"),
    ("I cm",      "dim_i",        "num"),
    ("J cm",      None,           "num"),   # No existe en CSV, siempre vacío
    ("AngV",      "ang1",         "ang"),
    ("AngV1",     "ang2",         "ang"),
    ("AngV2",     "ang3",         "ang"),
    ("AngV3",     "ang4",         "ang"),
    ("R cm",      "radio",        "num"),
    ("PesoKg",    "peso_unitario","dec3"),
    ("PesoTotal", "peso_total",   "dec2"),
]

# Columnas a consultar de la BD
DB_FIELDS = [
    "eje", "sector", "nombre_plano", "piso", "ciclo", "cant_total", "diam", "figura",
    "largo_total", "marca", "cod_proyecto",
    "dim_a", "dim_b", "dim_c", "dim_d", "dim_e", "dim_f", "dim_g", "dim_h", "dim_i",
    "ang1", "ang2", "ang3", "ang4", "radio",
    "peso_unitario", "peso_total",
    "suf_tipo",   # 5N.42: se concatena a MARCA en el export (no es una columna propia de la planilla)
]


def _build_sheet(wb: Workbook, sheet_name: str, rows: list, sector: str, piso: str, ciclo: str):
    """Construye una hoja Excel con el formato aSa Studio."""
    ws = wb.create_sheet(title=sheet_name[:31])  # Excel limita a 31 chars

    # Filas 1-4 vacías (espacio para metadata). Fila 2: encabezado legible del archivo
    # con la ubicación → SECTOR - Piso - Ciclo - Eje.
    for i in range(1, 5):
        ws.cell(row=i, column=1, value="")
    c2 = ws.cell(row=2, column=1, value=_encabezado_hoja(rows, sector, piso, ciclo))
    c2.font = Font(bold=True, size=11)

    # Fila 5: headers
    header_font = Font(bold=True, size=10)
    thin_border = Border(
        bottom=Side(style='thin')
    )
    for col_idx, (label, _, _) in enumerate(EXPORT_COLUMNS, 1):
        cell = ws.cell(row=5, column=col_idx, value=label)
        cell.font = header_font
        cell.border = thin_border
        cell.alignment = Alignment(horizontal='center')

    # Filas de datos a partir de fila 6
    for row_idx, row_data in enumerate(rows, 6):
        for col_idx, (_, db_col, fmt) in enumerate(EXPORT_COLUMNS, 1):
            val = None if db_col is None else row_data.get(db_col)
            valor, formato = _valor_celda(val, fmt)
            cell = ws.cell(row=row_idx, column=col_idx, value=valor)
            if formato:
                cell.number_format = formato

    # Ajustar ancho de columnas
    for col_idx, (label, _, _) in enumerate(EXPORT_COLUMNS, 1):
        ws.column_dimensions[get_column_letter(col_idx)].width = max(len(label) + 2, 8)


def _encabezado_hoja(rows, sector, piso, ciclo):
    """SECTOR - Piso - Ciclo - Eje. El eje puede ser uno o varios en la hoja: si es único,
    se muestra; si hay varios, "(varios ejes)"."""
    ejes_hoja = sorted({str(r.get("eje")).strip() for r in rows if r.get("eje")})
    eje_txt = ejes_hoja[0] if len(ejes_hoja) == 1 else ("(varios ejes)" if ejes_hoja else "")
    return " - ".join(x for x in [sector, piso, ciclo, eje_txt] if x)


# Formato de número de las columnas con decimales fijos: (decimales, number_format).
_DECIMALES = {"dec1": (1, '0.0'), "dec2": (2, '0.00'), "dec3": (3, '0.000')}


def _valor_celda(val, fmt):
    """(valor, number_format o None) de una celda de datos según el formato de su
    columna. Vacío → 0 en las numéricas (salvo dec3) y "" en el resto; un valor que no
    se puede leer como número → 0, sin formato."""
    if val is None:
        return (0 if fmt in ("int", "num", "dec1", "dec2", "ang") else ""), None
    if fmt == "int":
        return _numero_o_cero(lambda: int(round(float(val)))), None
    if fmt in _DECIMALES:
        decimales, formato = _DECIMALES[fmt]
        try:
            return round(float(val), decimales), formato
        except (ValueError, TypeError):
            return 0, None
    if fmt == "num":
        return _numero_o_cero(lambda: float(val)), None
    if fmt == "ang":
        return _numero_o_cero(lambda: _angulo(float(val))), None
    return (str(val) if val else ""), None


def _angulo(fval):
    """Ángulo como lo lee aSa: «<90»; 0 queda 0."""
    return f"<{int(fval)}" if fval != 0 else 0


def _numero_o_cero(calcular):
    """El valor que da `calcular`, o 0 si el dato no es un número."""
    try:
        return calcular()
    except (ValueError, TypeError):
        return 0


def combinaciones_bloqueadas(cur, id_proyecto: str) -> dict:
    """{"SECTOR|PISO|CICLO": n} con barras sin aprobar en las cargas vigentes de ArmaScanner
    (imports.pendientes; armascanner.py). Una carga sin barras en la base ya no cuenta."""
    cur.execute("""
        SELECT i.pendientes FROM imports i
         WHERE i.id_proyecto = %s AND i.pendientes IS NOT NULL
           AND EXISTS (SELECT 1 FROM barras b WHERE b.import_id = i.id)
    """, (id_proyecto,))
    out = {}
    for (pend,) in cur.fetchall():
        for k, n in (pend or {}).items():
            if n:
                out[k] = out.get(k, 0) + int(n)
    return out


@router.get("/proyectos/{id_proyecto}/exportar")
def exportar_proyecto(
    id_proyecto: str,
    sectores: Optional[str] = Query(None, description="Comma-separated SECTOR_PISO_CICLO keys to export selectively"),
    user=Depends(get_current_user),
):
    """Exportar barras de un proyecto como ZIP de archivos Excel (uno por SECTOR+PISO+CICLO).

    Si `sectores` se proporciona (ej: 'ELEV_P1_C1,FUND_P1_C2'), solo se exportan
    esas combinaciones. Si está vacío o ausente, se exporta todo.
    """

    selected_set = _combinaciones_pedidas(sectores)

    with get_conn() as conn:
        with conn.cursor() as cur:
            # Verificar que el proyecto existe
            cur.execute("SELECT nombre_proyecto FROM proyectos WHERE id_proyecto = %s", (id_proyecto,))
            proy = cur.fetchone()
            if not proy:
                raise HTTPException(status_code=404, detail="Proyecto no encontrado")
            nombre_proyecto = proy[0]

            combos = _combinaciones_a_exportar(cur, id_proyecto, selected_set)
            _rechazar_bloqueadas(cur, id_proyecto, combos)
            zip_buffer = _zip_de_combinaciones(cur, id_proyecto, combos)

            # Log each exported sector to export_log
            email = user.get("email", "unknown")
            _registrar_exportacion(cur, id_proyecto, combos, email)

            audit(email, "exportar_excel", f"{len(combos)} sectores, {nombre_proyecto}", "proyecto", id_proyecto)

            # Nombre del ZIP: nombre del proyecto (sanitizado)
            safe_name = "".join(c for c in nombre_proyecto if c.isalnum() or c in " -_").strip()
            zip_filename = f"{safe_name or id_proyecto}_export.zip"

            return StreamingResponse(
                zip_buffer,
                media_type="application/zip",
                headers={"Content-Disposition": f'attachment; filename="{zip_filename}"'}
            )


def _combinaciones_pedidas(sectores):
    """Las combinaciones (SECTOR, PISO, CICLO) de 'ELEV_P1_C1,FUND_P1_C2', o None si no
    se pidió ninguna (= exportar todo). Una clave sin las tres partes se ignora."""
    if not (sectores and sectores.strip()):
        return None
    selected_set = set()
    for key in sectores.split(','):
        parts = key.strip().split('_', 2)  # SECTOR_PISO_CICLO
        if len(parts) == 3:
            selected_set.add(tuple(parts))
    return selected_set


def _combinaciones_a_exportar(cur, id_proyecto, selected_set):
    """Las combinaciones únicas de sector+piso+ciclo, en orden CONSTRUCTIVO (piso bajo→alto
    → sector FUND→ELEV→VCIELO→LCIELO → ciclo). Así los archivos del ZIP salen en el orden de
    la obra, no alfabético (P1, P10, P2…). Se ordena en Python con el helper canónico (evita
    replicar SQL). Si se pidieron algunas, sólo ésas. 404 si no queda ninguna."""
    from .orden import orden_constructivo_key as _orden_constructivo_key
    from .barras import _sql_excluir_borrador
    cur.execute("""
        SELECT DISTINCT sector, piso, ciclo
        FROM barras
        WHERE id_proyecto = %s AND sector IS NOT NULL AND sector != ''
    """ + _sql_excluir_borrador(), (id_proyecto,))
    combos = cur.fetchall()
    combos = sorted(combos, key=lambda c: _orden_constructivo_key(
        {"sector": c[0], "piso": c[1], "ciclo": c[2]}))

    # Filter by selected combinations if provided
    if selected_set is not None:
        combos = [c for c in combos if (c[0], c[1], c[2]) in selected_set]

    if not combos:
        raise HTTPException(status_code=404, detail="No hay barras para exportar en este proyecto")
    return combos


def _rechazar_bloqueadas(cur, id_proyecto, combos):
    """Planos subidos desde ArmaScanner con barras sin aprobar: esa combinación no se
    exporta hasta que el plano vuelva a subir con todo aprobado. [Usuario 19-nov]"""
    pendientes = combinaciones_bloqueadas(cur, id_proyecto)
    bloqueadas = [c for c in combos if "|".join(str(x or "").upper() for x in c) in pendientes]
    if bloqueadas:
        raise HTTPException(status_code=409, detail=(
            "No se puede exportar: hay planos de ArmaScanner con barras sin aprobar en "
            + ", ".join(f"{s} {p} {c}" for s, p, c in bloqueadas)
            + ". Apruébalas en ArmaScanner y vuelve a subir el plano."))


def _zip_de_combinaciones(cur, id_proyecto, combos):
    """El ZIP en memoria, con un .xlsx por combinación que tenga barras."""
    zip_buffer = BytesIO()
    with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zf:
        for sector, piso, ciclo in combos:
            rows = _filas_de_combinacion(cur, id_proyecto, sector, piso, ciclo)
            if not rows:
                continue
            filename = f"{sector} {piso} {ciclo}.xlsx"
            zf.writestr(filename, _xlsx_de_combinacion(rows, sector, piso, ciclo))
    zip_buffer.seek(0)
    return zip_buffer


def _filas_de_combinacion(cur, id_proyecto, sector, piso, ciclo):
    """Las barras de una combinación, en el orden del archivo y con la MARCA ya
    concatenada con su sufijo."""
    from .barras import _sql_excluir_borrador
    from .orden import orden_barra_en_archivo_key
    fields_sql = ", ".join(DB_FIELDS)
    cur.execute(f"""
        SELECT {fields_sql}
        FROM barras
        WHERE id_proyecto = %s AND sector = %s AND piso = %s AND ciclo = %s
        {_sql_excluir_borrador()}
    """, (id_proyecto, sector, piso, ciclo))

    col_names = [desc[0] for desc in cur.description]
    rows = [dict(zip(col_names, r)) for r in cur.fetchall()]

    # Orden DENTRO del archivo (lo que verá aSa): eje → tipología (MH,MV,TR,… según la
    # convención) → diámetro. Se ordena con la marca PURA, ANTES de concatenar el sufijo
    # (si no, marca+suf rompería el orden por tipología). Antes ordenaba eje/diam/cant
    # sin considerar la tipología.
    rows.sort(key=orden_barra_en_archivo_key)

    # 5N.42: la columna MARCA de la planilla aSa lleva la tipología CONCATENADA con
    # su sufijo (marca+suf_tipo) cuando existe. En la BD la tipología (marca) queda
    # intacta; el sufijo solo afecta este export. `suf_tipo` no es columna propia.
    for _r in rows:
        _suf = (_r.get("suf_tipo") or "").strip()
        if _suf:
            _r["marca"] = (str(_r.get("marca") or "") + _suf)
    return rows


def _xlsx_de_combinacion(rows, sector, piso, ciclo):
    """Los bytes del .xlsx de una combinación (una sola hoja, formato aSa Studio)."""
    wb = Workbook()
    # Eliminar hoja por defecto
    wb.remove(wb.active)

    sheet_name = f"{sector} {piso} {ciclo}"
    _build_sheet(wb, sheet_name, rows, sector, piso, ciclo)

    # Guardar workbook en buffer
    xlsx_buffer = BytesIO()
    wb.save(xlsx_buffer)
    xlsx_buffer.seek(0)
    return xlsx_buffer.getvalue()


def _registrar_exportacion(cur, id_proyecto, combos, email):
    """Una fila de export_log por combinación (con sus barras y kilos) y el sector
    marcado 'exportado'."""
    from .barras import _sql_excluir_borrador
    now_iso = __import__("datetime").datetime.utcnow().isoformat() + "Z"
    for sector, piso, ciclo in combos:
        export_key = f"{sector}_{piso}_{ciclo}"
        # Count barras/kilos for this combo
        cur.execute("""
            SELECT COUNT(*), COALESCE(SUM(peso_total), 0)
            FROM barras WHERE id_proyecto = %s AND sector = %s AND piso = %s AND ciclo = %s
        """ + _sql_excluir_borrador(), (id_proyecto, sector, piso, ciclo))
        stats = cur.fetchone()
        cur.execute("""
            INSERT INTO export_log (id_proyecto, sector, piso, ciclo, export_key, usuario, fecha, barras, kilos)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (id_proyecto, sector, piso, ciclo, export_key, email, now_iso,
              int(stats[0]) if stats else 0, round(float(stats[1]), 2) if stats else 0))
        # 5N.4 (Rediseño B): marcar el sector 'exportado' (mismo cursor = misma
        # transacción que el INSERT en export_log). El export_log se conserva para
        # el histórico/kilos; sector_estado es el estado consultable actual.
        try:
            from .sector_estado import marcar_sector_exportado
            marcar_sector_exportado(cur, id_proyecto, sector, piso, ciclo, por=email)
        except Exception:
            pass  # no romper la exportación por el estado


@router.get("/proyectos/{id_proyecto}/export-history")
def export_history(
    id_proyecto: str,
    user=Depends(get_current_user),
):
    """Retorna historial de exportaciones por sector para un proyecto.
    Para cada export_key, indica si fue exportado, cuántas veces y la última fecha.
    También incluye ultima_modificacion para detectar sectores modificados post-exportación."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM proyectos WHERE id_proyecto = %s", (id_proyecto,))
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Proyecto no encontrado")

            # Export log history
            cur.execute("""
                SELECT export_key,
                       COUNT(*) AS veces,
                       MAX(fecha) AS ultima_fecha,
                       (array_agg(usuario ORDER BY fecha DESC))[1] AS ultimo_usuario,
                       (array_agg(barras  ORDER BY fecha DESC))[1] AS barras_ultima_exp,
                       (array_agg(kilos   ORDER BY fecha DESC))[1] AS kilos_ultima_exp,
                       SUM(barras) AS total_barras,
                       SUM(kilos)  AS total_kilos
                FROM export_log
                WHERE id_proyecto = %s
                GROUP BY export_key
                ORDER BY export_key
            """, (id_proyecto,))
            rows = cur.fetchall()
            
            # Get last modification date per sector (max fecha_carga)
            from .barras import _sql_excluir_borrador
            cur.execute("""
                SELECT UPPER(sector) || '_' || piso || '_' || ciclo AS export_key,
                       MAX(fecha_carga) AS ultima_modificacion,
                       COUNT(*) AS barras_actuales
                FROM barras
                WHERE id_proyecto = %s AND sector IS NOT NULL AND sector != ''
            """ + _sql_excluir_borrador() + """
                GROUP BY UPPER(sector), piso, ciclo
            """, (id_proyecto,))
            mod_rows = cur.fetchall()
            mod_map = {r[0]: {"ultima_modificacion": r[1], "barras_actuales": int(r[2])} for r in mod_rows}

    history = {}
    for r in rows:
        key = r[0]
        mod_info = mod_map.get(key, {})
        history[key] = {
            "veces": int(r[1]),
            "ultima_fecha": r[2],
            "ultimo_usuario": r[3],
            "barras_ultima_exp": int(r[4] or 0),
            "kilos_ultima_exp": round(float(r[5] or 0), 2),
            "total_barras": int(r[6] or 0),
            "total_kilos": round(float(r[7] or 0), 2),
            "ultima_modificacion": mod_info.get("ultima_modificacion"),
            "barras_actuales": mod_info.get("barras_actuales", 0),
        }
    
    return {
        "id_proyecto": id_proyecto,
        "history": history
    }


@router.get("/proyectos/{id_proyecto}/export-report")
def export_report(
    id_proyecto: str,
    user=Depends(get_current_user),
):
    """Reporte completo: todos los sectores del proyecto con estado de exportación."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT nombre_proyecto FROM proyectos WHERE id_proyecto = %s", (id_proyecto,))
            prow = cur.fetchone()
            if not prow:
                raise HTTPException(status_code=404, detail="Proyecto no encontrado")

            # All sector combos in project, en orden CONSTRUCTIVO (mismo criterio que la exportación).
            from .orden import orden_constructivo_key as _orden_constructivo_key
            from .barras import _sql_excluir_borrador
            cur.execute("""
                SELECT sector, piso, ciclo, COUNT(*) AS barras, COALESCE(SUM(peso_total), 0) AS kilos
                FROM barras
                WHERE id_proyecto = %s AND sector IS NOT NULL AND sector != ''
            """ + _sql_excluir_borrador() + """
                GROUP BY sector, piso, ciclo
            """, (id_proyecto,))
            combos = sorted(cur.fetchall(), key=lambda c: _orden_constructivo_key(
                {"sector": c[0], "piso": c[1], "ciclo": c[2]}))

            # Export history
            cur.execute("""
                SELECT export_key, COUNT(*), MAX(fecha),
                       (array_agg(usuario ORDER BY fecha DESC))[1]
                FROM export_log WHERE id_proyecto = %s
                GROUP BY export_key
            """, (id_proyecto,))
            history = {r[0]: {"veces": int(r[1]), "ultima_fecha": r[2], "ultimo_usuario": r[3]} for r in cur.fetchall()}

    items = []
    for sector, piso, ciclo, barras, kilos in combos:
        key = f"{sector}_{piso}_{ciclo}"
        h = history.get(key)
        items.append({
            "sector": sector, "piso": piso, "ciclo": ciclo,
            "export_key": key,
            "barras": int(barras), "kilos": round(float(kilos), 2),
            "exportado": h is not None,
            "veces_exportado": h["veces"] if h else 0,
            "ultima_fecha": h["ultima_fecha"] if h else None,
            "ultimo_usuario": h["ultimo_usuario"] if h else None,
        })

    total = len(items)
    exportados = sum(1 for i in items if i["exportado"])

    return {
        "id_proyecto": id_proyecto,
        "nombre_proyecto": prow[0],
        "total_sectores": total,
        "exportados": exportados,
        "pendientes": total - exportados,
        "porcentaje": round(exportados / total * 100, 1) if total > 0 else 0,
        "items": items,
    }
