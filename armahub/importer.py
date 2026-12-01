"""
importer.py
-----------
Importación del CSV desde ArmaDetailer.

Endpoint:
- POST /import/armadetailer

Características:
- Busca cabecera "ID|ESTRUCTURA|" para ignorar metadata previa
- Lee CSV con separador "|"
- Calcula peso según fórmula ArmaHub
- UPSERT masivo (executemany + ON CONFLICT) para rendimiento
"""

from fastapi import APIRouter, UploadFile, File, Depends, Query
import pandas as pd
from io import StringIO
from datetime import datetime, timezone
from typing import Optional
import uuid

from .db import get_conn, audit
from .auth import get_current_user, _rol_proyecto_usuarios
from .peso import peso_unitario_kg
from . import cache as _cache

router = APIRouter()


@router.post("/import/armadetailer")
async def import_armadetailer(
    file: UploadFile = File(...),
    user=Depends(get_current_user),
    obra_destino: Optional[str] = Query(None, description="ID de obra destino (selector obligatorio en frontend)"),
    reasignar_a: Optional[str] = Query(None, description="ID de proyecto existente para reasignar barras"),
    forzar: bool = Query(False, description="Forzar importación ignorando duplicados de nombre"),
    calculista: Optional[str] = Query(None, description="Nombre del calculista (solo al crear proyecto nuevo)"),
    confirmar_nuevo: bool = Query(False, description="Confirmar creación de proyecto nuevo"),
    constructora_id: Optional[int] = Query(None, description="ID de constructora a asignar al proyecto nuevo"),
    asignar_a: Optional[str] = Query(None, description="ID de obra existente para asignar el código de proyecto del CSV como alias"),
    owner_id: Optional[int] = Query(None, description="(deprecado, ignorado)"),
    proyecto_nombre_manual: Optional[str] = Query(None, description="Nombre de proyecto cuando CSV no trae PROYECTO:"),
    proyecto_nombre_override: Optional[str] = Query(None, description="Nombre override para el proyecto (usuario editó el nombre)"),
    replace_keys: Optional[str] = Query(None, description="Lista de claves 'eje|piso|ciclo' separadas por ';' a reemplazar antes del UPSERT"),
    replace_full_planos: Optional[str] = Query(None, description="Lista de plano_code separados por ';' a reemplazar completos antes del UPSERT"),
):
    raw = (await file.read()).decode("utf-8", errors="replace")
    lines = raw.splitlines()

    # 1. A qué obra va (obra destino, o la línea PROYECTO: del CSV) y si el archivo ya se cargó.
    resp, proy = _resolver_proyecto(
        lines, file.filename, obra_destino, reasignar_a, forzar, confirmar_nuevo,
        proyecto_nombre_manual, proyecto_nombre_override,
    )
    if resp:
        return resp

    # 2. Leer y validar el CSV entero ANTES de tocar la BD.
    resp, df = _leer_y_validar_csv(lines, file.filename)
    if resp:
        return resp

    # 3. Proyecto nuevo, alias o existente (solo cuando NO viene obra_destino:
    #    en ese caso ya está resuelto).
    if not obra_destino:
        resp = _registrar_proyecto(proy, file.filename, user, asignar_a, confirmar_nuevo, constructora_id)
        if resp:
            return resp

    # 4. Cargar las barras.
    return _cargar_barras(df, proy, file.filename, user, replace_keys, replace_full_planos)


# ───────────────────────── 1. Resolución de la obra ─────────────────────────

def _resolver_proyecto(lines, archivo, obra_destino, reasignar_a, forzar, confirmar_nuevo,
                       proyecto_nombre_manual, proyecto_nombre_override):
    """Devuelve (respuesta, None) si hay que contestar ya, o (None, proy) con
    proy = {"id", "nombre", "plano", "nuevo"}."""
    # obra_destino: si viene, forzar todo al proyecto seleccionado
    resp, proyecto_id, proyecto_nombre = _proyecto_de_obra_destino(obra_destino)
    if resp:
        return resp, None

    proyecto_id, proyecto_nombre, plano_nombre = _leer_metadatos(
        lines, obra_destino, proyecto_id, proyecto_nombre)

    # ── Resolución de proyecto (solo si NO viene obra_destino) ──
    if not obra_destino:
        resp, proyecto_id, proyecto_nombre = _resolver_proyecto_del_csv(
            proyecto_id, proyecto_nombre, archivo, reasignar_a, forzar, confirmar_nuevo,
            proyecto_nombre_manual, proyecto_nombre_override,
        )
        if resp:
            return resp, None

    # --- Detección de archivo duplicado (mismo nombre, mismo proyecto) ---
    if not forzar:
        resp = _archivo_ya_cargado(proyecto_id, archivo)
        if resp:
            return resp, None

    return None, {"id": proyecto_id, "nombre": proyecto_nombre, "plano": plano_nombre, "nuevo": False}


def _proyecto_de_obra_destino(obra_destino):
    """(respuesta de error | None, id, nombre). Sin obra destino: fallback al CSV (flujo legacy)."""
    if not obra_destino:
        return None, None, None
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id_proyecto, nombre_proyecto FROM proyectos WHERE id_proyecto = %s", (obra_destino,))
            dest_row = cur.fetchone()
            if not dest_row:
                return {"ok": False, "error": f"Obra destino '{obra_destino}' no existe."}, None, None
            return None, dest_row[0], dest_row[1]


def _leer_metadatos(lines, obra_destino, proyecto_id, proyecto_nombre):
    """Lee PROYECTO: y PLANO: de los metadatos (primeras 10 líneas)."""
    plano_nombre = None
    for line in lines[:10]:
        if not obra_destino and line.startswith("PROYECTO:"):
            partes = line.replace("PROYECTO:", "").strip().split("|")
            if len(partes) >= 2:
                proyecto_id = partes[0].strip()
                proyecto_nombre = partes[1].strip()
        elif line.startswith("PLANO:"):
            # Formato esperado: "PLANO: UID-XXXX|Nombre del Plano"
            partes = line.replace("PLANO:", "").strip().split("|", 1)
            if len(partes) >= 2:
                plano_nombre = partes[1].strip()
    return proyecto_id, proyecto_nombre, plano_nombre


def _resolver_proyecto_del_csv(proyecto_id, proyecto_nombre, archivo, reasignar_a, forzar,
                               confirmar_nuevo, proyecto_nombre_manual, proyecto_nombre_override):
    """Flujo sin obra destino: (respuesta | None, id, nombre)."""
    # Aplicar override de nombre si el usuario lo editó en el modal
    if proyecto_nombre_override and proyecto_nombre_override.strip():
        proyecto_nombre = proyecto_nombre_override.strip()

    if not proyecto_id or not proyecto_nombre:
        resp, proyecto_id, proyecto_nombre = _proyecto_sin_cabecera(
            archivo, reasignar_a, confirmar_nuevo, proyecto_nombre_manual)
        if resp:
            return resp, proyecto_id, proyecto_nombre

    # --- Detección de proyectos duplicados (mismo nombre, distinto ID) ---
    if reasignar_a:
        # El usuario eligió reasignar a un proyecto existente
        proyecto_id = reasignar_a
    elif not forzar:
        resp = _proyecto_mismo_nombre(proyecto_id, proyecto_nombre, archivo)
        if resp:
            return resp, proyecto_id, proyecto_nombre
    return None, proyecto_id, proyecto_nombre


def _proyecto_sin_cabecera(archivo, reasignar_a, confirmar_nuevo, proyecto_nombre_manual):
    """El CSV no trae PROYECTO: completo: proyecto elegido, nuevo manual, o preguntar."""
    if reasignar_a:
        # El usuario eligió un proyecto existente — usar ese
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT nombre_proyecto FROM proyectos WHERE id_proyecto = %s", (reasignar_a,))
                row = cur.fetchone()
                if not row:
                    return {"ok": False, "error": f"Proyecto {reasignar_a} no existe."}, reasignar_a, None
                return None, reasignar_a, row[0]
    if confirmar_nuevo and proyecto_nombre_manual:
        # El usuario quiere crear un proyecto nuevo sin PROYECTO: en CSV
        return None, "MANUAL-" + str(uuid.uuid4().hex[:8].upper()), proyecto_nombre_manual
    # CSV sin PROYECTO: — pedir al frontend que elija
    return {
        "ok": False,
        "missing_project": True,
        "mensaje": "El archivo no contiene línea PROYECTO:. Selecciona un proyecto existente o crea uno nuevo.",
        "archivo": archivo,
    }, None, None


def _proyecto_mismo_nombre(proyecto_id, proyecto_nombre, archivo):
    """Aviso si ya hay otro proyecto con el mismo nombre y distinto ID."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id_proyecto, nombre_proyecto
                FROM proyectos
                WHERE nombre_proyecto = %s AND id_proyecto != %s
            """, (proyecto_nombre, proyecto_id))
            duplicado = cur.fetchone()
            if duplicado:
                return {
                    "ok": False,
                    "duplicate_warning": True,
                    "mensaje": f"Ya existe el proyecto \"{duplicado[1]}\" con ID {duplicado[0]}. El archivo trae ID {proyecto_id}.",
                    "proyecto_existente_id": duplicado[0],
                    "proyecto_existente_nombre": duplicado[1],
                    "proyecto_nuevo_id": proyecto_id,
                    "proyecto_nuevo_nombre": proyecto_nombre,
                    "archivo": archivo,
                }
    return None


def _archivo_ya_cargado(proyecto_id, archivo):
    """Aviso si el mismo archivo ya se cargó en el proyecto."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, fecha FROM imports WHERE id_proyecto = %s AND archivo = %s ORDER BY id DESC LIMIT 1",
                (proyecto_id, archivo)
            )
            dup_carga = cur.fetchone()
            if dup_carga:
                return {
                    "ok": False,
                    "duplicate_file": True,
                    "mensaje": f"El archivo '{archivo}' ya fue cargado en este proyecto el {dup_carga[1][:10]}. ¿Deseas reemplazar esa carga?",
                    "carga_existente_id": dup_carga[0],
                    "archivo": archivo,
                    "id_proyecto": proyecto_id,
                }
    return None


# ───────────────────────── 2. Lectura y validación del CSV ─────────────────────────

_COLUMNAS_REQUERIDAS = [
    "ID_UNICO", "ID_PROYECTO", "PLANO_CODE",
    "SECTOR", "PISO", "CICLO", "EJE",
    "DIAM", "LARGO_TOTAL", "CANT",
    "VERSION_MOD"
]
_SECTORES_VALIDOS = {"FUND", "ELEV", "LCIELO", "VCIELO"}


def _indice_cabecera(lines):
    """Índice de la cabecera "ID|ESTRUCTURA|" (lo anterior es metadata), o None."""
    for i, line in enumerate(lines):
        if line.startswith("ID|ESTRUCTURA|"):
            return i
    return None


def _tabla_csv(lines, header_idx):
    return pd.read_csv(StringIO("\n".join(lines[header_idx:])), sep="|")


def _leer_y_validar_csv(lines, archivo):
    """(respuesta | None, df). Valida todas las filas antes de cualquier operación en BD."""
    header_idx = _indice_cabecera(lines)
    if header_idx is None:
        return {"ok": False, "error": "No se encontró cabecera ID|ESTRUCTURA| en el CSV."}, None
    try:
        df = _tabla_csv(lines, header_idx)
    except Exception as e:
        # Un CSV mal formado (nº de columnas inconsistente por pipes/comillas en
        # valores de texto, etc.) hacía crashear pandas → HTTP 500 sin body →
        # el frontend mostraba "sesión expirada" engañosamente.
        return {
            "ok": False,
            "error": f"No se pudo leer el CSV '{archivo}'. Formato inválido: {str(e)[:200]}",
            "csv_parse_error": True,
            "archivo": archivo,
        }, None
    # Strip whitespace from column names (handles trailing spaces/CR from Excel re-saves)
    df.columns = df.columns.str.strip()
    resp = (_columnas_faltantes(df)
            or _sectores_invalidos(df, archivo)
            or _filas_invalidas(df, archivo))
    return resp, df


def _columnas_faltantes(df):
    missing = [c for c in _COLUMNAS_REQUERIDAS if c not in df.columns]
    if missing:
        found = list(df.columns)
        return {"ok": False, "error": f"Faltan columnas requeridas: {missing}. Columnas encontradas en archivo: {found}"}
    return None


def _sector_normalizado(val):
    return str(val).strip().upper()


def _sectores_invalidos(df, archivo):
    """Validación de sectores: rechazar archivo si contiene sectores inválidos."""
    sectores_en_csv = set()
    for val in df["SECTOR"].dropna().unique():
        s = _sector_normalizado(val)
        if s and s != "NAN":
            sectores_en_csv.add(s)
    sectores_invalidos = sectores_en_csv - _SECTORES_VALIDOS
    if not sectores_invalidos:
        return None
    # Contar barras por sector inválido
    conteo = {}
    for val in df["SECTOR"].dropna():
        s = _sector_normalizado(val)
        if s in sectores_invalidos:
            conteo[s] = conteo.get(s, 0) + 1
    detalle = ", ".join(f"{s} ({n} barras)" for s, n in sorted(conteo.items()))
    return {
        "ok": False,
        "invalid_sectors": True,
        "mensaje": f"El archivo contiene sectores inválidos: {detalle}. Sectores permitidos: {', '.join(sorted(_SECTORES_VALIDOS))}. Corrige el archivo y vuelve a cargarlo.",
        "sectores_invalidos": sorted(sectores_invalidos),
        "sectores_validos": sorted(_SECTORES_VALIDOS),
        "archivo": archivo,
    }


def _texto_celda(val):
    return str(val).strip() if pd.notna(val) else ""


def _filas_invalidas(df, archivo):
    """Pre-validación de TODAS las filas: errores por fila y ID_UNICO repetidos."""
    total_filas = len(df)
    filas_invalidas = []
    id_unico_all = []  # collect for duplicate detection
    for idx, r in df.iterrows():
        row_num = idx + 2  # +2: 1-indexed + header row
        errores_fila = _errores_fila(r, df, id_unico_all)
        if errores_fila:
            filas_invalidas.append((row_num, errores_fila))

    # Check 1: per-row validation errors
    if filas_invalidas:
        return _resp_filas_invalidas(filas_invalidas, total_filas, archivo)
    # Check 2: duplicate ID_UNICO within the same file
    return _resp_id_unico_duplicados(id_unico_all, total_filas, archivo)


def _errores_fila(r, df, id_unico_all):
    """Errores de una fila; anota su ID_UNICO en id_unico_all si lo trae."""
    # 1. ID_UNICO obligatorio
    id_unico_val = _texto_celda(r["ID_UNICO"])
    if not id_unico_val or id_unico_val.lower() == "nan":
        return ["ID_UNICO vacío"]
    id_unico_all.append(id_unico_val)
    # 2. ID consistency: ID_UNICO debe contener ID_PROYECTO + PLANO_CODE + ID
    inconsistencias = _inconsistencias_id(r, df, id_unico_val)
    if inconsistencias:
        return ["ID inconsistente: " + "; ".join(inconsistencias)]
    return []


def _bar_id(r, df):
    if "ID" in df.columns and pd.notna(r.get("ID")):
        bar_id = str(r["ID"]).strip()
        return "" if bar_id.lower() == "nan" else bar_id
    return ""


def _falta_en(valor, id_unico_val):
    return bool(valor) and valor.lower() != "nan" and valor not in id_unico_val


def _inconsistencias_id(r, df, id_unico_val):
    row_proyecto = _texto_celda(r["ID_PROYECTO"])
    row_plano = _texto_celda(r["PLANO_CODE"])
    bar_id = _bar_id(r, df)
    inconsistencias = []
    if _falta_en(row_proyecto, id_unico_val):
        inconsistencias.append(f"ID_PROYECTO '{row_proyecto}' no en ID_UNICO")
    if _falta_en(row_plano, id_unico_val):
        inconsistencias.append(f"PLANO_CODE '{row_plano}' no en ID_UNICO")
    if bar_id and bar_id not in id_unico_val:
        inconsistencias.append(f"ID '{bar_id}' no en ID_UNICO")
    return inconsistencias


def _resp_filas_invalidas(filas_invalidas, total_filas, archivo):
    n_inv = len(filas_invalidas)
    detalle = "; ".join(f"Fila {rn}: {', '.join(errs)}" for rn, errs in filas_invalidas[:10])
    if n_inv > 10:
        detalle += f" ... y {n_inv - 10} más"
    return {
        "ok": False,
        "validation_failed": True,
        "mensaje": f"{n_inv}/{total_filas} barras inválidas. {detalle}",
        "barras_invalidas": n_inv,
        "total_filas": total_filas,
        "archivo": archivo,
    }


def _resp_id_unico_duplicados(id_unico_all, total_filas, archivo):
    id_unico_counts = {}
    for v in id_unico_all:
        id_unico_counts[v] = id_unico_counts.get(v, 0) + 1
    duplicados = {k: c for k, c in id_unico_counts.items() if c > 1}
    if not duplicados:
        return None
    n_dup_ids = len(duplicados)
    n_dup_barras = sum(duplicados.values())
    detalle = ", ".join(f"'{k}' (×{c})" for k, c in list(duplicados.items())[:5])
    if n_dup_ids > 5:
        detalle += f" ... y {n_dup_ids - 5} más"
    return {
        "ok": False,
        "validation_failed": True,
        "mensaje": f"Archivo tiene {total_filas} barras pero {n_dup_ids} ID_UNICO están duplicados ({n_dup_barras} filas afectadas). Solo se cargarían {len(id_unico_counts)} únicas. Duplicados: {detalle}",
        "barras_invalidas": n_dup_barras,
        "total_filas": total_filas,
        "archivo": archivo,
    }


# ───────────────────────── 3. Proyecto nuevo, alias o existente ─────────────────────────

def _registrar_proyecto(proy, archivo, user, asignar_a, confirmar_nuevo, constructora_id):
    """Detecta si el proyecto es nuevo o existente (incluye aliases), crea el alias
    pedido, pide confirmación del nuevo o lo guarda. Respuesta para cortar, o None."""
    csv_proyecto_id = proy["id"]  # guardar el ID original del CSV
    resolved_via_alias = _buscar_proyecto_o_alias(proy)

    # Si el usuario quiere asignar a una obra existente (crear alias)
    if asignar_a and csv_proyecto_id:
        resp = _asignar_alias(proy, csv_proyecto_id, asignar_a, user)
        if resp:
            return resp
        resolved_via_alias = True

    # Si es proyecto nuevo y no se confirmó → pedir confirmación via popup
    if proy["nuevo"] and not confirmar_nuevo:
        return _pedir_confirmacion_nuevo(proy, csv_proyecto_id, archivo)

    _guardar_proyecto(proy, resolved_via_alias, user, constructora_id)
    return None


def _buscar_proyecto_o_alias(proy):
    """Busca el proyecto por ID o por alias. Marca proy["nuevo"] si no está.
    Devuelve True si se resolvió por alias."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id_proyecto FROM proyectos WHERE id_proyecto = %s", (proy["id"],))
            if cur.fetchone():
                return False
            # Buscar en aliases
            cur.execute("SELECT id_proyecto FROM proyecto_aliases WHERE alias = %s", (proy["id"],))
            alias_row = cur.fetchone()
            if not alias_row:
                proy["nuevo"] = True
                return False
            proy["id"] = alias_row[0]
            cur.execute("SELECT nombre_proyecto FROM proyectos WHERE id_proyecto = %s", (proy["id"],))
            prow = cur.fetchone()
            if prow:
                proy["nombre"] = prow[0]
            return True


def _asignar_alias(proy, csv_proyecto_id, asignar_a, user):
    """Deja el código del CSV como alias de la obra asignar_a. Respuesta de error o None."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            # Validar que el CSV project ID no esté ya asignado a OTRA obra
            cur.execute("SELECT id_proyecto FROM proyectos WHERE id_proyecto = %s", (csv_proyecto_id,))
            if cur.fetchone():
                return {"ok": False, "error": f"El código {csv_proyecto_id} ya existe como proyecto independiente y no puede reasignarse."}
            cur.execute("SELECT id_proyecto FROM proyecto_aliases WHERE alias = %s", (csv_proyecto_id,))
            existing_alias = cur.fetchone()
            if existing_alias and existing_alias[0] != asignar_a:
                return {"ok": False, "error": f"El código {csv_proyecto_id} ya está asignado a otra obra ({existing_alias[0]})."}
            # Verificar que la obra destino existe
            cur.execute("SELECT id_proyecto, nombre_proyecto FROM proyectos WHERE id_proyecto = %s", (asignar_a,))
            dest = cur.fetchone()
            if not dest:
                return {"ok": False, "error": f"Obra destino {asignar_a} no existe."}
            # Crear alias si no existe
            if not existing_alias:
                cur.execute("""
                    INSERT INTO proyecto_aliases (alias, id_proyecto, creado_por)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (alias) DO NOTHING
                """, (csv_proyecto_id, asignar_a, user.get("email", "unknown")))
            proy["id"] = asignar_a
            proy["nombre"] = dest[1]
            proy["nuevo"] = False
    return None


def _pedir_confirmacion_nuevo(proy, csv_proyecto_id, archivo):
    # Obtener lista de obras existentes para que el frontend ofrezca asignar
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id_proyecto, nombre_proyecto FROM proyectos ORDER BY nombre_proyecto")
            obras_sin_id = [{"id_proyecto": r[0], "nombre_proyecto": r[1]} for r in cur.fetchall()]
    return {
        "ok": False,
        "new_project": True,
        "mensaje": f"Proyecto nuevo detectado: \"{proy['nombre']}\" (ID: {csv_proyecto_id}). Puedes crear un proyecto nuevo o asignar a una obra existente.",
        "proyecto_id": csv_proyecto_id,
        "proyecto_nombre": proy["nombre"],
        "archivo": archivo,
        "obras_existentes": obras_sin_id,
    }


def _guardar_proyecto(proy, resolved_via_alias, user, constructora_id):
    """Guardar o actualizar proyecto en tabla proyectos."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            if proy["nuevo"]:
                _crear_proyecto(cur, proy, user, constructora_id)
            elif not resolved_via_alias:
                # Existente: solo actualizar nombre (si vino de alias, mantener nombre de la obra)
                cur.execute("""
                    UPDATE proyectos SET nombre_proyecto = %s WHERE id_proyecto = %s
                """, (proy["nombre"], proy["id"]))


def _crear_proyecto(cur, proy, user, constructora_id):
    cur.execute("""
        INSERT INTO proyectos (id_proyecto, nombre_proyecto, usuario_creador, constructora_id)
        VALUES (%s, %s, %s, %s)
    """, (proy["id"], proy["nombre"], user.get("email", "unknown"), constructora_id))
    # Auto-add creator to proyecto_usuarios. proyecto_usuarios.rol
    # tiene un CHECK legacy que NO acepta 'miembro'/'jefe_servicio';
    # se mapean a 'cubicador' (rol equivalente en cubicación) para no
    # violar el constraint y colgar la importación.
    cur.execute("SELECT id FROM users WHERE email = %s", (user.get("email"),))
    creator_row = cur.fetchone()
    if creator_row:
        rol = _rol_proyecto_usuarios(user.get('role', ''))
        cur.execute("""
            INSERT INTO proyecto_usuarios (id_proyecto, user_id, rol)
            VALUES (%s, %s, %s)
            ON CONFLICT (id_proyecto, user_id) DO NOTHING
        """, (proy["id"], creator_row[0], rol))


# ───────────────────────── 4. Carga de las barras ─────────────────────────

_UPSERT_BARRAS_SQL = """
    INSERT INTO barras
    (id_unico,id_proyecto,nombre_proyecto,plano_code,nombre_plano,sector,piso,ciclo,eje,diam,largo_total,mult,cant,cant_total,peso_unitario,peso_total,version_mod,version_exp,fecha_carga,
     bar_id,estructura,tipo,marca,figura,esp,dim_a,dim_b,dim_c,dim_d,dim_e,dim_f,dim_g,dim_h,dim_i,ang1,ang2,ang3,ang4,radio,cod_proyecto,nombre_dwg,
     origen,import_id,creado_por)
    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
            %s,%s,%s)
    ON CONFLICT (id_unico, id_proyecto) DO UPDATE SET
        nombre_proyecto=EXCLUDED.nombre_proyecto,
        plano_code=EXCLUDED.plano_code,
        nombre_plano=EXCLUDED.nombre_plano,
        sector=EXCLUDED.sector,
        piso=EXCLUDED.piso,
        ciclo=EXCLUDED.ciclo,
        eje=EXCLUDED.eje,
        diam=EXCLUDED.diam,
        largo_total=EXCLUDED.largo_total,
        mult=EXCLUDED.mult,
        cant=EXCLUDED.cant,
        cant_total=EXCLUDED.cant_total,
        peso_unitario=EXCLUDED.peso_unitario,
        peso_total=EXCLUDED.peso_total,
        version_mod=EXCLUDED.version_mod,
        version_exp=EXCLUDED.version_exp,
        fecha_carga=EXCLUDED.fecha_carga,
        bar_id=EXCLUDED.bar_id,
        estructura=EXCLUDED.estructura,
        tipo=EXCLUDED.tipo,
        marca=EXCLUDED.marca,
        figura=EXCLUDED.figura,
        esp=EXCLUDED.esp,
        dim_a=EXCLUDED.dim_a,
        dim_b=EXCLUDED.dim_b,
        dim_c=EXCLUDED.dim_c,
        dim_d=EXCLUDED.dim_d,
        dim_e=EXCLUDED.dim_e,
        dim_f=EXCLUDED.dim_f,
        dim_g=EXCLUDED.dim_g,
        dim_h=EXCLUDED.dim_h,
        dim_i=EXCLUDED.dim_i,
        ang1=EXCLUDED.ang1,
        ang2=EXCLUDED.ang2,
        ang3=EXCLUDED.ang3,
        ang4=EXCLUDED.ang4,
        radio=EXCLUDED.radio,
        cod_proyecto=EXCLUDED.cod_proyecto,
        nombre_dwg=EXCLUDED.nombre_dwg,
        origen=EXCLUDED.origen,
        import_id=EXCLUDED.import_id,
        creado_por=COALESCE(barras.creado_por, EXCLUDED.creado_por)
    WHERE (barras.origen IS NULL OR barras.origen = 'csv')

    """

# 5N.1 (INVARIANTE de canales de datos): la importación CSV solo tiene
# AUTORIDAD sobre sus propias barras (origen='csv' o la data legada sin
# origen). Las barras origen='manual'/'pedido' son OTRO canal y NUNCA se
# borran por un reimport, aunque compartan (eje,piso,ciclo) o plano_code.
# Este filtro va en TODOS los DELETE del import (guardia única del invariante).
_ORIGEN_CSV = "(origen IS NULL OR origen = 'csv')"

_COLUMNAS_DIMENSION = ("ESP", "A", "B", "C", "D", "E", "F", "G", "H", "I",
                       "ANG1", "ANG2", "ANG3", "ANG4", "R")


def _cargar_barras(df, proy, archivo, user, replace_keys, replace_full_planos):
    proyecto_id = proy["id"]
    proyecto_nombre = proy["nombre"]
    now_iso = datetime.now(timezone.utc).isoformat()
    rows_to_upsert, rejected_rows, warnings, cod_prod_corregidos = _armar_filas(df, proy, now_iso)

    total_kilos = sum(r[15] for r in rows_to_upsert if r[15] is not None)  # index 15 = peso_total
    estado = _estado_import(rows_to_upsert, rejected_rows)

    with get_conn() as conn:
        with conn.cursor() as cur:
            # Registrar import PRIMERO para obtener import_id
            import_id = _registrar_import(
                cur, df, proy, user, archivo, now_iso, rows_to_upsert, rejected_rows, warnings,
                total_kilos, estado, replace_keys, replace_full_planos,
            )
            # ── DELETE selectivo previo (decidido por el usuario en preview) ──
            barras_eliminadas_previo, editadas_borradas = _borrar_reemplazo(
                cur, proyecto_id, import_id, replace_full_planos, replace_keys)
            # ── UPSERT barras ──
            # El ON CONFLICT (id_unico) DO UPDATE maneja reimportaciones.
            # La limpieza de cargas antiguas se hace via DELETE /cargas/{id}
            # (que borra por import_id), NO por plano_code — evita borrar
            # data de otros archivos que comparten plano_code.
            if rows_to_upsert:
                _subir_barras(cur, rows_to_upsert, import_id, user, proyecto_id)
            _marcar_supersedidos(cur, import_id, proyecto_id)

    audit(user.get("email","unknown"), "importar_csv", f"{archivo} → {proyecto_nombre} ({len(rows_to_upsert)} barras, {round(total_kilos,1)} kg, estado={estado})", "proyecto", proyecto_id)
    _auditar_editadas_borradas(user, archivo, proyecto_nombre, proyecto_id, editadas_borradas)

    _cache.invalidate("stats:", "landing:")

    # Con UNIQUE(id_unico, id_proyecto) el mismo id_unico puede existir en distintas
    # obras sin conflicto. No se necesita pre-detección cross-obra: barras_otra_obra
    # y obras_conflicto quedan en 0 / {}.
    return {
        "ok": True,
        "proyecto": proyecto_nombre,
        "id_proyecto": proyecto_id,
        "barras": len(rows_to_upsert),
        "rows_upserted": len(rows_to_upsert),
        "kilos": round(total_kilos, 2),
        "total_filas": len(df),
        "rechazadas": len(rejected_rows),
        "filas_rechazadas": len(rejected_rows),
        "warnings": warnings[:30],
        "advertencias": len(warnings),
        "rejected": rejected_rows[:30],
        "estado": estado,
        "is_new_project": proy["nuevo"],
        "barras_eliminadas_previo": barras_eliminadas_previo,
        "barras_otra_obra": 0,
        "obras_conflicto": {},
        "fund_misplaced": _fundaciones_mal_ubicadas(rows_to_upsert),
        "cod_prod_corregidos": cod_prod_corregidos,
        "import_id": import_id,
    }


def _armar_filas(df, proy, now_iso):
    """Filas para el UPSERT, filas rechazadas, advertencias y nº de COD_PROD corregidos."""
    rows_to_upsert = []
    rejected_rows = []
    warnings = []
    cod_prod_corregidos = 0
    for idx, r in df.iterrows():
        row_num = idx + 2  # +2: 1-indexed + header row
        fila, rechazo, corregido = _fila_import(r, df, row_num, proy, now_iso, warnings)
        if rechazo:
            rejected_rows.append(rechazo)
            continue
        cod_prod_corregidos += corregido
        rows_to_upsert.append(fila)
    return rows_to_upsert, rejected_rows, warnings, cod_prod_corregidos


def _fila_import(r, df, row_num, proy, now_iso, warnings):
    """(fila, None, 0|1) o (None, motivo del rechazo, 0)."""
    # Validación: ID_UNICO obligatorio
    id_unico = _texto_celda(r["ID_UNICO"])
    if not id_unico or id_unico == "nan":
        return None, f"Fila {row_num}: ID_UNICO vacío", 0

    numeros, rechazo = _numeros_fila(r, df, row_num)
    if rechazo:
        return None, rechazo, 0
    diam, largo, mult, cant_total = numeros

    # Corrección automática de COD_PROD desfasado respecto al DIAM.
    # No se muta el DataFrame (evita crashes/upcast al asignar string a una
    # columna que pandas infirió como numérica). El valor corregido se guarda
    # aparte y se usa directo en el upsert.
    cod_prod_corregido = _cod_prod_corregido(r, df, diam)

    # Advertencia: datos incompletos para calcular peso
    if diam is None or largo is None:
        warnings.append(f"Fila {row_num}: sin diam/largo, peso no calculado")

    fila = _fila_upsert(r, df, id_unico, proy, numeros, now_iso, cod_prod_corregido)
    return fila, None, (0 if cod_prod_corregido is None else 1)


def _float_celda(val):
    return float(val) if pd.notna(val) else None


def _numeros_fila(r, df, row_num):
    """Parseo numérico — valores no numéricos en campos estructurales son rechazo duro.
    Devuelve ((diam, largo, mult, cant_total), None) o (None, motivo)."""
    try:
        diam = _float_celda(r["DIAM"])
    except (ValueError, TypeError):
        return None, f"Fila {row_num}: DIAM inválido '{r['DIAM']}'"
    try:
        largo = _float_celda(r["LARGO_TOTAL"])
    except (ValueError, TypeError):
        return None, f"Fila {row_num}: LARGO_TOTAL inválido '{r['LARGO_TOTAL']}'"
    mult = _opt_float(r, df, "MULT")
    try:
        cant_total = _float_celda(r["CANT"])
    except (ValueError, TypeError):
        return None, f"Fila {row_num}: CANT inválido '{r['CANT']}'"
    return (diam, largo, mult, cant_total), None


def _columna_cod(df):
    return "COD_PROD" if "COD_PROD" in df.columns else ("COD_PROYECTO" if "COD_PROYECTO" in df.columns else None)


def _cod_prod_corregido(r, df, diam):
    """Código esperado para el DIAM si el del CSV no coincide; si no, None."""
    if diam is None:
        return None
    _cod_esperado = _DIAM_COD_MAP.get(diam)
    if _cod_esperado is None:
        return None
    _col_cod = _columna_cod(df)
    if _col_cod is None:
        return None
    _cod_actual = _normalizar_cod_prod(r[_col_cod])
    return _cod_esperado if _cod_actual and _cod_actual != _cod_esperado else None


def _clean(val):
    """Normalización de texto: strip whitespace, reemplazar nan."""
    s = _texto_celda(val)
    return s if s and s.lower() != "nan" else ""


def _opt_float(r, df, col):
    if col not in df.columns:
        return None
    try:
        return float(r[col]) if pd.notna(r[col]) else None
    except (ValueError, TypeError):
        return None


def _opt_text(r, df, col):
    if col not in df.columns:
        return None
    return _clean(r[col]) or None


def _fila_upsert(r, df, id_unico, proy, numeros, now_iso, cod_prod_corregido):
    diam, largo, mult, cant_total = numeros
    if cant_total is not None and mult is not None and mult > 0:
        cant = cant_total / mult
    else:
        cant = cant_total

    # M1.3: fórmula única en peso.py (diam mm, largo cm => kg)
    peso_unitario = peso_unitario_kg(diam, largo)
    peso_total = None
    if peso_unitario is not None and cant_total is not None:
        peso_total = peso_unitario * cant_total

    _col_cod = _columna_cod(df)
    return (
        id_unico,
        proy["id"],
        proy["nombre"],
        _clean(r["PLANO_CODE"]),
        proy["plano"],
        _clean(r["SECTOR"]),
        _clean(r["PISO"]),
        _clean(r["CICLO"]),
        _clean(r["EJE"]),
        diam,
        largo,
        mult,
        cant,
        cant_total,
        peso_unitario,
        peso_total,
        _clean(r["VERSION_MOD"]),
        _opt_text(r, df, "VERSION_EXP"),
        now_iso,
        # Columnas adicionales ArmaDetailer
        _opt_text(r, df, "ID"),
        _opt_text(r, df, "ESTRUCTURA"),
        _opt_text(r, df, "TIPO"),
        _opt_text(r, df, "MARCA"),
        _opt_text(r, df, "FIGURA"),
        *[_opt_float(r, df, c) for c in _COLUMNAS_DIMENSION],
        cod_prod_corregido or _normalizar_cod_prod(r[_col_cod] if _col_cod else None) or None,
        _opt_text(r, df, "NOMBRE_DWG"),
    )


def _estado_import(rows_to_upsert, rejected_rows):
    if len(rows_to_upsert) == 0 and len(rejected_rows) > 0:
        return "error"
    if len(rejected_rows) > 0:
        return "parcial"
    return "ok"


def _primera_version_y_plano(df):
    """Versión y plano de la primera fila, para el registro del import."""
    if len(df) == 0:
        return None, None
    fila0 = df.iloc[0]
    first_version = (str(fila0["VERSION_EXP"]).strip() if "VERSION_EXP" in df.columns and pd.notna(fila0["VERSION_EXP"]) else None) or None
    first_plano = str(fila0["PLANO_CODE"]) if pd.notna(fila0["PLANO_CODE"]) else None
    return first_version, first_plano


def _modo_reemplazo(replace_full_planos, replace_keys):
    """Modo y alcance del reemplazo (trazabilidad)."""
    if replace_full_planos and replace_keys:
        return 'mixto', f"planos: {replace_full_planos}; ejes: {replace_keys}"[:500]
    if replace_full_planos:
        return 'por_planos', replace_full_planos[:500]
    if replace_keys:
        return 'por_ejes', replace_keys[:500]
    return 'ninguno', None


def _registrar_import(cur, df, proy, user, archivo, now_iso, rows_to_upsert, rejected_rows, warnings,
                      total_kilos, estado, replace_keys, replace_full_planos):
    """INSERT en imports; devuelve el import_id."""
    first_version, first_plano = _primera_version_y_plano(df)
    # Construir resumen de errores (max 500 chars para BD)
    all_issues = rejected_rows + warnings[:20]  # Limitar warnings
    errores_text = "; ".join(all_issues)[:500] if all_issues else None
    modo_reemplazo, scope_reemplazo = _modo_reemplazo(replace_full_planos, replace_keys)
    cur.execute("""
        INSERT INTO imports (id_proyecto, nombre_proyecto, usuario, archivo, fecha, barras_count, kilos, estado, version_archivo, plano_code, errores, modo_reemplazo, scope_reemplazo, barras_eliminadas_previo)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id
    """, (
        proy["id"],
        proy["nombre"],
        user.get("email", "unknown"),
        archivo or "sin_nombre.csv",
        now_iso,
        len(rows_to_upsert),
        round(total_kilos, 2),
        estado,
        first_version,
        first_plano,
        errores_text,
        modo_reemplazo,
        scope_reemplazo,
        0,  # se actualiza después del DELETE selectivo
    ))
    return cur.fetchone()[0]


def _borrar_reemplazo(cur, proyecto_id, import_id, replace_full_planos, replace_keys):
    """DELETE selectivo previo (sólo barras del canal CSV). Devuelve (nº borradas,
    barras EDITADAS A MANO que se borraron)."""
    # 5M.5: capturar las barras EDITADAS A MANO que este DELETE borra, para
    # dejar rastro en el audit_log (el re-import las elimina sin retorno).
    borradas = {"n": 0, "editadas": []}
    if replace_full_planos:
        planos = [p.strip() for p in replace_full_planos.split(';') if p.strip()]
        if planos:
            cur.execute(
                "DELETE FROM barras WHERE id_proyecto = %s AND plano_code = ANY(%s) "
                "AND " + _ORIGEN_CSV + " "
                "RETURNING marca, piso, eje, ciclo, editado_por",
                (proyecto_id, planos),
            )
            _anotar_borradas(cur, borradas)
    if replace_keys:
        for eje, piso, ciclo in _tripletas_reemplazo(replace_keys):
            cur.execute(
                """
                DELETE FROM barras
                WHERE id_proyecto = %s
                  AND COALESCE(eje, '')   = %s
                  AND COALESCE(piso, '')  = %s
                  AND COALESCE(ciclo, '') = %s
                  AND """ + _ORIGEN_CSV + """
                RETURNING marca, piso, eje, ciclo, editado_por
                """,
                (proyecto_id, eje, piso, ciclo),
            )
            _anotar_borradas(cur, borradas)

    # Persistir barras eliminadas en el registro de import
    if borradas["n"] > 0:
        cur.execute(
            "UPDATE imports SET barras_eliminadas_previo = %s WHERE id = %s",
            (borradas["n"], import_id),
        )
    return borradas["n"], borradas["editadas"]


def _tripletas_reemplazo(replace_keys):
    """'eje|piso|ciclo;…' → [(eje, piso, ciclo)], ignorando tokens vacíos o mal formados."""
    triples = []
    for token in replace_keys.split(';'):
        parts = token.strip().split('|')
        if token.strip() and len(parts) == 3:
            triples.append((parts[0].strip(), parts[1].strip(), parts[2].strip()))
    return triples


def _anotar_borradas(cur, borradas):
    for m, pi, ej, ci, edp in cur.fetchall():
        borradas["n"] += 1
        if edp:
            borradas["editadas"].append({"marca": m, "piso": pi, "eje": ej, "ciclo": ci, "editado_por": edp})


def _subir_barras(cur, rows_to_upsert, import_id, user, proyecto_id):
    # creado_por = quién importó → cada barra CSV sabe su responsable, igual que las
    # manuales, para KPIs de productividad por persona (CSV + manual sobre `barras`).
    _importador = user.get("email", "unknown")
    rows_with_import = [row + ('csv', import_id, _importador) for row in rows_to_upsert]
    cur.executemany(_UPSERT_BARRAS_SQL, rows_with_import)
    # Verificar integridad post-upsert: las barras realmente deben haber
    # quedado en la BD con el import_id correcto.
    cur.execute("SELECT COUNT(*) FROM barras WHERE import_id = %s", (import_id,))
    actual_en_db = cur.fetchone()[0]
    if actual_en_db != len(rows_to_upsert):
        raise RuntimeError(
            f"Integridad post-carga fallida: se esperaban {len(rows_to_upsert)} barras "
            f"pero quedaron {actual_en_db} en la BD. Se revirtio la importacion."
        )
    _homologar_marcas_import(cur, import_id)
    _marcar_sectores_import(cur, proyecto_id, import_id)


def _homologar_marcas_import(cur, import_id):
    # HOMOLOGAR LA MARCA CON EL CATÁLOGO, en la misma transacción (25-sep).
    # ArmaDetailer manda la tipología en MAYÚSCULAS (F'S, FI, CBSN, RP) y el
    # catálogo la escribe como se usa en obra (F's, Fi, CBSn, Rp). Sin esto
    # conviven dos escrituras del mismo código y los subtabs de tipología del
    # editor —que comparan contra el catálogo— no muestran esas barras.
    # La migración 110 limpió el histórico UNA vez; ésta es la otra mitad, la
    # que impide que la próxima carga lo vuelva a ensuciar. Es la MISMA regla
    # (catalogo.homologar_marcas), acotada a lo que acaba de entrar.
    try:
        from .catalogo import homologar_marcas
        n_homol = homologar_marcas(cur, "barras", "b.import_id = %s", (import_id,))
        if n_homol:
            print(f"[import] marcas homologadas con el catalogo: {n_homol}")
    except Exception as _e:
        # La escritura de la marca no puede tumbar una importación válida:
        # las barras ya están bien cargadas, sólo quedarían con la mayúscula
        # del CSV (que es como venían antes de esto).
        print(f"[import] no se pudo homologar marcas: {_e}")


def _marcar_sectores_import(cur, proyecto_id, import_id):
    # 5N.4 (Rediseño B): el reimport cambió el contenido de sus sectores →
    # marcarlos 'modificado' (mismo cursor = misma transacción). Se hace en
    # bloque por los sectores distintos que trajo este import.
    try:
        from .sector_estado import marcar_sector_modificado
        cur.execute(
            "SELECT DISTINCT sector, piso, ciclo FROM barras WHERE import_id = %s",
            (import_id,),
        )
        for _sec, _pis, _cic in cur.fetchall():
            marcar_sector_modificado(cur, proyecto_id, _sec, _pis, _cic, por="import_csv")
    except Exception:
        pass  # el estado del sector no debe romper la importación


def _marcar_supersedidos(cur, import_id, proyecto_id):
    # ── Marcar imports supersedidos ──────────────────────────────────────
    # Si un import anterior de esta obra quedó sin barras activas (porque
    # el DELETE selectivo o el UPSERT las reasignó al nuevo import_id),
    # se marca como supersedido por el import actual.
    cur.execute("""
        UPDATE imports
        SET supersedida_por = %s
        WHERE id_proyecto = %s
          AND id != %s
          AND supersedida_por IS NULL
          AND NOT EXISTS (
              SELECT 1 FROM barras WHERE barras.import_id = imports.id
          )
    """, (import_id, proyecto_id, import_id))


def _auditar_editadas_borradas(user, archivo, proyecto_nombre, proyecto_id, editadas_borradas):
    # 5M.5: rastro del EVENTO DESTRUCTIVO — el re-import eliminó barras que habían
    # sido editadas a mano en la plataforma (se borran sin retorno). Una línea de
    # audit con el conteo + detalle (marca/ubicación/quién editó), para poder
    # responder "¿por qué se perdió mi corrección?".
    if not editadas_borradas:
        return
    n = len(editadas_borradas)
    muestras = editadas_borradas[:15]
    detalle_list = "; ".join(
        f"{(b['marca'] or b.get('id_unico') or '?')} ({'/'.join([x for x in [b.get('piso'), b.get('eje'), b.get('ciclo')] if x])}) editó {(b['editado_por'] or '?').split('@')[0]}"
        for b in muestras
    )
    if n > len(muestras):
        detalle_list += f"; …y {n - len(muestras)} más"
    audit(
        user.get("email", "unknown"),
        "reimport_borro_editadas",
        f"Import '{archivo}' → {proyecto_nombre}: eliminó {n} barra(s) editada(s) a mano en la plataforma: {detalle_list}",
        "proyecto",
        proyecto_id,
    )


def _fundaciones_mal_ubicadas(rows_to_upsert):
    # ── Auditoría de fundaciones mal catalogadas ──
    # Convención ArmaHub: las barras con sector=FUND deben estar asignadas al
    # piso "PF" (nivel base). Si vienen con piso distinto (P1, S1, etc.) se
    # avisa al usuario para que corrija la cubicación en origen.
    fund_misplaced = {}  # { piso: {"barras": int, "kg": float} }
    for row in rows_to_upsert:
        sector_val = (row[5] or "").upper()
        piso_val = (row[6] or "").strip()
        if sector_val == "FUND" and piso_val.upper() not in ("PF", "FUND", "FUNDACION", "FUNDACIÓN"):
            slot = fund_misplaced.setdefault(piso_val or "(sin piso)", {"barras": 0, "kg": 0.0})
            slot["barras"] += 1
            slot["kg"] += float(row[15] or 0)  # peso_total
    return [
        {"piso": p, "barras": v["barras"], "kg": round(v["kg"], 2)}
        for p, v in sorted(fund_misplaced.items())
    ]


# ========================= MAPEO DIÁMETRO → CÓDIGO PRODUCTO =========================

# Códigos de producto oficiales Armacero por diámetro (mm)
# Fuente de verdad compartida (diametros.py): el mismo mapa lo usa lotes.py al crear
# barras manuales, sin importar importer.py (que arrastra pandas).
from .diametros import DIAM_COD_MAP as _DIAM_COD_MAP


def _es_nulo(val) -> bool:
    if val is None:
        return True
    try:
        if pd.isna(val):
            return True
    except (ValueError, TypeError):
        pass
    return False


def _normalizar_cod_prod(val) -> str:
    """Convierte un valor de COD_PROD a string limpio. Si pandas infirió la
    columna como numérica (todos los códigos son números), el valor llega como
    float y str() daría '110002788.0'. Aquí se recorta el '.0' para comparar y
    guardar el código como texto entero, sin decimal espurio. Devuelve '' si es
    nulo/vacío/nan.
    """
    if _es_nulo(val):
        return ""
    # Números (float/int) → entero sin decimal
    if isinstance(val, float):
        return str(int(val)) if val.is_integer() else str(val)
    if isinstance(val, int):
        return str(val)
    s = str(val).strip()
    if s.lower() == "nan" or not s:
        return ""
    # String que en realidad es un float entero ('110002788.0')
    if s.endswith(".0") and s[:-2].isdigit():
        return s[:-2]
    return s


def _detectar_cod_prod_desfasados(raw: str) -> list[dict]:
    """Parsea el CSV y retorna filas donde COD_PROD no coincide con el código
    esperado para su DIAM. Cada entry: {fila, diam, cod_actual, cod_esperado}.
    Solo evalúa filas con DIAM conocido y COD_PROD no vacío.
    """
    lines = raw.splitlines()
    header_idx = _indice_cabecera(lines)
    if header_idx is None:
        return []
    try:
        df = _tabla_csv(lines, header_idx)
    except Exception:
        return []
    df.columns = df.columns.str.strip()
    col_cod = _columna_cod(df)
    if "DIAM" not in df.columns or col_cod is None:
        return []

    desfasados = []
    for idx, r in df.iterrows():
        desfase = _desfase_cod_prod(idx, r, col_cod)
        if desfase:
            desfasados.append(desfase)
    return desfasados


def _desfase_cod_prod(idx, r, col_cod):
    """{fila, diam, cod_actual, cod_esperado} si el COD_PROD no es el de su DIAM; si no, None."""
    try:
        diam = _float_celda(r["DIAM"])
    except (ValueError, TypeError):
        return None
    if diam is None:
        return None
    cod_esperado = _DIAM_COD_MAP.get(diam)
    if cod_esperado is None:
        return None  # diámetro no está en el mapa (diámetro no estándar)
    cod_actual = _normalizar_cod_prod(r[col_cod])
    if not cod_actual or cod_actual == cod_esperado:
        return None  # sin código en CSV — no hay desfase detectable; o coincide
    return {
        "fila": int(idx) + 2,
        "diam": diam,
        "cod_actual": cod_actual,
        "cod_esperado": cod_esperado,
    }


# ========================= PREVIEW DE IMPORTACIÓN =========================

def _parse_csv_preview_groups(raw: str):
    """Lee el CSV, ubica la cabecera 'ID|ESTRUCTURA|' y devuelve:
      - groups_epc: dict {(eje, piso, ciclo): count}   — claves de reemplazo (sin plano)
      - groups_ep:  dict {(eje, piso): {"count": int, "planos": set, "ciclos": set}}
      - planos: set de plano_codes detectados (a nivel CSV)
      - ejes_planos: dict {eje: set(planos)} — para detectar multi-plano por eje
    Para el preview no calcula peso. plano_code se ignora a propósito en las
    claves de reemplazo: si Detailer entrega varios plano_code para un mismo
    eje, igual queremos que el reemplazo borre todas las barras del eje en
    ese (piso, ciclo).
    """
    lines = raw.splitlines()
    header_idx = _indice_cabecera(lines)
    if header_idx is None:
        return None, None, None, None
    try:
        df = _tabla_csv(lines, header_idx)
    except Exception:
        return None, None, None, None
    df.columns = df.columns.str.strip()
    needed = {"PISO", "CICLO", "EJE"}
    if not needed.issubset(set(df.columns)):
        return None, None, None, None
    has_plano = "PLANO_CODE" in df.columns
    grupos = ({}, {}, set(), {})
    for _, r in df.iterrows():
        plano = _valor_preview(r, "PLANO_CODE") if has_plano else ""
        _sumar_a_grupos(grupos, plano, _valor_preview(r, "PISO"), _valor_preview(r, "CICLO"), _valor_preview(r, "EJE"))
    return grupos


def _valor_preview(r, col):
    v = r.get(col)
    if v is None:
        return ""
    try:
        if pd.isna(v):
            return ""
    except Exception:
        pass
    s = str(v).strip()
    return "" if s.lower() == "nan" else s


def _sumar_a_grupos(grupos, plano, piso, ciclo, eje):
    groups_epc, groups_ep, planos, ejes_planos = grupos
    if plano:
        planos.add(plano)
    if eje:
        ejes_planos.setdefault(eje, set())
        if plano:
            ejes_planos[eje].add(plano)
    k_epc = (eje, piso, ciclo)
    groups_epc[k_epc] = groups_epc.get(k_epc, 0) + 1
    slot = groups_ep.setdefault((eje, piso), {"count": 0, "planos": set(), "ciclos": set()})
    slot["count"] += 1
    if plano:
        slot["planos"].add(plano)
    if ciclo:
        slot["ciclos"].add(ciclo)


@router.post("/import/armadetailer/preview")
async def import_armadetailer_preview(
    file: UploadFile = File(...),
    user=Depends(get_current_user),
    obra_destino: str = Query(..., description="ID de obra destino (obligatorio)"),
):
    """Devuelve un preview del impacto del CSV agrupado por (eje, piso),
    restringido a los ejes/pisos que vienen en el CSV. NO toca la BD.

    plano_code se IGNORA en la lógica de reemplazo (bug Detailer puede entregar
    varios planos para un mismo eje). El reemplazo se hace por (eje, piso, ciclo).

    Para cada (eje, piso) presente en el CSV devuelve:
      - existentes_bd: barras BD para ese (eje, piso) en TODOS los ciclos
      - existentes_replace: barras BD en (eje, piso, ciclo) presentes en CSV (serán reemplazadas)
      - existentes_keep: barras BD en (eje, piso, ciclo) NO incluidos en CSV (se conservan)
      - nuevas_csv: barras que aporta el CSV
      - final: existentes_keep + nuevas_csv
      - action: 'replace' si existentes_replace > 0, sino 'add'
    """
    raw = (await file.read()).decode("utf-8", errors="replace")

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id_proyecto, nombre_proyecto FROM proyectos WHERE id_proyecto = %s", (obra_destino,))
            row = cur.fetchone()
            if not row:
                return {"ok": False, "error": f"Obra destino '{obra_destino}' no existe."}
            proyecto_nombre = row[1]

            groups_epc, groups_ep, planos_csv, ejes_planos = _parse_csv_preview_groups(raw)
            if groups_epc is None:
                return {"ok": False, "error": "No se pudo leer el CSV (cabecera ID|ESTRUCTURA| no encontrada o columnas EJE/PISO/CICLO faltantes)."}

            ejes_csv  = sorted({e for (e, _p) in groups_ep.keys() if e})
            pisos_csv = sorted({p for (_e, p) in groups_ep.keys()}, key=_piso_sort_key)
            planos_list = sorted(planos_csv) if planos_csv else []

            db = _conteos_bd_preview(cur, obra_destino, ejes_csv, pisos_csv)
            editadas_detalle = _editadas_a_reemplazar(cur, obra_destino, ejes_csv, pisos_csv, set(groups_epc.keys()))

    # Set de claves (eje, piso, ciclo) presentes en CSV → ciclos que serán reemplazados
    replace_epc_keys = set(groups_epc.keys())

    # Filas por (eje, piso)
    sorted_eps = sorted(groups_ep.keys(), key=lambda k: (k[0], _piso_sort_key(k[1])))
    pisos_rows = [_fila_preview(eje, piso, groups_ep[(eje, piso)], db, replace_epc_keys)
                  for (eje, piso) in sorted_eps]

    # Server-side: armar replace_keys (formato eje|piso|ciclo) para el import real
    replace_keys_str = ";".join(f"{e}|{pi}|{ci}" for (e, pi, ci) in sorted(replace_epc_keys))
    multi_plano_warning, ejes_con_multi_plano = _multi_plano(ejes_planos, planos_list)
    cod_prod_desfasados = _detectar_cod_prod_desfasados(raw)

    return {
        "ok": True,
        "obra_id": obra_destino,
        "obra_nombre": proyecto_nombre,
        "archivo": file.filename,
        "planos": planos_list,
        "ejes": ejes_csv,
        "pisos": pisos_rows,
        "replace_keys": replace_keys_str,
        "multi_plano_warning": multi_plano_warning,
        "ejes_multi_plano": ejes_con_multi_plano,
        "cod_prod_desfasados": cod_prod_desfasados,
        # 5M.5: barras editadas a mano en la plataforma que este re-import pisaría.
        "editadas_a_reemplazar": editadas_detalle,
        "summary": _resumen_preview(groups_ep, pisos_rows, cod_prod_desfasados),
    }


def _conteos_bd_preview(cur, obra_destino, ejes_csv, pisos_csv):
    """BD: contar barras por (eje, piso, ciclo) restringido a los ejes y pisos del CSV.
    Devuelve (n, n_edit, n_manual), cada uno {(eje, piso, ciclo): int}."""
    # n = total; n_edit = cuántas fueron EDITADAS a mano en la plataforma
    # (editado_por IS NOT NULL) — 5M.5: para avisar qué trabajo manual
    # reescribiría el re-import.
    from .barras import _sql_excluir_borrador
    db_epc: dict = {}
    db_epc_edit: dict = {}
    db_epc_manual: dict = {}   # 5N.2: barras manual/pedido que se CONSERVAN
    if ejes_csv and pisos_csv:
        cur.execute(
            """
            SELECT COALESCE(eje, '')   AS eje,
                   COALESCE(piso, '')  AS piso,
                   COALESCE(ciclo, '') AS ciclo,
                   COUNT(*)                                                 AS n,
                   COUNT(*) FILTER (WHERE editado_por IS NOT NULL)           AS n_edit,
                   COUNT(*) FILTER (WHERE origen IN ('manual','pedido'))     AS n_manual
            FROM barras
            WHERE id_proyecto = %s
              AND COALESCE(eje, '')  = ANY(%s)
              AND COALESCE(piso, '') = ANY(%s)
            """ + _sql_excluir_borrador() + """
            GROUP BY 1, 2, 3
            """,
            (obra_destino, ejes_csv, pisos_csv),
        )
        # 5N.2: n_manual = barras origen manual/pedido que NO se borran (otro
        # canal). Se informa al usuario que se CONSERVARÁN (no es una alerta de
        # pérdida como las editadas — es tranquilizador).
        for eje, piso, ciclo, n, n_edit, n_manual in cur.fetchall():
            db_epc[(eje, piso, ciclo)] = int(n)
            db_epc_edit[(eje, piso, ciclo)] = int(n_edit or 0)
            db_epc_manual[(eje, piso, ciclo)] = int(n_manual or 0)
    return db_epc, db_epc_edit, db_epc_manual


def _editadas_a_reemplazar(cur, obra_destino, ejes_csv, pisos_csv, replace_keys_pre):
    """Detalle de las barras editadas a mano que serían reemplazadas (para
    mostrar quién editó qué). Solo en (eje, piso, ciclo) que el CSV pisa."""
    from .barras import _sql_excluir_borrador
    editadas_detalle = []
    if not (ejes_csv and pisos_csv and replace_keys_pre):
        return editadas_detalle
    cur.execute(
        """
        SELECT COALESCE(eje,'') , COALESCE(piso,''), COALESCE(ciclo,''),
               marca, id_unico, editado_por, editado_fecha
        FROM barras
        WHERE id_proyecto = %s
          AND editado_por IS NOT NULL
          AND COALESCE(eje, '')  = ANY(%s)
          AND COALESCE(piso, '') = ANY(%s)
        """ + _sql_excluir_borrador() + """
        ORDER BY editado_fecha DESC NULLS LAST
        LIMIT 200
        """,
        (obra_destino, ejes_csv, pisos_csv),
    )
    for e, pi, ci, marca, id_unico, edp, edf in cur.fetchall():
        if (e, pi, ci) in replace_keys_pre:
            editadas_detalle.append({
                "eje": e, "piso": pi, "ciclo": ci,
                "marca": marca, "id_unico": id_unico,
                "editado_por": edp, "editado_fecha": edf,
            })
    return editadas_detalle


def _fila_preview(eje, piso, info, db, replace_epc_keys):
    db_epc, db_epc_edit, db_epc_manual = db
    nuevas_csv = info["count"]
    planos_str = ", ".join(sorted(info["planos"])) if info["planos"] else ""

    existentes_replace = 0
    existentes_keep = 0
    editadas_replace = 0   # 5M.5: editadas a mano que este re-import pisaría
    manual_conserva = 0    # 5N.2: barras manual/pedido que se CONSERVAN (otro canal)
    for (e, pi, ci), n in db_epc.items():
        if e != eje or pi != piso:
            continue
        n_man = db_epc_manual.get((e, pi, ci), 0)
        manual_conserva += n_man
        if (e, pi, ci) in replace_epc_keys:
            # Las CSV se reemplazan; las manual/pedido NO (invariante de canales).
            existentes_replace += (n - n_man)
            editadas_replace += db_epc_edit.get((e, pi, ci), 0)
        else:
            existentes_keep += n
    existentes_bd = existentes_replace + existentes_keep + manual_conserva
    final = existentes_keep + manual_conserva + nuevas_csv
    action = "replace" if existentes_replace > 0 else "add"

    return {
        "eje": eje,
        "piso": piso,
        "plano_code": planos_str,
        "existentes_bd": existentes_bd,
        "existentes_replace": existentes_replace,
        "existentes_keep": existentes_keep,
        "editadas_replace": editadas_replace,
        "manual_conserva": manual_conserva,   # 5N.2: informativo (se conservan)
        "nuevas_csv": nuevas_csv,
        "final": final,
        "action": action,
    }


def _multi_plano(ejes_planos, planos_list):
    """Detección de multi-plano por eje (bug Detailer) — informativo, ya no afecta el cálculo."""
    multi_plano_warning = False
    ejes_con_multi_plano = []
    for eje, planos_set in (ejes_planos or {}).items():
        if len(planos_set) > 1:
            multi_plano_warning = True
            ejes_con_multi_plano.append({"eje": eje, "planos": sorted(planos_set)})
    if len(planos_list) > 1:
        multi_plano_warning = True
    return multi_plano_warning, ejes_con_multi_plano


def _resumen_preview(groups_ep, pisos_rows, cod_prod_desfasados):
    return {
        "total_csv": sum(info["count"] for info in groups_ep.values()),
        "total_db_a_reemplazar": sum(r["existentes_replace"] for r in pisos_rows),
        "total_editadas_a_reemplazar": sum(r["editadas_replace"] for r in pisos_rows),   # 5M.5
        "total_manual_conserva": sum(r.get("manual_conserva", 0) for r in pisos_rows),   # 5N.2: barras manual/pedido que se CONSERVAN
        "pisos_a_reemplazar": sum(1 for r in pisos_rows if r["action"] == "replace"),
        "pisos_a_sumar": sum(1 for r in pisos_rows if r["action"] == "add"),
        "cod_prod_a_corregir": len(cod_prod_desfasados),
    }


def _piso_sort_key(piso: str):
    """Orden natural para pisos tipo P1, P2, ..., P10, P11."""
    s = (piso or "").strip()
    if not s:
        return (1, 0, "")
    # Extraer prefijo no numérico + número final si lo hay
    import re
    m = re.match(r"^([A-Za-z\-_/]*)(\d+)?", s)
    if m and m.group(2):
        return (0, int(m.group(2)), m.group(1) or "")
    return (2, 0, s)