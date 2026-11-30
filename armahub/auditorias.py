"""
AUDITORÍAS DE CUBICACIÓN — backend (1-oct).

QUÉ SE AUDITA. Un ELEMENTO CONSTRUCTIVO —«Muro Eje A P1 Ciclo 1»—, no una barra suelta.
En las barras ese elemento es la clave (sector · piso · ciclo · eje): `sector` dice si es
elevación (ELEV), losa (LCIELO), viga de cielo (VCIELO) o fundación (FUND); `estructura`
el tipo (Muro, Losa, Viga, Columna). El elemento se audita entero, con todas sus barras.

EL FLUJO (definición del usuario, 1-oct): en un formulario se elige obra, quién audita, el
alcance (losa/elevación, pisos, ciclos) y cuántos elementos; las fechas se llenan solas.
El sistema saca la MUESTRA al azar dentro del alcance. Después, en la auditoría, el
auditor ve cada elemento completo y marca si hay desviación y qué encontró. La
corrección NO la hace el auditor en el sistema: se le manda al cubicador una acción.

VOCABULARIO (ISO 19011 / 9001, para que el informe hable el idioma de Calidad):
  alcance · criterio · muestra · hallazgo → conforme | observación | no conformidad
  (menor / mayor) · corrección (arreglar lo encontrado) · acción correctiva (eliminar
  la causa) · verificación. La «rotación» de obras que viene después es el PROGRAMA de
  auditoría, basado en riesgo (las obras con más reclamos primero).

LA MUESTRA SE GUARDA, no se vuelve a sortear. Se saca al azar ordenando por un hash del
elemento más una semilla —con la misma semilla sale la misma muestra, y eso permite
explicar de dónde salió—, pero los elementos quedan escritos en `auditoria_elementos`: si
se resorteara, el auditor abriría mañana una lista distinta de la que empezó a revisar.

LAS FECHAS LAS PONE EL SISTEMA. Creación hoy; plazo a DIAS_PLAZO hábiles; inicio al primer
hallazgo; cierre cuando se revisa el último elemento. Y el ESTADO se DERIVA de los
hallazgos: nadie lo elige. Así no puede haber una auditoría «cerrada» a medio revisar.
"""
import re
import secrets
import logging
from datetime import date, datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from psycopg.errors import UniqueViolation
from pydantic import BaseModel

# `_es_barra` vive en asa_barras desde el 25-nov (Material disponible la usa); el nombre de
# acá se mantiene porque chequeos_api lo trae de este módulo.
from .asa_barras import barra_de_item, lados_de_legangle, trazos_de
from .asa_barras import es_barra as _es_barra
from .auth import get_current_user
from .orden import sql_tipologia_order
from .db import get_conn, audit
from .hoja_pdf import HojaPDF

router = APIRouter()

# Lo que `sector` significa en las barras. Es lo que el formulario ofrece como «tipo».
SECTORES = {"ELEV": "Elevación", "LCIELO": "Losa", "VCIELO": "Viga de cielo", "FUND": "Fundación"}
MUESTRA_POR_DEFECTO = 10
MUESTRA_MAXIMA = 200
# QUIÉN VE Y HACE AUDITORÍAS: administración y los cubicadores, nadie más (decisión
# del usuario, 2-oct). Un USC o un externo no tiene nada que hacer acá: esto mide el
# trabajo del área de cubicación. La regla de INDEPENDENCIA —no auditas lo que tú
# cubicaste— se avisa elemento a elemento, no se resuelve con el rol.
# QUIEN AUDITA. No existe un rol «cubicador»: los cubicadores son usuarios con rol
# miembro (los contratados por Armacero) o externo, y lo que los define es pertenecer al
# AREA de Cubicaciones. Filtrar por un rol inexistente dejaba en la lista solo a los dos
# administradores y les escondia el tab a los que de verdad auditan.
ROLES_ADMINISTRAN = ("admin", "admin_calidad")
AREA_AUDITA = "Cubicaciones"
# Se mantiene el nombre por los tests y el shell: son los roles que PUEDEN contener a un
# auditor. La pertenencia al area la decide la base, no el rol.
ROLES_AUDITAN = ("admin", "admin_calidad", "miembro", "externo")
# Estados de la auditoría (los usa el front; se congelan acá para que haya UNA lista).
# CUATRO, desde el 9-oct. «cerrada» significaba «se revisó el último elemento», y eso no es
# cerrar: es terminar de mirar. Ahora cerrar es RESOLVER, y entre mirar y resolver está el
# ENVÍO, que es el acto que le pasa la pelota al auditado. Lo fijó el usuario: «al enviar,
# recién ahí el cubicador auditado puede accionar sobre la auditoría».
ESTADOS = ("planificada", "en_curso", "enviada", "cerrada")
# Hallazgos posibles sobre un elemento, en el idioma de la ISO.
# LO QUE EL AUDITOR DECLARA, y nada más que eso (7-oct). Antes eran cuatro y dos de ellas
# —«NC menor» y «NC mayor»— le pedían GRADUAR: dos auditores gradúan distinto el mismo
# defecto y el indicador queda a merced de quién miró. Ahora declara un hecho verificable
# —está conforme, hay algo que observar, o hay un hallazgo— y LA GRAVEDAD LA CALCULA EL
# SISTEMA con un dato que ya tiene: si el código alcanzó a despacharse (ver `gravedad_de`).
HALLAZGOS = ("conforme", "observacion", "hallazgo")
# El que abre una acción para quien cubicó. Los otros dos no.
HALLAZGO_ABRE_ACCION = "hallazgo"
# LA ÚNICA DEFINICIÓN SQL DE «BARRA CON ACCIÓN» (4-nov). El 3-nov se corrigió que una barra
# no conforme dentro de un elemento marcado OBSERVACIÓN no cuenta como pendiente —la regla
# es HALLAZGO_ABRE_ACCION— pero sólo en el contador del panel; el cierre, el aviso al enviar,
# el panel del auditado, la comprobación y el aviso a fábrica seguían contándola. Era un fix
# a medias. Toda consulta que cuente barras por corregir usa este fragmento (alias i, e).
SQL_ELEMENTO_CON_ACCION = "e.hallazgo = '%s'" % HALLAZGO_ABRE_ACCION
SQL_BARRA_CON_ACCION = "i.conforme IS FALSE AND " + SQL_ELEMENTO_CON_ACCION
# LA NOTA DEL ELEMENTO (12-nov): el auditor elige si es un COMENTARIO —nadie lo responde, va
# al final del informe— o si REQUIERE TRATAMIENTO —es un hallazgo del elemento, igual que una
# barra no conforme, y el auditado lo resuelve—. Antes se respondía sólo si el elemento no
# tenía barras marcadas; con barras no la contestaba nadie.
NOTA_COMENTARIO, NOTA_TRATAMIENTO = "comentario", "tratamiento"
NOTA_TRATOS = (NOTA_COMENTARIO, NOTA_TRATAMIENTO)
# La única definición SQL de «nota que se trata» (alias e), como la de la barra.
SQL_NOTA_SE_TRATA = ("e.hallazgo = '%s' AND e.nota_trato = '%s' AND TRIM(COALESCE(e.texto, '')) <> ''"
                     % (HALLAZGO_ABRE_ACCION, NOTA_TRATAMIENTO))
# El área cuyo Ishikawa da las causas de una no conformidad (tabla `areas`).
AREA_CUBICACIONES = "Cubicaciones"
# De dónde sale la muestra. 'armahub' = las barras de acá; 'asa' = los ítems de aSa, para
# las obras que no están en ArmaHub (319 contra 18).
ORIGENES = ("armahub", "asa")
# Las obras de prueba de aSa no se auditan. Mismo patrón que usa Programación.
PATRON_OBRAS_FUERA = r"\m(prueba|no usar|barras)\M"
# Los dos estados de aSa que dejan un código FUERA de una auditoría, y por razones
# distintas: el anulado no es trabajo, y el despachado ya se fabricó y se fue a la obra
# —auditarlo llega tarde, y lo que vale es revisar antes de que salga—. Son los mismos
# nombres que usa Programación (`programacion.ESTADO_NUNCA`): acá se repiten para no
# importar ese módulo entero sólo por dos textos.
ESTADO_NUNCA = "Cancelled"
ESTADO_DESPACHADO = "Shipped"
# Desde cuántos días un código despachado se marca como «salió hace rato». No cambia
# ninguna regla: sólo pinta, para que al elegir el alcance se vea de un vistazo hasta
# dónde se está yendo hacia atrás.
DIAS_DESPACHO_ANTIGUO = 30
# Una auditoría sobre aSa pide los ítems CC a CC (la vista entera se atora), y cada
# consulta tarda entre 1 y 11 segundos. Con más de esto la creación se haría eterna.
MUESTRA_MAXIMA_ASA = 20

# Estados de la acción que nace de una no conformidad. La CORRECCIÓN la hace quien
# cubicó, en su cubicación; el auditor sólo VERIFICA. Por eso son tres y no dos.
#
# «desestimada» es del comentario suelto del elemento, no de las barras: ahí el descarte
# vive en la propia barra (`desestimado`) y el elemento lo deriva. Un comentario que no
# tiene barra dónde apoyarse necesita poder quedar sin efecto en el elemento mismo.
ACCIONES = ("pendiente", "corregida", "verificada", "desestimada")
# LOS DOS PLAZOS, que el usuario fijó en 24 horas cada uno. Son dos y no uno: cada uno es
# de una persona distinta y arranca en un momento distinto.
#
# HORAS_AUDITORIA corre desde que se CREA la auditoría: lo que tiene el auditor para
# revisarla. HORAS_CORRECCION corre desde que se ENVÍA, porque hasta ese segundo el
# auditado no podía hacer nada —su panel ni siquiera le mostraba las barras—.
HORAS_AUDITORIA = 24
# HORAS QUE TIENE EL AUDITADO PARA CORREGIR, desde que se le ENVÍA la auditoría. Es OTRO
# plazo que el de arriba y lo fijó el usuario: 24 horas. Antes el panel del auditado
# mostraba `plazo_fecha` —el del auditor, diez días hábiles desde que se creó la
# auditoría— y eso daba las dos lecturas equivocadas: una barra enviada hoy aparecía con
# una semana de holgura, y una de una auditoría vieja nacía vencida.
HORAS_CORRECCION = 24
# Se conserva porque lo leen el informe y los tests de la numeración: `plazo_fecha` sigue
# existiendo y ahora es, simplemente, la FECHA en que vence la auditoría.
DIAS_PLAZO = 10

_CLAVE = "(sector, piso, ciclo, eje)"
# Cuando un ítem de aSa no trae ElementID. Medido el 1-oct: viene en el 100%, pero si
# faltara, el elemento se agrupa igual bajo esta etiqueta en vez de desaparecer.
SIN_ELEMENTO = "(sin elemento)"


def _lista(valor: Optional[str]):
    return [v for v in (valor or "").split(",") if v.strip()]


def _hoy() -> date:
    return datetime.now(timezone.utc).date()


def _habiles(desde: date, n: int) -> date:
    """`n` días hábiles después de `desde`. Sin feriados: los mismos que usa Programación."""
    d = desde
    while n > 0:
        d += timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d


def _es_del_area(cur, email: str) -> bool:
    cur.execute("""SELECT 1 FROM area_usuarios au
                     JOIN areas a ON a.id = au.area_id
                     JOIN users u ON u.id = au.user_id
                    WHERE a.nombre = %s AND u.email = %s LIMIT 1""", (AREA_AUDITA, email))
    return cur.fetchone() is not None


def _puede_auditar(user):
    """Administracion siempre; el resto, solo si integra el area de Cubicaciones. Se
    consulta ANTES de que el endpoint abra su propia conexion, asi que no se anidan."""
    if user.get("role") in ROLES_ADMINISTRAN:
        return
    if user.get("role") in ROLES_AUDITAN:
        with get_conn() as conn:
            with conn.cursor() as cur:
                if _es_del_area(cur, user.get("email", "")):
                    return
    raise HTTPException(status_code=403, detail="No tiene permiso para auditar.")


def _puede_ver(user):
    """Ver una auditoría es lo mismo que poder hacerla: administración y cubicadores. El
    módulo entero queda cerrado para el resto, no sólo los botones."""
    _puede_auditar(user)


def vence_en(desde: datetime, horas: int, feriados=frozenset()) -> datetime:
    """Cuándo vence un plazo de `horas` contado desde `desde`. Función pura, para probarla.

    Las horas son corridas, PERO EL VENCIMIENTO NO CAE EN DÍA NO HÁBIL: si cae sábado,
    domingo o feriado, se corre al siguiente día hábil a la misma hora. Dar por vencido un
    sábado algo que se envió el viernes sería inventar un incumplimiento, porque no hay
    nadie cubicando. Lo pidió así el usuario: «son días hábiles. Si hay un feriado no
    debería correr».

    `feriados` es un conjunto de `date`. Se recibe en vez de consultarlo acá adentro para
    que la función siga siendo pura y se pueda probar sin base: quien la llama lo trae con
    `feriados_de()`."""
    cuando = desde + timedelta(hours=horas)
    # El tope evita un bucle infinito si alguien cargara un año entero como feriado.
    for _ in range(400):
        if cuando.weekday() < 5 and cuando.date() not in feriados:
            return cuando
        cuando += timedelta(days=1)
    return cuando


def feriados_de(cur) -> frozenset:
    """Los feriados cargados, como un conjunto de fechas. Se lee cada vez: son treinta
    filas y el plazo se calcula dos veces por auditoría —al crearla y al enviarla—, así que
    no vale la pena una caché que después haya que invalidar a mano cuando se corrija uno."""
    try:
        cur.execute("SELECT fecha FROM feriados")
        return frozenset(r[0] for r in cur.fetchall())
    except Exception:
        # Si la tabla todavía no existe, el plazo igual se calcula saltando el fin de
        # semana. Un feriado de más no puede tumbar la creación de una auditoría.
        return frozenset()


def nota_se_trata(e: dict) -> bool:
    """¿La nota de este elemento es trabajo del auditado? Sí si el auditor eligió que
    requiere tratamiento —tenga o no barras marcadas el elemento—. Lo mismo que
    SQL_NOTA_SE_TRATA, para lo que ya está en la mano. Función pura."""
    return bool(e.get("hallazgo") == HALLAZGO_ABRE_ACCION and (e.get("texto") or "").strip()
                and e.get("nota_trato") == NOTA_TRATAMIENTO)


def estado_elemento(barras: Optional[str], nota: Optional[str]) -> Optional[str]:
    """EL ESTADO DEL ELEMENTO CON SUS BARRAS Y SU NOTA (12-nov). Pendiente si cualquiera de
    las dos lo está; si no, manda el de las barras: la nota no se comprueba en aSa, así que
    no la sube a «verificada» ni la baja. Sin barras, el de la nota —que puede ser
    «desestimada», no aplica—; sin nota, el de las barras. Función pura."""
    if not barras:
        return nota
    if nota is None:
        return barras
    if "pendiente" in (barras, nota):
        return "pendiente"
    return barras


def estado_de(revisados: int, total: int, enviada: bool = False,
              resueltas: int = 0, abiertas: int = 0, a_mano: bool = False) -> str:
    """El estado NO se elige: se deriva. Función pura para poder probarla.

      planificada  sin revisar
      en_curso     algo revisado, todavía NO enviada → sólo el auditor la ve
      enviada      el auditor la terminó y la mandó; quedan barras por resolver
      cerrada      enviada y sin barras abiertas, o cerrada a mano

    REVISAR TODO YA NO CIERRA. Antes sí, y era el error de fondo: el auditor terminaba de
    mirar y la auditoría quedaba «cerrada» con todos sus hallazgos sin tocar. Terminar de
    mirar sólo habilita el botón de enviar.

    Y RESOLVER TODO TAMPOCO CIERRA (20-oct). El cierre es un acto, no una consecuencia: lo
    aprieta quien respondió, y en ese momento se comprueba contra aSa y queda la firma. Lo
    pidió así el usuario: «una vez marcados todos los Resueltos, aparece opción de CERRAR
    auditoría». Antes la última barra comprobada la cerraba sola y el auditado nunca
    firmaba su propio cierre.

    LA ÚNICA QUE SIGUE CERRÁNDOSE SOLA es la que no dejó nada que resolver —todo conforme—:
    ahí no hay barras que marcar ni botón que apretar, y dejarla «enviada» para siempre
    sería pedirle a alguien un trámite por un trabajo que no existe.

    `abiertas` son las barras con hallazgo sin resolver más los comentarios de elemento sin
    responder; `resueltas`, lo ya resuelto. Que las dos sean cero significa que no hubo
    nada que hacer. `a_mano` es el cierre con firma: el del auditado y la válvula del
    auditor para lo que no se puede resolver."""
    if a_mano:
        return "cerrada"
    if enviada:
        return "cerrada" if (resueltas + abiertas) <= 0 else "enviada"
    if revisados <= 0:
        return "planificada"
    return "en_curso"


@router.get("/auditorias/obras")
def obras(user=Depends(get_current_user)):
    _puede_ver(user)
    """Las obras que tienen algo que auditar (barras en ArmaHub), con su tamaño y sus
    reclamos abiertos —el dato que después ordena el programa de auditorías—, y la
    gente que puede auditar."""
    # LA LISTA DE OBRAS DE ARMAHUB YA NO SE OFRECE (15-oct). La auditoría es siempre sobre
    # aSa, así que la única lista de obras que necesita la pantalla es la de jobs. Acá
    # vivió hasta hoy una consulta sobre `barras` que listaba las obras de ArmaHub, y
    # encima un parche de la mañana que les pegaba el frente para distinguir las tres de
    # San Pablo: todo eso era el enredo que el usuario pidió eliminar, y se fue con él.
    with get_conn() as conn:
        with conn.cursor() as cur:
            # Los que pueden quedar como auditor: los integrantes del area de
            # Cubicaciones. Es la misma lista que mantiene el usuario en el panel de
            # areas, asi que agregar o sacar un cubicador se hace alla y no aca.
            cur.execute(
                """SELECT DISTINCT u.email, TRIM(COALESCE(u.nombre,'') || ' ' || COALESCE(u.apellido,'')), u.role
                     FROM users u
                     JOIN area_usuarios au ON au.user_id = u.id
                     JOIN areas a ON a.id = au.area_id
                    WHERE a.nombre = %s AND COALESCE(u.activo, TRUE)
                    ORDER BY 2, 1""",
                (AREA_AUDITA,))
            auditores = [{"email": r[0], "nombre": r[1] or r[0], "role": r[2]} for r in cur.fetchall()]
            # Las CAUSAS posibles de una no conformidad: el Ishikawa del área Cubicaciones
            # que Calidad ya tiene cargado. Así las auditorías alimentan el mismo Pareto
            # que los reclamos, en vez de inventar otra lista.
            cur.execute(
                """SELECT c.slug, c.nombre, s.codigo, s.descripcion, c.area_id
                     FROM area_rca_subcausas s
                     JOIN area_rca_categorias c ON c.id = s.categoria_id
                     JOIN areas a ON a.id = c.area_id
                    WHERE a.nombre = %s AND COALESCE(s.activo, TRUE)
                    ORDER BY c.orden, s.orden""", (AREA_CUBICACIONES,))
            filas_causa = cur.fetchall()
            causas = [{"categoria": r[0], "categoria_nombre": r[1], "codigo": r[2], "descripcion": r[3]}
                      for r in filas_causa]
            # EL ID DEL ÁREA VIAJA CON EL CATÁLOGO. La causa se elige en el MISMO modal con
            # la matriz que usan los reclamos, y ese modal pide las categorías por área. Sin
            # este id habría que adivinar cuál es, o duplicar la matriz acá.
            causas_area = filas_causa[0][4] if filas_causa else None
            # LAS OBRAS DE aSa: todas las activas, incluidas las que también tienen barras
            # en ArmaHub. Hasta el 15-oct ésas se excluían de acá porque se auditaban por
            # ArmaHub; al quedar la auditoría sólo sobre aSa, excluirlas las dejaba sin
            # forma de auditarse (San Pablo, Zañartu y las demás con cubicación en casa).
            # UNA FILA POR JOB DE aSa, no por nombre. Nueve obras tienen dos jobs con el
            # mismo nombre, y agrupando por nombre el conteo decía una cosa y la muestra
            # miraba otra: se elegía «422 códigos» y se sorteaba dentro de 63.
            cur.execute(
                """SELECT MAX(p.job_name), p.asa_job_id, COUNT(*), COALESCE(SUM(p.kg), 0),
                          MAX(GREATEST(p.order_date, p.proj_ship_date))
                     FROM asa_pedidos p
                    WHERE COALESCE(p.estado,'') <> 'Cancelled'
                      AND p.asa_job_id IS NOT NULL
                      AND p.job_name !~* %s AND p.asa_job_id NOT IN (SELECT asa_job_id FROM asa_obras WHERE excluida)
                      AND GREATEST(p.order_date, p.proj_ship_date) >= CURRENT_DATE - make_interval(months => 12)
                    GROUP BY p.asa_job_id ORDER BY 1""",
                (PATRON_OBRAS_FUERA,))
            asa_obras = [{"job": r[1], "obra": r[0], "cc": r[2], "kg": float(r[3] or 0),
                          "ultimo": r[4].isoformat() if r[4] else None} for r in cur.fetchall()]
    return {"obras_asa": asa_obras, "auditores": auditores, "sectores": SECTORES,
            "estados": list(ESTADOS), "hallazgos": list(HALLAZGOS), "acciones": list(ACCIONES),
            "causas": causas, "causas_area": causas_area,
            "muestra_por_defecto": MUESTRA_POR_DEFECTO, "dias_plazo": DIAS_PLAZO}


@router.get("/auditorias/elemento")
def elemento(id_proyecto: str, sector: str = "", piso: str = "", ciclo: str = "", eje: str = "",
             elemento_id: int = 0, user=Depends(get_current_user)):
    """UN ELEMENTO ENTERO, barra por barra, para revisarlo: marca, diámetro, figura y sus
    dimensiones, largo, cantidad, peso y de qué plano salió. Es lo que el auditor mira."""
    _puede_ver(user)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT marca, diam, figura, dim_a, dim_b, dim_c, dim_d, dim_e, dim_f, dim_g, dim_h, dim_i,
                          largo_total, cant, mult, cant_total, peso_unitario, peso_total,
                          nombre_plano, tipo, INITCAP(estructura), COALESCE(creado_por, editado_por, '?'),
                          bar_id, id_unico, ang1, ang2, ang3, ang4, radio
                     FROM barras
                    WHERE id_proyecto = %s AND COALESCE(sector,'') = %s AND COALESCE(piso,'') = %s
                      AND COALESCE(ciclo,'') = %s AND COALESCE(eje,'') = %s
                    -- EL MISMO ORDEN QUE EL RESTO DE LA PLATAFORMA. Las tipologías tienen
                    -- una secuencia constructiva (MH, MV, TR, …, CB) que vive en orden.py y
                    -- la usan el despiece y el export; ordenar alfabético acá dejaba la
                    -- lista en otro orden que el que el cubicador tiene en pantalla.
                    ORDER BY """ + sql_tipologia_order("marca") + """, marca, diam, bar_id""",
                (id_proyecto, sector, piso, ciclo, eje))
            dims = "abcdefghi"
            barras = []
            for r in cur.fetchall():
                barras.append({
                    "marca": r[0], "diam": r[1], "figura": r[2],
                    "dims": {dims[i]: r[3 + i] for i in range(9) if r[3 + i] not in (None, 0)},
                    "largo": r[12], "cant": r[13], "mult": r[14], "cant_total": r[15],
                    "peso_unitario": r[16], "peso_total": r[17], "plano": r[18], "tipo": r[19],
                    "estructura": r[20], "cubicado_por": r[21], "bar_id": r[22], "id_unico": r[23],
                    # Los ángulos y el radio, como los muestra el Bar Manager (0 = no usado).
                    "angulos": [float(r[i]) for i in range(24, 28) if r[i] not in (None, 0)],
                    "radio": r[28] or None})
    if not barras:
        raise HTTPException(status_code=404, detail="Ese elemento no tiene barras.")
    _poner_refs(barras)
    revisados = {}
    if elemento_id:
        with get_conn() as conn:
            with conn.cursor() as cur:
                revisados = _hallazgos_de_items(cur, elemento_id)
    return {"id_proyecto": id_proyecto, "sector": sector, "piso": piso, "ciclo": ciclo, "eje": eje,
            "barras": barras, "n": len(barras), "revisados": revisados,
            "kg": sum(float(b["peso_total"] or 0) for b in barras),
            "planos": sorted({b["plano"] for b in barras if b["plano"]}),
            "cubicaron": sorted({b["cubicado_por"] for b in barras})}


# Acá vivió `/auditorias/universo`: tipos, pisos y ciclos de una obra de ArmaHub para
# armar el alcance. Era del origen ArmaHub y se fue con él (15-oct): nadie lo llamaba ya.


@router.get("/auditorias/muestra")
def muestra(id_proyecto: str, n: int = MUESTRA_POR_DEFECTO, sectores: str = "", pisos: str = "",
            ciclos: str = "", semilla: str = "", user=Depends(get_current_user)):
    """La MUESTRA: `n` elementos al azar dentro del alcance. Reproducible con la semilla.
    Cada elemento viene entero: cuántas barras, cuántos kilos y quién lo cubicó, que es
    lo que después permite exigir independencia (que no audite el mismo que cubicó)."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            total, elementos, semilla, n = _sortear(cur, id_proyecto, n, sectores, pisos, ciclos, semilla)
    return {"semilla": semilla, "n": n, "total_rango": total, "elementos": elementos,
            "kg": sum(e["kg"] for e in elementos), "barras": sum(e["barras"] for e in elementos)}


def _alcance_de_barras(id_proyecto: str, sectores: str, pisos: str, ciclos: str) -> tuple:
    """El WHERE del alcance sobre `barras` y sus parámetros: la obra y, si se marcó algo, el
    sector, el piso y el ciclo."""
    where, params = ["id_proyecto = %s"], [id_proyecto]
    for col, valor in (("sector", sectores), ("piso", pisos), ("ciclo", ciclos)):
        lista = _lista(valor)
        if lista:
            where.append(f"COALESCE({col},'') = ANY(%s)")
            params.append(lista)
    return " AND ".join(where), params


def _nombre_de_elemento_de_barras(r) -> str:
    return " · ".join(x for x in (r[4] or SECTORES.get(r[0] or "", ""),
                                  ("Eje " + r[3]) if r[3] else "", r[1], r[2]) if x)


def _elemento_sorteado_de_fila(r) -> dict:
    return {"sector": r[0] or "", "tipo": SECTORES.get(r[0] or "", r[0]), "piso": r[1] or "",
            "ciclo": r[2] or "", "eje": r[3] or "", "estructura": r[4], "barras": r[5],
            "kg": float(r[6] or 0), "cubicado_por": r[7],
            "nombre": _nombre_de_elemento_de_barras(r)}


def _sortear(cur, id_proyecto: str, n, sectores: str, pisos: str, ciclos: str, semilla: str):
    """EL SORTEO, en un solo lugar: lo usan la vista previa y la creación de la auditoría.
    Si estuviera escrito dos veces, la muestra que se ve y la que se guarda podrían
    dejar de ser la misma."""
    n = max(1, min(int(n or MUESTRA_POR_DEFECTO), MUESTRA_MAXIMA))
    semilla = (semilla or secrets.token_hex(4)).strip()
    cond, params = _alcance_de_barras(id_proyecto, sectores, pisos, ciclos)
    cur.execute(f"SELECT COUNT(DISTINCT {_CLAVE}) FROM barras WHERE {cond}", params)
    total = cur.fetchone()[0]
    if not total:
        raise HTTPException(status_code=400, detail="No hay elementos en ese alcance.")
    # El orden es un hash de la clave más la semilla: al azar, pero el MISMO azar
    # cada vez que se pida con la misma semilla.
    cur.execute(
        f"""SELECT sector, piso, ciclo, eje, MAX(INITCAP(estructura)),
                   COUNT(*), COALESCE(SUM(peso_total),0),
                   STRING_AGG(DISTINCT COALESCE(creado_por, editado_por, '?'), ', ')
              FROM barras WHERE {cond}
             GROUP BY 1, 2, 3, 4
             ORDER BY md5(COALESCE(sector,'') || '|' || COALESCE(piso,'') || '|' ||
                          COALESCE(ciclo,'') || '|' || COALESCE(eje,'') || '|' || %s)
             LIMIT %s""",
        # Se piden de más porque después se descartan los ya auditados: pedir justo `n`
        # dejaría la muestra corta en una obra que ya lleva varias auditorías.
        params + [semilla, n * 4])
    elementos = [_elemento_sorteado_de_fila(r) for r in cur.fetchall()]
    # Fuera los que ya salieron en otra auditoría de la obra.
    vistos = _ya_auditados(cur, id_proyecto)
    nuevos = [e for e in elementos if _clave_elemento(e) not in vistos]
    if not nuevos:
        raise HTTPException(status_code=400,
                            detail="Todos los elementos de ese alcance ya fueron auditados. Amplía el alcance.")
    return total, nuevos[:n], semilla, min(n, len(nuevos))


# ---------------------------------------------------------------------------
# EL MISMO TRABAJO, PERO SOBRE aSa
# ---------------------------------------------------------------------------
# El elemento de aSa es `CtrlCode` + `ElementID` de getOrderItemView. Se guarda en las
# mismas columnas que el de ArmaHub: `eje` lleva el ElementID —que en muros ES el eje, con
# la misma nomenclatura— y `estructura` el ElementDesc. Así la revisión, los hallazgos y
# las acciones son UN solo camino y no dos.
# `LengthTheor` y `LengthCut` NO son lo mismo y la diferencia importa (7-oct, lo cazó el
# cubicador que hizo la primera auditoría): el TEÓRICO es la suma de los largos parciales
# —medidos al vértice, que es como se cubica y como los suma ArmaHub— y el de CORTE
# descuenta lo que se come cada doblez. Medido sobre 318 barras: `LengthTheor` coincide
# EXACTO con la suma de los lados en las 318, y `LengthCut` difiere en 35 de 50 en un solo
# código. Mostrábamos el de corte, así que el auditor veía 2.576 donde su cubicación dice
# 2.640 y parecía un error que no existía.
CAMPOS_ITEM = ["CtrlCode", "ElementID", "ElementDesc", "BarMark", "BarSizeDescr", "ShpNameID",
               "ShapeDims", "LegAngle", "LengthCut", "LengthTheor", "TotalQty", "LineWeight", "PinDiam",
               "Notes", "ShopMessage", "OrderDescr"]


def _ya_auditados(cur, id_proyecto: str) -> set:
    """Los elementos que YA salieron en otra auditoría de esta obra.

    Una obra grande necesita varias auditorías, y si el sorteo pudiera repetir
    elementos se revisaría dos veces lo mismo mientras otras partes no se miran
    nunca. Se excluyen los ya sorteados, no sólo los ya revisados: un elemento que
    está en una auditoría abierta ya tiene dueño.

    La clave incluye el código de control porque en aSa dos códigos distintos
    pueden traer el mismo ElementID (`01`, `02`...)."""
    cur.execute(
        """SELECT COALESCE(e.cc,''), e.sector, e.piso, e.ciclo, e.eje
             FROM auditoria_elementos e JOIN auditorias a ON a.id = e.auditoria_id
            WHERE a.id_proyecto = %s""", (id_proyecto,))
    return {tuple(r) for r in cur.fetchall()}


def refs_de_barras(barras) -> list:
    """La REFERENCIA de cada barra dentro del elemento: su marca, y un ordinal si esa
    marca se repite (`10mmA110#2`). Es con lo que se guarda el hallazgo por barra.

    No se usa el id interno de aSa porque las barras no están espejadas —se piden en
    vivo— y ese id podría cambiar; la marca es lo que el cubicador ve en el plano y
    lo que puede buscar para corregir. Función pura: se prueba sin base ni red."""
    vistas: dict = {}
    refs = []
    for b in barras:
        marca = str((b.get("marca") if isinstance(b, dict) else b) or "?").strip() or "?"
        vistas[marca] = vistas.get(marca, 0) + 1
        refs.append(marca if vistas[marca] == 1 else "%s#%d" % (marca, vistas[marca]))
    return refs


def _poner_refs(barras):
    for b, r in zip(barras, refs_de_barras(barras)):
        b["ref"] = r
    return barras


def _sin_tildes(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return "".join(c for c in s if c.isalnum())


def alias_de(nombre: str, apellido: str, login_asa: str) -> bool:
    """¿`login_asa` es el nombre de esta persona en aSa? Función pura, para probarla sola.

    En las auditorías de aSa, `cubicado_por` NO es un correo: es el login de aSa, que se
    arma con la inicial del nombre pegada al apellido — `Nlopez`, `HMONDACA`, `Dvenegas`—
    y a veces con dos iniciales (`JHvelasquez`). El correo nunca va a calzar con eso.

    LA REGLA: termina en el apellido y empieza con la inicial del nombre. Medido sobre los
    18 nombres que aSa trae en el último año y los usuarios del área de Cubicaciones:
    calza con los 7 cubicadores que están en la plataforma y NO se equivoca con ninguno.
    Los once que quedan fuera son gente que simplemente no es usuario acá.
    """
    a, n, l = _sin_tildes(apellido), _sin_tildes(nombre), _sin_tildes(login_asa)
    return bool(a and n and l and l.endswith(a) and l[:1] == n[:1])


def alias_cubicador(cur, email: str) -> list:
    """Con qué nombres aparece esta persona en `cubicado_por`: su correo —así es en las
    auditorías de ArmaHub— y su login de aSa. Sin esto, las 47 barras por corregir que hay
    hoy no le llegan a nadie: están todas a nombre de «Nlopez»."""
    nombres = [email]
    cur.execute("SELECT nombre, apellido FROM users WHERE email = %s", (email,))
    fila = cur.fetchone()
    if not fila:
        return nombres
    nombre, apellido = fila
    # LOS CANDIDATOS SALEN DE aSa, NO DE LAS AUDITORÍAS (13-oct). Antes sólo se miraban los
    # `cubicado_por` de `auditoria_elementos`, así que un cubicador que todavía no había
    # salido en ninguna auditoría no se reconocía: por eso el dueño de un hallazgo de
    # chequeos no podía declarar lo suyo («JHvelasquez» no estaba en esa tabla). La fuente
    # correcta es `detail_person` de aSa —el universo de logins, 45 nombres— más lo que
    # haya en auditorías y chequeos, que es donde después se compara.
    cur.execute("""SELECT DISTINCT NULLIF(TRIM(quien), '') FROM (
                       SELECT cubicado_por AS quien FROM auditoria_elementos
                       UNION SELECT cubico FROM chequeo_senales
                       UNION SELECT detail_person FROM asa_pedidos
                   ) t WHERE quien IS NOT NULL""")
    for (login,) in cur.fetchall():
        if login and alias_de(nombre, apellido, login):
            nombres.append(login)
    return nombres


def correo_de_login(cur, login: str) -> Optional[str]:
    """El correo de quien en aSa se llama `login` («HMONDACA»). La regla inversa de
    `alias_cubicador`: el login es la inicial del nombre pegada al apellido (`alias_de`).
    None si nadie calza —un cubicador externo que ya no está, por ejemplo—."""
    login = (login or "").strip()
    if not login:
        return None
    cur.execute("SELECT email, nombre, apellido FROM users WHERE COALESCE(activo, TRUE)")
    for email, nombre, apellido in cur.fetchall():
        if alias_de(nombre or "", apellido or "", login):
            return email
    return None


def nombre_visible(nombre: str, apellido: str) -> str:
    """Cómo se escribe una persona en pantalla: «J Rodriguez». Inicial del nombre y el
    apellido, que es como se la nombra en la planta y lo que cabe en un chip."""
    n, a = (nombre or "").strip(), (apellido or "").strip()
    if a.isupper():
        a = a.title()
    return ("%s %s" % (n[:1].upper(), a)).strip() if a else n


# Quien no es usuario de la plataforma pero sí aparece en los filtros. El login se escribe
# como se lee; lo único que NO se puede derivar es un apellido que no está en el login, y
# por eso las excepciones se escriben a mano, con nombre y fecha de quien las dio.
NOMBRES_A_MANO = {
    "MarioP": "M Puyo",        # el usuario, 2-nov: externo que ya no trabaja acá
}
# Lo que no es el login de una persona: una sigla, una cuenta de sistema. Se deja igual.
LOGINS_TAL_CUAL = {"rmc", "admin", "asaadmin"}


def _login_no_es_persona(l: str) -> bool:
    return not l or "@" in l or " " in l or l.lower() in LOGINS_TAL_CUAL or not l.isalpha()


def nombre_de_login(login: str) -> str:
    """El login de aSa, escrito como se lee: `jsanchez` → «J Sanchez», `Turtubia` →
    «T Urtubia», `FiorellaB` → «Fiorella B». Esto NO inventa datos: sólo separa lo que ya
    está pegado en el login. Un apellido que no esté ahí no se adivina —para eso están las
    excepciones a mano—, y lo que no parece el nombre de una persona se deja igual."""
    l = (login or "").strip()
    if l in NOMBRES_A_MANO:
        return NOMBRES_A_MANO[l]
    if _login_no_es_persona(l):
        return l
    # Una mayúscula en medio parte el login: `CManriquez`, `FiorellaB`, `MDIAZ` no.
    corte = next((i for i in range(1, len(l)) if l[i].isupper() and not l[i - 1].isupper()), 0)
    if corte:
        a, b = l[:corte], l[corte:]
        return "%s %s" % (a.title() if len(a) > 1 else a.upper(),
                          b.title() if len(b) > 1 else b.upper())
    # Sin corte: la primera letra es la inicial y el resto el apellido.
    return "%s %s" % (l[0].upper(), l[1:].title())


def nombres_asa(cur) -> dict:
    """Los logins de aSa que SÍ son alguien de la plataforma, y cómo se escriben.

    El usuario (2-nov): «me gustaría estandarizar para que a todos los filtros les pongas
    el nombre real del cubicador: jrodriguez → J Rodriguez, HMONDACA → H Mondaca», y
    «revisa los filtros activos para no ponerle nombre a todo el mundo». Por eso el mapa
    sólo trae a quien es usuario: a los demás —externos que ya no están, `RMC`, `aSaAdmin`—
    la pantalla los deja con su login, que es el único nombre que de verdad tenemos.

    Dos formas de login, las dos medidas sobre los datos reales:
      · inicial del nombre + apellido — `jrodriguez`, `HMONDACA` —, la de `alias_de`;
      · nombre entero + inicial del apellido — `EugenioZ` —, que es la misma regla dada
        vuelta y aparece en los logins viejos.
    """
    cur.execute("SELECT nombre, apellido FROM users WHERE COALESCE(activo, TRUE)")
    gente = [(n or "", a or "") for n, a in cur.fetchall()]
    cur.execute("""SELECT DISTINCT NULLIF(TRIM(quien), '') FROM (
                       SELECT cubicado_por quien FROM auditoria_elementos
                       UNION SELECT cubico FROM chequeo_senales
                       UNION SELECT detail_person FROM asa_pedidos
                   ) t WHERE quien IS NOT NULL""")
    out = {}
    for (login,) in cur.fetchall():
        l = _sin_tildes(login)
        for nombre, apellido in gente:
            n, a = _sin_tildes(nombre), _sin_tildes(apellido)
            if not (n and a):
                continue
            if alias_de(nombre, apellido, login) or l == n + a[:1]:
                out[login] = nombre_visible(nombre, apellido)
                break
        else:
            # No es usuario: no hay nombre real que poner, pero el login se escribe como se
            # lee. Lo que no parece el nombre de una persona sale igual que como entró.
            bonito = nombre_de_login(login)
            if bonito != login:
                out[login] = bonito
    return out


@router.get("/cubicadores/nombres")
def cubicadores_nombres(user=Depends(get_current_user)):
    """El mapa login de aSa → nombre, para que toda la plataforma escriba igual a la misma
    persona. Lo pide el front una vez y lo guarda."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            return {"nombres": nombres_asa(cur)}


def _json(d):
    """Un dict a JSONB. Se escribe acá y no se importa `json` en cada sitio."""
    import json
    return json.dumps(d, ensure_ascii=False)


def _hallazgos_de_items(cur, elemento_id: int) -> dict:
    """Lo ya registrado barra por barra, para repintarlo al reabrir el elemento: el
    veredicto, lo que debería decir, y en qué va la corrección."""
    cur.execute(
        """SELECT ref, conforme, observacion, revisado_por, revisado_el, esperado,
                  corregido, corregido_por, corregido_el, nota_correccion,
                  tipo_correccion, cc_nuevo, verificado, verificado_el, verificado_dato,
                  causa, causa_categoria, causa_texto, causa_por
             FROM auditoria_items WHERE elemento_id = %s""", (elemento_id,))
    return {r[0]: {"conforme": r[1], "observacion": r[2], "revisado_por": r[3],
                   "revisado_el": r[4].isoformat() if r[4] else None,
                   "esperado": r[5] or {},
                   "corregido": bool(r[6]), "corregido_por": r[7],
                   "corregido_el": r[8].isoformat() if r[8] else None,
                   "nota_correccion": r[9], "tipo_correccion": r[10], "cc_nuevo": r[11],
                   "verificado": r[12],
                   "verificado_el": r[13].isoformat() if r[13] else None,
                   "verificado_dato": r[14],
                   "causa": r[15], "causa_categoria": r[16], "causa_texto": r[17],
                   "causa_por": r[18]} for r in cur.fetchall()}


def _clave_elemento(e) -> tuple:
    return (e.get("cc") or "", e["sector"], e["piso"], e["ciclo"], e["eje"])


def _orden_azar(valor: str, semilla: str) -> str:
    """El mismo azar reproducible que usa el sorteo en SQL, pero en Python."""
    import hashlib
    return hashlib.md5(("%s|%s" % (valor, semilla)).encode("utf-8")).hexdigest()


def _items_de(cc: str):
    """Los ítems de UN código de control. aSa se atora si se le pide la vista sin filtrar
    por CtrlCode, y el tope de este endpoint es 500 (no 2.000 como los otros)."""
    from . import asa
    try:
        return asa.consultar("getOrderItemView", select=CAMPOS_ITEM, filtro="CtrlCode eq '%s'" % cc, top=500)
    except asa.AsaError as e:
        raise HTTPException(status_code=502, detail="aSa no respondió por el código %s: %s" % (cc, e))


# LO QUE SE LEE DEL NOMBRE. En aSa el tipo, el piso y el ciclo no son campos, pero el
# cubicador los escribe en el nombre del código («Elev S3 C7», «LC S1 C5 Lourdes», «ELEV.
# 10°P (CICLO 1)») y el tipo suele venir además en el ElementDesc («LCIELO», «ELEV»,
# «L Fund»). Se leen con reglas cortas y conservadoras —sólo las formas que se repiten en
# las 12.000 descripciones de 2025— y lo que no se reconoce queda vacío para que lo
# complete el auditor, que corrige en la fila. Lo leído NO se da por confirmado: viaja
# sin `ubicado_el` y la pantalla lo muestra como «leído del nombre». Decisión del usuario
# (6-oct): «si puedes derivarlo del nombre y es fácil, mucho mejor: así completas los
# raros solamente».
_FAMILIAS_SECTOR = (
    ("ELEV", re.compile(r"^(ELEV|ELEVACION(ES)?|MURO(S)?)\.?$")),
    ("LCIELO", re.compile(r"^(LC|L\.?C\.?|LOSA(S)?|LCIELO)\.?$")),
    ("VCIELO", re.compile(r"^(VC|V\.?C\.?|VIGA(S)?|VCIELO)\.?$")),
    ("FUND", re.compile(r"^(FUND|FUNDACION(ES)?|L\.?\s?FUND)\.?$")),
)
# El piso: «P3» / «S1» / «PB», o el número con grado («10°P», «1°SUBT.», «C2°P» = cielo del
# 2° piso) o con la palabra entera («10 PISO», «4SUBT»). Con grado no hace falta mirar qué
# hay antes: el ° ya dice que es un ordinal.
_RE_PISO = re.compile(r"(?<![A-Z0-9])(?:(P|S)(\d{1,2})|(PB))(?![A-Z0-9°])"
                      r"|(\d{1,2})\s*°\s*(P|PISO|S|SUBT|SUB)\b"
                      r"|(?<![A-Z0-9])(\d{1,2})\s*(PISO|SUBT|SUB)\b")
_RE_CICLO = re.compile(r"(?<![A-Z0-9])(?:C(\d{1,2})(?![A-Z0-9°])|CICLO\s*([A-Z]?\d{1,2})\b)")


def _sector_de_familia(texto: str) -> str:
    """La familia de sector (ELEV, LCIELO, VCIELO, FUND) que calza entera con el texto."""
    for sec, patron in _FAMILIAS_SECTOR:
        if texto and patron.match(texto):
            return sec
    return ""


def _sector_desde_nombre(descr_u: str, estr_u: str) -> str:
    # El tipo: primero el ElementDesc entero («L Fund»), después los tokens del nombre.
    sector = _sector_de_familia(estr_u.strip()) if estr_u else ""
    if sector:
        return sector
    for token in re.split(r"[\s,;/()\-]+", descr_u):
        sector = _sector_de_familia(token)
        if sector:
            return sector
    return ""


def _piso_desde_texto(texto: str) -> str:
    m = _RE_PISO.search(texto)
    if not m:
        return ""
    if m.group(3):
        return "PB"
    if m.group(1):
        return m.group(1) + m.group(2)
    numero = m.group(4) or m.group(6)
    palabra = m.group(5) or m.group(7)
    return ("S" if palabra.startswith("S") else "P") + numero


def _ciclo_desde_texto(texto: str) -> str:
    m = _RE_CICLO.search(texto)
    if not m:
        return ""
    bruto = m.group(1) or m.group(2)
    return ("C" + bruto) if bruto.isdigit() else bruto


def _ubicacion_desde_nombre(descr: Optional[str], estructura: Optional[str]) -> dict:
    """{sector, piso, ciclo} leídos del nombre del código y del ElementDesc; vacío lo que
    no se reconoce con certeza. Nunca adivina: «VIGAS+LOSAS» no es ni viga ni losa."""
    descr_u = (descr or "").upper().replace("_", " ")
    estr_u = (estructura or "").upper().replace("_", " ")
    piso = ciclo = ""
    for texto in (descr_u, estr_u):
        piso = piso or _piso_desde_texto(texto)
        ciclo = ciclo or _ciclo_desde_texto(texto)
    return {"sector": _sector_desde_nombre(descr_u, estr_u), "piso": piso, "ciclo": ciclo}


def _agrupar_items_por_elemento(items, cc: str, descr: str, cubico: Optional[str]) -> dict:
    """Un elemento por ElementID, con sus barras y kilos. La línea del elemento (ver
    _es_barra) no cuenta como barra."""
    por: dict = {}
    for it in items:
        eid = (it.get("ElementID") or "").strip()
        clave = eid or SIN_ELEMENTO
        # `ref_origen` es el ElementID TAL CUAL lo manda aSa: con él se vuelven a pedir las
        # barras. `eje` arranca igual pero es la etiqueta, y el auditor la puede corregir.
        e = por.setdefault(clave, {"cc": cc, "sector": "", "piso": "", "ciclo": "", "eje": clave,
                                   "ref_origen": eid,
                                   "estructura": (it.get("ElementDesc") or "").strip() or None,
                                   "barras": 0, "kg": 0.0, "cubicado_por": cubico,
                                   "tipo": None, "descr_cc": descr})
        if not _es_barra(it):
            continue
        e["barras"] += 1
        e["kg"] += float(it.get("LineWeight") or 0)
    return por


def _elementos_de_items(items, cc: str, descr: str, cubico: Optional[str]):
    """Agrupa los ítems de un CC por elemento. Un CC puede traer uno o veintidós. La línea
    del elemento (ver _es_barra) sólo aporta el nombre si ninguna barra lo trae."""
    por = _agrupar_items_por_elemento(items, cc, descr, cubico)
    for clave, e in por.items():
        # EL NOMBRE ES SÓLO DEL ELEMENTO. El código de control y su descripción tienen sus
        # propias columnas: pegarlos acá daba «SUP4 · INF · FUN C17», que además repite el
        # eje. Cada columna dice una cosa.
        e["nombre"] = (e["estructura"]
                       or (clave if clave != SIN_ELEMENTO else "")
                       or descr or cc)
        # Tipo, piso y ciclo: lo que se lee del nombre (ver _ubicacion_desde_nombre).
        e.update(_ubicacion_desde_nombre(descr, e["estructura"]))
    return list(por.values())


@router.get("/auditorias/cc")
def codigos_de_control(job: str, user=Depends(get_current_user)):
    _puede_ver(user)
    """LOS CÓDIGOS DE CONTROL de una obra de aSa, para elegir de cuáles sacar la muestra.

    LOS DESPACHADOS TAMBIÉN SE OFRECEN (7-oct). Antes se escondían: auditar algo que ya
    salió llega tarde, y ése seguía siendo el criterio. Pero esconderlos le quitaba al
    cubicador una decisión que es suya —a veces hay que revisar lo que ya se fue, porque
    es justo donde puede haber un error que ya costó plata—. Ahora se ofrecen todos,
    del más nuevo al más antiguo, y el que elige hasta dónde revisar es el usuario.

    ORDENADOS POR LA FECHA DEL PEDIDO, UNA SOLA PARA TODOS (8-oct). Antes se ordenaba por
    una fecha mezclada: la de despacho para los despachados y la del pedido para el resto.
    Eso ponía los despachados arriba, y es justo al revés: un código que ya salió se
    cubicó ANTES que uno que sigue abierto —tuvo tiempo de fabricarse y despacharse—, así
    que tiene que ir más abajo. Lo cazó el usuario mirando la pantalla: el SUBM se pidió
    el 26 de agosto y despachó el 2 de octubre, y aparecía tercero, sobre códigos pedidos
    un mes después. Con `order_date` para todos, los Open quedan arriba, los Processed al
    medio y los Shipped al final, que es el orden en que se cubicaron.

    La fecha de despacho no se pierde: viaja aparte y es la que cuenta los días para
    pintar lo que salió hace más de un mes.

    En aSa no hay piso ni ciclo: lo que hay es `Descr`, el nombre que el usuario le
    puso al código —en edificación suele llevar ELEV, FUND, LC o VC, pero no siempre—.
    Por eso se eligen los códigos a mano en vez de intentar clasificarlos."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT control_code, COALESCE(descr,''), kg, order_date, COALESCE(estado,''),
                          COALESCE(detail_person,''), sched_estado, proj_ship_date
                     FROM asa_pedidos
                    WHERE asa_job_id = %s
                      AND COALESCE(estado,'') <> %s
                      AND job_name !~* %s AND asa_job_id NOT IN (SELECT asa_job_id FROM asa_obras WHERE excluida)
                    -- PRIMERO LO QUE NO SALIÓ, DESPUÉS LO DESPACHADO, y dentro de cada
                    -- grupo del más nuevo al más antiguo. Ordenar sólo por fecha dejaba
                    -- los despachados intercalados entre los vivos, y en la práctica no
                    -- se eligen juntos: lo normal es revisar lo que todavía se puede
                    -- atajar. Siguen estando y se pueden elegir igual, pero abajo.
                    --
                    -- Una sola fecha ordena, y es la del pedido. Mezclar la de despacho
                    -- para unos y la del pedido para otros ordena por dos varas distintas
                    -- y sube justo lo que se cubicó hace más tiempo.
                    ORDER BY (COALESCE(estado,'') = %s), order_date DESC NULLS LAST,
                             control_code""",
                (job, ESTADO_NUNCA, PATRON_OBRAS_FUERA, ESTADO_DESPACHADO))
            hoy = date.today()
            ccs = [_codigo_de_control_de_fila(r, hoy) for r in cur.fetchall()]
            cur.execute(
                """SELECT MAX(job_name),
                          COUNT(*) FILTER (WHERE COALESCE(estado,'') = %s),
                          COUNT(*) FILTER (WHERE COALESCE(estado,'') NOT IN (%s, %s))
                     FROM asa_pedidos WHERE asa_job_id = %s AND job_name !~* %s AND asa_job_id NOT IN (SELECT asa_job_id FROM asa_obras WHERE excluida)""",
                (ESTADO_DESPACHADO, ESTADO_NUNCA, ESTADO_DESPACHADO, job, PATRON_OBRAS_FUERA))
            obra, despachados, vivos = cur.fetchone()
            vivos = (vivos or 0) + (despachados or 0)   # ahora se ofrecen los dos
            # Cuántos elementos de cada código ya salieron en otra auditoría: así se ve
            # qué códigos conviene elegir y cuáles ya se miraron.
            cur.execute(
                """SELECT e.cc, COUNT(*) FROM auditoria_elementos e
                          JOIN auditorias a ON a.id = e.auditoria_id
                    WHERE a.id_proyecto = %s AND e.cc IS NOT NULL GROUP BY 1""", (job,))
            ya = dict(cur.fetchall())
    for c in ccs:
        c["auditados"] = ya.get(c["cc"], 0)
    return {"job": job, "obra": obra, "ccs": ccs, "total": vivos or 0,
            "despachados": despachados or 0, "maximo": MUESTRA_MAXIMA_ASA,
            "dias_antiguo": DIAS_DESPACHO_ANTIGUO,
            "con_auditoria": sum(1 for c in ccs if c["auditados"])}


def _codigo_de_control_de_fila(r, hoy: date) -> dict:
    """Un código de control de la lista, con sus dos cuentas de días."""
    despachado = r[4] == ESTADO_DESPACHADO
    pedido, despacho = r[3], r[7]
    # DOS CUENTAS DE DÍAS, porque son dos preguntas distintas:
    #  · `dias` — desde que se pidió. Es la que ordena y la que dice hace
    #    cuánto se cubicó eso.
    #  · `dias_despacho` — desde que salió, sólo si salió. Es la que decide si
    #    el código se pinta por despachado hace rato.
    dias = (hoy - pedido).days if pedido else None
    dias_desp = (hoy - despacho).days if (despachado and despacho) else None
    return {"cc": r[0], "descr": r[1], "kg": float(r[2] or 0),
            "fecha": _iso(pedido), "estado": r[4],
            "persona": r[5], "planta": r[6],
            "despacho": _iso(despacho),
            "despachado": despachado,
            "dias": dias, "dias_despacho": dias_desp,
            "antiguo": bool(dias_desp is not None
                            and dias_desp > DIAS_DESPACHO_ANTIGUO)}


# REPARTIR LA MUESTRA obliga a abrir tantos códigos como elementos (hasta 20), y cada uno
# le cuesta a aSa de 1 a 11 s: de a uno eran minutos. Se piden de a cuatro a la vez —cada
# pedido es chico, un solo código— y con un tope por si muchos ya están auditados enteros.
ASA_EN_PARALELO = 4
TOPE_CODIGOS_ASA = 40


def _repartir(por_cc, n: int) -> list:
    """La muestra REPARTIDA entre los códigos: la primera vuelta toma un elemento de cada
    código (en el orden sorteado), la segunda otro, y así hasta juntar `n`. Cada lista
    viene ya barajada, así que lo que aporta cada código es al azar. Función pura."""
    muestra, vuelta = [], 0
    while len(muestra) < n:
        tomados = [els[vuelta] for els in por_cc if vuelta < len(els)]
        if not tomados:
            break
        muestra.extend(tomados[:n - len(muestra)])
        vuelta += 1
    return muestra


def _candidatos_de_asa(cur, job: str, elegidos: list) -> list:
    """Los códigos elegidos que están en el espejo y todavía no se despacharon."""
    cur.execute(
        """SELECT control_code, COALESCE(descr,''), COALESCE(detail_person,'')
             FROM asa_pedidos
            WHERE asa_job_id = %s AND control_code = ANY(%s)
              AND COALESCE(estado,'') NOT IN (%s, %s)""",
        (job, elegidos, ESTADO_NUNCA, ESTADO_DESPACHADO))
    candidatos = cur.fetchall()
    if not candidatos:
        raise HTTPException(status_code=400,
                            detail="Esos códigos no están en el espejo, o ya fueron despachados.")
    return candidatos


def _elementos_por_codigo(candidatos: list, meta: int, vistos: set, semilla: str) -> tuple:
    """Abre códigos en aSa (de a `ASA_EN_PARALELO`) hasta juntar `meta` con elementos sin
    auditar. Devuelve (los elementos de cada código abierto, cuántos elementos vio aSa)."""
    por_cc, pendientes, leidos, hubo = [], list(candidatos), 0, 0
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=ASA_EN_PARALELO) as pool:
        while len(por_cc) < meta and pendientes and leidos < TOPE_CODIGOS_ASA:
            lote = pendientes[:min(meta - len(por_cc), TOPE_CODIGOS_ASA - leidos)]
            pendientes, leidos = pendientes[len(lote):], leidos + len(lote)
            for (cc, descr, quien), items in zip(lote, pool.map(lambda c: _items_de(c[0]), lote)):
                els = _elementos_de_items(items, cc, descr, quien)
                hubo += len(els)
                els = [e for e in els if _clave_elemento(e) not in vistos]
                if els:
                    els.sort(key=lambda e: _orden_azar(e["cc"] + "|" + e["eje"], semilla))
                    por_cc.append(els)
    return por_cc, hubo


def _sortear_asa(cur, job: str, n, ccs, semilla: str):
    """La muestra sobre aSa: `n` ELEMENTOS al azar, REPARTIDOS entre los códigos que se
    eligieron. Los ítems no están espejados, así que:

      1. se barajan los códigos elegidos (azar reproducible por semilla);
      2. se les piden los ítems a aSa a los que hagan falta: uno por elemento si hay más
         códigos que elementos, todos si hay menos;
      3. cada código aporta un elemento al azar por vuelta (`_repartir`).

    Son ELEMENTOS, no códigos: con 3 códigos y una muestra de 10, cada código aporta 3 o 4.
    Antes se juntaba una bolsa hasta tener 3×n elementos y se sorteaba de ahí: un código
    con 30 elementos llenaba la bolsa solo y la muestra salía entera de él (20-nov,
    A-2026-028: 5 códigos elegidos, los 5 elementos de uno)."""
    n = max(1, min(int(n or MUESTRA_POR_DEFECTO), MUESTRA_MAXIMA_ASA))
    semilla = (semilla or secrets.token_hex(4)).strip()
    elegidos = [str(c).strip() for c in (ccs or []) if str(c).strip()]
    if not elegidos:
        raise HTTPException(status_code=400, detail="Elige al menos un código de control.")
    candidatos = _candidatos_de_asa(cur, job, elegidos)
    candidatos.sort(key=lambda c: _orden_azar(c[0], semilla))
    # Fuera los que ya salieron en otra auditoría de la obra: una obra grande necesita
    # varias auditorías y repetir elementos deja partes sin mirar nunca. Un código con
    # todo auditado no cuenta, y se abre el siguiente.
    vistos = _ya_auditados(cur, job)
    por_cc, hubo = _elementos_por_codigo(candidatos, min(n, len(candidatos)), vistos, semilla)
    if not hubo:
        raise HTTPException(status_code=502, detail="aSa no devolvió ítems para esos códigos de control.")
    if not por_cc:
        raise HTTPException(status_code=400,
                            detail="Todos los elementos de esos códigos ya fueron auditados. Elige otros códigos.")
    muestra = _repartir(por_cc, n)
    return len(candidatos), muestra, semilla, len(muestra)


@router.get("/auditorias/elemento-asa")
def elemento_asa(cc: str, element: str = "", elemento_id: int = 0, user=Depends(get_current_user)):
    """Un elemento de aSa, barra por barra: marca, Ø, figura, largo, cantidad y peso. La
    geometría viene entera en `LegAngle` (lado, largo, ángulo, gancho); acá se muestra
    como texto, que es lo que pidió el usuario para revisar rápido."""
    _puede_ver(user)
    # El elemento se pide por su referencia EN aSa (el ElementID). La etiqueta `(sin
    # elemento)` no es un ElementID: significa «los ítems a los que aSa no les puso
    # ninguno», y filtrar por ese texto devolvía cero ítems y un 404 sin explicación.
    items = [it for it in _items_de(cc) if _es_barra(it) and _es_del_elemento(it, element)]
    if not items:
        raise HTTPException(status_code=404, detail="Ese elemento no tiene ítems en aSa.")
    # LA BARRA DE aSa, ARMADA EN UN SOLO LUGAR (asa_barras.py, 25-nov): los lados, el dibujo
    # (reconstrucción o, de respaldo, el trazo que exportó aSa) y lo que muestra la tabla.
    # La usa también Material disponible.
    with get_conn() as conn:
        with conn.cursor() as cur:
            trazos = trazos_de(cur, [(it.get("ShpNameID") or "").strip() for it in items])
    barras = [barra_de_item(it, trazos) for it in items]
    _poner_refs(barras)
    revisados = {}
    if elemento_id:
        with get_conn() as conn:
            with conn.cursor() as cur:
                revisados = _hallazgos_de_items(cur, elemento_id)
    return {"cc": cc, "element": element, "barras": barras, "n": len(barras), "revisados": revisados,
            "kg": sum(float(b["peso_total"] or 0) for b in barras),
            "planos": sorted({b["plano"] for b in barras if b["plano"]}),
            "cubicaron": [], "descr": (items[0].get("OrderDescr") or "")}


def _es_del_elemento(it: dict, element: str) -> bool:
    """Sin elemento pedido, todos; si no, los del ElementID pedido (o los que no tienen
    ninguno, si lo pedido es la etiqueta `(sin elemento)`)."""
    return (not element
            or (it.get("ElementID") or "").strip() == ("" if element == SIN_ELEMENTO else element))


# ---------------------------------------------------------------------------
# LA AUDITORÍA: crear, listar, revisar, cerrar
# ---------------------------------------------------------------------------
class CrearBody(BaseModel):
    id_proyecto: str            # obra de ArmaHub, o el JobID de aSa si origen='asa'
    auditor: str
    origen: str = "armahub"
    n: int = MUESTRA_POR_DEFECTO
    # Alcance de ArmaHub
    sectores: List[str] = []
    pisos: List[str] = []
    ciclos: List[str] = []
    # Alcance de aSa: los códigos de control elegidos. Allá no hay sector/piso/ciclo.
    ccs: List[str] = []
    notas: Optional[str] = None


def _codigo(cur) -> str:
    """A-2026-001: el número que se dice en voz alta. Corre por año.

    NO SE CUENTAN LAS QUE HAY: se lleva un correlativo aparte. Contarlas tenía dos caras
    y las dos muerden. Borrar una dejaba un hueco y la siguiente pedía un número ya usado,
    que chocaba con el índice único y salía como «Error interno del servidor». Y aunque no
    chocara, REUSAR el número es peor: al crear una auditoría se manda un correo con su
    código, así que dos correos distintos hablarían de la misma A-2026-002.

    El INSERT ... ON CONFLICT DO UPDATE toma el candado de la fila del año, así que dos
    personas creando a la vez se ordenan solas: no hacen falta reintentos.
    """
    anio = _hoy().year
    cur.execute(
        """INSERT INTO auditoria_correlativo (anio, ultimo) VALUES (%s, 1)
           ON CONFLICT (anio) DO UPDATE SET ultimo = auditoria_correlativo.ultimo + 1
           RETURNING ultimo""", (anio,))
    return "A-%d-%03d" % (anio, cur.fetchone()[0])


@router.post("/auditorias")
def crear(body: CrearBody, request: Request, user=Depends(get_current_user)):
    """Crea la auditoría y GUARDA la muestra sorteada. A partir de acá la lista de
    elementos no cambia: es contra ésa que se audita."""
    _puede_auditar(user)
    email = user.get("email", "?")
    if body.origen not in ORIGENES:
        raise HTTPException(status_code=422, detail="Origen no válido: " + " / ".join(ORIGENES))
    # LA AUDITORÍA ES SIEMPRE SOBRE aSa (15-oct). Lo fijó el usuario: «para la auditoría
    # hoy puedo elegir ArmaHub o aSa, pero en realidad debe ser siempre aSa, de hecho
    # eliminemos la opción de ArmaHub para evitar enredos». Lo que se audita es lo que va
    # a fabricación, y eso vive en aSa; las obras de ArmaHub son contenedores de
    # cubicación, y una misma obra de aSa puede ser varias de ArmaHub (los tres frentes de
    # San Pablo), que es justamente el enredo. El origen 'armahub' queda en la tabla para
    # leer lo que ya existe; crear algo nuevo con él no.
    if body.origen != "asa":
        raise HTTPException(status_code=410,
                            detail="Las auditorías se hacen sobre aSa: elige la obra como "
                                   "está allá (el job) y sus códigos de control.")
    es_asa = True
    with get_conn() as conn:
        with conn.cursor() as cur:
            if es_asa:
                obra, total, elementos, semilla, alcance = _muestra_de_la_obra_de_asa(cur, body)
            else:
                obra, total, elementos, semilla, alcance = _muestra_de_la_obra_de_armahub(cur, body)
            hoy = _hoy()
            # EL PLAZO DEL AUDITOR: 24 horas desde ahora, sin contar fines de semana ni
            # feriados.
            vence_auditoria = vence_en(datetime.now(timezone.utc), HORAS_AUDITORIA,
                                       feriados_de(cur))
            cur.execute(
                """INSERT INTO auditorias (codigo, id_proyecto, obra, auditor, origen, sectores, pisos, ciclos,
                                           n, total_rango, semilla, estado, creada_fecha, plazo_fecha,
                                           creada_por, notas, ccs, auditoria_vence)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'planificada',%s,%s,%s,%s,%s,%s) RETURNING id""",
                (_codigo(cur), body.id_proyecto, obra, body.auditor, body.origen,
                 alcance[0], alcance[1], alcance[2], len(elementos), total, semilla, hoy,
                 # `plazo_fecha` es la FECHA de ese vencimiento: la leen el informe, la
                 # lista y los correos, y así no hay que tocar ninguno de los tres.
                 vence_auditoria.date(), email, body.notas, body.ccs if es_asa else [],
                 vence_auditoria))
            aud_id = cur.fetchone()[0]
            cur.executemany(
                """INSERT INTO auditoria_elementos
                       (auditoria_id, cc, sector, piso, ciclo, eje, nombre, estructura, barras, kg,
                        cubicado_por, ref_origen, descr_cc)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                [(aud_id, e.get("cc"), e["sector"], e["piso"], e["ciclo"], e["eje"], e["nombre"],
                  e["estructura"], e["barras"], e["kg"], e["cubicado_por"],
                  # Sólo en aSa: la referencia con la que se le vuelven a pedir las barras.
                  # En ArmaHub la clave son las cuatro columnas y no hay nada que guardar.
                  e.get("ref_origen") if es_asa else None,
                  # La descripción del código de control, en foto: el nombre que alguien le
                  # puso en aSa puede cambiar, y el informe tiene que seguir diciendo
                  # contra qué se auditó.
                  e.get("descr_cc") if es_asa else None) for e in elementos])
            audit(email, "auditoria_crear",
                  f"{body.origen} · {obra}: {len(elementos)} de {total}", "auditoria", str(aud_id))
    aud = detalle(aud_id, user)
    # Fuera de la transacción: el correo avisa, no decide. Si falla, la auditoría ya está.
    aud["correo"] = _avisar_auditoria_nueva(aud, request)
    return aud


def _muestra_de_la_obra_de_asa(cur, body: CrearBody) -> tuple:
    """(obra, total, elementos, semilla, alcance) sobre aSa: la obra es el JobID y su nombre
    sale del espejo."""
    cur.execute("""SELECT MAX(job_name) FROM asa_pedidos WHERE asa_job_id = %s
                    AND COALESCE(estado,'') <> 'Cancelled'""", (body.id_proyecto,))
    fila = cur.fetchone()
    if not fila or not fila[0]:
        raise HTTPException(status_code=404, detail="Ese job no está en el espejo de aSa.")
    obra = fila[0]
    total, elementos, semilla, n = _sortear_asa(cur, body.id_proyecto, body.n, body.ccs, "")
    # El alcance de aSa son los códigos elegidos: van en su propia columna.
    return obra, total, elementos, semilla, ([], [], [])


def _muestra_de_la_obra_de_armahub(cur, body: CrearBody) -> tuple:
    """(obra, total, elementos, semilla, alcance) sobre las barras de ArmaHub."""
    cur.execute("SELECT COALESCE(nombre_proyecto, id_proyecto) FROM proyectos WHERE id_proyecto = %s",
                (body.id_proyecto,))
    fila = cur.fetchone()
    cur.execute("SELECT 1 FROM barras WHERE id_proyecto = %s LIMIT 1", (body.id_proyecto,))
    if not cur.fetchone():
        raise HTTPException(status_code=404, detail="Esa obra no tiene barras en ArmaHub.")
    obra = fila[0] if fila else body.id_proyecto
    total, elementos, semilla, n = _sortear(
        cur, body.id_proyecto, body.n, ",".join(body.sectores), ",".join(body.pisos),
        ",".join(body.ciclos), "")
    return obra, total, elementos, semilla, (body.sectores, body.pisos, body.ciclos)


@router.get("/auditorias")
def listar(id_proyecto: str = "", auditor: str = "", estado: str = "", limite: int = 100,
           user=Depends(get_current_user)):
    """La lista: estado, fechas y qué encontró cada una. El resumen por hallazgo se cuenta
    en la base, no en el navegador: es lo que se mira sin abrir nada."""
    _puede_ver(user)
    where, params = ["1=1"], []
    # LA LISTA ES PARA TODO EL EQUIPO (21-oct), también las que todavía no se envían: lo
    # que cambia es qué ve y qué puede hacer quien la abre (ver `detalle`).
    for col, valor in (("a.id_proyecto", id_proyecto), ("a.auditor", auditor), ("a.estado", estado)):
        if valor:
            where.append(f"{col} = %s")
            params.append(valor)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""SELECT a.id, a.codigo, a.obra, a.id_proyecto, a.auditor, a.sectores, a.pisos, a.ciclos,
                           a.n, a.total_rango, a.estado, a.creada_fecha, a.plazo_fecha, a.inicio_fecha,
                           a.cierre_fecha, a.semilla, a.origen, a.ccs,
                           COUNT(e.id) FILTER (WHERE e.hallazgo IS NOT NULL) AS revisados,
                           COUNT(e.id) FILTER (WHERE e.hallazgo = 'conforme')    AS conforme,
                           COUNT(e.id) FILTER (WHERE e.hallazgo = 'observacion') AS observacion,
                           COUNT(e.id) FILTER (WHERE e.hallazgo = 'hallazgo')    AS hallazgo,
                           COUNT(e.id) FILTER (WHERE e.accion_estado = 'pendiente') AS acciones_abiertas,
                           COALESCE(SUM(e.kg), 0),
                           a.enviada_el, a.enviada_por, a.cerrada_a_mano, a.cerrada_motivo,
                           -- EL AVANCE DE LA RESOLUCIÓN, para verlo sin entrar: de las
                           -- barras con hallazgo, cuántas quedaron resueltas y cuántas se
                           -- desestimaron. Se cuenta con sub-consultas y no con más
                           -- FILTER sobre el JOIN de elementos, porque el grano de esta
                           -- consulta es el ELEMENTO y contar barras ahí las multiplicaría.
                           (SELECT COUNT(*) FROM auditoria_items i
                             JOIN auditoria_elementos e2 ON e2.id = i.elemento_id
                            WHERE e2.auditoria_id = a.id AND i.conforme IS FALSE AND e2.hallazgo = 'hallazgo'),
                           (SELECT COUNT(*) FROM auditoria_items i
                             JOIN auditoria_elementos e2 ON e2.id = i.elemento_id
                            WHERE e2.auditoria_id = a.id AND i.conforme IS FALSE AND e2.hallazgo = 'hallazgo'
                              AND (i.desestimado OR i.verificado = 'ok')),
                           (SELECT COUNT(*) FROM auditoria_items i
                             JOIN auditoria_elementos e2 ON e2.id = i.elemento_id
                            WHERE e2.auditoria_id = a.id AND i.conforme IS FALSE AND e2.hallazgo = 'hallazgo'
                              AND i.desestimado)
                      FROM auditorias a
                      LEFT JOIN auditoria_elementos e ON e.auditoria_id = a.id
                     WHERE {' AND '.join(where)}
                     GROUP BY a.id ORDER BY a.creada_fecha DESC, a.id DESC LIMIT %s""",
                params + [max(1, min(int(limite or 100), 500))])
            filas = [_fila_lista(r) for r in cur.fetchall()]
    return {"auditorias": filas}


def _iso(fecha) -> Optional[str]:
    """La fecha como texto ISO, o None si no hay."""
    return fecha.isoformat() if fecha else None


def _fila_lista(r):
    return {"id": r[0], "codigo": r[1], "obra": r[2], "id_proyecto": r[3], "auditor": r[4],
            "sectores": r[5] or [], "pisos": r[6] or [], "ciclos": r[7] or [],
            "n": r[8], "total_rango": r[9], "estado": r[10],
            "creada": _iso(r[11]),
            "plazo": _iso(r[12]),
            "inicio": _iso(r[13]),
            "cierre": _iso(r[14]),
            "semilla": r[15], "origen": r[16], "ccs": r[17] or [], "revisados": r[18],
            "resultado": {"conforme": r[19], "observacion": r[20], "hallazgo": r[21]},
            "acciones_abiertas": r[22], "kg": float(r[23] or 0),
            # EL ENVÍO. Mientras no esté, la auditoría es un borrador: el auditado no la ve
            # y no puede accionar sobre ella. Las columnas 24-30 son las MISMAS en la lista
            # y en el detalle, a propósito: las dos consultas pasan por acá y si cada una
            # pusiera lo suyo en otra posición, esto leería un campo por otro.
            "enviada": _iso(r[24]),
            "enviada_por": r[25],
            "cerrada_a_mano": bool(r[26]),
            "cerrada_motivo": r[27],
            "barras_malas": r[28] or 0,
            "barras_resueltas": r[29] or 0,
            "barras_desestimadas": r[30] or 0}


@router.get("/auditorias/indicadores")
def indicadores(desde: str = "", hasta: str = "", user=Depends(get_current_user)):
    """LO QUE LA AUDITORÍA DEJA: conformidad por cubicador, por obra, por causa y por mes.
    Sin esto los hallazgos se registran y nadie los suma, que es la forma más común de
    que un sistema de calidad no sirva para nada.

    Sólo cuenta elementos REVISADOS: un elemento pendiente no es ni conforme ni no
    conforme, y meterlo en el denominador bajaría el porcentaje de quien aún no termina.
    La «conformidad» es conformes sobre revisados; una observación no es conformidad."""
    _puede_ver(user)
    cond, params = _filtro_de_fechas(desde, hasta)
    campos = ("COUNT(*) AS revisados,"
              " COUNT(*) FILTER (WHERE e.hallazgo = 'conforme')    AS conforme,"
              " COUNT(*) FILTER (WHERE e.hallazgo = 'observacion') AS observacion,"
              " COUNT(*) FILTER (WHERE e.hallazgo = 'hallazgo')    AS hallazgo,"
              " COALESCE(SUM(e.kg), 0) AS kg")

    def arma(filas, clave):
        salida = []
        for r in filas:
            rev = r[1] or 0
            salida.append({clave: r[0], "revisados": rev, "conforme": r[2], "observacion": r[3],
                           "hallazgo": r[4], "kg": float(r[5] or 0),
                           # `nc` se mantiene con ese nombre: lo lee el front y lo que
                           # cuenta es lo mismo de siempre, lo que abre una acción.
                           "nc": r[4] or 0,
                           "conformidad": round((r[2] or 0) / rev * 100) if rev else None})
        return salida

    with get_conn() as conn:
        with conn.cursor() as cur:
            base = f"FROM auditoria_elementos e JOIN auditorias a ON a.id = e.auditoria_id WHERE {cond}"
            cur.execute(f"SELECT COALESCE(e.cubicado_por,'(sin dato)'), {campos} {base} GROUP BY 1 ORDER BY 2 DESC", params)
            por_cubicador = arma(cur.fetchall(), "cubicador")
            cur.execute(f"SELECT a.obra, {campos} {base} GROUP BY 1 ORDER BY 2 DESC", params)
            por_obra = arma(cur.fetchall(), "obra")
            cur.execute(
                f"""SELECT TO_CHAR(a.creada_fecha, 'YYYY-MM'), {campos} {base} GROUP BY 1 ORDER BY 1""", params)
            por_mes = arma(cur.fetchall(), "mes")
            # EL PARETO SE CUENTA SOBRE BARRAS (8-oct), porque ahí vive la causa desde que
            # la clasifica quien responde. Antes era una línea por ELEMENTO: un eje con tres
            # barras mal por tres razones distintas aportaba una sola, y la razón que
            # quedaba era la que el auditor hubiera elegido para el conjunto.
            #
            # «Sin clasificar» se cuenta y no se esconde: es la medida de cuánto del Pareto
            # todavía no sirve para decidir nada.
            #
            # LA NOTA QUE REQUIERE TRATAMIENTO ES UN HALLAZGO MÁS (12-nov) y su causa se cuenta
            # acá, igual que la de una barra. Esto es el Pareto de AUDITORÍAS: no se cruza con
            # el de los reclamos —el usuario: «esto es un método distinto … mantener eso
            # separado»—; ningún reporte de reclamos lee estas tablas.
            cur.execute(
                f"""SELECT causa, COUNT(*) FROM (
                        SELECT COALESCE(NULLIF(CONCAT_WS(' · ', i.causa, i.causa_texto), ''),
                                        '(sin clasificar)') AS causa
                          FROM auditoria_items i
                          JOIN auditoria_elementos e ON e.id = i.elemento_id
                          JOIN auditorias a ON a.id = e.auditoria_id
                         WHERE {cond} AND i.conforme IS FALSE
                        UNION ALL
                        SELECT COALESCE(NULLIF(CONCAT_WS(' · ', e.causa, e.causa_texto), ''),
                                        '(sin clasificar)')
                          FROM auditoria_elementos e
                          JOIN auditorias a ON a.id = e.auditoria_id
                         WHERE {cond} AND {SQL_NOTA_SE_TRATA}) t
                     GROUP BY 1 ORDER BY 2 DESC""", params + params)
            # `kg` se mantiene en cero y no se quita: lo lee el front y los kilos son del
            # elemento, no de la barra — repartirlos sería inventar un número.
            causas = [{"causa": r[0], "n": r[1], "kg": 0.0} for r in cur.fetchall()]
            cur.execute(f"SELECT 'total', {campos} {base}", params)
            total = (arma(cur.fetchall(), "x") or [{}])[0]
            cur.execute(
                f"""SELECT COUNT(*) FILTER (WHERE e.accion_estado = 'pendiente'),
                           COUNT(*) FILTER (WHERE e.accion_estado = 'corregida'),
                           COUNT(*) FILTER (WHERE e.accion_estado = 'verificada') {base}""", params)
            p, c, v = cur.fetchone()
            cur.execute(
                """SELECT COUNT(*), COUNT(*) FILTER (WHERE estado = 'cerrada') FROM auditorias a
                    WHERE (%s = '' OR a.creada_fecha >= %s::date) AND (%s = '' OR a.creada_fecha <= %s::date)""",
                (desde, desde or None, hasta, hasta or None))
            n_aud, n_cerradas = cur.fetchone()
            # CUÁNTO SE HA MIRADO, EN CUENTAS Y NO EN PORCENTAJES (20-oct). El usuario sacó
            # el «% de conformidad»: lo que quiere ver es cuántas auditorías, cuántos
            # hallazgos, sobre cuántas obras y cuántos cubicadores, y cuánto queda sin
            # corregir. Las obras y los cubicadores se cuentan sobre lo REVISADO, igual que
            # el resto: una auditoría creada y sin mirar todavía no auditó a nadie.
            cur.execute(
                f"""SELECT COUNT(DISTINCT a.id_proyecto),
                           COUNT(DISTINCT NULLIF(TRIM(COALESCE(e.cubicado_por, '')), '')) {base}""",
                params)
            obras_aud, cubs_aud = cur.fetchone()
    _poner_pct_de_hallazgos(total)
    return {"desde": desde, "hasta": hasta, "total": total,
            "auditorias": n_aud, "cerradas": n_cerradas,
            "obras_auditadas": obras_aud or 0, "cubicadores_auditados": cubs_aud or 0,
            "acciones": {"pendiente": p, "corregida": c, "verificada": v},
            "por_cubicador": por_cubicador, "por_obra": por_obra, "por_mes": por_mes,
            "causas": causas}


def _filtro_de_fechas(desde: str, hasta: str) -> tuple:
    """El WHERE de los indicadores (sólo elementos revisados) y sus parámetros."""
    where, params = ["e.hallazgo IS NOT NULL"], []
    if desde:
        where.append("a.creada_fecha >= %s")
        params.append(desde)
    if hasta:
        where.append("a.creada_fecha <= %s")
        params.append(hasta)
    return " AND ".join(where), params


def _poner_pct_de_hallazgos(total: dict) -> None:
    """EL % DE HALLAZGOS SOBRE LO AUDITADO, que es el único porcentaje que el usuario quiso
    dejar: «5 de 30». Tiene un denominador que se entiende —los elementos que se
    miraron— y no se mueve solo, que era el problema de los de cobertura."""
    rev = total.get("revisados") or 0
    total["pct_hallazgos"] = round((total.get("hallazgo") or 0) / rev * 100) if rev else None


@router.get("/auditorias/cobertura")
def cobertura(id_proyecto: str, origen: str = "armahub", user=Depends(get_current_user)):
    """CUÁNTO DE LA OBRA SE HA AUDITADO, y qué falta. Lista TODO y marca lo auditado.

    Es la pregunta que no responde una auditoría suelta: «¿qué parte de esta obra ya se
    miró?». Sin esto se puede auditar tres veces el mismo sector y nunca el resto.

    Las dos fuentes no se miden igual, y decirlo importa:
      · ArmaHub: la unidad es el ELEMENTO (sector·piso·ciclo·eje) y se conocen todos,
        así que el porcentaje es exacto.
      · aSa: los elementos sólo se conocen pidiéndolos código a código, y eso tarda
        segundos por código. Así que la unidad es el CÓDIGO DE CONTROL: se informa
        cuántos tienen al menos un elemento auditado. Es más grueso, y se dice."""
    _puede_ver(user)
    if origen not in ORIGENES:
        raise HTTPException(status_code=422, detail="Origen no válido.")
    with get_conn() as conn:
        with conn.cursor() as cur:
            auditados = _auditados_de_la_obra(cur, id_proyecto)
            if origen == "asa":
                filas = _filas_de_cobertura_asa(cur, id_proyecto, auditados)
                unidad = "código de control"
            else:
                filas = _filas_de_cobertura_armahub(cur, id_proyecto, auditados)
                unidad = "elemento"
    return {"id_proyecto": id_proyecto, "origen": origen, "unidad": unidad,
            **_totales_de_cobertura(filas), "filas": filas}


def _auditados_de_la_obra(cur, id_proyecto: str) -> dict:
    """Lo que ya salió en alguna auditoría de la obra, por su clave."""
    cur.execute(
        """SELECT COALESCE(e.cc,''), e.sector, e.piso, e.ciclo, e.eje, e.hallazgo,
                  a.codigo, e.nombre
             FROM auditoria_elementos e JOIN auditorias a ON a.id = e.auditoria_id
            WHERE a.id_proyecto = %s""", (id_proyecto,))
    return {(r[0], r[1], r[2], r[3], r[4]): {"hallazgo": r[5], "auditoria": r[6],
                                             "nombre": r[7]} for r in cur.fetchall()}


def _fila_de_cobertura_asa(r, por_cc: dict) -> dict:
    vistos = por_cc.get(r[0], [])
    return {"clave": r[0], "nombre": r[1] or r[0], "kg": float(r[2] or 0),
            "estado": r[3], "quien": r[4], "auditados": len(vistos),
            # Despachado = ya no se puede auditar. Entra al total de
            # la obra pero no al denominador de lo auditable.
            "auditable": r[3] != ESTADO_DESPACHADO,
            "hallazgos": [v["hallazgo"] for v in vistos if v["hallazgo"]],
            "auditorias": sorted({v["auditoria"] for v in vistos})}


def _filas_de_cobertura_asa(cur, id_proyecto: str, auditados: dict) -> list:
    cur.execute(
        """SELECT control_code, COALESCE(descr,''), kg, COALESCE(estado,''),
                  COALESCE(detail_person,'')
             FROM asa_pedidos
            WHERE asa_job_id = %s AND COALESCE(estado,'') <> %s AND job_name !~* %s AND asa_job_id NOT IN (SELECT asa_job_id FROM asa_obras WHERE excluida)
            ORDER BY order_date DESC NULLS LAST, control_code""",
        (id_proyecto, ESTADO_NUNCA, PATRON_OBRAS_FUERA))
    por_cc: dict = {}
    for clave, info in auditados.items():
        por_cc.setdefault(clave[0], []).append(info)
    return [_fila_de_cobertura_asa(r, por_cc) for r in cur.fetchall()]


def _partes_de_clave(r) -> list:
    """sector, piso, ciclo y eje de una fila de barras, sin nulos."""
    return [r[0] or "", r[1] or "", r[2] or "", r[3] or ""]


def _fila_de_cobertura_armahub(r, auditados: dict) -> dict:
    partes = _partes_de_clave(r)
    info = auditados.get(("",) + tuple(partes))
    return {"clave": "|".join(partes),
            "nombre": _nombre_de_elemento_de_barras(r), "kg": float(r[6] or 0), "estado": "",
            "quien": r[7], "barras": r[5],
            "auditados": 1 if info else 0, "auditable": True,
            "hallazgos": [info["hallazgo"]] if info and info["hallazgo"] else [],
            "auditorias": [info["auditoria"]] if info else []}


def _filas_de_cobertura_armahub(cur, id_proyecto: str, auditados: dict) -> list:
    cur.execute(
        f"""SELECT sector, piso, ciclo, eje, MAX(INITCAP(estructura)), COUNT(*),
                   COALESCE(SUM(peso_total),0),
                   STRING_AGG(DISTINCT COALESCE(creado_por, editado_por, '?'), ', ')
              FROM barras WHERE id_proyecto = %s
             GROUP BY 1,2,3,4 ORDER BY 1,2,3,4""", (id_proyecto,))
    return [_fila_de_cobertura_armahub(r, auditados) for r in cur.fetchall()]


def _totales_de_cobertura(filas: list) -> dict:
    """DOS DENOMINADORES, y la diferencia importa: lo despachado ya no se puede auditar,
    así que medir contra el total de la obra castiga por algo que nadie puede hacer. Se
    informan los dos: contra lo auditable (lo exigible) y contra el total (el panorama)."""
    total = len(filas)
    auditables = [f for f in filas if f["auditable"]]
    con = sum(1 for f in filas if f["auditados"])
    kg_total = sum(f["kg"] for f in filas)
    kg_aud = sum(f["kg"] for f in auditables)
    kg_con = sum(f["kg"] for f in filas if f["auditados"])
    return {"total": total, "auditable": len(auditables), "auditados": con,
            "pct": round(con / len(auditables) * 100) if auditables else 0,
            "pct_total": round(con / total * 100) if total else 0,
            "kg": kg_total, "kg_auditable": kg_aud, "kg_auditados": kg_con,
            "pct_kg": round(kg_con / kg_aud * 100) if kg_aud else 0}


def _leer_cabecera_detalle(cur, auditoria_id: int) -> dict:
    """La fila de la auditoría (con sus cuentas) armada como la lista, más lo propio del detalle."""
    cur.execute(
        """SELECT a.id, a.codigo, a.obra, a.id_proyecto, a.auditor, a.sectores, a.pisos, a.ciclos,
                  a.n, a.total_rango, a.estado, a.creada_fecha, a.plazo_fecha, a.inicio_fecha,
                  a.cierre_fecha, a.semilla, a.origen, a.ccs,
                  COUNT(e.id) FILTER (WHERE e.hallazgo IS NOT NULL),
                  COUNT(e.id) FILTER (WHERE e.hallazgo = 'conforme'),
                  COUNT(e.id) FILTER (WHERE e.hallazgo = 'observacion'),
                  COUNT(e.id) FILTER (WHERE e.hallazgo = 'hallazgo'),
                  COUNT(e.id) FILTER (WHERE e.accion_estado = 'pendiente'),
                  COALESCE(SUM(e.kg), 0),
                  -- 24-30: lo mismo que la lista y en el mismo orden, porque las
                  -- dos filas las arma `_fila_lista`. Lo propio del detalle va
                  -- DESPUÉS, no en el medio.
                  a.enviada_el, a.enviada_por, a.cerrada_a_mano, a.cerrada_motivo,
                  (SELECT COUNT(*) FROM auditoria_items i
                    JOIN auditoria_elementos e2 ON e2.id = i.elemento_id
                   WHERE e2.auditoria_id = a.id AND i.conforme IS FALSE AND e2.hallazgo = 'hallazgo'),
                  (SELECT COUNT(*) FROM auditoria_items i
                    JOIN auditoria_elementos e2 ON e2.id = i.elemento_id
                   WHERE e2.auditoria_id = a.id AND i.conforme IS FALSE AND e2.hallazgo = 'hallazgo'
                     AND (i.desestimado OR i.verificado = 'ok')),
                  (SELECT COUNT(*) FROM auditoria_items i
                    JOIN auditoria_elementos e2 ON e2.id = i.elemento_id
                   WHERE e2.auditoria_id = a.id AND i.conforme IS FALSE AND e2.hallazgo = 'hallazgo'
                     AND i.desestimado),
                  a.notas, a.creada_por, a.cerrada_por,
                  -- 34-35: lo que aSa dijo al cerrar y quién cerró, para la
                  -- pantalla de la auditoría cerrada.
                  a.cierre_chequeo, a.cierre_tipo
             FROM auditorias a
             LEFT JOIN auditoria_elementos e ON e.auditoria_id = a.id
            WHERE a.id = %s GROUP BY a.id""", (auditoria_id,))
    r = cur.fetchone()
    if not r:
        raise HTTPException(status_code=404, detail="Auditoría no encontrada.")
    aud = _fila_lista(r)
    aud["notas"] = r[31]
    aud["creada_por"] = r[32]
    aud["cerrada_por"] = r[33]
    aud["cierre_chequeo"] = r[34]
    aud["cierre_tipo"] = r[35]
    return aud


def _elemento_de_fila(e, auditor_alias: set) -> dict:
    """Un elemento de la muestra, tal como lo ve el detalle."""
    return {"id": e[0], "cc": e[19], "sector": e[1], "piso": e[2], "ciclo": e[3], "eje": e[4], "nombre": e[5],
            "estructura": e[6], "barras": e[7], "kg": float(e[8] or 0), "cubicado_por": e[9],
            "tipo": SECTORES.get(e[1] or "", e[1]),
            "hallazgo": e[10], "texto": e[11], "causa": e[12],
            "revisado_por": e[13], "revisado_el": _iso(e[14]),
            "accion_estado": e[15], "accion_por": e[16],
            "accion_el": _iso(e[17]), "accion_nota": e[18],
            "items": e[20], "items_malos": e[21],
            # La referencia en aSa (con ella se piden las barras) viaja aparte del
            # `eje`, que es la etiqueta y el auditor puede corregir.
            "ref_origen": e[22], "ubicado_por": e[23],
            "ubicado_el": _iso(e[24]),
            # El código de control y su descripción son columnas, no parte del nombre.
            "descr_cc": e[25],
            "causa_categoria": e[26], "causa_texto": e[27],
            "estado_cc": e[28],
            "despacho_cc": _iso(e[29]),
            "despachado": (e[28] or "") == ESTADO_DESPACHADO,
            # EN FABRICACIÓN: lo urgente. Un código Processed con una barra mal es el
            # único caso del módulo que no puede esperar al flujo.
            "fabricando": (e[28] or "") == ESTADO_FABRICANDO,
            # La gravedad del hallazgo, calculada: no se le pregunta a nadie.
            "gravedad": gravedad_de(e[10], e[28]),
            "gravedad_txt": GRAVEDAD.get(gravedad_de(e[10], e[28]) or "", ""),
            # INDEPENDENCIA: no se bloquea, se avisa. Bloquear sería inútil en una
            # obra que cubicó una sola persona; lo que importa es que se vea.
            "conflicto": (e[9] or "").strip() in auditor_alias,
            "accion_cc_nuevo": e[30],
            "nota_trato": e[31], "nota_estado": e[32]}


def _leer_elementos_detalle(cur, auditoria_id: int, auditor_alias: set) -> list:
    cur.execute(
        """SELECT e.id, e.sector, e.piso, e.ciclo, e.eje, e.nombre, e.estructura, e.barras,
                  e.kg, e.cubicado_por, e.hallazgo, e.texto, e.causa, e.revisado_por,
                  e.revisado_el, e.accion_estado, e.accion_por, e.accion_el, e.accion_nota, e.cc,
                  (SELECT COUNT(*) FROM auditoria_items i WHERE i.elemento_id = e.id),
                  (SELECT COUNT(*) FROM auditoria_items i
                    WHERE i.elemento_id = e.id AND i.conforme IS FALSE),
                  e.ref_origen, e.ubicado_por, e.ubicado_el, e.descr_cc,
                  -- De dónde salió la causa, para que el RCA del comentario de
                  -- elemento abra la matriz con lo elegido ya marcado.
                  e.causa_categoria, e.causa_texto,
                  -- EL ESTADO DEL CÓDIGO, HOY. La muestra se sortea entre los que
                  -- NO están despachados, pero el estado cambia después: un
                  -- código Open el lunes sale el jueves y la auditoría ya estaba
                  -- creada. Auditar algo despachado llega tarde —lo que vale es
                  -- revisar antes de que salga— así que el auditor tiene que
                  -- verlo en la lista, no descubrirlo al abrir el elemento.
                  p.estado, p.proj_ship_date,
                  -- 30: dónde quedó resuelto el comentario, si fue en otro código.
                  e.accion_cc_nuevo,
                  -- 31-32: la nota del elemento, comentario o tratamiento (12-nov).
                  e.nota_trato, e.nota_estado
             FROM auditoria_elementos e
             LEFT JOIN asa_pedidos p ON p.control_code = e.cc
            WHERE e.auditoria_id = %s ORDER BY e.id""", (auditoria_id,))
    return [_elemento_de_fila(fila, auditor_alias) for fila in cur.fetchall()]


def _barra_mala_de_fila(fila_b) -> tuple:
    """(id del elemento, la barra no conforme como la ve el detalle)."""
    (eid, ref, marca, obs, corr, ca, ca_txt, esp, ver,
     des, des_mot, des_por, tipo_c, cc_n, item_n, nota_c,
     item_id_b, objec, ca_cat, corr_por, ca_por, des_tipo,
     orig, vdato, des_el, corr_el) = fila_b
    return eid, {"ref": ref, "marca": marca, "observacion": obs,
                 "corregido": bool(corr), "causa": ca, "causa_texto": ca_txt,
                 "esperado": esp or {}, "verificado": ver,
                 "desestimado": bool(des), "desestimado_motivo": des_mot,
                 "desestimado_por": des_por, "tipo_correccion": tipo_c,
                 "cc_nuevo": cc_n, "item_nuevo": item_n, "nota_correccion": nota_c,
                 # El id de la barra viaja para que el auditor pueda objetar su
                 # descarte desde la tabla de lo que salió de la auditoría.
                 "item_id": item_id_b, "objecion": objec,
                 # La categoría viaja para que el modal del Ishikawa abra con la
                 # causa ya elegida marcada, en vez de en blanco.
                 "causa_categoria": ca_cat, "corregido_por": corr_por, "causa_por": ca_por,
                 "desestimado_tipo": des_tipo,
                 "original": orig or {},
                 "verificado_porque": (vdato or {}).get("porque") if vdato else None,
                 # Qué cambió, con sus números: la fila lo dice bajo «Editada en aSa».
                 "verificado_cambios": cambios_en_asa(orig, (vdato or {}).get("real"))
                                       if ver == "ok" else [],
                 "desestimado_el": _iso(des_el),
                 "corregido_el": _iso(corr_el)}


def _leer_barras_malas(cur, auditoria_id: int) -> dict:
    """LO QUE SE ENCONTRÓ EN CADA BARRA, por su nombre. Va aparte de `texto` —la
    observación del elemento entero— porque son dos cosas distintas y mezclarlas dejaba el
    informe ilegible. Sólo las no conformes: las conformes no tienen nada que contar."""
    cur.execute(
        """SELECT i.elemento_id, i.ref, i.marca, i.observacion, i.corregido,
                  i.causa, i.causa_texto, i.esperado, i.verificado,
                  i.desestimado, i.desestimado_motivo, i.desestimado_por,
                  i.tipo_correccion, i.cc_nuevo, i.item_nuevo, i.nota_correccion,
                  i.id, i.objecion, i.causa_categoria, i.corregido_por, i.causa_por,
                  i.desestimado_tipo,
                  -- LA FOTO DE LA BARRA AL AUDITARLA y lo que dijo aSa al comparar:
                  -- la tabla muestra marca, figura, lados y ángulos como la
                  -- revisión de barras, y al lado si la barra se editó en aSa.
                  i.dato_original, i.verificado_dato, i.desestimado_el, i.corregido_el
             FROM auditoria_items i
             JOIN auditoria_elementos e ON e.id = i.elemento_id
            WHERE e.auditoria_id = %s AND i.conforme IS FALSE
            ORDER BY i.elemento_id, i.ref""", (auditoria_id,))
    por_elemento = {}
    for fila_b in cur.fetchall():
        eid, barra = _barra_mala_de_fila(fila_b)
        por_elemento.setdefault(eid, []).append(barra)
    return por_elemento


def _ve_los_hallazgos(user: dict, aud: dict) -> bool:
    """ANTES DEL ENVÍO, LOS HALLAZGOS SON DEL AUDITOR (21-oct). Quien no audita puede
    abrirla —la lista es para todo el equipo— y ve el encabezado y las cuentas, pero no las
    barras ni los comentarios: están a medio revisar y el auditado «debe ver sólo lo de
    abajo una vez enviada». Se los entrega el envío."""
    _yo = user.get("email", "?")
    return bool(aud.get("enviada") or user.get("role") in ROLES_ADMINISTRAN
                or _yo == aud.get("auditor") or _yo == aud.get("creada_por"))


def _marca_como_mio(e: dict, mios: set, soy_admin: bool) -> bool:
    quien = (e.get("cubicado_por") or "").strip()
    return bool(soy_admin or (quien in mios and quien))


def _es_ajeno(cur, logins_de: dict, actor, dueno) -> bool:
    """QUIÉN LO RESOLVIÓ EN LUGAR DEL DUEÑO, para que la fila lo diga. El dueño es un login
    de aSa y quien actuó es un correo: se cruzan con `alias_cubicador`, una vez por persona
    que actuó, no por barra."""
    d = (dueno or "").strip()
    if not actor or not d:
        return False
    if actor not in logins_de:
        logins_de[actor] = set(alias_cubicador(cur, actor))
    return d not in logins_de[actor]


def _anotar_quien_resolvio(cur, e: dict, logins_de: dict) -> None:
    for b in e["barras_malas"]:
        actor = b.get("corregido_por") or b.get("desestimado_por") or b.get("causa_por")
        b["resuelto_por_otro"] = actor if _es_ajeno(cur, logins_de, actor, e.get("cubicado_por")) else None
    e["resuelto_por_otro"] = (e.get("accion_por")
                              if e["nota_tratamiento"]
                              and _es_ajeno(cur, logins_de, e.get("accion_por"), e.get("cubicado_por"))
                              else None)


def _anotar_elemento_detalle(cur, e: dict, aud: dict, ctx: dict) -> bool:
    """Lo que el backend le dice al front de cada elemento: sus barras malas (si se pueden
    ver), si es mío, si el veredicto no es del auditor y quién resolvió. Devuelve si tiene
    algo que hacer para quien pregunta (`tengo_barras`)."""
    ve_hallazgos, soy_admin = ctx["ve_hallazgos"], ctx["soy_admin"]
    por_elemento, admins = ctx["por_elemento"], ctx["admins"]
    e["barras_malas"] = por_elemento.get(e["id"], []) if ve_hallazgos else []
    if not ve_hallazgos:
        e["texto"] = None
    e["mio"] = _marca_como_mio(e, ctx["mios"], soy_admin)
    # UN VEREDICTO QUE NO ES DEL AUDITOR SE VE (15-oct). El 11-oct el auditado de
    # Zañartu guardó cuatro elementos como «conforme» desde el formulario del
    # auditor y nadie lo notó hasta que la auditoría se cerró «sin hallazgos».
    # El backend ya no lo deja (b3f108a) y la migración 153 anuló lo escrito;
    # esto es para que, si alguna vez vuelve a pasar por el camino que sea, no
    # pase en silencio.
    rp = e.get("revisado_por")
    e["revisado_por_ajeno"] = bool(rp and rp != aud.get("auditor") and rp not in admins)
    # LA NOTA QUE REQUIERE TRATAMIENTO (12-nov; antes «comentario suelto»,
    # 15-oct). Lo que no es de ninguna barra —«falta trabas de muro»: la barra
    # que falta no está— el auditor lo escribe en la nota del elemento, y elige
    # si es un comentario o si requiere tratamiento. Si lo requiere, es una
    # línea más del trabajo del auditado, tenga o no barras marcadas el
    # elemento. Lo dice el backend y no el front, igual que el resto de
    # quién-puede-qué.
    e["nota_tratamiento"] = nota_se_trata(e)
    _anotar_quien_resolvio(cur, e, ctx["logins_de"])
    return bool((e["barras_malas"] or e["nota_tratamiento"]) and (e["mio"] or soy_admin))


def _poner_permisos_del_detalle(cur, user: dict, aud: dict) -> tuple:
    """QUIÉN PUEDE QUÉ, DICHO POR EL BACKEND. El front no puede deducirlo: saber si una barra
    es «mía» exige comparar el login de aSa de quien cubicó con mi correo, y esa equivalencia
    la resuelve `alias_cubicador` acá. Deducirla en el navegador es tener la regla escrita
    dos veces, y la copia se queda atrás. Devuelve (si soy administración, mis nombres)."""
    mios = set(alias_cubicador(cur, user.get("email", "?")))
    soy_admin = user.get("role") in ROLES_ADMINISTRAN
    soy_auditor = user.get("email", "?") == aud.get("auditor") or soy_admin
    aud["soy_auditor"] = soy_auditor
    # Editar lo que marcó el auditor: sólo él, y sólo mientras no la haya enviado.
    # La fecha de envío viaja como `enviada` (la arma `_fila_lista`), no como
    # `enviada_el`: con el nombre equivocado esto daba True sobre una auditoría ya
    # enviada, la pantalla abría el formulario y el guardado moría en un 409.
    aud["puedo_editar"] = bool(soy_auditor and not aud.get("enviada"))
    # CUALQUIER CUBICADOR PUEDE RESOLVER (21-oct); al dueño le llega aviso. Sólo
    # el cliente externo queda fuera, que no resuelve nada de nadie.
    # ...PERO NO EL AUDITOR SOBRE LO QUE ÉL MISMO MARCÓ (28-oct): sería juez y parte.
    # Él ve el Resumen como lo va resolviendo el auditado y conserva su réplica —«No
    # lo acepto»— sobre un descarte. Administración sí puede, porque ya era auditor.
    aud["puedo_actuar"] = (user.get("role") != "cliente"
                           and (soy_admin or user.get("email", "?") != aud.get("auditor")))
    aud["motivos"] = MOTIVOS_NO_APLICA_AUD
    return soy_admin, mios


def _pendientes_del_detalle(aud: dict) -> tuple:
    """(barras con acción, las pendientes, notas a tratar, las pendientes). SÓLO LO QUE ABRE
    ACCIÓN (3-nov): una barra no conforme en un elemento marcado observación no es trabajo
    del auditado ni sale en el panel. Contarla acá dejaba un «quedan N» imposible de bajar
    y la auditoría no cerraba."""
    todas = [b for e in aud["elementos"] if e.get("accion_estado") for b in e["barras_malas"]]
    pendientes = [b for b in todas if not b["corregido"] and not b["desestimado"]]
    # Las notas que requieren tratamiento cuentan igual que una barra: son trabajo
    # del auditado y, si quedan pendientes, la auditoría no está resuelta.
    notas = [e for e in aud["elementos"] if e.get("nota_tratamiento")]
    notas_pend = [e for e in notas if (e.get("nota_estado") or "pendiente") == "pendiente"]
    return todas, pendientes, notas, notas_pend


def _poner_cierre_del_detalle(aud: dict, tengo_barras: bool) -> None:
    """PUEDO CERRAR: lo dice el backend con la misma regla que valida el endpoint, para que
    el botón no ofrezca algo que va a dar 400. Cierra quien respondió, y sólo cuando no
    queda ninguna barra pendiente."""
    todas, pendientes, notas, notas_pend = _pendientes_del_detalle(aud)
    aud["barras_pendientes"] = len(pendientes) + len(notas_pend)
    aud["puedo_cerrar"] = bool(aud.get("enviada") and aud.get("estado") != "cerrada"
                               and (todas or notas)
                               and not pendientes and not notas_pend and tengo_barras)


def _poner_resumen_del_detalle(aud: dict) -> None:
    """TRES CUENTAS EN VEZ DE LA COBERTURA (20-oct). Acá iba «cobertura de la obra», con
    porcentajes sobre dos denominadores que se movían solos —lo auditable cambia cada vez
    que un código se despacha— y que el usuario no podía interpretar: «están un poco
    raros los indicadores y no se entiende sobre qué se están tomando los porcentajes…
    mejor mostrar cantidad de elementos auditados, cantidad de ítems auditados, cantidad
    de hallazgos». Las tres salen de lo que el detalle ya tiene en la mano: ni una
    consulta más, y se fue la que pedía la obra entera código a código."""
    elementos = aud.get("elementos") or []
    con_veredicto = [e for e in elementos if e.get("hallazgo")]
    aud["resumen"] = {
        "elementos_auditados": len(con_veredicto),
        "elementos": len(elementos),
        "items_auditados": sum(int(e.get("items") or 0) for e in elementos),
        # Un hallazgo es una barra marcada; la nota que requiere tratamiento cuenta como
        # uno, porque es una cosa que hay que resolver igual que una barra. El comentario
        # del auditor no: nadie lo responde.
        "hallazgos": sum(int(e.get("items_malos") or 0) for e in elementos)
                     + len([e for e in elementos if e.get("nota_tratamiento")]),
    }


@router.get("/auditorias/{auditoria_id}")
def detalle(auditoria_id: int, user=Depends(get_current_user)):
    """La auditoría con su muestra, elemento por elemento y con su hallazgo."""
    _puede_ver(user)
    with get_conn() as conn:
        with conn.cursor() as cur:
            aud = _leer_cabecera_detalle(cur, auditoria_id)
            ve_hallazgos = _ve_los_hallazgos(user, aud)
            # INDEPENDENCIA (4-nov): el auditor es un correo y quien cubicó es un login de
            # aSa; compararlos directo nunca daba conflicto. Se pasa por los alias.
            auditor_alias = set(alias_cubicador(cur, aud.get("auditor") or ""))
            aud["elementos"] = _leer_elementos_detalle(cur, auditoria_id, auditor_alias)
            por_elemento = _leer_barras_malas(cur, auditoria_id)
            soy_admin, mios = _poner_permisos_del_detalle(cur, user, aud)
            cur.execute("SELECT email FROM users WHERE role IN ('admin', 'admin_calidad')")
            ctx = {"ve_hallazgos": ve_hallazgos, "soy_admin": soy_admin, "mios": mios,
                   "por_elemento": por_elemento,
                   "admins": {r[0] for r in cur.fetchall()}, "logins_de": {}}
            tengo_barras = False
            for e in aud["elementos"]:
                if _anotar_elemento_detalle(cur, e, aud, ctx):
                    tengo_barras = True
            _poner_cierre_del_detalle(aud, tengo_barras)
    _poner_resumen_del_detalle(aud)
    return aud


class HallazgoBody(BaseModel):
    hallazgo: str
    texto: Optional[str] = None
    # Sin causa, igual que `RevisionBody`: el auditor declara QUÉ está mal y el POR QUÉ lo
    # clasifica el auditado, por barra. Esta puerta es la vieja —el elemento entero de un
    # golpe, sin pasar por las barras— y se deja porque alguna auditoría se registró así.


@router.put("/auditorias/{auditoria_id}/elementos/{elemento_id}")
def registrar_hallazgo(auditoria_id: int, elemento_id: int, body: HallazgoBody,
                       request: Request, user=Depends(get_current_user)):
    """Registra el hallazgo de UN elemento. Si no es conforme exige decir qué se encontró
    —un hallazgo sin texto no sirve de evidencia— y abre la acción para quien cubicó.
    Después recalcula el estado y las fechas de la auditoría: nadie las escribe."""
    _puede_auditar(user)
    email = user.get("email", "?")
    texto = _texto_del_hallazgo(body)
    es_nc = body.hallazgo in ("hallazgo",)
    with get_conn() as conn:
        with conn.cursor() as cur:
            _solo_antes_de_enviar(cur, auditoria_id, user)
            cur.execute(
                """SELECT e.nombre, e.cubicado_por, e.accion_estado, a.codigo, a.obra, a.n
                     FROM auditoria_elementos e JOIN auditorias a ON a.id = e.auditoria_id
                    WHERE e.id = %s AND e.auditoria_id = %s""", (elemento_id, auditoria_id))
            el = cur.fetchone()
            if not el:
                raise HTTPException(status_code=404, detail="Ese elemento no es de esta auditoría.")
            nombre, cubico, accion_previa, codigo, obra, _n = el
            # La acción nace con la NC y se va si el hallazgo deja de serlo. Lo ya
            # verificado no se pisa: sería borrar el trabajo del cubicador.
            accion = None
            if es_nc:
                accion = accion_previa if accion_previa in ("corregida", "verificada") else "pendiente"
            cur.execute(
                """UPDATE auditoria_elementos
                      SET hallazgo = %s, texto = %s, revisado_por = %s, revisado_el = now(),
                          accion_estado = %s
                    WHERE id = %s""",
                (body.hallazgo, texto or None, email, accion, elemento_id))
            cerro = _recalcular(cur, auditoria_id)
            audit(email, "auditoria_hallazgo", f"{codigo} · {nombre}: {body.hallazgo}", "auditoria", str(auditoria_id))
    # La acción le llega a quien cubicó. Fuera de la transacción: que falle el aviso no
    # puede deshacer el hallazgo.
    if es_nc and cubico and accion_previa != "verificada":
        _avisar(cubico, f"Auditoría {codigo} · {obra}: {_NOMBRE[body.hallazgo]} en {nombre}. {texto[:120]}")
    aud = detalle(auditoria_id, user)
    # EL RESULTADO, al cerrar: el último hallazgo es el que cierra la auditoría, y es el
    # único momento en que hay algo que contarle a los tres.
    if cerro:
        aud["correo_cierre"] = _avisar_auditoria_cerrada(aud, request)
    return aud


def _texto_del_hallazgo(body: HallazgoBody) -> str:
    """Valida el hallazgo declarado y devuelve su texto. Si no es conforme exige decir qué
    se encontró: un hallazgo sin texto no sirve de evidencia."""
    if body.hallazgo not in HALLAZGOS:
        raise HTTPException(status_code=422, detail="Hallazgo no válido: " + " / ".join(HALLAZGOS))
    texto = (body.texto or "").strip()
    if body.hallazgo != "conforme" and not texto:
        raise HTTPException(status_code=400, detail="Di qué encontraste: un hallazgo sin texto no es evidencia.")
    return texto


_NOMBRE = {"conforme": "Conforme", "observacion": "Observación", "hallazgo": "Hallazgo"}


def _lo_de_una_barra(b: dict) -> str:
    """«ref: observación» de una barra, o vacío si no escribieron nada."""
    obs = (b.get("observacion") or "").strip()
    return "%s: %s" % (b.get("ref") or b.get("marca") or "barra", obs) if obs else ""


def que_se_encontro(elemento, tope: int = 0) -> str:
    """Lo que se encontró en un elemento, en una línea: primero la observación general, si
    el auditor escribió una, y después lo de cada barra con el nombre de la barra adelante.

    Esto se arma AL ESCRIBIR y no al guardar (8-oct). Antes la concatenación se guardaba en
    `texto` y pisaba el campo de la observación general, así que en el informe no se podía
    saber si una frase era del elemento o de una barra. Función pura."""
    partes = [(elemento.get("texto") or "").strip()]
    partes += [_lo_de_una_barra(b) for b in (elemento.get("barras_malas") or [])]
    txt = " · ".join(p for p in partes if p)
    return (txt[:tope - 1] + "…") if (tope and len(txt) > tope) else txt

# LA GRAVEDAD NO SE OPINA, SE MIRA. Un hallazgo atajado antes de que el código saliera no
# es lo mismo que uno que llegó a la obra: el primero se corrige y no le cuesta nada a
# nadie; el segundo obliga a refabricar y ÉSE es el que después pesa en los indicadores.
# El dato que lo decide —el estado del código en aSa— ya está en el espejo.
GRAVEDAD = {
    "antes": "Detectado antes del despacho",
    "despachado": "Detectado después del despacho",
    "sin_dato": "Sin estado del código",
}


def gravedad_de(hallazgo: Optional[str], estado_cc: Optional[str]) -> Optional[str]:
    """La gravedad de un hallazgo, calculada. None cuando no hay hallazgo que graduar.
    Función pura, para poder probarla."""
    if hallazgo != HALLAZGO_ABRE_ACCION:
        return None
    if not estado_cc:
        return "sin_dato"
    return "despachado" if estado_cc == ESTADO_DESPACHADO else "antes"

# Cuánto se acepta escribir en cada campo de ubicación. Son etiquetas de plano («P3»,
# «Ciclo 2», «Eje K2»), no descripciones.
LARGO_UBICACION = 40


class UbicacionBody(BaseModel):
    sector: Optional[str] = None
    piso: Optional[str] = None
    ciclo: Optional[str] = None
    eje: Optional[str] = None


@router.put("/auditorias/{auditoria_id}/elementos/{elemento_id}/ubicacion")
def ubicar_elemento(auditoria_id: int, elemento_id: int, body: UbicacionBody,
                    user=Depends(get_current_user)):
    """DÓNDE ESTÁ EL ELEMENTO, cuando el sistema no lo puede saber.

    QUÉ SE PUEDE SACAR SOLO Y QUÉ NO:

      · En ArmaHub los cuatro campos SON la clave con la que se buscan las barras del
        elemento, y vienen de la cubicación. Acá no se tocan: cambiarlos dejaría la
        auditoría apuntando a un elemento que no existe. Si están mal, se arreglan en la
        cubicación, que es donde el error importa de verdad.
      · En aSa el único que existe es el `ElementID` —en muros ES el eje, con la misma
        nomenclatura de ArmaHub—. El piso y el ciclo no están en ningún campo, y sacarlos
        del texto del nombre del código de control sería adivinar. Así que llegan vacíos y
        los escribe el auditor, que tiene el plano delante.

    El `eje` se puede corregir (aSa dice «01» y en el plano es «Eje A»), y eso no rompe
    nada porque la referencia con la que se le piden las barras a aSa vive aparte, en
    `ref_origen`, y no se toca nunca.
    """
    _puede_auditar(user)
    email = user.get("email", "?")
    campos = _campos_de_ubicacion(body)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT a.origen, a.codigo, e.nombre, e.ref_origen, e.eje
                     FROM auditoria_elementos e JOIN auditorias a ON a.id = e.auditoria_id
                    WHERE e.id = %s AND e.auditoria_id = %s""", (elemento_id, auditoria_id))
            el = cur.fetchone()
            if not el:
                raise HTTPException(status_code=404, detail="Ese elemento no es de esta auditoría.")
            origen, codigo, nombre, ref, eje_actual = el
            # NI ESTO SE TOCA DESPUÉS DEL ENVÍO (15-oct). La ubicación sale impresa en el
            # informe, debajo del hallazgo: cambiarla después de enviada cambia lo que el
            # auditado ya leyó y lo que el PDF dice. Si está mal, se reabre.
            _solo_antes_de_enviar(cur, auditoria_id, user)
            _exigir_ubicacion_editable(origen, campos)
            _escribir_ubicacion(cur, elemento_id, campos, email)
            audit(email, "auditoria_ubicar",
                  "%s · %s: %s" % (codigo, nombre,
                                   ", ".join("%s=%s" % (k, v or "—") for k, v in campos.items())),
                  "auditoria", str(auditoria_id))
    return detalle(auditoria_id, user)


def _campos_de_ubicacion(body: UbicacionBody) -> dict:
    """Lo que llegó para escribir, ya limpio y validado. Sin nada, es un 400."""
    campos = {}
    if body.sector is not None:
        s = (body.sector or "").strip()
        if s and s not in SECTORES:
            raise HTTPException(status_code=422, detail="Tipo no válido: " + " / ".join(SECTORES))
        campos["sector"] = s
    for nombre, valor in (("piso", body.piso), ("ciclo", body.ciclo), ("eje", body.eje)):
        if valor is None:
            continue
        v = " ".join((valor or "").split())        # sin dobles espacios ni saltos
        if len(v) > LARGO_UBICACION:
            raise HTTPException(status_code=422,
                                detail="El %s es una etiqueta de plano: hasta %d caracteres."
                                       % (nombre, LARGO_UBICACION))
        campos[nombre] = v
    if not campos:
        raise HTTPException(status_code=400, detail="No llegó ningún campo que escribir.")
    return campos


def _exigir_ubicacion_editable(origen: str, campos: dict) -> None:
    if origen != "asa":
        raise HTTPException(
            status_code=400,
            detail="En una obra de ArmaHub el tipo, el piso, el ciclo y el eje salen de "
                   "la cubicación y son la clave del elemento. Se corrigen en la "
                   "cubicación, no en la auditoría.")
    if "eje" in campos and not campos["eje"]:
        raise HTTPException(status_code=400,
                            detail="El eje no puede quedar vacío: es cómo se nombra el elemento.")


def _escribir_ubicacion(cur, elemento_id: int, campos: dict, email: str) -> None:
    # Los nombres de columna salen de una lista cerrada (sector/piso/ciclo/eje), no
    # de lo que mande el navegador; los valores van como parámetros.
    sets = ", ".join(c + " = %s" for c in campos)
    try:
        cur.execute(
            "UPDATE auditoria_elementos SET " + sets +
            ", ubicado_por = %s, ubicado_el = now() WHERE id = %s",
            list(campos.values()) + [email, elemento_id])
    except UniqueViolation:
        raise HTTPException(
            status_code=400,
            detail="Esa ubicación ya la tiene otro elemento de esta auditoría. "
                   "Dos elementos distintos no pueden llamarse igual.")


# CÓMO SE NOMBRA A LA GENTE Y A LAS COSAS EN LOS CORREOS (7-oct). Tres reglas del
# usuario: el elemento se identifica entero —código, elemento y la descripción del código,
# que es la que dice piso, ciclo y si es elevación o losa—, las personas van por su nombre
# y no por su correo, y el texto va en tercera persona y formal.
def _nombres(correos) -> dict:
    """email -> «Nombre Apellido». Lo que no esté en la tabla queda con la parte de antes
    del arroba, que es mejor que un correo entero en medio de una frase."""
    correos = sorted({(c or "").strip() for c in (correos or []) if c and "@" in c})
    salida = {c: c.split("@")[0] for c in correos}
    if not correos:
        return salida
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """SELECT email, TRIM(COALESCE(nombre,'') || ' ' || COALESCE(apellido,''))
                         FROM users WHERE email = ANY(%s)""", (correos,))
                for email, nombre in cur.fetchall():
                    if (nombre or "").strip():
                        salida[email] = nombre.strip()
    except Exception:
        pass
    return salida


def _quien(correo, nombres) -> str:
    return (nombres or {}).get((correo or "").strip(), (correo or "").split("@")[0] or "—")


def _fecha_larga(iso) -> str:
    """dd/mm/aaaa. Un 2026-10-21 en medio de una frase se lee como un número de serie."""
    s = str(iso or "")[:10]
    p = s.split("-")
    return "%s/%s/%s" % (p[2], p[1], p[0]) if len(p) == 3 else (s or "sin plazo")


def _elemento_txt(e) -> str:
    """El elemento, identificado entero: «SUQC · L101 · LC S1 C5 Lourdes». El código solo
    no le dice nada a nadie; la descripción es la que trae piso, ciclo y de qué es."""
    partes = [x for x in ((e.get("cc") or "").strip(),
                          (e.get("nombre") or e.get("eje") or "").strip(),
                          (e.get("descr_cc") or "").strip()) if x]
    return " · ".join(partes) or "(sin identificar)"


def _lista_elementos(elementos) -> str:
    """Los elementos como lista HTML, para que se lean uno por línea y no en un párrafo."""
    if not elementos:
        return ""
    filas = "".join("<li style='margin:2px 0'>%s</li>" % _elemento_txt(e) for e in elementos)
    return "<ul style='margin:4px 0 0;padding-left:20px'>%s</ul>" % filas


def _html_correo(titulo: str, lineas: list, pie: str = "", enlace: str = "",
                 texto_enlace: str = "Abrir la auditoría") -> str:
    """El correo de una auditoría. Sobrio y corto: lo que hay que hacer, para cuándo y un
    botón que lleva DERECHO a ella (sin el botón, «entra a ArmaHub y búscala» es trabajo
    que se le pasa al que recibe el correo)."""
    cuerpo = "".join("<p style='margin:0 0 8px'>%s</p>" % x for x in lineas)
    boton = ("<p style='margin:18px 0 4px'>"
             "<a href='%s' style=\"display:inline-block;background:#1565C0;color:#fff;"
             "text-decoration:none;font-weight:700;font-size:14px;padding:10px 20px;"
             "border-radius:6px\">%s</a></p>"
             "<p style='margin:0;font-size:11px;color:#90a4ae'>Si el botón no funciona, "
             "copia esta dirección: %s</p>") % (enlace, texto_enlace, enlace) if enlace else ""
    return (
        "<div style=\"font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;"
        "font-size:14px;color:#263238;max-width:620px\">"
        "<h2 style='color:#1565C0;margin:0 0 4px;font-size:18px'>%s</h2>"
        "<hr style='border:0;border-top:2px solid #1565C0;margin:6px 0 14px'>"
        "%s%s"
        "<p style='margin-top:18px;font-size:12px;color:#78909c'>%s</p></div>"
    ) % (titulo, cuerpo, boton, pie or "ArmaHub · Auditorías de cubicación")


def _avisar_correo(destinatarios, asunto: str, titulo: str, lineas: list, enlace: str = ""):
    """Manda el correo si Resend está configurado. NUNCA tumba lo que se estaba haciendo:
    una auditoría creada no se deshace porque el correo falle."""
    destinatarios = sorted({d for d in (destinatarios or []) if d and "@" in d})
    if not destinatarios:
        return {"enviado": False, "motivo": "sin destinatarios"}
    try:
        from . import mailer
        if not mailer.is_configured():
            return {"enviado": False, "motivo": "falta RESEND_API_KEY"}
        mailer.send_email(to=destinatarios, subject=asunto,
                          html=_html_correo(titulo, lineas, enlace=enlace))
        return {"enviado": True, "a": destinatarios}
    except Exception as e:
        return {"enviado": False, "motivo": str(e)[:120]}


# A DÓNDE LLEVA EL BOTÓN DEL CORREO. El front guarda su posición en el hash
# (#mod=...&tab=...), así que un enlace con ese hash abre la pantalla correcta; `aud` lo
# lee el tab de Auditorías y abre ESA auditoría. La base sale de APP_URL si está puesta y,
# si no, de la propia petición: así el enlace sirve igual en Render y en local sin tener
# que acordarse de configurar nada.
def _url_app(request=None) -> str:
    import os
    base = (os.getenv("APP_URL", "") or "").strip().rstrip("/")
    if base:
        return base
    if request is not None:
        try:
            return str(request.base_url).rstrip("/")
        except Exception:
            pass
    return ""


def _enlace_auditoria(aud_id, request=None) -> str:
    base = _url_app(request)
    return "%s/#mod=reclamos&tab=auditorias&aud=%s" % (base, aud_id) if base else ""


# A QUIÉN SE LE MANDA LA COPIA del correo de una auditoría nueva. Por defecto a los `admin`
# y no a todo `ROLES_ADMINISTRAN`: el usuario la pidió para sí mismo y dijo «por ahora que
# no copie a Constanza», que es `admin_calidad`. Con `AUDITORIA_COPIA` (correos separados
# por coma) se cambia sin tocar código — sumar a alguien no debería ser un despliegue.
ROLES_COPIA_AUDITORIA = ("admin",)


def _correo_administracion() -> list:
    """La copia para administración: lo que diga AUDITORIA_COPIA o, si no está, los
    usuarios con rol admin."""
    import os
    fijos = [x.strip() for x in (os.getenv("AUDITORIA_COPIA", "") or "").split(",") if x.strip()]
    if fijos:
        return fijos
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """SELECT email FROM users
                        WHERE role = ANY(%s) AND COALESCE(activo, TRUE) AND email IS NOT NULL""",
                    (list(ROLES_COPIA_AUDITORIA),))
                return [r[0] for r in cur.fetchall()]
    except Exception:
        return []


def _cubicadores_auditados(elementos: list) -> list:
    """Los que cubicaron algo de la muestra, sin repetir y en orden."""
    return sorted({(e.get("cubicado_por") or "").strip()
                   for e in elementos if (e.get("cubicado_por") or "").strip()})


def _correo_del_auditado(aud: dict, cub: str, mios: list, audita: str, nombres: dict,
                         asignada: str, plazo: str, enlace: str) -> dict:
    """El correo de UN auditado: sólo con SUS elementos y sin ver los ajenos."""
    return _avisar_correo(
        [cub], "Auditoría %s · cubicación auditada · %s" % (aud["codigo"], aud["obra"]),
        "Cubicación incluida en una auditoría",
        ["Obra: <b>%s</b>" % aud["obra"],
         "Auditoría: <b>%s</b>" % aud["codigo"],
         "Audita: <b>%s</b>" % audita,
         "Auditado: <b>%s</b>" % _quien(cub, nombres),
         "Fecha de asignación: <b>%s</b> · Plazo de cierre: <b>%s</b>" % (asignada, plazo),
         "Elementos de su cubicación incluidos en la muestra (%d):%s"
         % (len(mios), _lista_elementos(mios)),
         "Debe entregar al auditor los planos de los elementos indicados y verificar en "
         "la plataforma <b>BShark</b> que correspondan a las versiones vigentes.",
         "Las no conformidades que se detecten se asignarán como acción a quien cubicó, "
         "y la corrección se realiza en la cubicación."],
        enlace=enlace)


def _avisar_auditoria_nueva(aud: dict, request=None) -> dict:
    """Los correos al asignar una auditoría. Tres destinatarios y un mismo hecho contado
    desde donde le toca a cada uno:

      · al AUDITOR, lo que tiene que revisar y hasta cuándo;
      · al AUDITADO, UNO POR PERSONA y sólo con SUS elementos —antes iban todos en el
        mismo `to:` y cada uno veía a quién más estaban auditando—, con lo que se le pide:
        entregar los planos al auditor y verificar en BShark que sean la versión vigente;
      · a ADMINISTRACIÓN, la copia.

    Todos llevan un botón que abre ESA auditoría. El texto va en tercera persona: es un
    registro de calidad, no un mensaje entre dos personas.
    """
    elementos = aud.get("elementos") or []
    auditados = _cubicadores_auditados(elementos)
    nombres = _nombres([aud.get("auditor")] + auditados)
    audita = _quien(aud.get("auditor"), nombres)
    plazo = _fecha_larga(aud.get("plazo"))
    asignada = _fecha_larga(aud.get("creada"))
    cab = "%s · %s" % (aud["codigo"], aud["obra"])
    enlace = _enlace_auditoria(aud["id"], request)
    # Las tres líneas que comparten los tres correos: de qué auditoría se habla y quiénes
    # son las partes. Repetirlas es a propósito — cada correo tiene que poder leerse solo.
    comunes = [
        "Obra: <b>%s</b>" % aud["obra"],
        "Auditoría: <b>%s</b>" % aud["codigo"],
        "Audita: <b>%s</b>" % audita,
        "Auditado: <b>%s</b>" % (", ".join(_quien(x, nombres) for x in auditados) or "—"),
        "Fecha de asignación: <b>%s</b> · Plazo de cierre: <b>%s</b>" % (asignada, plazo),
    ]

    r1 = _avisar_correo(
        [aud["auditor"]], "Auditoría %s asignada · %s" % (aud["codigo"], aud["obra"]),
        "Auditoría de cubicación asignada",
        comunes + ["Elementos a revisar (%d de %d del alcance):%s"
                   % (len(elementos), aud.get("total_rango") or 0, _lista_elementos(elementos))],
        enlace=enlace)

    # UNO POR AUDITADO: cada uno recibe el suyo, con sus elementos y sin ver los ajenos.
    envios = {}
    for cub in auditados:
        mios = [e for e in elementos if (e.get("cubicado_por") or "").strip() == cub]
        envios[cub] = _correo_del_auditado(aud, cub, mios, audita, nombres, asignada, plazo, enlace)

    # La copia NO repite a quien ya recibió el suyo: dos correos del mismo hecho en la
    # misma bandeja es ruido, y el del auditor dice más.
    ya = set([aud["auditor"]] + auditados)
    copia = [c for c in _correo_administracion() if c not in ya]
    r3 = _avisar_correo(
        copia, "Auditoría %s asignada · %s" % (aud["codigo"], aud["obra"]),
        "Auditoría de cubicación asignada",
        comunes + ["Alcance: <b>%d</b> elementos sorteados de %d · <b>%s</b> kg.%s"
                   % (len(elementos), aud.get("total_rango") or 0,
                      _kg(aud.get("kg")), _lista_elementos(elementos))],
        enlace=enlace)
    return {"auditor": r1, "auditados": envios, "administracion": r3}


def _kg(v) -> str:
    try:
        return format(int(round(float(v or 0))), ",d").replace(",", ".")
    except (TypeError, ValueError):
        return "0"


def _detalle_de_los_con_hallazgo(no_conformes: list) -> str:
    """Los elementos con hallazgo del correo de cierre, uno por línea."""
    filas = "".join(
        "<li style='margin:2px 0'>%s — <b>%s</b>%s</li>"
        % (_elemento_txt(e), _NOMBRE.get(e.get("hallazgo"), e.get("hallazgo") or ""),
           (": " + que_se_encontro(e, 200)) if que_se_encontro(e) else "")
        for e in no_conformes)
    return "<ul style='margin:4px 0 0;padding-left:20px'>%s</ul>" % filas


def _resultado_en_el_correo(aud: dict, no_conformes: list) -> list:
    """Las líneas del correo de cierre que dicen cómo terminó: lo auditado y qué queda."""
    # Las cuentas de la pantalla y del informe (9-nov): antes acá iban elementos por
    # severidad —«Hallazgos: 1»— cuando la página decía 2 (barras).
    r = aud.get("resumen") or {}
    lineas = ["Resultado: <b>%d</b> elemento(s) auditados · <b>%d</b> ítem(s) auditados · <b>%d</b> hallazgo(s)."
              % (int(r.get("elementos_auditados") or 0), int(r.get("items_auditados") or 0),
                 int(r.get("hallazgos") or 0))]
    if no_conformes:
        lineas.append("Elementos con hallazgo:%s" % _detalle_de_los_con_hallazgo(no_conformes))
        lineas.append("Acciones abiertas: <b>%d</b>. La corrección la realiza quien cubicó, en su "
                      "cubicación, y el auditor la verifica." % int(aud.get("acciones_abiertas") or 0))
    else:
        lineas.append("No se detectaron hallazgos.")
    return lineas


def _avisar_auditoria_cerrada(aud: dict, request=None) -> dict:
    """EL RESULTADO, cuando la auditoría se cierra. A los tres (pedido del usuario, 7-oct):
    una auditoría que nadie lee no corrige nada, y el cierre es el único momento en que
    hay algo que contar. Un solo correo con el mismo contenido para todos: el resultado es
    el mismo para quien audita, para quien fue auditado y para administración."""
    elementos = aud.get("elementos") or []
    revisados = [e for e in elementos if e.get("hallazgo")]
    auditados = _cubicadores_auditados(elementos)
    nombres = _nombres([aud.get("auditor")] + auditados)
    no_conformes = [e for e in revisados if e.get("hallazgo") != "conforme"]
    lineas = [
        "Obra: <b>%s</b>" % aud["obra"],
        "Auditoría: <b>%s</b>" % aud["codigo"],
        "Audita: <b>%s</b>" % _quien(aud.get("auditor"), nombres),
        "Auditado: <b>%s</b>" % (", ".join(_quien(x, nombres) for x in auditados) or "—"),
        "Fecha de cierre: <b>%s</b>" % _fecha_larga(aud.get("cierre")),
    ] + _resultado_en_el_correo(aud, no_conformes)
    ya = set([aud.get("auditor")] + auditados)
    destinatarios = sorted({x for x in ya if x} | {c for c in _correo_administracion() if c})
    return _avisar_correo(
        destinatarios, "Auditoría %s cerrada · %s" % (aud["codigo"], aud["obra"]),
        "Resultado de la auditoría de cubicación", lineas,
        enlace=_enlace_auditoria(aud["id"], request))


def _avisar(destinatario: str, mensaje: str):
    """Aviso en la campana. `reclamo_id` va NULL: esto no es un reclamo (el front ya
    tolera notificaciones sin reclamo asociado)."""
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                # AL CORREO, NO AL LOGIN (21-oct). Varios avisos salían con el login de aSa
                # («HMONDACA») como destinatario y la campana busca por correo: 37 de 48
                # avisos de auditoría —incluido el «tienes 24 horas» del envío— no le
                # llegaron nunca a nadie. Si viene un login, se resuelve acá; si no calza
                # con ningún usuario (un externo que ya no está), no hay a quién avisar.
                quien = destinatario if "@" in (destinatario or "") else correo_de_login(cur, destinatario)
                if not quien:
                    return
                cur.execute(
                    """INSERT INTO notificaciones (destinatario, tipo_evento, reclamo_id, mensaje, fecha)
                       VALUES (%s, 'auditoria_accion', NULL, %s, %s)""",
                    (quien, mensaje, datetime.now(timezone.utc).isoformat()))
    except Exception:
        pass


def _avisar_si_ajeno(user, cubico: Optional[str], mensaje: str) -> bool:
    """CUALQUIER CUBICADOR PUEDE RESOLVER LO AJENO, PERO EL DUEÑO SE ENTERA (21-oct).

    El usuario: «a veces puede que un cubicador no esté disponible y otro deba resolver…
    cualquier cubicador puede resolver pero debe dar aviso». Quién lo hizo ya queda en la
    barra (`corregido_por`, `desestimado_por`, `causa_por`); esto es el aviso al dueño,
    sólo cuando quien actúa no es él. Devuelve si era ajeno."""
    c = (cubico or "").strip()
    if not c:
        return False
    with get_conn() as conn:
        with conn.cursor() as cur:
            if c in alias_cubicador(cur, user.get("email", "?")):
                return False
    _avisar(c, mensaje)
    return True


def _accion_de_items(cur, elemento_id: int) -> Optional[str]:
    """EN QUÉ VA LA CORRECCIÓN DEL ELEMENTO, mirando sus barras. No se elige: se deriva,
    igual que el estado de la auditoría.

    El usuario lo fijó así: «el hallazgo es por ITEM siempre; la corrección también». El
    elemento ya no es la unidad de trabajo —lo es la barra— pero su estado sigue haciendo
    falta para la lista y para el informe, donde una fila por barra no cabe.

      pendiente   queda alguna barra mala sin corregir
      corregida   el auditado las declaró todas corregidas
      verificada  el SISTEMA comprobó contra aSa que ya no están mal. Nadie la pone a
                  mano: antes la ponía el auditor y el usuario lo sacó, porque corregir
                  es responsabilidad del auditado y comprobar es del sistema.

    UNA BARRA DESESTIMADA CUENTA COMO RESUELTA, no como corregida: el auditado dijo con su
    motivo que lo observado no corresponde. No traba el elemento —si trabara, el desestimar
    no serviría de nada— pero se cuenta aparte en el informe y en los indicadores, para que
    nadie pueda mejorar su propio número en silencio.
    """
    cur.execute(
        """SELECT COUNT(*),
                  COUNT(*) FILTER (WHERE corregido OR desestimado),
                  COUNT(*) FILTER (WHERE verificado = 'ok' OR desestimado)
             FROM auditoria_items WHERE elemento_id = %s AND conforme IS FALSE""",
        (elemento_id,))
    malas, corregidas, verificadas = cur.fetchone()
    # LA NOTA QUE REQUIERE TRATAMIENTO ES UNA LÍNEA MÁS (12-nov). El hallazgo que no es de
    # ninguna barra —«falta trabas de muro»— vive en la nota del elemento y lo resuelve el
    # auditado ahí mismo, con su propio estado (`nota_estado`). Antes sólo existía sin
    # barras marcadas; ahora también con ellas, y el elemento queda pendiente mientras
    # falte cualquiera de las dos. Sin nota a tratar y sin barras no hay nada que
    # corregir, y queda en NULL como siempre.
    cur.execute("""SELECT hallazgo, COALESCE(texto, ''), nota_trato, nota_estado
                     FROM auditoria_elementos WHERE id = %s""", (elemento_id,))
    fila = cur.fetchone() or (None, "", None, None)
    nota = ((fila[3] or "pendiente")
            if nota_se_trata({"hallazgo": fila[0], "texto": fila[1], "nota_trato": fila[2]}) else None)
    if not malas:
        return nota
    barras = ("verificada" if verificadas >= malas
              else "corregida" if corregidas >= malas else "pendiente")
    return estado_elemento(barras, nota)


def _recalcular(cur, auditoria_id: int) -> bool:
    """El estado y las fechas se DERIVAN de los hallazgos, en la base y no en el front.

    Devuelve True si la auditoría ACABA de cerrarse, para que quien llama mande el correo
    del resultado una sola vez. Se mira el estado anterior en vez de confiar en el nuevo:
    revisar de nuevo el último elemento de una auditoría ya cerrada la deja cerrada igual,
    y no es un cierre."""
    cur.execute("SELECT estado, enviada_el IS NOT NULL, cerrada_a_mano FROM auditorias WHERE id = %s",
                (auditoria_id,))
    fila = cur.fetchone()
    antes = fila[0] if fila else None
    enviada, a_mano = (bool(fila[1]), bool(fila[2])) if fila else (False, False)
    cur.execute(
        """SELECT COUNT(*), COUNT(*) FILTER (WHERE hallazgo IS NOT NULL)
             FROM auditoria_elementos WHERE auditoria_id = %s""", (auditoria_id,))
    total, revisados = cur.fetchone()
    # LO QUE FALTA RESOLVER, barra por barra.
    #
    # LO RESUELVE QUIEN LO HIZO (20-oct). Antes una barra sólo contaba como resuelta si el
    # sistema la había comprobado contra aSa, y eso tenía dos problemas: la barra rehecha
    # en otro código no se puede comprobar nunca, y el auditado quedaba esperando un
    # barrido para ver avanzar su propio trabajo. El usuario: «vamos a reemplazar la
    # revisión automática por un botón que el usuario marque como resuelto, es menos
    # engorroso… una vez marcados todos los Resueltos, aparece opción de CERRAR».
    #
    # La comprobación no se fue: se corrió al CIERRE, que es el momento en que importa, y
    # avisa sin bloquear. Así el botón sirve para trazar el avance —que es para lo que
    # está— y el registro igual queda con lo que aSa decía al cerrar.
    # SÓLO LAS BARRAS DE LOS HALLAZGOS (3-nov). Una barra no conforme dentro de un elemento
    # marcado OBSERVACIÓN no abre acción —esa es la regla, HALLAZGO_ABRE_ACCION— y no sale
    # en el panel; contarla acá dejaba un «quedan 9» que nadie podía resolver y la
    # auditoría no cerraba nunca. El contador y el panel cuentan lo mismo.
    cur.execute(
        """SELECT COUNT(*) FILTER (WHERE i.desestimado OR i.corregido),
                  COUNT(*) FILTER (WHERE NOT i.desestimado AND NOT i.corregido)
             FROM auditoria_items i
             JOIN auditoria_elementos e ON e.id = i.elemento_id
            WHERE e.auditoria_id = %s AND i.conforme IS FALSE AND e.hallazgo = %s""",
        (auditoria_id, HALLAZGO_ABRE_ACCION))
    resueltas, abiertas = cur.fetchone()
    # Las notas que requieren tratamiento cuentan igual: son trabajo del auditado. Y las
    # resueltas cuentan como resueltas (12-nov): antes una auditoría cuyo único hallazgo era
    # un comentario ya respondido quedaba en cero y cero y se cerraba sola, sin la firma de
    # quien respondió.
    cur.execute(
        """SELECT COUNT(*) FILTER (WHERE COALESCE(e.nota_estado, 'pendiente') <> 'pendiente'),
                  COUNT(*) FILTER (WHERE COALESCE(e.nota_estado, 'pendiente') = 'pendiente')
             FROM auditoria_elementos e
            WHERE e.auditoria_id = %s AND """ + SQL_NOTA_SE_TRATA, (auditoria_id,))
    n_res, n_abi = cur.fetchone()
    resueltas = (resueltas or 0) + (n_res or 0)
    abiertas = (abiertas or 0) + (n_abi or 0)
    estado = estado_de(revisados, total, enviada, resueltas or 0, abiertas or 0, a_mano)
    cur.execute(
        """UPDATE auditorias
              SET estado = %s,
                  inicio_fecha = CASE WHEN %s > 0 THEN COALESCE(inicio_fecha, CURRENT_DATE) ELSE NULL END,
                  cierre_fecha = CASE WHEN %s = 'cerrada' THEN COALESCE(cierre_fecha, CURRENT_DATE) ELSE NULL END
            WHERE id = %s""", (estado, revisados, estado, auditoria_id))
    return estado == "cerrada" and antes != "cerrada"


class EnvioBody(BaseModel):
    """El envío no lleva nada: el plazo de corrección es una REGLA (24 horas desde este
    momento), no algo que se negocie auditoría por auditoría."""


def _solo_el_auditor(cur, auditoria_id: int, user) -> tuple:
    """La auditoría, comprobando que quien pregunta sea su auditor o administración.

    Enviar, reabrir y cerrar a mano son del auditor: son los tres actos que cambian de
    manos el trabajo, y si los pudiera hacer cualquiera el registro no diría nada."""
    cur.execute(
        """SELECT codigo, obra, estado, auditor, enviada_el, plazo_fecha, cerrada_a_mano
             FROM auditorias WHERE id = %s""", (auditoria_id,))
    fila = cur.fetchone()
    if not fila:
        raise HTTPException(status_code=404, detail="Auditoría no encontrada.")
    if user.get("email", "?") != fila[3] and user.get("role") not in ROLES_ADMINISTRAN:
        raise HTTPException(status_code=403, detail="Enviar y cerrar son del auditor de esta auditoría.")
    return fila


@router.post("/auditorias/{auditoria_id}/enviar")
def enviar(auditoria_id: int, body: EnvioBody, request: Request, user=Depends(get_current_user)):
    """EL AUDITOR ENVÍA LA AUDITORÍA. Es el acto que le pasa la pelota al auditado.

    Antes de esto no existe para nadie más que el auditor: sus barras no aparecen en el
    panel del cubicador y no se puede accionar sobre ellas. Lo fijó el usuario: «al enviar,
    recién ahí el cubicador auditado puede accionar sobre la auditoría».

    NO SE PUEDE ENVIAR A MEDIO REVISAR, y también lo decidió él. La razón es que el
    auditado arrancaría a corregir sobre información incompleta y el plazo correría sobre
    una foto que todavía va a cambiar. Si hay que adelantar algo urgente, para eso está el
    aviso de fabricación —que sale solo y no espera el envío—, no una auditoría a medias."""
    _puede_auditar(user)
    email = user.get("email", "?")
    with get_conn() as conn:
        with conn.cursor() as cur:
            codigo, obra, estado, _auditor, enviada_el, plazo, _a_mano = \
                _solo_el_auditor(cur, auditoria_id, user)
            if enviada_el:
                raise HTTPException(status_code=400, detail="Esta auditoría ya fue enviada.")
            cur.execute(
                """SELECT COUNT(*), COUNT(*) FILTER (WHERE hallazgo IS NOT NULL)
                     FROM auditoria_elementos WHERE auditoria_id = %s""", (auditoria_id,))
            total, revisados = cur.fetchone()
            if not total:
                raise HTTPException(status_code=400, detail="Esta auditoría no tiene elementos.")
            if revisados < total:
                raise HTTPException(
                    status_code=400,
                    detail="Faltan %d de %d elementos por revisar: una auditoría se envía "
                           "terminada." % (total - revisados, total))
            # LA NOTA SIN ELEGIR NO SE ENVÍA (12-nov). Si el auditor escribió una nota del
            # elemento, tiene que decir si es un comentario o si requiere tratamiento: sin
            # eso el auditado no sabe si tiene que responderla. Pasa con las notas que
            # quedaron escritas en borradores de antes de que existiera la pregunta.
            cur.execute(
                """SELECT COUNT(*) FROM auditoria_elementos
                    WHERE auditoria_id = %s AND TRIM(COALESCE(texto, '')) <> ''
                      AND nota_trato IS NULL""", (auditoria_id,))
            sin_elegir = cur.fetchone()[0]
            if sin_elegir:
                raise HTTPException(
                    status_code=400,
                    detail="%d nota(s) de elemento sin elegir si son Comentario o Requieren "
                           "tratamiento: ábrelas y elige antes de enviar." % sin_elegir)
            # EL PLAZO DE CORRECCIÓN ARRANCA ACÁ, no cuando se creó la auditoría: hasta
            # este segundo el auditado no podía hacer nada.
            vence = vence_en(datetime.now(timezone.utc), HORAS_CORRECCION, feriados_de(cur))
            cur.execute(
                """UPDATE auditorias SET enviada_el = now(), enviada_por = %s,
                          correccion_vence = %s WHERE id = %s""",
                (email, vence, auditoria_id))
            _recalcular(cur, auditoria_id)
            # A QUIÉN LE TOCA QUÉ, para avisar UNA vez a cada uno. Antes salía un aviso por
            # cada elemento no conforme, a medida que el auditor revisaba: siete avisos
            # sueltos de una auditoría sin terminar es ruido, y le adelantaba el resultado.
            cur.execute(
                """SELECT TRIM(e.cubicado_por), COUNT(*)
                     FROM auditoria_items i
                     JOIN auditoria_elementos e ON e.id = i.elemento_id
                    WHERE e.auditoria_id = %s AND """ + SQL_BARRA_CON_ACCION + """
                      AND COALESCE(TRIM(e.cubicado_por), '') <> ''
                    GROUP BY 1""", (auditoria_id,))
            porcub = dict(cur.fetchall())
            # Y las notas que requieren tratamiento, que son trabajo suyo igual (12-nov): sin
            # esto, quien sólo tenía una nota que responder no se enteraba.
            cur.execute(
                """SELECT TRIM(e.cubicado_por), COUNT(*) FROM auditoria_elementos e
                    WHERE e.auditoria_id = %s AND """ + SQL_NOTA_SE_TRATA + """
                      AND COALESCE(TRIM(e.cubicado_por), '') <> ''
                    GROUP BY 1""", (auditoria_id,))
            for quien, n in cur.fetchall():
                porcub[quien] = porcub.get(quien, 0) + n
            audit(email, "auditoria_enviada",
                  "%s · %s: %d elementos, %d persona(s) con hallazgos por corregir"
                  % (codigo, obra, total, len(porcub)), "auditoria", str(auditoria_id))
    fecha = vence.strftime("%d-%m a las %H:%M")
    for quien, n in porcub.items():
        _avisar(quien, "Auditoría %s · %s: %d hallazgo(s) tuyos por corregir. Tienes %d horas: "
                       "vence el %s." % (codigo, obra, n, HORAS_CORRECCION, fecha))
    return detalle(auditoria_id, user)


class ReaperturaBody(BaseModel):
    motivo: str


@router.post("/auditorias/{auditoria_id}/reabrir")
def reabrir(auditoria_id: int, body: ReaperturaBody, user=Depends(get_current_user)):
    """DESHACE EL ENVÍO. La vuelve a en_curso y la saca del panel del auditado.

    Hace falta porque el auditor puede descubrir que escribió algo mal recién después de
    enviar. Pero no es gratis: lo que el auditado ya declaró o desestimó se conserva —no es
    nuestro para borrarlo— y el motivo es obligatorio, porque reabrir una auditoría enviada
    es algo que a su vez hay que poder auditar."""
    _puede_auditar(user)
    email = user.get("email", "?")
    motivo = (body.motivo or "").strip()
    if len(motivo) < 10:
        raise HTTPException(status_code=400,
                            detail="Di por qué la reabres: queda en el registro de la auditoría.")
    with get_conn() as conn:
        with conn.cursor() as cur:
            codigo, _obra, _estado, _auditor, enviada_el, _plazo, _a_mano = \
                _solo_el_auditor(cur, auditoria_id, user)
            if not enviada_el:
                raise HTTPException(status_code=400, detail="Esta auditoría no está enviada.")
            cur.execute(
                """UPDATE auditorias
                      SET enviada_el = NULL, enviada_por = NULL, cerrada_a_mano = FALSE,
                          cerrada_motivo = NULL, cerrada_por = NULL, cierre_fecha = NULL,
                          -- El plazo no corre mientras la auditoría está reabierta: el
                          -- auditado dejó de verla. Al reenviarla se cuentan 24 h de nuevo.
                          correccion_vence = NULL
                    WHERE id = %s""", (auditoria_id,))
            _recalcular(cur, auditoria_id)
            audit(email, "auditoria_reabierta", "%s: %s" % (codigo, motivo),
                  "auditoria", str(auditoria_id))
    return detalle(auditoria_id, user)


def _comprobar_al_marcar(cur, ids) -> None:
    """LA COMPARACIÓN DEL MOMENTO DE MARCAR (6-nov), una lectura por código para todas.

    Lo que el cubicador declaró se guarda aunque la comparación reviente: la fila queda «Sin
    comprobar» y el cierre la vuelve a mirar y la anota entre las que no se pudieron leer,
    igual que `_chequear_lo_resuelto`. El error queda en el log, no se traga."""
    cache = {}
    for item_id in ids:
        try:
            comprobar_item(cur, item_id, cache)
        except Exception:
            logging.getLogger(__name__).exception("comparar con aSa la barra %s al marcarla", item_id)


def _chequear_lo_resuelto(cur, auditoria_id: int) -> dict:
    """LE PREGUNTA A aSa POR CADA BARRA QUE SE DECLARÓ RESUELTA, y devuelve en qué quedó.

    Tres montones, y los tres importan:
      cumplen       aSa ya dice lo que tiene que decir.
      siguen_igual  aSa dice todavía lo que decía cuando se auditó. Es lo que se avisa.
      sin_leer      no se pudo saber: la barra se rehízo en otro código, el código no
                    contestó, la obra no es de aSa. No se cuenta como incumplimiento —
                    acusar por una caída de red sería lo peor que podría hacer esto.

    Guarda el resultado en cada barra (`verificado`), así que el chequeo también sirve de
    registro: después se puede mirar qué dijo aSa en el momento del cierre."""
    cur.execute(
        """SELECT i.id, i.ref FROM auditoria_items i
             JOIN auditoria_elementos e ON e.id = i.elemento_id
            WHERE e.auditoria_id = %s AND """ + SQL_BARRA_CON_ACCION + """
              AND i.corregido AND NOT i.desestimado
            ORDER BY i.id""", (auditoria_id,))
    barras = cur.fetchall()
    out = {"cuando": datetime.now(timezone.utc).isoformat(), "miradas": len(barras),
           "cumplen": [], "siguen_igual": [], "sin_leer": []}
    cache = {}
    for item_id, ref in barras:
        try:
            r = comprobar_item(cur, item_id, cache)
        except Exception as exc:          # aSa caído, un código raro: no bloquea el cierre
            out["sin_leer"].append({"ref": ref, "porque": str(exc)[:160]})
            continue
        fila = {"ref": ref, "porque": r.get("porque") or ""}
        if r.get("resultado") == "ok":
            out["cumplen"].append(fila)
        elif r.get("resultado") == "sigue_igual":
            out["siguen_igual"].append(fila)
        else:
            out["sin_leer"].append(fila)
    return out


@router.post("/auditorias/{auditoria_id}/cerrar-resueltas")
def cerrar_resueltas(auditoria_id: int, request: Request, user=Depends(get_current_user)):
    """EL AUDITADO CIERRA, cuando ya no le queda ninguna barra pendiente.

    Lo pidió el usuario (13-oct): «debe haber un botón de cerrar, que sólo se puede
    presionar una vez cerradas todas las barras», y que lo apriete el auditado.

    POR QUÉ UN BOTÓN Y NO EL CIERRE AUTOMÁTICO (20-oct). Antes la auditoría se cerraba sola
    cuando el sistema comprobaba la última barra contra aSa. Eso dejaba dos agujeros: la
    barra rehecha en otro código no se puede comprobar nunca, así que el trabajo estaba
    hecho y el registro decía que no; y el auditado nunca firmaba su propio cierre. Ahora
    él marca «Resuelto» a medida que avanza y cierra cuando terminó: esto es la firma.

    Y ACÁ SE COMPRUEBA, QUE ES CUANDO IMPORTA. Al cerrar se le vuelve a preguntar a aSa por
    cada barra que se declaró resuelta. SI ALGUNA SIGUE IDÉNTICA, NO SE CIERRA (6-nov). Hasta
    hoy se avisaba y se podía «cerrar igual»; el usuario lo sacó: «el cerrar igual no me
    gusta, porque rompe el flujo». Lo que hay que hacer con una barra idéntica es corregirla
    en aSa o marcarla «No aplica» con su explicación. Lo raro —una barra que no se puede
    resolver— tiene su válvula en el auditor: «cerrar a mano», con motivo.

    La lectura va a la API de aSa en vivo, sin pasar por nuestra copia (`_items_de` →
    `asa.consultar`), que es lo que hace que el aviso signifique algo.

    LO QUE NO PERMITE es cerrar con algo pendiente. La condición se comprueba acá y no sólo
    escondiendo el botón: la pantalla se puede quedar abierta de antes, y entre que se pinta
    y se aprieta alguien pudo reabrir una barra.
    """
    _puede_ver(user)
    email = user.get("email", "?")
    with get_conn() as conn:
        with conn.cursor() as cur:
            codigo, auditor = _auditoria_para_cerrar(cur, auditoria_id)
            cuentas = _cuentas_para_cerrar(cur, auditoria_id, email)
            total = cuentas["total"]
            _exigir_que_se_pueda_cerrar(user, cuentas)
            # LO QUE DICE aSa AHORA MISMO sobre lo que se declaró resuelto. Es una lectura
            # por código (1 a 2 segundos cada uno) y se hace una sola vez en la vida de la
            # auditoría: acá.
            chequeo = _chequear_lo_resuelto(cur, auditoria_id)
            _exigir_que_ninguna_siga_igual(chequeo)
            motivo = _motivo_del_cierre_del_auditado(total, chequeo)
            cur.execute(
                """UPDATE auditorias
                      SET cerrada_a_mano = TRUE, cerrada_por = %s, cerrada_motivo = %s,
                          cierre_tipo = 'auditado', cierre_chequeo = %s
                    WHERE id = %s""",
                (email, motivo, _json(chequeo), auditoria_id))
            cerro = _recalcular(cur, auditoria_id)
            audit(email, "auditoria_cerrada_auditado",
                  "%s: %d barra(s) resueltas · aSa: %d ya cumplen, %d siguen igual, %d no se "
                  "pudieron leer" % (codigo, total or 0, len(chequeo["cumplen"]),
                                     len(chequeo["siguen_igual"]), len(chequeo["sin_leer"])),
                  "auditoria", str(auditoria_id))
    aud = detalle(auditoria_id, user)
    # EL MISMO AVISO QUE LOS OTROS DOS CIERRES. Un cierre es un cierre venga de donde
    # venga: si éste no mandara el correo, el auditor se enteraría de que su auditoría
    # terminó sólo si entra a mirarla.
    if cerro:
        aud["correo_cierre"] = _avisar_auditoria_cerrada(aud, request)
        if auditor:
            _avisar(auditor, "Auditoría %s: %s cerró sus correcciones."
                    % (codigo, email.split("@")[0]))
    return aud


def _auditoria_para_cerrar(cur, auditoria_id: int) -> tuple:
    """(código, auditor) de una auditoría enviada y todavía abierta; si no, 404 o 400."""
    cur.execute("SELECT codigo, auditor, enviada_el, estado FROM auditorias WHERE id = %s",
                (auditoria_id,))
    fila = cur.fetchone()
    if not fila:
        raise HTTPException(status_code=404, detail="Auditoría no encontrada.")
    codigo, auditor, enviada_el, estado = fila
    if not enviada_el:
        raise HTTPException(status_code=400,
                            detail="Primero hay que enviarla: no se cierra lo que nadie vio.")
    if estado == "cerrada":
        raise HTTPException(status_code=400, detail="Esta auditoría ya está cerrada.")
    return codigo, auditor


def _cuentas_para_cerrar(cur, auditoria_id: int, email: str) -> dict:
    """Lo que falta y de quién es, para decidir si quien pregunta puede cerrar: barras y
    notas pendientes, cuántas son suyas y cuántas resolvió él."""
    # QUIÉN: alguien que tenga barras acá (el auditado) o administración. El auditor
    # tiene su propio camino —«cerrar a mano», con motivo— porque cerrar lo que él
    # mismo observó sin que nadie responda es otra cosa y tiene que quedar dicho.
    mios = alias_cubicador(cur, email)
    cur.execute(
        """SELECT COUNT(*) FILTER (WHERE NOT i.corregido AND NOT i.desestimado),
                  COUNT(*),
                  COUNT(*) FILTER (WHERE TRIM(COALESCE(e.cubicado_por, '')) = ANY(%s))
             FROM auditoria_items i
             JOIN auditoria_elementos e ON e.id = i.elemento_id
            WHERE e.auditoria_id = %s AND """ + SQL_BARRA_CON_ACCION + """""",
        (mios, auditoria_id))
    pendientes, total, mias = cur.fetchone()
    # LAS NOTAS QUE REQUIEREN TRATAMIENTO CUENTAN IGUAL (15-oct; 12-nov con o sin
    # barras). Un hallazgo que no es de ninguna barra se resuelve en el elemento, y
    # si queda pendiente la auditoría tampoco está resuelta: cerrarla dejaría la
    # nota sin respuesta.
    cur.execute(
        """SELECT COUNT(*) FILTER (WHERE COALESCE(e.nota_estado, 'pendiente') = 'pendiente'),
                  COUNT(*),
                  COUNT(*) FILTER (WHERE TRIM(COALESCE(e.cubicado_por, '')) = ANY(%s))
             FROM auditoria_elementos e
            WHERE e.auditoria_id = %s AND """ + SQL_NOTA_SE_TRATA,
        (mios, auditoria_id))
    notas_pend, notas, notas_mias = cur.fetchone()
    total = (total or 0) + (notas or 0)
    # También cierra quien resolvió algo acá en lugar del dueño (21-oct): si pudo
    # resolver, puede firmar que terminó. El registro guarda quién cerró.
    cur.execute(
        """SELECT COUNT(*) FROM auditoria_items i JOIN auditoria_elementos e ON e.id = i.elemento_id
            WHERE e.auditoria_id = %s AND (i.corregido_por = %s OR i.desestimado_por = %s)""",
        (auditoria_id, email, email))
    resolvi = cur.fetchone()[0]
    # Y quien respondió una nota a tratar (12-nov), que es un hallazgo igual que una barra.
    cur.execute(
        """SELECT COUNT(*) FROM auditoria_elementos e
            WHERE e.auditoria_id = %s AND e.accion_por = %s AND """ + SQL_NOTA_SE_TRATA,
        (auditoria_id, email))
    resolvi += cur.fetchone()[0]
    return {"pendientes": pendientes, "total": total, "mias": mias, "notas_pend": notas_pend,
            "notas_mias": notas_mias, "resolvi": resolvi}


def _exigir_que_se_pueda_cerrar(user: dict, c: dict) -> None:
    """Cierra quien tuvo barras o notas que corregir, o las resolvió, o administración; y
    sólo cuando no queda nada pendiente."""
    if (user.get("role") not in ROLES_ADMINISTRAN
            and not c["mias"] and not c["notas_mias"] and not c["resolvi"]):
        raise HTTPException(
            status_code=403,
            detail="Cierra quien tuvo barras que corregir en esta auditoría, o quien las resolvió.")
    if c["pendientes"] or c["notas_pend"]:
        falta = []
        if c["pendientes"]:
            falta.append("%d barra(s)" % c["pendientes"])
        if c["notas_pend"]:
            falta.append("%d nota(s) de elemento" % c["notas_pend"])
        raise HTTPException(
            status_code=400,
            detail="Todavía quedan %s sin resolver: cada uno tiene que quedar "
                   "corregido o sin efecto antes de cerrar." % " y ".join(falta))


def _exigir_que_ninguna_siga_igual(chequeo: dict) -> None:
    if chequeo["siguen_igual"]:
        # 409: la petición está bien, la auditoría todavía no. El detalle lleva la
        # lista para que la pantalla diga cuáles son. Lo que aSa dijo ya quedó en
        # cada barra (`verificado`), así que la tabla lo muestra al repintar.
        raise HTTPException(
            status_code=409,
            detail={"motivo": "sigue_igual",
                    "mensaje": "No se puede cerrar: en aSa %d barra(s) siguen idénticas "
                               "a cuando se auditaron. Corrígelas en aSa, o márcalas "
                               "«No aplica» con su explicación."
                               % len(chequeo["siguen_igual"]),
                    "barras": chequeo["siguen_igual"]})


def _motivo_del_cierre_del_auditado(total, chequeo: dict) -> str:
    motivo = "Cerrada por quien respondió: las %d barra(s) quedaron resueltas." % (total or 0)
    if chequeo["cumplen"]:
        motivo += " aSa confirmó %d." % len(chequeo["cumplen"])
    if chequeo["sin_leer"]:
        # No es culpa de nadie y no bloquea, pero el registro tiene que decirlo: un
        # cierre «comprobado» con cero barras leídas no está comprobado.
        motivo += (" %d no se pudieron comprobar (rehechas en otro código, sin "
                   "registro de cómo estaban, o aSa no contestó)." % len(chequeo["sin_leer"]))
    return motivo


class CierreBody(BaseModel):
    motivo: str


@router.post("/auditorias/{auditoria_id}/cerrar")
def cerrar_a_mano(auditoria_id: int, body: CierreBody, request: Request,
                  user=Depends(get_current_user)):
    """CIERRE A MANO, con motivo. La válvula para lo que el sistema NO puede comprobar.

    El cierre normal es derivado: la auditoría se cierra sola cuando no queda ninguna barra
    abierta. Pero hay casos en que eso nunca va a pasar y no es culpa de nadie —la barra ya
    no existe en aSa, el código se anuló, la obra terminó—, y sin esta puerta la auditoría
    queda abierta para siempre. El motivo es obligatorio: un cierre sin explicación es
    justamente lo que hace que después nadie confíe en el indicador."""
    _puede_auditar(user)
    email = user.get("email", "?")
    motivo = (body.motivo or "").strip()
    if len(motivo) < 10:
        raise HTTPException(status_code=400,
                            detail="Di por qué se cierra sin resolver: queda en el informe.")
    with get_conn() as conn:
        with conn.cursor() as cur:
            codigo, _obra, _estado, _auditor, enviada_el, _plazo, a_mano = \
                _solo_el_auditor(cur, auditoria_id, user)
            if not enviada_el:
                raise HTTPException(status_code=400,
                                    detail="Primero hay que enviarla: no se cierra lo que nadie vio.")
            if a_mano:
                raise HTTPException(status_code=400, detail="Esta auditoría ya está cerrada a mano.")
            cur.execute(
                """UPDATE auditorias SET cerrada_a_mano = TRUE, cerrada_motivo = %s,
                          cerrada_por = %s WHERE id = %s""", (motivo, email, auditoria_id))
            cerro = _recalcular(cur, auditoria_id)
            audit(email, "auditoria_cerrada_a_mano", "%s: %s" % (codigo, motivo),
                  "auditoria", str(auditoria_id))
    aud = detalle(auditoria_id, user)
    if cerro:
        aud["correo_cierre"] = _avisar_auditoria_cerrada(aud, request)
    return aud


# ---------------------------------------------------------------------------
# CUANDO EL CÓDIGO YA SE ESTÁ FABRICANDO
# ---------------------------------------------------------------------------
# El estado de aSa que dice «esto ya entró a producción». Un código Processed con una barra
# mal sin corregir es el único caso urgente de todo el módulo: la barra se está fabricando
# ahora y cada hora que pasa es material cortado mal.
ESTADO_FABRICANDO = "Processed"


def avisar_fabricacion(cur) -> list:
    """Avisa de las barras mal que ya entraron a fabricación. Devuelve lo avisado.

    LA ÚNICA EXCEPCIÓN AL ENVÍO, y la pidió el usuario: «sería deseable indicar si la
    figura está como procesada, avisar al auditor para que sepa que debe apurarse y avisar
    ojalá al cubicador para arreglar, aunque no se haya terminado la auditoría».

    Tiene toda la razón en que ésta es la que vale: el orden del flujo existe para que
    nadie trabaje sobre información a medias, pero una barra que ya está en la máquina no
    puede esperar a que el auditor termine de revisar los otros once elementos. Por eso el
    aviso lleva el código y la marca: con eso se va a arreglar directo a aSa, sin necesitar
    que la auditoría aparezca en el panel.

    SE AVISA UNA VEZ POR CÓDIGO. Un aviso diario que dice lo mismo se deja de leer, y
    entonces el día que importa tampoco se lee."""
    cur.execute(
        """SELECT e.id, e.cc, a.codigo, a.obra, a.auditor, e.cubicado_por, e.nombre,
                  COUNT(*) FILTER (WHERE i.conforme IS FALSE
                                     AND NOT i.desestimado
                                     AND COALESCE(i.verificado,'') <> 'ok'),
                  STRING_AGG(DISTINCT i.ref, ', ') FILTER (WHERE i.conforme IS FALSE
                                     AND NOT i.desestimado
                                     AND COALESCE(i.verificado,'') <> 'ok')
             FROM auditoria_elementos e
             JOIN auditorias a ON a.id = e.auditoria_id
             JOIN auditoria_items i ON i.elemento_id = e.id
             JOIN asa_pedidos p ON p.control_code = e.cc
            WHERE e.aviso_fabrica_el IS NULL AND """ + SQL_ELEMENTO_CON_ACCION + """
              AND COALESCE(p.estado, '') = %s
              AND e.cc IS NOT NULL
            GROUP BY e.id, e.cc, a.codigo, a.obra, a.auditor, e.cubicado_por, e.nombre
           HAVING COUNT(*) FILTER (WHERE i.conforme IS FALSE
                                     AND NOT i.desestimado
                                     AND COALESCE(i.verificado,'') <> 'ok') > 0""",
        (ESTADO_FABRICANDO,))
    filas = cur.fetchall()
    avisados = []
    for eid, cc, codigo, obra, auditor, cubico, nombre, n, refs in filas:
        texto = ("EN FABRICACIÓN con %d barra(s) sin corregir: código %s · %s (%s). "
                 "Arreglar en aSa ahora." % (n, cc, nombre or "", refs or ""))
        # Al AUDITOR, para que apure la auditoría; a QUIEN CUBICÓ, para que lo arregle.
        # Los dos reciben lo mismo porque el hecho es uno.
        for quien in (auditor, cubico):
            if quien:
                _avisar(quien, "Auditoría %s · %s: %s" % (codigo, obra, texto))
        cur.execute("UPDATE auditoria_elementos SET aviso_fabrica_el = now() WHERE id = %s",
                    (eid,))
        avisados.append({"elemento_id": eid, "cc": cc, "codigo": codigo, "barras": n,
                         "refs": refs, "auditor": auditor, "cubicado_por": cubico})
    return avisados


@router.post("/auditorias/avisos-fabricacion")
def avisos_fabricacion(user=Depends(get_current_user)):
    """Dispara el aviso de fabricación a pedido. Lo mismo que hace el reloj, por si hace
    falta antes de la corrida: lo urgente no se espera."""
    _puede_auditar(user)
    with get_conn() as conn:
        with conn.cursor() as cur:
            avisados = avisar_fabricacion(cur)
    return {"avisados": avisados, "n": len(avisados)}


# ---------------------------------------------------------------------------
# LA COMPROBACIÓN: EL SISTEMA VA A MIRAR LA BARRA
# ---------------------------------------------------------------------------
# Comprobar que algo se corrigió no es trabajo de una persona. El auditado DECLARA que
# corrigió —eso es un dicho— y acá se va a mirar la barra a aSa, en vivo, para ver si es
# cierto. Son dos campos distintos en la base justamente para no confundirlos.
#
# NO HACE FALTA SINCRONIZAR NADA. `_items_de(cc)` le pide a aSa UN código de control
# (`CtrlCode eq '...'`) y la respuesta es del momento, no de la última corrida nocturna. Es
# la misma puerta con la que el auditor abre un elemento, así que comprobar una barra
# cuesta una llamada por código y trae la data al día. Lo pidió así el usuario: «debería
# generar una actualización o una búsqueda de esas barras (para no lanzar actualización
# total), cosa de que traiga la data al día y no la data de la mañana anterior».
#
# DOS NIVELES DE COMPROBACIÓN, y los dos los definió el usuario:
#
#   ESPECÍFICA — el auditor corrigió los números en el formulario (diámetro, lados,
#   cantidad, figura). Entonces hay un valor esperado y se compara campo por campo: la
#   barra está corregida si TODOS los campos que el auditor cambió coinciden ahora.
#
#   DÉBIL — el auditor sólo dejó un comentario. No hay con qué comparar, pero sí está la
#   foto de cómo estaba la barra al auditarla, así que se puede decir si CAMBIÓ o si sigue
#   idéntica. Es lo único honesto que se puede afirmar ahí, y es lo que el usuario pidió:
#   «puede ser que verifique si existió algún tipo de cambio o no, aunque no haya datos
#   para corroborar».
#
# TRES RESULTADOS, no dos: `ok`, `sigue_igual` y `no_aplica` (no se pudo mirar). Meter el
# tercero dentro de `sigue_igual` haría que una caída de aSa se vea igual que una
# corrección no hecha, y el auditado cargaría con un problema de red.

# Lo que se compara, y con qué tolerancia. Las medidas de aSa vienen en mm con decimales;
# 1 mm es menos que cualquier error de cubicación real y más que cualquier ruido de
# redondeo. El diámetro y la cantidad son exactos: no hay media barra ni medio milímetro
# de φ.
TOLERANCIA_MM = 1.0
# ÁNGULOS Y MANDRIL (6-nov): «puede cambiar diámetro o un parámetro». Con sólo los lados,
# una barra a la que le cambiaron un ángulo salía «idéntica» y trababa el cierre. Las fotos
# de antes de hoy no los traen y no cuentan en contra: un campo que la foto no tiene no se
# compara (`_igual` con esperado vacío).
CAMPOS_COMPARABLES = ("diam", "cant", "largo", "figura", "lados", "angulos", "radio")
TOLERANCIA_GRADOS = 1.0
# Cómo se dice cada campo en la pantalla (el «por qué» va en el título de la etiqueta).
NOMBRE_CAMPO = {"diam": "diámetro", "cant": "cantidad", "largo": "largo", "figura": "figura",
                "lados": "lados", "angulos": "ángulos", "radio": "mandril"}


def _igual_figura(esperado, real) -> bool:
    return str(esperado).strip().upper() == str(real or "").strip().upper()


def _igual_cantidad(esperado, real) -> bool:
    """Diámetro y cantidad: casi exactos (0,01), no la tolerancia de mm de los largos."""
    try:
        return abs(float(esperado) - float(real or 0)) < 0.01
    except (TypeError, ValueError):
        return False


def _igual_angulos(esperado, real) -> bool:
    # La lista de ángulos entre lados, en el orden de aSa. Otro largo es otra figura.
    if not isinstance(esperado, list) or not isinstance(real, list) or len(esperado) != len(real):
        return False
    try:
        return all(abs(float(a) - float(b)) <= TOLERANCIA_GRADOS for a, b in zip(esperado, real))
    except (TypeError, ValueError):
        return False


def _lado_coincide(valor, actual) -> bool:
    if actual is None:
        return False
    try:
        return abs(float(valor) - float(actual)) <= TOLERANCIA_MM
    except (TypeError, ValueError):
        return False


def _igual_lados(esperado, real) -> bool:
    # Un dict {A: 120, C: 45}: cada lado que el auditor corrigió, comparado con el
    # que tiene la barra ahora. Un lado que la barra ya no tiene NO coincide.
    if not isinstance(esperado, dict):
        return False
    for letra, valor in esperado.items():
        if valor in (None, ""):
            continue
        if not _lado_coincide(valor, (real or {}).get(str(letra).upper())):
            return False
    return True


def _igual_largo(esperado, real) -> bool:
    try:
        return abs(float(esperado) - float(real or 0)) <= TOLERANCIA_MM
    except (TypeError, ValueError):
        return str(esperado).strip() == str(real or "").strip()


# Cómo se compara cada campo; el que no está se compara como un largo.
_IGUAL_POR_CAMPO = {"figura": _igual_figura, "diam": _igual_cantidad, "cant": _igual_cantidad,
                    "angulos": _igual_angulos, "lados": _igual_lados}


def _igual(esperado, real, campo: str) -> bool:
    """Si el valor real ya es el que el auditor dijo que tenía que ser. Función pura."""
    if esperado is None or esperado == "":
        return True                      # el auditor no tocó este campo
    return _IGUAL_POR_CAMPO.get(campo, _igual_largo)(esperado, real)


def _campos_dichos(campos) -> str:
    return ", ".join(NOMBRE_CAMPO.get(k, k) for k in sorted(campos))


def _veredicto_sin_barra(tipo: str) -> tuple:
    # LA BARRA QUE YA NO ESTÁ SE EDITÓ (6-nov), salvo en un código NUEVO.
    if tipo == "nuevo":
        return "no_aplica", ("Esa marca no está en el código nuevo: revisa el código y la "
                             "marca que escribiste.")
    return "ok", "La barra ya no está en su código: se cambió o se sacó en aSa."


def _veredicto_contra_lo_pedido(pedidos: dict, real: dict) -> tuple:
    malos = [k for k, v in pedidos.items() if not _igual(v, real.get(k), k)]
    if not malos:
        return "ok", "Coincide con lo que el auditor pidió: " + _campos_dichos(pedidos)
    return "sigue_igual", "Todavía no coincide en: " + _campos_dichos(malos)


def _veredicto_contra_el_original(original: dict, real: dict) -> tuple:
    # SIN VALOR ESPERADO: lo único que se puede decir es si cambió.
    if not original:
        return "no_aplica", ("Se auditó sin registrar cómo estaba la barra ni qué debía "
                             "decir, así que no hay con qué comparar.")
    campos = [c for c in CAMPOS_COMPARABLES if c in original or c in real]
    distintos = [c for c in campos if not _igual(original.get(c), real.get(c), c)]
    if distintos:
        return "ok", "La barra cambió en: " + _campos_dichos(distintos)
    return "sigue_igual", "La barra está idéntica a cuando se auditó."


def comparar(esperado: dict, original: dict, real: dict, tipo: str = "item") -> tuple:
    """El veredicto de UNA barra: (resultado, por qué). Función pura, sin base ni red.

    `esperado` es lo que el auditor dijo que debía decir; `original`, cómo estaba cuando se
    auditó; `real`, lo que aSa dice hoy. Se prueba sin tocar nada.

    LA BARRA QUE YA NO ESTÁ SE EDITÓ (6-nov). Si en su código ya no hay una barra con esa
    marca, alguien la cambió o la sacó: es una edición en aSa, igual que en la revisión de
    barras («corregido»). Antes salía «no se pudo comprobar». En un código NUEVO es otra
    cosa: ahí la marca la escribió quien resolvió, y no encontrarla es un dato mal escrito,
    no una corrección."""
    if not real:
        return _veredicto_sin_barra(tipo)
    esperado = esperado or {}
    pedidos = {k: v for k, v in esperado.items()
               if k in CAMPOS_COMPARABLES and v not in (None, "")}
    if pedidos:
        return _veredicto_contra_lo_pedido(pedidos, real)
    return _veredicto_contra_el_original(original, real)


def _num(v) -> str:
    """Un número sin el «.0» de sobra: 42.0 → «42», 37.5 → «37.5»."""
    try:
        return "%g" % round(float(v), 1)
    except (TypeError, ValueError):
        return str(v)


def _cambio_de_lado(letra, a, b) -> Optional[str]:
    """Un lado que cambió, en cm; None si sigue igual."""
    if a is not None and b is not None:
        if _igual(a, b, "largo"):
            return None
        return "%s %s → %s cm" % (letra, _num(float(a) / 10), _num(float(b) / 10))
    # el lado apareció o se fue
    return "%s %s → %s" % (letra, "—" if a is None else _num(float(a) / 10) + " cm",
                           "—" if b is None else _num(float(b) / 10) + " cm")


def _cambios_de_lados(antes, ahora) -> list:
    if not isinstance(antes, dict):
        return []
    ahora = ahora or {}
    cambios = [_cambio_de_lado(letra, antes.get(letra), ahora.get(letra))
               for letra in sorted(set(antes) | set(ahora))]
    return [c for c in cambios if c]


def _texto_de_angulos(angulos) -> str:
    return ", ".join(_num(x) + "°" for x in angulos or []) or "—"


def _texto_del_cambio(campo: str, antes, ahora) -> str:
    if campo == "cant":
        return "cantidad %s → %s" % (_num(antes), _num(ahora))
    if campo == "diam":
        return "φ%s → φ%s" % (_num(antes), _num(ahora))
    if campo == "largo":
        return "largo %s → %s cm" % (_num(float(antes) / 10), _num(float(ahora or 0) / 10))
    if campo == "angulos":
        return "ángulos %s → %s" % (_texto_de_angulos(antes), _texto_de_angulos(ahora))
    if campo == "radio":
        return "mandril %s → %s mm" % (_num(antes), _num(ahora))
    return "%s %s → %s" % (NOMBRE_CAMPO.get(campo, campo), antes, ahora or "—")


def cambios_en_asa(original: Optional[dict], real: Optional[dict]) -> list:
    """LO QUE CAMBIÓ EN aSa, dicho con sus números (12-nov): [«cantidad 46 → 42», «B 430 → 380 cm»].

    «Editada en aSa» sola no decía qué: el auditor escribió «cantidad deberían ser 42», la
    columna Cant muestra la foto (46) y no se sabía si había quedado en 42. El usuario:
    «sería bueno que cuando registre el cambio de editado en aSa muestre qué es lo que
    cambió». Se compara la FOTO de la auditoría con lo que se leyó de aSa al comprobar
    (`verificado_dato.real`), con las mismas tolerancias que `comparar`. Sólo los campos que
    la foto tiene: las de antes del 6-nov no traen ángulos ni mandril, y eso no es un cambio.
    Lados y largo en cm, como la tabla. Función pura."""
    if not original or not real:
        return []
    out = []
    for campo in CAMPOS_COMPARABLES:
        antes, ahora = original.get(campo), real.get(campo)
        if antes is None or antes == "":
            continue
        if campo == "lados":
            out.extend(_cambios_de_lados(antes, ahora))
        elif not _igual(antes, ahora, campo):
            out.append(_texto_del_cambio(campo, antes, ahora))
    return out


def _items_del_codigo(cc: str, cache: Optional[dict]) -> list:
    """Los ítems de un código, con UNA lectura por código aunque se comprueben varias
    barras de él (lote, cierre) cuando hay caché."""
    if cache is None:
        return _items_de(cc) or []
    if cc not in cache:
        cache[cc] = _items_de(cc) or []
    return cache[cc]


def _barra_comparable(it: dict, base: str) -> Optional[dict]:
    """El ítem de aSa como barra comparable (mm), si es la de esa marca y se pudo leer."""
    if str(it.get("BarMark") or "").strip() != base:
        return None
    from .chequeos import normalizar_asa
    n = normalizar_asa(it, base)
    if not n:
        return None
    lados = {}
    for l in (n.get("lados") or []):
        nombre = str(l.get("nombre") or "").strip().upper()
        if nombre:
            lados[nombre] = l.get("largo")
    return {"diam": n.get("diam"), "cant": n.get("cant"), "largo": n.get("largo"),
            "figura": n.get("figura"), "lados": lados,
            # Con la MISMA función que arma la foto (`elemento-asa` → `lados_de_legangle`), para
            # que la lista se compare contra una lista hecha igual.
            "angulos": lados_de_legangle(it.get("LegAngle"))["angulos"],
            "radio": it.get("PinDiam")}


def _barra_hoy(cc: str, marca: str, cache: Optional[dict] = None) -> Optional[dict]:
    """La barra que aSa tiene HOY en ese código, buscada por su marca.

    La marca puede repetirse dentro de un código —de ahí los `#2` de `refs_de_barras`— así
    que se devuelve la primera: si hay dos con la misma marca, las dos tendrían que estar
    corregidas para que la cubicación esté bien, y comprobar una basta para saber que se
    trabajó. Devuelve los campos ya comparables, en las unidades de aSa (mm)."""
    base = (marca or "").split("#")[0].strip()
    if not cc or not base:
        return None
    # UNA LECTURA POR CÓDIGO aunque se comprueben varias barras de él (lote, cierre).
    for it in _items_del_codigo(cc, cache):
        barra = _barra_comparable(it, base)
        if barra:
            return barra
    return None


def _por_que_no_se_comprueba(item_id: int, origen, desest, corregido) -> Optional[dict]:
    """Los tres casos en que no hay nada que mirar en aSa; None si hay que comprobar."""
    if origen != "asa":
        # La barra de una obra de ArmaHub no vive en aSa: se corrige en la cubicación de
        # acá. Comprobarla es otro trabajo —mirar la tabla `barras`— y mientras no exista,
        # se dice en vez de devolver un «sigue igual» que no significaría nada.
        return {"item_id": item_id, "resultado": "no_aplica",
                "porque": "Es una barra de ArmaHub: la comprobación automática hoy sólo "
                          "mira las obras de aSa."}
    if desest:
        return {"item_id": item_id, "resultado": "no_aplica",
                "porque": "Desestimada por quien cubicó: no hay nada que comprobar."}
    if not corregido:
        return {"item_id": item_id, "resultado": "no_aplica",
                "porque": "Todavía no se declaró corregida."}
    return None


def _donde_y_cual(tipo, cc_nuevo, item_nuevo, marca, ref, cc) -> tuple:
    """(código, marca) donde mirar: el nuevo si se rehízo, el mismo si se corrigió."""
    if tipo == "nuevo":
        return (cc_nuevo or "").strip(), (item_nuevo or marca or ref or "").strip()
    return (cc or "").strip(), (marca or ref or "").strip()


def _comparar_con_lo_declarado(esperado, original, real, tipo) -> tuple:
    return comparar(esperado or {}, original or {}, real or {},
                    "nuevo" if tipo == "nuevo" else "item")


def comprobar_item(cur, item_id: int, cache: Optional[dict] = None) -> dict:
    """Va a mirar UNA barra a aSa y guarda el veredicto.

    DÓNDE MIRAR depende de lo que declaró el auditado, y es el único dato que el sistema no
    puede adivinar: si corrigió la misma barra, se mira su código; si la rehízo en otro
    código, hay que mirar ESE código y ESA marca —la barra vieja va a seguir diciendo lo
    mismo para siempre, y mirarla diría que no se corrigió cuando sí se corrigió—."""
    cur.execute(
        """SELECT i.esperado, i.dato_original, i.tipo_correccion, i.cc_nuevo, i.item_nuevo,
                  i.ref, i.marca, e.cc, i.corregido, i.desestimado, a.origen
             FROM auditoria_items i
             JOIN auditoria_elementos e ON e.id = i.elemento_id
             JOIN auditorias a ON a.id = e.auditoria_id
            WHERE i.id = %s""", (item_id,))
    fila = cur.fetchone()
    if not fila:
        return {"item_id": item_id, "resultado": "no_aplica", "porque": "La barra no existe."}
    (esperado, original, tipo, cc_nuevo, item_nuevo, ref, marca, cc,
     corregido, desest, origen) = fila
    nada_que_mirar = _por_que_no_se_comprueba(item_id, origen, desest, corregido)
    if nada_que_mirar:
        return nada_que_mirar
    donde, cual = _donde_y_cual(tipo, cc_nuevo, item_nuevo, marca, ref, cc)
    try:
        real = _barra_hoy(donde, cual, cache)
    except HTTPException as e:
        # aSa no respondió. NO se escribe nada: dejar `sigue_igual` por una caída de red
        # sería acusar al auditado de no haber hecho su trabajo.
        return {"item_id": item_id, "resultado": "no_aplica",
                "porque": "aSa no respondió por el código %s." % donde,
                "reintentable": True, "detalle": str(getattr(e, "detail", e))[:200]}
    resultado, porque = _comparar_con_lo_declarado(esperado, original, real, tipo)
    cur.execute(
        """UPDATE auditoria_items
              SET verificado = %s, verificado_el = now(), verificado_dato = %s
            WHERE id = %s""",
        (resultado, _json({"porque": porque, "donde": donde, "marca": cual,
                           "real": real or None}), item_id))
    return {"item_id": item_id, "ref": ref, "resultado": resultado, "porque": porque,
            "donde": donde, "marca": cual}


@router.post("/auditorias/{auditoria_id}/comprobar")
def comprobar(auditoria_id: int, user=Depends(get_current_user)):
    """COMPRUEBA A PEDIDO todas las barras declaradas corregidas de esta auditoría.

    Existe aparte del barrido automático por lo mismo que en el módulo de chequeos: el
    auditado acaba de corregir y quiere ver el resultado ahora, no mañana a las seis."""
    _puede_ver(user)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT i.id FROM auditoria_items i
                     JOIN auditoria_elementos e ON e.id = i.elemento_id
                    WHERE e.auditoria_id = %s AND """ + SQL_BARRA_CON_ACCION + """
                      AND i.corregido AND NOT i.desestimado
                    ORDER BY i.id""", (auditoria_id,))
            ids = [r[0] for r in cur.fetchall()]
            salida = [comprobar_item(cur, i) for i in ids]
            # Los elementos y la auditoría se re-derivan: comprobar puede cerrarla.
            cur.execute(
                "SELECT DISTINCT elemento_id FROM auditoria_items WHERE id = ANY(%s)", (ids,))
            for (eid,) in cur.fetchall():
                cur.execute("UPDATE auditoria_elementos SET accion_estado = %s WHERE id = %s",
                            (_accion_de_items(cur, eid), eid))
            _recalcular(cur, auditoria_id)
            audit(user.get("email", "?"), "auditoria_comprobada",
                  "%d barra(s): %d ok" % (len(salida),
                                          sum(1 for s in salida if s["resultado"] == "ok")),
                  "auditoria", str(auditoria_id))
    aud = detalle(auditoria_id, user)
    aud["comprobacion"] = salida
    return aud


class AccionBody(BaseModel):
    estado: str
    nota: Optional[str] = None


class ItemBody(BaseModel):
    ref: str
    marca: Optional[str] = None
    conforme: bool
    observacion: Optional[str] = None
    # LO QUE DEBERÍA DECIR LA BARRA: {"A": 120, "cant": 103}. Las llaves son las columnas
    # de la grilla. Un texto libre —«la cantidad debe ser 103»— no se puede comparar con
    # nada; esto sí, y es lo que después deja que el sistema compruebe la corrección sin
    # que nadie tenga que mirar.
    esperado: Optional[dict] = None
    # CÓMO ESTABA LA BARRA CUANDO SE AUDITÓ, tal como la vio el auditor. Es el ANTES, y sin
    # él no se puede comprobar nada: para decir «esto cambió» hace falta con qué comparar.
    # Lo manda el navegador porque es exactamente lo que tenía en pantalla; el backend no
    # lo tiene a mano sin volver a pedirle la barra a aSa, y esa barra ya sería otra foto.
    original: Optional[dict] = None


class RevisionBody(BaseModel):
    """La revisión de UN elemento: el veredicto de cada barra y la severidad del conjunto."""
    items: List[ItemBody] = []
    hallazgo: Optional[str] = None     # severidad; si no viene, se deriva de las barras
    # LA CAUSA YA NO VIENE ACÁ (8-oct). El auditor ve QUÉ está mal; el POR QUÉ lo sabe
    # quien lo hizo, y lo clasifica al responder — por ítem, no por elemento. Vive en
    # `auditoria_items.causa` y entra por /items/{id}/causa.
    texto: Optional[str] = None        # opcional: lo que se encontró ya está en las barras
    # Si hay nota: «comentario» o «tratamiento» (12-nov). Con nota es obligatorio elegir.
    nota_trato: Optional[str] = None


def severidad_derivada(items, severidad: Optional[str]) -> str:
    """El hallazgo DEL ELEMENTO a partir de sus barras. Si todas están conformes es
    conforme y no hay nada que elegir; si alguna no lo está, manda lo que dijo el auditor
    y, si no dijo nada, se asume HALLAZGO —nunca se suaviza a «observación» por omisión,
    porque eso borraría la acción—. Función pura."""
    if not items:
        return severidad or "conforme"
    if all(getattr(i, "conforme", None) if not isinstance(i, dict) else i.get("conforme") for i in items):
        return "conforme"
    if severidad in ("observacion", "hallazgo"):
        return severidad
    return "hallazgo"


@router.put("/auditorias/{auditoria_id}/elementos/{elemento_id}/revision")
def guardar_revision(auditoria_id: int, elemento_id: int, body: RevisionBody,
                     request: Request, user=Depends(get_current_user)):
    """Guarda la revisión completa de un elemento: cada barra con su veredicto y, si hay
    alguna no conforme, la severidad del conjunto. La causa no: ésa la pone el auditado.

    Una barra NO conforme EXIGE decir qué tiene: sin eso no es evidencia, y el cubicador
    no sabría qué corregir."""
    _puede_auditar(user)
    email = user.get("email", "?")
    hallazgo, malas, texto, trato = _validar_revision(body)
    es_nc = hallazgo in ("hallazgo",)
    with get_conn() as conn:
        with conn.cursor() as cur:
            _solo_antes_de_enviar(cur, auditoria_id, user)
            cur.execute(
                """SELECT e.nombre, e.cubicado_por, e.accion_estado, a.codigo, a.obra, e.cc
                     FROM auditoria_elementos e JOIN auditorias a ON a.id = e.auditoria_id
                    WHERE e.id = %s AND e.auditoria_id = %s""", (elemento_id, auditoria_id))
            el = cur.fetchone()
            if not el:
                raise HTTPException(status_code=404, detail="Ese elemento no es de esta auditoría.")
            nombre, cubico, accion_previa, codigo, obra, cc = el
            # El nombre es sólo del elemento: en un aviso suelto hay que decir el código,
            # o el cubicador no sabe en cuál de sus veinte códigos mirar.
            nombre = " · ".join(x for x in (cc, nombre) if x)
            if body.items:
                _guardar_barras_de_la_revision(cur, elemento_id, body.items, email)
            # `causa` no se toca: el auditor dejó de escribirla, y la columna se conserva
            # porque las auditorías viejas la tienen y borrarla sería perder lo clasificado.
            # La nota que pasa a requerir tratamiento parte pendiente; si vuelve a ser
            # comentario, lo que ya respondió el auditado se conserva: no es nuestro.
            cur.execute(
                """UPDATE auditoria_elementos
                      SET hallazgo = %s, texto = %s, revisado_por = %s, revisado_el = now(),
                          nota_trato = %s,
                          nota_estado = CASE WHEN %s = 'tratamiento'
                                             THEN COALESCE(nota_estado, 'pendiente') ELSE nota_estado END
                    WHERE id = %s""",
                (hallazgo, texto or None, email, trato, trato, elemento_id))
            # EL ESTADO DEL ELEMENTO SE DERIVA de sus barras y de su nota (12-nov), con la
            # misma regla que usa todo el resto.
            cur.execute("UPDATE auditoria_elementos SET accion_estado = %s WHERE id = %s",
                        (_accion_de_items(cur, elemento_id) if es_nc else None, elemento_id))
            cerro = _recalcular(cur, auditoria_id)
            audit(email, "auditoria_revision",
                  "%s · %s: %s (%d barras, %d no conformes)" % (codigo, nombre, hallazgo,
                                                                len(body.items), len(malas)),
                  "auditoria", str(auditoria_id))
    if es_nc and cubico and accion_previa != "verificada":
        _avisar(cubico, "Auditoría %s · %s: %s en %s. %s" % (codigo, obra, _NOMBRE[hallazgo], nombre, texto[:120]))
    aud = detalle(auditoria_id, user)
    if cerro:
        aud["correo_cierre"] = _avisar_auditoria_cerrada(aud, request)
    return aud


def _exigir_observacion_en_las_malas(items) -> None:
    """Una barra NO conforme EXIGE decir qué tiene: sin eso no es evidencia."""
    for it in items:
        if not it.conforme and not (it.observacion or "").strip():
            raise HTTPException(status_code=400,
                                detail="La barra %s está marcada no conforme: di qué tiene." % it.ref)


def _trato_de_la_nota(body: RevisionBody, texto: str) -> Optional[str]:
    """LA NOTA: COMENTARIO O TRATAMIENTO (12-nov). La elige el auditor, y si escribió nota es
    obligatorio elegir: sin eso el auditado no sabe si tiene que responderla."""
    trato = ((body.nota_trato or "").strip() or None) if texto else None
    if texto and trato not in NOTA_TRATOS:
        raise HTTPException(status_code=400,
                            detail="Elige si la nota del elemento es un Comentario o Requiere tratamiento.")
    return trato


def _validar_revision(body: RevisionBody) -> tuple:
    """Todo lo que se comprueba de la revisión ANTES de tocar la base. Devuelve
    (hallazgo del elemento, barras no conformes, texto, trato de la nota)."""
    _exigir_observacion_en_las_malas(body.items)
    hallazgo = severidad_derivada(body.items, body.hallazgo)
    if hallazgo not in HALLAZGOS:
        raise HTTPException(status_code=422, detail="Hallazgo no válido: " + " / ".join(HALLAZGOS))
    malas = [it for it in body.items if not it.conforme]
    # CADA COSA EN SU CAMPO (8-oct). Antes, si el auditor no escribía una observación
    # general, acá se le metía la concatenación de lo que había dicho barra por barra. El
    # resultado era que en el informe «10mmA34: cantidad debe ser 103 · 10mmA5: cantidad
    # debe ser 103» aparecía en la misma columna que un comentario del elemento entero, y
    # no había forma de distinguir uno de otro. Lo cazó el usuario leyendo el resumen.
    #
    # Son dos cosas distintas y se guardan distinto: lo de cada barra vive en su fila de
    # `auditoria_items` —que es donde dice a qué barra le pasa—, y `texto` es sólo lo que
    # el auditor escribió del elemento. Quien arma el informe las junta al mostrarlas.
    texto = (body.texto or "").strip()
    # La evidencia no se pierde por esto: toda barra no conforme está obligada a decir qué
    # tiene (se valida arriba). Sólo hace falta pedir un texto cuando no hay barra alguna
    # que lo explique, que es el caso de un elemento marcado sin revisar sus barras.
    if hallazgo != "conforme" and not texto and not malas:
        raise HTTPException(status_code=400, detail="Di qué encontraste: un hallazgo sin texto no es evidencia.")
    # Si la nota requiere tratamiento es un hallazgo del elemento aunque todas sus barras
    # estén bien: «falta un cabezal» no se puede marcar en ninguna barra, porque la que
    # falta no está.
    trato = _trato_de_la_nota(body, texto)
    if trato == NOTA_TRATAMIENTO:
        hallazgo = HALLAZGO_ABRE_ACCION
    return hallazgo, malas, texto, trato


def _guardar_barras_de_la_revision(cur, elemento_id: int, items, email: str) -> None:
    """Una fila por barra revisada; si ya estaba, se actualiza el veredicto."""
    cur.executemany(
        """INSERT INTO auditoria_items (elemento_id, ref, marca, conforme, observacion,
                                        esperado, dato_original, revisado_por, revisado_el)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s, now())
           ON CONFLICT (elemento_id, ref) DO UPDATE SET
               marca = EXCLUDED.marca, conforme = EXCLUDED.conforme,
               observacion = EXCLUDED.observacion, esperado = EXCLUDED.esperado,
               -- EL ANTES NO SE PISA si ya estaba: es la foto del momento en
               -- que se auditó, y volver a guardar la revisión más tarde
               -- traería una barra que puede haber cambiado en el medio.
               dato_original = COALESCE(auditoria_items.dato_original, EXCLUDED.dato_original),
               revisado_por = EXCLUDED.revisado_por, revisado_el = now()""",
        [(elemento_id, it.ref, it.marca, it.conforme,
          (it.observacion or "").strip() or None,
          _json(it.esperado) if it.esperado else None,
          _json(it.original) if it.original else None, email)
         for it in items])


@router.put("/auditorias/{auditoria_id}/elementos/{elemento_id}/accion")
def mover_accion(auditoria_id: int, elemento_id: int, body: AccionBody, user=Depends(get_current_user)):
    """Mueve a mano el estado de la acción de un elemento.

    PUERTA DE ADMINISTRACIÓN, no el flujo (8-oct). El flujo es por barra: el auditado
    declara la corrección en /items/{id}/correccion y el estado del elemento se DERIVA de
    sus barras (`_accion_de_items`). Esto queda para desatascar un caso suelto —una barra
    que ya no existe en aSa, un elemento que nació mal— y por eso no lo llama ninguna
    pantalla. Verificar sigue pidiendo ser el auditor o administración: si lo pudiera hacer
    el mismo que corrigió, la verificación no verificaría nada."""
    email = user.get("email", "?")
    if body.estado not in ACCIONES:
        raise HTTPException(status_code=422, detail="Estado no válido: " + " / ".join(ACCIONES))
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT e.accion_estado, e.cubicado_por, e.nombre, a.auditor, a.codigo
                     FROM auditoria_elementos e JOIN auditorias a ON a.id = e.auditoria_id
                    WHERE e.id = %s AND e.auditoria_id = %s""", (elemento_id, auditoria_id))
            fila = cur.fetchone()
            if not fila:
                raise HTTPException(status_code=404, detail="Ese elemento no es de esta auditoría.")
            actual, cubico, nombre, auditor, codigo = fila
            if actual is None:
                raise HTTPException(status_code=400, detail="Ese elemento no tiene una no conformidad.")
            _exigir_quien_mueve_la_accion(user, body, cubico, auditor)
            cur.execute(
                """UPDATE auditoria_elementos SET accion_estado = %s, accion_por = %s,
                          accion_el = now(), accion_nota = %s WHERE id = %s""",
                (body.estado, email, (body.nota or "").strip() or None, elemento_id))
            audit(email, "auditoria_accion", f"{codigo} · {nombre}: {body.estado}", "auditoria", str(auditoria_id))
    if body.estado == "corregida" and auditor:
        _avisar(auditor, f"Auditoría {codigo}: {nombre} fue corregida. Falta verificar.")
    return detalle(auditoria_id, user)


def _exigir_quien_mueve_la_accion(user: dict, body: AccionBody, cubico, auditor) -> None:
    """QUIÉN PUEDE EMPUJAR ESTO (15-oct). No lo llama ninguna pantalla, pero es un
    PUT abierto: sin esta puerta cualquier usuario con sesión podía dejar sus
    propias no conformidades en «corregida» por la API, sin RCA y sin pasar por
    sus barras. Queda para el auditor, administración y el cubicado."""
    email = user.get("email", "?")
    es_admin = user.get("role") in ("admin", "admin_calidad")
    if email != auditor and not es_admin and email != cubico:
        raise HTTPException(status_code=403,
                            detail="Esa acción es del auditor, del cubicador auditado o de "
                                   "administración.")
    if body.estado == "verificada" and email != auditor and not es_admin:
        raise HTTPException(status_code=403, detail="Verificar es del auditor de esta auditoría.")


class CorreccionBody(BaseModel):
    """Lo que declara el AUDITADO sobre una barra que le marcaron."""
    corregido: bool = True
    # QUÉ SE HIZO, OBLIGATORIO AL RESOLVER (6-nov). Era opcional —«un posible comentario
    # en caso de que haya alguna consideración mixta»—; el usuario lo dejó fijo: «dejamos
    # siempre al final un campo de texto obligatorio… ese se debe llenar siempre». La
    # observación del auditor es un texto, y la respuesta también.
    nota: Optional[str] = None
    # `item` = se corrigió la misma barra, y entonces el sistema puede ir a mirarla.
    # `nuevo` = se hizo un ítem o un código nuevo, y entonces NO puede: la barra vieja va
    # a seguir diciendo lo mismo para siempre y comprobarla diría que no se corrigió.
    tipo: str = "item"
    cc_nuevo: Optional[str] = None
    # LA MARCA DENTRO DEL CÓDIGO NUEVO. Sin ella habría que adivinar cuál de las barras del
    # código nuevo reemplaza a ésta, y comprobar se volvería imposible. Si no se indica, se
    # asume que conservó la misma marca, que es lo habitual.
    item_nuevo: Optional[str] = None


def _solo_si_enviada(cur, auditoria_id: int) -> None:
    """Antes del envío la auditoría no existe para el auditado, así que tampoco puede
    accionar sobre ella. Se comprueba en el BACKEND y no sólo escondiendo el botón: el
    panel se puede quedar abierto de antes, y una auditoría se puede reabrir mientras
    alguien la tiene en pantalla."""
    cur.execute("SELECT enviada_el FROM auditorias WHERE id = %s", (auditoria_id,))
    fila = cur.fetchone()
    if not fila or not fila[0]:
        raise HTTPException(status_code=409,
                            detail="Esta auditoría todavía no fue enviada: el auditor la "
                                   "está revisando.")


def _solo_antes_de_enviar(cur, auditoria_id: int, user) -> tuple:
    """LO QUE MARCÓ EL AUDITOR QUEDA FIRME AL ENVIAR, y sólo lo escribe él.

    Faltaban las dos mitades: cualquier cubicador podía abrir una auditoría ajena y
    cambiar lo que el auditor marcó, y podía hacerlo DESPUÉS de enviada —o sea mientras el
    auditado corregía contra ese mismo texto—. Un registro de calidad que se puede
    reescribir por detrás no prueba nada, y acá hay plazos colgando de esa fecha.

    Para cambiar algo después del envío está REABRIR, que es del auditor y queda escrito.
    """
    fila = _solo_el_auditor(cur, auditoria_id, user)
    if fila[4]:   # enviada_el
        raise HTTPException(
            status_code=409,
            detail="Esta auditoría ya se envió: lo que marcaste quedó firme y el auditado "
                   "está trabajando sobre eso. Si hay que cambiarlo, reábrela primero.")
    return fila


def _barra_del_auditado(cur, auditoria_id: int, item_id: int, user) -> tuple:
    """La barra marcada, comprobando que quien pregunta pueda tocarla.

    QUIÉN PUEDE: quien cubicó, o administración. El auditor no corrige ni clasifica lo que
    él mismo marcó —sería juez y parte— y el resto no tiene nada que hacer acá. Está en una
    función porque lo piden los dos verbos del auditado (corregir y clasificar) y la regla
    tiene que ser LA MISMA en los dos: dos copias se desincronizan."""
    cur.execute(
        """SELECT i.elemento_id, i.conforme, i.ref, e.cubicado_por, e.nombre,
                  a.codigo, a.auditor
             FROM auditoria_items i
             JOIN auditoria_elementos e ON e.id = i.elemento_id
             JOIN auditorias a ON a.id = e.auditoria_id
            WHERE i.id = %s AND e.auditoria_id = %s""", (item_id, auditoria_id))
    fila = cur.fetchone()
    if not fila:
        raise HTTPException(status_code=404, detail="Esa barra no es de esta auditoría.")
    if fila[1] is not False:
        raise HTTPException(status_code=400, detail="Esa barra no tiene nada que corregir.")
    # YA NO EXIGE SER EL DUEÑO (21-oct): cualquier cubicador puede resolverla, y si no es
    # la suya, al dueño le llega aviso (`_avisar_si_ajeno`, desde quien llama). Lo pidió
    # el usuario: hay que poder avanzar cuando el que cubicó no está.
    return fila


def _elemento_del_auditado(cur, auditoria_id: int, elemento_id: int, user) -> tuple:
    """EL COMENTARIO SUELTO DEL ELEMENTO, comprobando que quien pregunta pueda resolverlo.

    POR QUÉ EXISTE (15-oct). El hallazgo es por barra, pero NO TODO HALLAZGO ES DE UNA
    BARRA: «falta trabas de muro» no se puede colgar de ninguna, porque la barra que falta
    no está. El auditor lo escribe en el comentario del elemento y hasta hoy ese comentario
    no tenía dónde resolverse: el auditado lo leía y el elemento quedaba pendiente para
    siempre. El usuario lo dijo así: «el comentario general queda para que lo trate el
    auditado, pero falta algún check para resolver el comentario que quede».

    Mismo dueño que la barra: quien cubicó, o administración. Y sólo si el auditor eligió
    que la nota requiere tratamiento (12-nov), tenga o no barras marcadas el elemento."""
    cur.execute(
        """SELECT e.cubicado_por, e.nombre, e.hallazgo, e.texto, e.causa, e.accion_estado,
                  a.codigo, a.auditor, e.nota_trato
             FROM auditoria_elementos e
             JOIN auditorias a ON a.id = e.auditoria_id
            WHERE e.id = %s AND e.auditoria_id = %s""", (elemento_id, auditoria_id))
    fila = cur.fetchone()
    if not fila:
        raise HTTPException(status_code=404, detail="Ese elemento no es de esta auditoría.")
    cubico, nombre, hallazgo, texto, _causa, _accion, _codigo, _auditor, trato = fila
    if hallazgo != HALLAZGO_ABRE_ACCION:
        raise HTTPException(status_code=400, detail="Ese elemento no tiene una no conformidad.")
    if not (texto or "").strip():
        raise HTTPException(status_code=400,
                            detail="Ese elemento no tiene nota que resolver.")
    # TENGA O NO BARRAS MARCADAS (12-nov): decide lo que eligió el auditor. Antes se
    # respondía sólo sin barras marcadas, y con barras la nota no la contestaba nadie.
    if trato != NOTA_TRATAMIENTO:
        raise HTTPException(status_code=400,
                            detail="Esa nota es un comentario del auditor: no se responde.")
    # Igual que la barra (21-oct): cualquiera lo resuelve; al dueño, aviso.
    return fila


class ResolucionBody(BaseModel):
    """CÓMO EL AUDITADO RESUELVE EL COMENTARIO DE UN ELEMENTO. Las mismas tres cosas que
    hace sobre una barra, porque es la misma pregunta a otra escala: si aplica, por qué
    pasó, y si ya quedó arreglado en aSa."""
    aplica: bool = True
    causa: Optional[str] = None
    causa_categoria: Optional[str] = None
    causa_texto: Optional[str] = None
    corregido: bool = False
    nota: Optional[str] = None
    # Resuelto en un código nuevo (6-nov). No hay barra que comprobar: queda dicho dónde.
    tipo: str = "item"
    cc_nuevo: Optional[str] = None


@router.put("/auditorias/{auditoria_id}/elementos/{elemento_id}/resolucion")
def resolver_comentario(auditoria_id: int, elemento_id: int, body: ResolucionBody,
                        user=Depends(get_current_user)):
    """El auditado resuelve el comentario suelto del elemento: aplica o no, por qué pasó, y
    si ya lo corrigió. Mismas reglas que la barra —RCA antes de darlo por corregido, y sólo
    con la auditoría enviada—, porque es el mismo trabajo sobre lo que no cabe en una
    barra."""
    _puede_ver(user)
    email = user.get("email", "?")
    with get_conn() as conn:
        with conn.cursor() as cur:
            fila = _elemento_del_auditado(cur, auditoria_id, elemento_id, user)
            nombre, causa_hoy, codigo = fila[1], fila[4], fila[6]
            _solo_si_enviada(cur, auditoria_id)
            causa = (body.causa or "").strip() or causa_hoy
            nota = (body.nota or "").strip() or None
            estado, causa = _estado_de_la_resolucion(body, causa, nota)
            cur.execute(
                """UPDATE auditoria_elementos
                      SET causa = %s, causa_categoria = %s, causa_texto = %s,
                          nota_estado = %s, accion_nota = %s, accion_por = %s,
                          accion_el = now(), accion_cc_nuevo = %s
                    WHERE id = %s""",
                (causa, (body.causa_categoria or "").strip() or None,
                 (body.causa_texto or "").strip() or None, estado, nota, email,
                 _cc_nuevo_de_la_resolucion(body, estado), elemento_id))
            # El estado del ELEMENTO se deriva (12-nov): la nota y, si tiene, sus barras.
            cur.execute("UPDATE auditoria_elementos SET accion_estado = %s WHERE id = %s",
                        (_accion_de_items(cur, elemento_id), elemento_id))
            _recalcular(cur, auditoria_id)
            audit(email, "auditoria_resolucion",
                  "%s · %s: %s%s" % (codigo, nombre, estado,
                                     _rca_en_el_registro(causa, causa_hoy, body.aplica)),
                  "auditoria", str(auditoria_id))
    _avisar_de_la_resolucion(user, email, fila, estado)
    return detalle(auditoria_id, user)


def _estado_de_la_resolucion(body: ResolucionBody, causa, nota) -> tuple:
    """(estado de la nota, causa que queda) según lo que respondió el auditado."""
    if not body.aplica:
        # NO APLICA. Igual que la barra desestimada: no traba el elemento, pero
        # pide el motivo —sin motivo, «no aplica» es borrar el hallazgo— y queda
        # escrito quién lo dijo, para que el auditor lo pueda objetar.
        if not nota:
            raise HTTPException(status_code=400,
                                detail="Si no aplica, di por qué: sin motivo esto "
                                       "es borrar el hallazgo.")
        # EL RCA SE VA (20-oct). Lo pidió el usuario: «al presionar no aplica no se
        # debe ingresar RCA, este se borra o queda sin efecto, para que no
        # distorsione data». Y tiene razón de fondo: el indicador de causas de la
        # auditoría —interno de este módulo; NO es el Pareto de los reclamos y no se
        # mezcla con él— cuenta por qué pasaron los errores, y un hallazgo que no
        # correspondía no es un error: dejarle su causa le daría peso a una causa que
        # nunca existió. Cuál era queda en el registro, abajo.
        causa = None
        body.causa_categoria = body.causa_texto = None
        return "desestimada", causa
    if body.corregido:
        if not causa:
            raise HTTPException(
                status_code=400,
                detail="Antes de darlo por corregido, clasifica por qué pasó (RCA).")
        if len(nota or "") < MIN_NOTA:
            raise HTTPException(status_code=400, detail=FALTA_NOTA)
        if body.tipo == "nuevo" and not (body.cc_nuevo or "").strip():
            raise HTTPException(status_code=400,
                                detail="Si quedó en un código nuevo, di cuál.")
        return "corregida", causa
    return "pendiente", causa


def _cc_nuevo_de_la_resolucion(body: ResolucionBody, estado: str) -> Optional[str]:
    """El código donde quedó resuelto, sólo si se resolvió en uno nuevo."""
    if estado == "corregida" and body.tipo == "nuevo":
        return (body.cc_nuevo or "").strip() or None
    return None


def _rca_en_el_registro(causa, causa_hoy, aplica: bool) -> str:
    """Lo que el registro dice del RCA: el elegido, o cuál se quitó al dejarlo sin efecto."""
    if causa:
        return " (%s)" % causa
    if causa_hoy and not aplica:
        return " — se quitó el RCA %s" % causa_hoy
    return ""


def _avisar_de_la_resolucion(user: dict, email: str, fila, estado: str) -> None:
    """Al auditor, si quedó resuelto o sin efecto; y al dueño del elemento, si lo resolvió otro."""
    nombre, codigo, auditor = fila[1], fila[6], fila[7]
    if estado in ("corregida", "desestimada") and auditor:
        _avisar(auditor, "Auditoría %s: %s — el comentario del elemento quedó %s."
                % (codigo, nombre, "sin efecto" if estado == "desestimada" else "resuelto"))
    _avisar_si_ajeno(user, fila[0], "Auditoría %s · %s: %s dejó el comentario del elemento %s en tu lugar."
                     % (codigo, nombre, email.split("@")[0],
                        {"corregida": "resuelto", "desestimada": "sin efecto"}.get(estado, "por resolver")))


class CausaBody(BaseModel):
    """LA CAUSA RAÍZ DE UNA BARRA, como la clasifica quien respondió.

    Va aparte de la corrección a propósito: entender por qué pasó y arreglarlo son dos
    momentos distintos —se puede clasificar antes de corregir, o reclasificar después—, y
    obligar a hacer los dos de una vez haría que nadie clasifique."""
    causa: str                             # el código de la sub-causa del Ishikawa
    causa_categoria: Optional[str] = None  # la M a la que pertenece
    causa_texto: Optional[str] = None      # la sub-causa, como se leyó al elegirla


@router.put("/auditorias/{auditoria_id}/items/{item_id}/causa")
def clasificar_item(auditoria_id: int, item_id: int, body: CausaBody,
                    user=Depends(get_current_user)):
    """EL AUDITADO CLASIFICA POR QUÉ PASÓ, barra por barra.

    Lo pidió el usuario: «sacarlo de la auditoría y dejarlo para que el cubicador que
    responde clasifique... como es por ITEM, debiera ser un Ishikawa por ítem».

    Y NO SE MEZCLA CON EL DE LOS RECLAMOS: esto vive en `auditoria_items`, los reclamos en
    `reclamos`, y ningún reporte de reclamos lee esta tabla. Un hallazgo de auditoría no es
    un reclamo del cliente —el primero lo encontramos nosotros antes de fabricar, el
    segundo lo encontró el cliente después— y sumarlos daría un Pareto que no describe
    ninguna de las dos cosas. Lo que hoy comparten es el CATÁLOGO de causas, que es el
    Ishikawa del área Cubicaciones."""
    _puede_ver(user)
    email = user.get("email", "?")
    codigo_causa = (body.causa or "").strip()
    if not codigo_causa:
        raise HTTPException(status_code=400, detail="Elige una causa.")
    with get_conn() as conn:
        with conn.cursor() as cur:
            _, _, ref, cubico, nombre, codigo, _ = _barra_del_auditado(cur, auditoria_id, item_id, user)
            _solo_si_enviada(cur, auditoria_id)
            # LO QUE NO APLICA NO SE CLASIFICA (5-nov). Al dejarla sin efecto se le borra la
            # causa para que no pese en el indicador; dejar ponérsela después era volver a
            # meterla por la otra puerta.
            cur.execute("SELECT desestimado FROM auditoria_items WHERE id = %s", (item_id,))
            if (cur.fetchone() or [False])[0]:
                raise HTTPException(status_code=400,
                                    detail="Esa barra no aplica: no lleva RCA. Si sí aplica, vuelve a marcarla «Aplica».")
            cur.execute(
                """UPDATE auditoria_items
                      SET causa = %s, causa_categoria = %s, causa_texto = %s,
                          causa_por = %s, causa_el = now()
                    WHERE id = %s""",
                (codigo_causa, (body.causa_categoria or "").strip() or None,
                 (body.causa_texto or "").strip() or None, email, item_id))
            audit(email, "auditoria_causa",
                  "%s · %s · %s: %s" % (codigo, nombre, ref, codigo_causa),
                  "auditoria", str(auditoria_id))
    _avisar_si_ajeno(user, cubico, "Auditoría %s · %s · %s: %s clasificó la causa (%s) en tu lugar."
                     % (codigo, nombre, ref, email.split("@")[0], codigo_causa))
    return detalle(auditoria_id, user)


@router.put("/auditorias/{auditoria_id}/items/{item_id}/correccion")
def corregir_item(auditoria_id: int, item_id: int, body: CorreccionBody,
                  user=Depends(get_current_user)):
    """EL AUDITADO DECLARA QUE CORRIGIÓ UNA BARRA.

    Es suyo y de nadie más: el auditor declara el hallazgo y ahí termina su trabajo. Y lo
    que declara acá es un DICHO, no una comprobación — eso lo hace el sistema aparte, y
    por eso se guardan en campos distintos."""
    _puede_ver(user)
    email = user.get("email", "?")
    _validar_correccion(body)
    with get_conn() as conn:
        with conn.cursor() as cur:
            elemento_id, _, ref, cubico, nombre, codigo, auditor = \
                _barra_del_auditado(cur, auditoria_id, item_id, user)
            _solo_si_enviada(cur, auditoria_id)
            if body.corregido:
                _exigir_causa_antes_de_corregir(cur, item_id)
            cur.execute(
                """UPDATE auditoria_items
                      SET corregido = %s, corregido_por = %s,
                          corregido_el = CASE WHEN %s THEN now() END,
                          nota_correccion = %s, tipo_correccion = %s, cc_nuevo = %s,
                          item_nuevo = %s,
                          -- Lo comprobado antes era de la corrección anterior: se borra, y
                          -- si esto es una corrección nueva se vuelve a comprobar abajo.
                          verificado = NULL, verificado_el = NULL, verificado_dato = NULL
                    WHERE id = %s""",
                _params_de_correccion(body, email, item_id))
            # SE COMPRUEBA AL MARCAR, NO DE NOCHE (6-nov). La fila dice en el acto si la
            # barra se editó en aSa; esperar a la noche era dejar al cubicador sin poder
            # cerrar hasta el día siguiente. Una lectura del código a aSa.
            if body.corregido:
                _comprobar_al_marcar(cur, [item_id])
            accion = _accion_de_items(cur, elemento_id)
            cur.execute("UPDATE auditoria_elementos SET accion_estado = %s WHERE id = %s",
                        (accion, elemento_id))
            audit(email, "auditoria_correccion",
                  "%s · %s · %s: %s" % (codigo, nombre, ref,
                                        "corregida" if body.corregido else "reabierta"),
                  "auditoria", str(auditoria_id))
    _avisar_de_la_correccion(user, email, body, (codigo, nombre, ref, auditor, cubico))
    return detalle(auditoria_id, user)


def _validar_correccion(body: CorreccionBody) -> None:
    if body.tipo not in ("item", "nuevo"):
        raise HTTPException(status_code=422, detail="Tipo no válido: item / nuevo.")
    if body.corregido and body.tipo == "nuevo" and not (body.cc_nuevo or "").strip():
        raise HTTPException(status_code=400,
                            detail="Si se hizo un código nuevo, hay que decir cuál: sin eso "
                                   "nadie puede ir a buscarlo después.")
    if body.corregido and len((body.nota or "").strip()) < MIN_NOTA:
        raise HTTPException(status_code=400, detail=FALTA_NOTA)


def _exigir_causa_antes_de_corregir(cur, item_id: int) -> None:
    """SIN CAUSA NO SE DA POR CORREGIDA. Lo fijó el usuario (13-oct): «no se puede
    presionar resuelto si no se clasifica el Ishikawa».

    Y no es burocracia: una corrección sin causa arregla la barra y deja el
    problema vivo. El Pareto de causas es lo único que dice si el error se repite
    por el plano, por la figura o por la digitación, y se llena acá o no se llena.
    Dejar sin efecto NO la pide: ahí no hubo error que explicar, y su motivo ya
    va escrito y firmado."""
    cur.execute("SELECT causa FROM auditoria_items WHERE id = %s", (item_id,))
    if not (cur.fetchone() or [None])[0]:
        raise HTTPException(
            status_code=400,
            detail="Antes de darla por corregida, clasifica por qué pasó (RCA). "
                   "Sin eso se arregla la barra y el problema queda vivo.")


def _texto_o_none(valor) -> Optional[str]:
    """El texto sin espacios sobrantes, o None si queda vacío."""
    return (valor or "").strip() or None


def _params_de_correccion(body: CorreccionBody, email: str, item_id: int) -> tuple:
    return (body.corregido, email if body.corregido else None, body.corregido,
            _texto_o_none(body.nota),
            body.tipo if body.corregido else None,
            _texto_o_none(body.cc_nuevo) if body.corregido else None,
            _texto_o_none(body.item_nuevo) if body.corregido else None,
            item_id)


def _avisar_de_la_correccion(user: dict, email: str, body: CorreccionBody, datos: tuple) -> None:
    """Al auditor, si quedó resuelta; y al dueño de la barra, si la resolvió otro."""
    codigo, nombre, ref, auditor, cubico = datos
    if body.corregido and auditor:
        _avisar(auditor, "Auditoría %s: %s · %s quedó resuelta." % (codigo, nombre, ref))
    _avisar_si_ajeno(user, cubico, "Auditoría %s · %s · %s: %s la marcó %s en tu lugar."
                     % (codigo, nombre, ref, email.split("@")[0],
                        "resuelta" if body.corregido else "por resolver otra vez"))


# EL TEXTO DE LA LÍNEA (6-nov): el mismo mínimo para Resuelto en CC, Resuelto en nuevo CC
# y No aplica. Diez caracteres es lo que ya pedía el «no aplica».
MIN_NOTA = 10
FALTA_NOTA = ("Escribe qué hiciste: el texto de la línea es obligatorio y lo lee quien "
              "auditó.")


# LOS MOTIVOS POR LOS QUE UN HALLAZGO DE AUDITORÍA NO APLICA (21-oct). Mismo mecanismo
# que en la revisión de barras —una lista y una explicación— para poder leer después lo que
# el texto libre esconde: si muchos marcan «criterio acordado con el auditor», el problema
# está en el criterio. Son las razones de ESTE módulo —acá lo marcó una persona mirando la
# barra, no una regla—, y las palabras las fija el usuario.
MOTIVOS_NO_APLICA_AUD = {
    "correcto": "Lo observado era correcto",
    "ya_corregido": "Ya estaba corregido antes de la auditoría",
    "acordado": "Criterio acordado con el auditor",
    "otro": "Otro (explicar)",
}


class DesestimarBody(BaseModel):
    """El auditado dice que lo observado no corresponde: por qué (lista) y la explicación."""
    motivo: str
    desestimado: bool = True
    motivo_tipo: Optional[str] = None


@router.put("/auditorias/{auditoria_id}/items/{item_id}/desestimar")
def desestimar_item(auditoria_id: int, item_id: int, body: DesestimarBody,
                    user=Depends(get_current_user)):
    """EL AUDITADO DESESTIMA UN HALLAZGO, con su motivo.

    Lo pidió el usuario: «el cubicador auditado podría resolver que la observación del
    auditor no es la correcta, pero debe tener un botón que le permita marcar como lista la
    barra donde desestime la corrección (suponiendo que el auditor tuviese mal un
    criterio)». Y es correcto que exista: el auditor se puede equivocar, y sin esta salida
    el auditado sólo podría elegir entre corregir algo que está bien o dejar la barra
    abierta para siempre.

    QUÉ HACE Y QUÉ NO. La barra deja de estar abierta —no traba el cierre ni cuenta como
    pendiente— pero NO desaparece: se cuenta en su propia columna, el auditor recibe el
    aviso y queda quién lo hizo, cuándo y por qué. Si se desestima mal, el error salta en
    la obra y el registro dice que se avisó y no se consideró. El motivo es obligatorio
    justamente porque ése es todo el valor de esto.

    Si saliera del conteo sin dejar rastro, el auditado podría mejorar su propio indicador
    de conformidad por decisión propia, y el indicador dejaría de medir nada."""
    _puede_ver(user)
    email = user.get("email", "?")
    motivo = _motivo_de_desestimar(body)
    with get_conn() as conn:
        with conn.cursor() as cur:
            elemento_id, _c, ref, cubico, nombre, codigo, auditor = \
                _barra_del_auditado(cur, auditoria_id, item_id, user)
            _solo_si_enviada(cur, auditoria_id)
            cur.execute(
                """UPDATE auditoria_items
                      SET desestimado = %s,
                          desestimado_motivo = %s,
                          desestimado_tipo = CASE WHEN %s THEN %s END,
                          desestimado_por = CASE WHEN %s THEN %s END,
                          desestimado_el = CASE WHEN %s THEN now() END
                    WHERE id = %s""",
                (body.desestimado, motivo or None, body.desestimado, body.motivo_tipo,
                 body.desestimado, email, body.desestimado, item_id))
            quitado = _quitar_el_rca_al_desestimar(cur, item_id) if body.desestimado else None
            accion = _accion_de_items(cur, elemento_id)
            cur.execute("UPDATE auditoria_elementos SET accion_estado = %s WHERE id = %s",
                        (accion, elemento_id))
            _recalcular(cur, auditoria_id)
            audit(email, "auditoria_desestimada",
                  "%s · %s · %s: %s%s" % (codigo, nombre, ref,
                                          motivo if body.desestimado else "vuelta a abrir",
                                          (" — se quitó el RCA %s" % quitado) if quitado else ""),
                  "auditoria", str(auditoria_id))
    _avisar_de_la_desestimacion(user, email, body, motivo, (codigo, nombre, ref, auditor, cubico))
    return detalle(auditoria_id, user)


def _motivo_de_desestimar(body: DesestimarBody) -> str:
    """Valida lo que llegó y devuelve el motivo, ya sin espacios sobrantes."""
    motivo = (body.motivo or "").strip()
    # LA CATEGORÍA DEJÓ DE PEDIRSE (5-nov): basta la explicación, como en la revisión de
    # barras. Si llega una, tiene que ser de las conocidas.
    if body.desestimado and body.motivo_tipo and body.motivo_tipo not in MOTIVOS_NO_APLICA_AUD:
        raise HTTPException(status_code=400, detail="Motivo de «no aplica» desconocido.")
    if body.desestimado and len(motivo) < 10:
        raise HTTPException(
            status_code=400,
            detail="Di por qué no corresponde: el auditor lo va a leer y queda en el informe.")
    return motivo


def _quitar_el_rca_al_desestimar(cur, item_id: int) -> Optional[str]:
    """Volver a descartar después de una objeción la limpia: si no, la barra
    quedaría mostrando a la vez «descartada» y «el auditor no lo aceptó», que no
    es el estado en que está. Lo que pasó queda en el registro de auditoría.

    Y SE VA EL RCA (20-oct). El usuario: «al presionar no aplica no se debe
    ingresar RCA, este se borra o queda sin efecto, para que no distorsione
    data». El indicador de causas de la auditoría —interno de este módulo; NO es
    el Pareto de los reclamos y no se mezcla con él— cuenta por qué pasaron los
    errores, y un hallazgo que no correspondía no es un error: dejarle su causa le
    daría peso a una causa que nunca existió. Cuál era queda en el registro, abajo.
    Devuelve la causa que había."""
    cur.execute("SELECT causa FROM auditoria_items WHERE id = %s", (item_id,))
    quitado = (cur.fetchone() or [None])[0]
    cur.execute("""UPDATE auditoria_items
                      SET objecion = NULL, objecion_por = NULL, objecion_el = NULL,
                          causa = NULL, causa_categoria = NULL, causa_texto = NULL,
                          causa_por = NULL, causa_el = NULL
                    WHERE id = %s""", (item_id,))
    return quitado


def _avisar_de_la_desestimacion(user: dict, email: str, body: DesestimarBody, motivo: str, datos: tuple) -> None:
    """Al auditor, si quedó sin efecto; y al dueño de la barra, si la dejó otro."""
    codigo, nombre, ref, auditor, cubico = datos
    if body.desestimado and auditor:
        _avisar(auditor, "Auditoría %s: %s · %s quedó SIN EFECTO (%s). %s"
                         % (codigo, nombre, ref, email.split("@")[0], motivo[:120]))
    _avisar_si_ajeno(user, cubico, "Auditoría %s · %s · %s: %s la dejó %s en tu lugar. %s"
                     % (codigo, nombre, ref, email.split("@")[0],
                        "sin efecto" if body.desestimado else "abierta otra vez", motivo[:120]))


class LoteBody(BaseModel):
    """Varias barras marcadas, un solo verbo: aplica | no_aplica | resuelto | causa."""
    ids: List[int]
    accion: str
    motivo_tipo: Optional[str] = None
    nota: Optional[str] = None
    # Resuelto (6-nov): en el mismo código o en uno nuevo. El código nuevo es uno para
    # todas; la marca, la de cada barra (`marcas`, por id), y vacía = conservó la suya.
    tipo: str = "item"
    cc_nuevo: Optional[str] = None
    marcas: Optional[dict] = None
    # El RCA de varias de una vez (6-nov): «que aplique incluso al RCA».
    causa: Optional[str] = None
    causa_categoria: Optional[str] = None
    causa_texto: Optional[str] = None


@router.put("/auditorias/{auditoria_id}/items/lote")
def lote_items(auditoria_id: int, body: LoteBody, user=Depends(get_current_user)):
    """DE A MUCHAS (21-oct), como en la revisión de barras: «muchas veces el hallazgo es el
    mismo para más de un ítem». Las mismas reglas que de a una —RCA antes de resolver,
    motivo y explicación para dejar sin efecto, y el RCA se va con el «no aplica»—, en una
    sola escritura y un solo detalle al final. Al dueño de cada barra ajena, UN aviso."""
    _puede_ver(user)
    email = user.get("email", "?")
    nota, ids = _validar_lote(body)
    with get_conn() as conn:
        with conn.cursor() as cur:
            _solo_si_enviada(cur, auditoria_id)
            filas = _leer_barras_del_lote(cur, auditoria_id, ids)
            codigo, auditor = filas[0][6], filas[0][7]
            sel = [f[0] for f in filas]
            if body.accion == "resuelto":
                _lote_resuelto(cur, body, filas, sel, nota, email)
            elif body.accion == "causa":
                _lote_causa(cur, body, filas, sel, nota, email)
            elif body.accion == "no_aplica":
                _lote_no_aplica(cur, body, filas, sel, nota, email)
            else:
                _lote_aplica(cur, body, filas, sel, nota, email)
            for eid in {f[3] for f in filas}:
                cur.execute("UPDATE auditoria_elementos SET accion_estado = %s WHERE id = %s",
                            (_accion_de_items(cur, eid), eid))
            _recalcular(cur, auditoria_id)
            audit(email, "auditoria_lote", "%s: %d barra(s) → %s" % (codigo, len(filas), body.accion),
                  "auditoria", str(auditoria_id))
    _avisar_del_lote(user, email, body, nota, codigo, auditor, filas)
    return detalle(auditoria_id, user)


def _validar_lote_resuelto(body: LoteBody, nota: str) -> None:
    if body.tipo not in ("item", "nuevo"):
        raise HTTPException(status_code=422, detail="Tipo no válido: item / nuevo.")
    if body.tipo == "nuevo" and not (body.cc_nuevo or "").strip():
        raise HTTPException(status_code=400, detail="Si quedaron en un código nuevo, di cuál.")
    if len(nota) < MIN_NOTA:
        raise HTTPException(status_code=400, detail=FALTA_NOTA)


def _validar_lote_no_aplica(body: LoteBody, nota: str) -> None:
    if body.motivo_tipo and body.motivo_tipo not in MOTIVOS_NO_APLICA_AUD:
        raise HTTPException(status_code=400, detail="Motivo de «no aplica» desconocido.")
    if len(nota) < 10:
        raise HTTPException(
            status_code=400,
            detail="Di por qué no corresponde: el auditor lo va a leer y queda en el informe.")


def _validar_lote(body: LoteBody) -> tuple:
    """Todo lo que se comprueba del lote ANTES de tocar la base: (nota, ids sin repetir)."""
    if body.accion not in ("aplica", "no_aplica", "resuelto", "causa"):
        raise HTTPException(status_code=422,
                            detail="Acción no válida: aplica / no_aplica / resuelto / causa.")
    nota = (body.nota or "").strip()
    if body.accion == "resuelto":
        _validar_lote_resuelto(body, nota)
    if body.accion == "causa" and not (body.causa or "").strip():
        raise HTTPException(status_code=400, detail="Elige una causa.")
    if body.accion == "no_aplica":
        _validar_lote_no_aplica(body, nota)
    ids = list(dict.fromkeys(body.ids or []))
    if not ids:
        raise HTTPException(status_code=400, detail="No marcaste ninguna barra.")
    return nota, ids


def _leer_barras_del_lote(cur, auditoria_id: int, ids: list) -> list:
    cur.execute(
        """SELECT i.id, i.ref, i.causa, i.elemento_id, e.cubicado_por, e.nombre,
                  a.codigo, a.auditor, a.estado
             FROM auditoria_items i
             JOIN auditoria_elementos e ON e.id = i.elemento_id
             JOIN auditorias a ON a.id = e.auditoria_id
            WHERE i.id = ANY(%s) AND e.auditoria_id = %s AND i.conforme IS FALSE""",
        (ids, auditoria_id))
    filas = cur.fetchall()
    if not filas:
        raise HTTPException(status_code=404, detail="Esas barras no son de esta auditoría.")
    if filas[0][8] == "cerrada":
        raise HTTPException(status_code=400, detail="Esta auditoría ya está cerrada.")
    return filas


def _lote_resuelto(cur, body: LoteBody, filas: list, sel: list, nota: str, email: str) -> None:
    sin_rca = [f[1] for f in filas if not f[2]]
    if sin_rca:
        raise HTTPException(
            status_code=400,
            detail="Antes de darlas por resueltas, clasifica por qué pasó (RCA) en: %s."
                   % ", ".join(sin_rca[:6]))
    marcas = {str(k): (v or "").strip() for k, v in (body.marcas or {}).items()}
    nuevo = body.tipo == "nuevo"
    for item_id in sel:
        cur.execute("""UPDATE auditoria_items
                          SET corregido = TRUE, corregido_por = %s, corregido_el = now(),
                              desestimado = FALSE, tipo_correccion = %s,
                              nota_correccion = %s, cc_nuevo = %s, item_nuevo = %s,
                              verificado = NULL, verificado_el = NULL,
                              verificado_dato = NULL
                        WHERE id = %s""",
                    (email, body.tipo, nota,
                     (body.cc_nuevo or "").strip() if nuevo else None,
                     (marcas.get(str(item_id)) or None) if nuevo else None, item_id))
    # Cada una contra aSa, con UNA lectura por código para todas.
    _comprobar_al_marcar(cur, sel)


def _lote_causa(cur, body: LoteBody, filas: list, sel: list, nota: str, email: str) -> None:
    # Sólo las abiertas: lo que no aplica no lleva RCA, y lo resuelto ya lo tiene.
    cur.execute("""UPDATE auditoria_items
                      SET causa = %s, causa_categoria = %s, causa_texto = %s,
                          causa_por = %s, causa_el = now()
                    WHERE id = ANY(%s) AND NOT desestimado AND NOT corregido""",
                ((body.causa or "").strip(), (body.causa_categoria or "").strip() or None,
                 (body.causa_texto or "").strip() or None, email, sel))


def _lote_no_aplica(cur, body: LoteBody, filas: list, sel: list, nota: str, email: str) -> None:
    # El RCA se va con el «no aplica», igual que de a una: un hallazgo que no
    # correspondía no es un error que clasificar.
    cur.execute("""UPDATE auditoria_items
                      SET desestimado = TRUE, desestimado_motivo = %s, desestimado_tipo = %s,
                          desestimado_por = %s, desestimado_el = now(), corregido = FALSE,
                          objecion = NULL, objecion_por = NULL, objecion_el = NULL,
                          causa = NULL, causa_categoria = NULL, causa_texto = NULL,
                          causa_por = NULL, causa_el = NULL
                    WHERE id = ANY(%s)""", (nota, body.motivo_tipo, email, sel))


def _lote_aplica(cur, body: LoteBody, filas: list, sel: list, nota: str, email: str) -> None:
    cur.execute("""UPDATE auditoria_items SET desestimado = FALSE, corregido = FALSE
                    WHERE id = ANY(%s)""", (sel,))


def _avisar_del_lote(user: dict, email: str, body: LoteBody, nota: str, codigo, auditor, filas: list) -> None:
    """Al auditor (si el verbo lo amerita) y, UN aviso, al dueño de cada barra ajena."""
    verbo = {"resuelto": "marcó resueltas", "no_aplica": "dejó sin efecto",
             "aplica": "volvió a abrir", "causa": "clasificó (RCA)"}[body.accion]
    if auditor and body.accion not in ("aplica", "causa"):
        _avisar(auditor, "Auditoría %s: %s %s %d barra(s). %s"
                % (codigo, email.split("@")[0], verbo, len(filas), nota[:100]))
    duenos = {}
    for f in filas:
        duenos.setdefault((f[4] or "").strip(), []).append(f[1])
    for cubico, refs in duenos.items():
        _avisar_si_ajeno(user, cubico, "Auditoría %s: %s %s %d barra(s) tuyas en tu lugar (%s). %s"
                         % (codigo, email.split("@")[0], verbo, len(refs), ", ".join(refs[:5]), nota[:100]))


class ObjecionBody(BaseModel):
    motivo: str


@router.put("/auditorias/{auditoria_id}/items/{item_id}/objecion")
def objetar_descarte(auditoria_id: int, item_id: int, body: ObjecionBody,
                     user=Depends(get_current_user)):
    """EL AUDITOR NO ACEPTA UN DESCARTE y vuelve a abrir esa barra.

    Es derecho a réplica, no deber de validar. El usuario preguntó si el auditor debía
    validar los descartes y la respuesta es que no: si validar fuera obligatorio, el auditor
    volvería al camino crítico —nada cerraría hasta que se pronuncie— y volveríamos a
    mezclar los roles que él mismo separó. El descarte vale por defecto; esto es para cuando
    de verdad no corresponde.

    LAS DOS POSTURAS QUEDAN. El motivo del descarte no se borra: el registro tiene que poder
    contar que el auditado descartó porque X y el auditor no lo aceptó porque Y. Si después
    el error sale en la obra, está escrito quién dijo qué."""
    _puede_auditar(user)
    email = user.get("email", "?")
    motivo = (body.motivo or "").strip()
    if len(motivo) < 10:
        raise HTTPException(status_code=400,
                            detail="Di por qué no aceptas el descarte: lo va a leer quien cubicó.")
    with get_conn() as conn:
        with conn.cursor() as cur:
            # No basta con «puede auditar»: objetar un descarte es del auditor DE ESTA
            # auditoría. Cualquier otro reabriría una barra de un trabajo que no es suyo.
            _solo_el_auditor(cur, auditoria_id, user)
            cur.execute(
                """SELECT i.elemento_id, i.ref, i.desestimado, i.desestimado_por,
                          e.nombre, a.codigo, a.auditor
                     FROM auditoria_items i
                     JOIN auditoria_elementos e ON e.id = i.elemento_id
                     JOIN auditorias a ON a.id = e.auditoria_id
                    WHERE i.id = %s AND e.auditoria_id = %s""", (item_id, auditoria_id))
            fila = cur.fetchone()
            if not fila:
                raise HTTPException(status_code=404, detail="Esa barra no es de esta auditoría.")
            elemento_id, ref, desest, desest_por, nombre, codigo, auditor = fila
            if email != auditor and user.get("role") not in ROLES_ADMINISTRAN:
                raise HTTPException(status_code=403,
                                    detail="Objetar un descarte es del auditor de esta auditoría.")
            if not desest:
                raise HTTPException(status_code=400, detail="Esa barra no está descartada.")
            cur.execute(
                """UPDATE auditoria_items
                      SET desestimado = FALSE, objecion = %s, objecion_por = %s,
                          objecion_el = now()
                    WHERE id = %s""", (motivo, email, item_id))
            accion = _accion_de_items(cur, elemento_id)
            cur.execute("UPDATE auditoria_elementos SET accion_estado = %s WHERE id = %s",
                        (accion, elemento_id))
            _recalcular(cur, auditoria_id)
            audit(email, "auditoria_objecion", "%s · %s · %s: %s" % (codigo, nombre, ref, motivo),
                  "auditoria", str(auditoria_id))
    if desest_por:
        _avisar(desest_por, "Auditoría %s: el auditor NO aceptó el descarte de %s · %s. %s"
                            % (codigo, nombre, ref, motivo[:120]))
    return detalle(auditoria_id, user)


@router.get("/auditorias/mias/items")
def mis_items(user=Depends(get_current_user)):
    """LO QUE LE TOCA CORREGIR A QUIEN PREGUNTA, barra por barra.

    Reemplaza a la lista por elemento: un elemento son cuatro o ciento cincuenta barras, y
    «este eje tiene un hallazgo» no dice cuál hay que ir a arreglar."""
    _puede_ver(user)
    email = user.get("email", "?")
    with get_conn() as conn:
        with conn.cursor() as cur:
            quien = alias_cubicador(cur, email)
            cur.execute(
                """SELECT a.id, a.codigo, a.obra, e.id, e.cc,
                          CONCAT_WS(' · ', NULLIF(e.cc, ''), e.nombre),
                          i.id, i.ref, i.marca, i.observacion, i.esperado,
                          i.corregido, i.nota_correccion, i.tipo_correccion, i.cc_nuevo,
                          i.verificado, a.correccion_vence, a.auditor, e.hallazgo,
                          i.causa, i.causa_categoria, i.causa_texto,
                          i.desestimado, i.desestimado_motivo, i.item_nuevo,
                          i.esperado IS NOT NULL OR i.dato_original IS NOT NULL,
                          a.enviada_el, e.cc, i.verificado_dato, i.cc_nuevo,
                          -- EL ESTADO DEL CÓDIGO EN aSa. Es lo que decide por cuál empezar:
                          -- una barra de un código que ya entró a fabricación se arregla
                          -- ahora, y una de un código despachado ya llegó tarde.
                          p.estado, i.objecion, i.objecion_por
                     FROM auditoria_items i
                     JOIN auditoria_elementos e ON e.id = i.elemento_id
                     JOIN auditorias a ON a.id = e.auditoria_id
                     LEFT JOIN asa_pedidos p ON p.control_code = e.cc
                    WHERE """ + SQL_BARRA_CON_ACCION + """ AND TRIM(e.cubicado_por) = ANY(%s)
                      -- SÓLO LAS ENVIADAS. Una auditoría en curso es un borrador del
                      -- auditor: mostrar sus barras acá le adelantaba al auditado un
                      -- resultado que todavía podía cambiar, y lo dejaba corriendo detrás
                      -- de correcciones sobre información incompleta.
                      AND a.enviada_el IS NOT NULL
                    ORDER BY (i.corregido OR i.desestimado), a.correccion_vence, a.codigo,
                             e.id, i.ref""",
                (quien,))
            filas = [_fila_de_mi_item(r) for r in cur.fetchall()]
    _marcar_las_vencidas(filas, datetime.now(timezone.utc))
    return {"items": filas,
            "pendientes": sum(1 for f in filas
                              if not f["corregido"] and not f["desestimado"]),
            "desestimadas": sum(1 for f in filas if f["desestimado"]),
            # LO QUE FALTA CLASIFICAR se cuenta aparte de lo que falta corregir: son dos
            # deudas distintas, y una barra corregida sin causa deja el Pareto cojo.
            "sin_causa": sum(1 for f in filas
                             if not f["causa"] and not f["desestimado"]),
            "vencidas": sum(1 for f in filas if f["vencido"])}


def _fila_de_mi_item(r) -> dict:
    """Una barra por corregir, como la ve su dueño."""
    return {"auditoria_id": r[0], "codigo": r[1], "obra": r[2], "elemento_id": r[3],
            "cc": r[4], "elemento": r[5], "item_id": r[6], "ref": r[7],
            "marca": r[8], "observacion": r[9], "esperado": r[10] or {},
            "corregido": bool(r[11]), "nota_correccion": r[12],
            "tipo_correccion": r[13], "cc_nuevo": r[14], "verificado": r[15],
            "vence": _iso(r[16]), "auditor": r[17],
            "hallazgo": r[18], "causa": r[19], "causa_categoria": r[20],
            "causa_texto": r[21], "desestimado": bool(r[22]),
            "desestimado_motivo": r[23], "item_nuevo": r[24],
            "objecion": r[31], "objecion_por": r[32],
            # SI SE PUEDE COMPROBAR SOLA. Las barras auditadas antes del 9-oct no
            # tienen ni el valor esperado ni la foto original, así que de ésas no
            # se puede afirmar nada: la pantalla lo dice en vez de inventar una
            # comprobación que no existe.
            "comprobable": bool(r[25]),
            "enviada": _iso(r[26]),
            # POR QUÉ el sistema dijo lo que dijo. Un «sigue igual» sin explicar
            # no se puede discutir ni arreglar.
            "verificado_porque": (r[28] or {}).get("porque") if r[28] else None,
            "cc_nuevo": r[29], "estado_cc": r[30],
            "fabricando": (r[30] or "") == ESTADO_FABRICANDO,
            "despachado": (r[30] or "") == ESTADO_DESPACHADO}


def _marcar_las_vencidas(filas: list, ahora: datetime) -> None:
    for f in filas:
        # EL PLAZO, REGISTRADO. Todavía no dispara nada —el correo no está— pero el dato
        # viaja desde ya, para que cuando se habilite no haya que reconstruirlo. Se compara
        # con la HORA y no con el día: 24 horas desde las 16:30 vencen a las 16:30.
        f["vencido"] = bool(f["vence"] and not f["corregido"] and not f["desestimado"]
                            and datetime.fromisoformat(f["vence"]) < ahora)


@router.get("/auditorias/mias/acciones")
def mis_acciones(user=Depends(get_current_user)):
    """Lo que le toca corregir a quien pregunta: sus no conformidades abiertas."""
    _puede_ver(user)
    email = user.get("email", "?")
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                # El elemento con su código de control delante: esta lista se mira sin
                # abrir la auditoría, y el nombre solo no dice en qué código buscarlo.
                """SELECT a.id, a.codigo, a.obra, e.id,
                          CONCAT_WS(' · ', NULLIF(e.cc, ''), e.nombre),
                          e.hallazgo, e.texto, e.causa,
                          e.accion_estado, a.plazo_fecha, a.auditor
                     FROM auditoria_elementos e JOIN auditorias a ON a.id = e.auditoria_id
                    WHERE TRIM(e.cubicado_por) = ANY(%s) AND e.accion_estado IS NOT NULL
                    ORDER BY (e.accion_estado = 'verificada'), a.plazo_fecha""",
                (alias_cubicador(cur, email),))
            filas = [{"auditoria_id": r[0], "codigo": r[1], "obra": r[2], "elemento_id": r[3],
                      "elemento": r[4], "hallazgo": r[5], "texto": r[6], "causa": r[7],
                      "accion_estado": r[8], "plazo": r[9].isoformat() if r[9] else None,
                      "auditor": r[10]} for r in cur.fetchall()]
    return {"acciones": filas}


@router.get("/auditorias/{auditoria_id}/pdf")
def informe_pdf(auditoria_id: int, user=Depends(get_current_user)):
    """El informe de la auditoría, para mandar o archivar. Una página cuando cabe."""
    _puede_ver(user)
    from fastapi import Response
    aud = detalle(auditoria_id, user)
    pdf = _InformePDF(aud).build()
    audit(user.get("email", "?"), "auditoria_pdf", aud["codigo"], "auditoria", str(auditoria_id))
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": 'inline; filename="%s.pdf"' % aud["codigo"]})


def _quien_corto(correo) -> str:
    return (correo or "").split("@")[0]


def _donde_se_resolvio(b: dict) -> str:
    """«en OTRO · I9: » cuando la barra se rehízo en un código nuevo; vacío si no."""
    if b.get("tipo_correccion") != "nuevo":
        return ""
    return "en %s%s: " % (b.get("cc_nuevo") or "otro código",
                          (" · " + b["item_nuevo"]) if b.get("item_nuevo") else "")


def _asa_de_resuelta(b: dict) -> str:
    """Lo que dijo aSa al comprobar la barra resuelta, con sus números."""
    if b.get("verificado") == "ok":
        cb = b.get("verificado_cambios") or []
        return ("Editada en aSa: " + "; ".join(cb)) if cb else "Editada en aSa"
    if b.get("verificado") == "sigue_igual":
        return "Idéntica en aSa: no se editó"
    return "Sin comprobar en aSa"


def _estado_de_barra(b: dict) -> tuple:
    """(estado, resolución, lo que dijo aSa) de una barra mala."""
    if b.get("desestimado"):
        return "No aplica", b.get("desestimado_motivo") or "", ""
    if b.get("corregido"):
        return ("Resuelto", _donde_se_resolvio(b) + (b.get("nota_correccion") or ""),
                _asa_de_resuelta(b))
    return "Pendiente", "", ""


def _teja_de_barra(e: dict, b: dict) -> dict:
    est, res, asa = _estado_de_barra(b)
    return {"item": b.get("ref") or b.get("marca") or "", "el": e.get("nombre") or "",
            "obs": b.get("observacion") or "", "est": est, "res": res, "asa": asa,
            "rca": _rca_de(b)}


def _teja_de_nota(e: dict) -> dict:
    """La nota del elemento que requiere tratamiento, como una teja más."""
    ne = e.get("nota_estado") or "pendiente"
    est = ("No aplica" if ne == "desestimada"
           else "Resuelto" if ne in ("corregida", "verificada") else "Pendiente")
    res = ((("en %s: " % e["accion_cc_nuevo"]) if e.get("accion_cc_nuevo") else "")
           + (e.get("accion_nota") or "")) if est != "Pendiente" else ""
    return {"item": "Elemento", "el": e.get("nombre") or "", "obs": e["texto"].strip(),
            "est": est, "res": res, "asa": "", "rca": _rca_de(e)}


def _poner_tejas_en_su_cuadro(cuadros: list, ix: dict, e: dict, tejas: list) -> None:
    """Las tejas del elemento van al cuadro de su código de control (se crea si no está)."""
    k = e.get("cc") or "-"
    if k not in ix:
        ix[k] = {"cc": k, "descr": e.get("descr_cc") or "", "cubs": [], "tejas": []}
        cuadros.append(ix[k])
    c = _quien_corto(e.get("cubicado_por"))
    if c and c not in ix[k]["cubs"]:
        ix[k]["cubs"].append(c)
    ix[k]["tejas"].extend(tejas)


def tejas_informe(aud: dict) -> tuple:
    """LOS HALLAZGOS DEL INFORME, POR CÓDIGO (12-nov): ([cuadros], [elementos sin hallazgos]).

    Cada cuadro es un código de control con sus hallazgos, y cada hallazgo una «teja»
    {item, el, obs, est, res, asa}. El usuario: «un cuadro por CC, compacto. Una "teja" por
    hallazgo que tenga Item - Observación - Resolución». `est` es Resuelto, No aplica,
    o Pendiente; `asa`, lo que dijo aSa al resolver, con sus números.

    LA NOTA DEL ELEMENTO (12-nov). Si el auditor eligió que requiere tratamiento, es un
    hallazgo más del elemento, con su respuesta, y va primera en su cuadro. Si la dejó como
    comentario no va acá sino al final del informe (`comentarios_informe`): antes salía acá
    como «Comentario · sin respuesta propia» y el usuario no la entendió. Función pura."""
    cuadros, ix, sin = [], {}, []
    for e in aud.get("elementos") or []:
        tejas = [_teja_de_barra(e, b) for b in e.get("barras_malas") or []]
        if e.get("nota_tratamiento"):
            tejas.insert(0, _teja_de_nota(e))
        if not tejas:
            sin.append(" · ".join(x for x in (e.get("cc"), e.get("nombre")) if x))
            continue
        _poner_tejas_en_su_cuadro(cuadros, ix, e, tejas)
    return cuadros, sin


def comentarios_informe(aud: dict) -> list:
    """LOS COMENTARIOS DEL AUDITOR (12-nov): las notas de elemento que el auditor dejó como
    comentario. Nadie las responde y no son hallazgo, así que van al final del informe, en
    azul. El usuario: «ese comentario igual deberás tirarlo al final del informe, puede ir
    hasta otro color». [{donde, texto}]. Función pura."""
    return [{"donde": " · ".join(x for x in (e.get("cc"), e.get("nombre")) if x),
             "texto": e["texto"].strip()}
            for e in aud.get("elementos") or []
            if (e.get("texto") or "").strip() and not e.get("nota_tratamiento")]


def _rca_de(x) -> Optional[tuple]:
    """La causa de una barra o de un elemento: (código, nombre, categoría), o None."""
    if not (x.get("causa") or "").strip():
        return None
    return (x["causa"].strip(), (x.get("causa_texto") or "").strip(), (x.get("causa_categoria") or "").strip())


def rca_informe(cuadros: list) -> list:
    """LAS CAUSAS DE LO QUE APLICÓ (12-nov), de la más repetida a la menos:
    [{codigo, causa, categoria, n}]. El usuario: «agrega al final del informe un resumen con
    los RCA». Sólo lo resuelto: lo que no aplica no se clasifica (el RCA se pide al resolver
    y el backend lo quita en el «no aplica»). Lo resuelto sin causa —auditorías de antes de
    que se pidiera— va al final como «Sin RCA», para que la suma cierre con «Aplican».
    Función pura."""
    cuenta, sin = {}, 0
    for c in cuadros:
        for t in c["tejas"]:
            if t["est"] != "Resuelto":
                continue
            if t.get("rca"):
                cuenta[t["rca"]] = cuenta.get(t["rca"], 0) + 1
            else:
                sin += 1
    filas = [{"codigo": k[0], "causa": k[1], "categoria": k[2], "n": n}
             for k, n in sorted(cuenta.items(), key=lambda kv: (-kv[1], kv[0][0]))]
    if sin:
        filas.append({"codigo": "", "causa": "Sin RCA", "categoria": "", "n": sin})
    return filas


def resumen_informe(cuadros: list) -> tuple:
    """El cierre del informe: por cubicador, cuántos hallazgos, cuántos aplican (resueltos),
    cuántos no, cuántos siguen pendientes y de los que aplican cuántos confirmó aSa. Los
    comentarios del auditor no están acá: no son hallazgo (`comentarios_informe`). Función
    pura: ({cubicador: cuentas}, total)."""
    por = {}
    for c in cuadros:
        quien = ", ".join(c["cubs"]) or "-"
        for t in c["tejas"]:
            d = por.setdefault(quien, {"n": 0, "aplica": 0, "nap": 0, "pend": 0, "val": 0})
            d["n"] += 1
            if t["est"] == "No aplica":
                d["nap"] += 1
            elif t["est"] == "Resuelto":
                d["aplica"] += 1
                if t["asa"].startswith("Editada"):
                    d["val"] += 1
            else:
                d["pend"] += 1
    total = {k: sum(d[k] for d in por.values()) for k in ("n", "aplica", "nap", "pend", "val")}
    return por, total


class _InformePDF(HojaPDF):
    """EL INFORME DE AUDITORÍA, REHECHO (12-nov). El de antes seguía el orden de la ISO 19011
    en párrafos —alcance, resultado, hallazgos, acciones, cobertura, conclusión— y el usuario
    lo encontró «súper cochino, no se entiende nada». Ahora es: la ficha en cuatro líneas, un
    CUADRO POR CÓDIGO con una TEJA por hallazgo (ítem · observación · resolución, y lo que
    dijo aSa), tres tejas por fila, y al final el resumen de lo que aplicó y lo que no, por
    cubicador. Una hoja cuando cabe. Maquetado y aprobado antes de programarlo.
    Mismo motor que el informe de reclamos (fpdf2, fuentes integradas); la hoja (colores, pie,
    título, línea y dato) es hoja_pdf.HojaPDF, la misma del informe de cierre de Deep Audit."""

    CHIP = {"Resuelto": ((36, 132, 71), (232, 245, 236)), "No aplica": ((104, 117, 130), (236, 239, 241)),
            "Pendiente": ((217, 119, 6), (255, 244, 230))}
    # «Información» de tokens.json: los comentarios del auditor, al final, en azul.
    INFO, INFO_FONDO = (23, 105, 194), (227, 242, 253)
    PIE = 277                     # hasta dónde se escribe: lo de abajo es del pie
    COLS = 3                      # tejas por fila (el usuario: «queda más compacto»)
    PAD, GAP, TI, LH, ETQ = 2.0, 2.5, 2.0, 3.4, 9.0

    def __init__(self, aud):
        super().__init__()
        self.a = aud
        self.tw = (self.W - 2 * self.PAD - (self.COLS - 1) * self.GAP) / self.COLS

    def build(self) -> bytes:
        cuadros, sin = tejas_informe(self.a)
        self._encabezado()
        self._titulo("Hallazgos por código")
        if not cuadros:
            self._linea("Sin hallazgos en la muestra revisada.", "I", self.GRIS)
        for c in cuadros:
            self._cuadro(c)
        if sin:
            self._linea("Sin hallazgos: " + ", ".join(sin), "I", self.GRIS)
        self._resumen(cuadros)
        self._causas(cuadros)
        self._comentarios(comentarios_informe(self.a))
        return self._bytes()

    def _encabezado(self):
        p, a, s = self.pdf, self.a, self._s
        p.set_font("Helvetica", "B", 15)
        p.set_text_color(*self.TXT)
        p.cell(150, 8, s("Informe de auditoría %s" % a["codigo"]))
        p.set_font("Helvetica", "B", 8)
        p.set_fill_color(*(self.VERDE if a.get("estado") == "cerrada" else self.AMBAR))
        p.set_text_color(255, 255, 255)
        p.cell(36, 6, s(ESTADO_INFORME.get(a.get("estado"), str(a.get("estado") or "").upper())),
               align="C", fill=True, new_x="LMARGIN", new_y="NEXT")
        p.set_fill_color(255, 255, 255)
        p.set_font("Helvetica", "", 9.5)
        p.set_text_color(*self.GRIS)
        p.cell(0, 5, s("%s · auditoría de cubicación" % a.get("obra", "")), new_x="LMARGIN", new_y="NEXT")
        p.ln(1.5)
        r = a.get("resumen") or {}
        ficha = [("Auditor", _quien_corto(a.get("auditor"))),
                 ("Fechas", "creada %s · cerrada %s" % (self._fecha(a.get("creada")), self._fecha(a.get("cierre")))),
                 ("Muestra", "%d elementos · %d barras revisadas · %s kg" % (
                     r.get("elementos_auditados") or 0, r.get("items_auditados") or 0,
                     "{:,.0f}".format(a.get("kg") or 0).replace(",", ".")))]
        y0 = p.get_y()
        for i, (k, v) in enumerate(ficha):
            p.set_xy(self.X0 + (i % 2) * 93, y0 + (i // 2) * 5)
            self._dato(k, v, 76)
        # Los códigos a lo ancho: una auditoría de aSa trae ocho o nueve y no caben en media hoja.
        p.set_xy(self.X0, y0 + 10)
        self._dato("Códigos", ", ".join(a.get("ccs") or []) or "-", self.W - 17, multi=True)
        p.set_draw_color(*self.BORDE)
        p.line(self.X0, p.get_y() + 1, self.X0 + self.W, p.get_y() + 1)
        p.set_xy(self.X0, p.get_y() + 4)

    # ── El cuadro de un código y sus tejas ──────────────────────────────────────────────
    def _lineas(self, txt, tam=7.5):
        from fpdf.enums import MethodReturnValue
        if not txt:
            return []
        self.pdf.set_font("Helvetica", "", tam)
        return self.pdf.multi_cell(self.tw - 2 * self.TI - self.ETQ, self.LH, self._s(txt), align="L",
                                   dry_run=True, output=MethodReturnValue.LINES)

    def _alto_teja(self, t):
        h = self.TI + 4.2
        h += max(1, len(self._lineas(t["obs"]))) * self.LH
        h += max(1, len(self._lineas(t["res"] or "-"))) * self.LH
        if t["asa"]:
            h += len(self._lineas(t["asa"], 7)) * self.LH
        return h + self.TI - 0.6

    def _filas(self, c):
        ts = c["tejas"]
        return [ts[i:i + self.COLS] for i in range(0, len(ts), self.COLS)]

    def _cabecera_cc(self, c, y, cont=False):
        p, s = self.pdf, self._s
        p.set_fill_color(*self.FONDO)
        p.rect(self.X0, y, self.W, 6.2, style="F")
        p.set_xy(self.X0 + self.PAD, y + 1)
        p.set_font("Helvetica", "B", 9)
        p.set_text_color(*self.TXT)
        p.cell(p.get_string_width(s(c["cc"])) + 3, 4.2, s(c["cc"]))
        p.set_font("Helvetica", "", 7.5)
        p.set_text_color(*self.GRIS)
        p.cell(110, 4.2, s(c["descr"] + (" (continuación)" if cont else "")))
        n = len(c["tejas"])
        p.set_xy(self.X0 + self.W - self.PAD - 70, y + 1)
        p.cell(70, 4.2, s("cubicó %s · %d hallazgo%s" % (", ".join(c["cubs"]) or "-", n, "" if n == 1 else "s")),
               align="R")
        p.set_fill_color(255, 255, 255)
        return y + 6.2

    def _cuadro(self, c):
        p = self.pdf
        filas = [(f, max(self._alto_teja(t) for t in f)) for f in self._filas(c)]
        alto = 6.2 + 2 * self.PAD + sum(h for _, h in filas) + self.GAP * (len(filas) - 1)
        y = p.get_y()
        # UN CUADRO NO SE PARTE SI CABE ENTERO EN UNA HOJA NUEVA: partido, dejaba una teja
        # sola arriba de la hoja siguiente.
        if (y + alto > self.PIE and alto <= self.PIE - 12) or y + 6.2 + 20 > self.PIE:
            p.add_page()
            y = p.get_y()
        top = y
        y = self._cabecera_cc(c, y) + self.PAD
        for f, h in filas:
            if y + h + self.PAD > self.PIE:
                p.set_draw_color(*self.BORDE)
                p.rect(self.X0, top, self.W, y - top, style="D")
                p.add_page()
                top = p.get_y()
                y = self._cabecera_cc(c, top, True) + self.PAD
            for j, t in enumerate(f):
                self._teja(self.X0 + self.PAD + j * (self.tw + self.GAP), y, t, h)
            y += h + self.GAP
        y += self.PAD - self.GAP
        p.set_draw_color(*self.BORDE)
        p.rect(self.X0, top, self.W, y - top, style="D")
        p.set_xy(self.X0, y + 3)

    def _teja(self, x, y, t, h):
        p, s, TI = self.pdf, self._s, self.TI
        p.set_draw_color(*self.BORDE)
        p.rect(x, y, self.tw, h, style="D", round_corners=True, corner_radius=1.2)
        p.set_xy(x + TI, y + TI - 0.4)
        p.set_font("Helvetica", "B", 8.5)
        p.set_text_color(*self.TXT)
        p.cell(p.get_string_width(s(t["item"])) + 2, 4, s(t["item"]))
        p.set_font("Helvetica", "", 7)
        p.set_text_color(*self.GRIS)
        p.cell(24, 4, s(t["el"])[:18])
        # El estado en un chip, a la derecha: se lee de un vistazo sin leer la resolución.
        fg, bg = self.CHIP.get(t["est"], self.CHIP["No aplica"])
        p.set_font("Helvetica", "B", 6.5)
        w = p.get_string_width(s(t["est"])) + 3.2
        p.set_fill_color(*bg)
        p.set_text_color(*fg)
        p.set_xy(x + self.tw - TI - w, y + TI)
        p.cell(w, 3.6, s(t["est"]), align="C", fill=True)
        p.set_fill_color(255, 255, 255)
        yy = self._campo(x + TI, y + TI + 4.6, "Obs.", t["obs"], self.TXT)
        col = {"Resuelto": self.VERDE, "Pendiente": self.AMBAR}.get(t["est"], self.GRIS)
        yy = self._campo(x + TI, yy, "Resol.", t["res"] or "-", col)
        if t["asa"]:
            p.set_xy(x + TI + self.ETQ, yy)
            p.set_font("Helvetica", "", 7)
            p.set_text_color(*(self.ROJO if t["asa"].startswith("Idéntica")
                               else self.VERDE if t["asa"].startswith("Editada") else self.GRIS))
            p.multi_cell(self.tw - 2 * TI - self.ETQ, self.LH, s(t["asa"]), align="L", new_x="LEFT", new_y="NEXT")

    def _campo(self, x, y, etq, txt, color):
        p = self.pdf
        p.set_xy(x, y)
        p.set_font("Helvetica", "B", 6.5)
        p.set_text_color(*self.GRIS)
        p.cell(self.ETQ, self.LH, self._s(etq))
        p.set_font("Helvetica", "", 7.5)
        p.set_text_color(*color)
        p.set_xy(x + self.ETQ, y)
        p.multi_cell(self.tw - 2 * self.TI - self.ETQ, self.LH, self._s(txt or "-"), align="L",
                     new_x="LEFT", new_y="NEXT")
        return p.get_y()

    # ── El resumen: lo que aplicó y lo que no ───────────────────────────────────────────
    def _resumen(self, cuadros):
        from fpdf.fonts import FontFace
        p, s = self.pdf, self._s
        por, tot = resumen_informe(cuadros)
        if p.get_y() + 14 + 4.5 * (len(por) + 2) + 12 > self.PIE:
            p.add_page()
        self._titulo("Resumen de hallazgos")
        cab = FontFace(emphasis="BOLD", color=self.GRIS, fill_color=self.FONDO, size_pt=7.5)
        p.set_font("Helvetica", "", 8)
        p.set_text_color(*self.TXT)
        with p.table(col_widths=(46, 28, 28, 28, 28, 28), width=self.W, line_height=3.6, padding=(0.7, 1),
                     text_align=("LEFT", "RIGHT", "RIGHT", "RIGHT", "RIGHT", "RIGHT"),
                     borders_layout="HORIZONTAL_LINES", headings_style=cab, first_row_as_headings=True) as t:
            fila = t.row()
            for x in ("Cubicador", "Hallazgos", "Aplican", "No aplican", "Pendientes", "Validados en aSa"):
                fila.cell(s(x))

            def una(nombre, d, negrita=False):
                e = "BOLD" if negrita else None
                fila = t.row()
                fila.cell(s(nombre), style=FontFace(emphasis=e))
                fila.cell(str(d["n"]), style=FontFace(emphasis=e))
                fila.cell(str(d["aplica"]), style=FontFace(emphasis=e, color=self.VERDE))
                fila.cell(str(d["nap"]), style=FontFace(emphasis=e, color=self.GRIS))
                fila.cell(str(d["pend"]), style=FontFace(emphasis=e, color=self.AMBAR if d["pend"] else self.TXT))
                fila.cell(s("%d de %d" % (d["val"], d["aplica"])) if d["aplica"] else "-", style=FontFace(emphasis=e))
            for c in sorted(por, key=lambda c: -por[c]["n"]):
                una(c, por[c])
            # El total va siempre: es el resumen, aunque haya un solo cubicador.
            una("Total", tot, True)
        p.ln(2)
        r = self.a.get("resumen") or {}
        rev = r.get("items_auditados") or 0
        self._linea("De %d barras revisadas, %d tuvieron hallazgo (%d%%). %d aplican y se resolvieron; "
                    "%d no aplican; %d pendientes. aSa confirmó la edición de %d de las %d que aplican." % (
                        rev, tot["n"], round(100.0 * tot["n"] / rev) if rev else 0, tot["aplica"], tot["nap"],
                        tot["pend"], tot["val"], tot["aplica"]))

    # ── Las causas (RCA) de lo que aplicó ───────────────────────────────────────────────
    def _fila_de_causa(self, t, f, total):
        """Una fila de la tabla de causas: en gris la que no tiene código (Sin RCA)."""
        from fpdf.fonts import FontFace
        from .admin import NOMBRES_CATEGORIAS
        s = self._s
        gris = FontFace(color=self.GRIS) if not f["codigo"] else None
        fila = t.row()
        fila.cell(s(f["codigo"] or "-"), style=FontFace(emphasis="BOLD") if f["codigo"] else gris)
        fila.cell(s(f["causa"] or "-"), style=gris)
        fila.cell(s(NOMBRES_CATEGORIAS.get(f["categoria"], f["categoria"]) or "-"), style=gris)
        fila.cell(str(f["n"]), style=gris)
        fila.cell("%d%%" % round(100.0 * f["n"] / total), style=gris)

    def _causas(self, cuadros):
        from fpdf.fonts import FontFace
        p, s = self.pdf, self._s
        filas = rca_informe(cuadros)
        if not filas:
            return
        total = sum(f["n"] for f in filas)
        if p.get_y() + 14 + 4.5 * (len(filas) + 2) > self.PIE:
            p.add_page()
        self._titulo("Causas (RCA) de los hallazgos que aplican")
        cab = FontFace(emphasis="BOLD", color=self.GRIS, fill_color=self.FONDO, size_pt=7.5)
        p.set_font("Helvetica", "", 8)
        p.set_text_color(*self.TXT)
        with p.table(col_widths=(18, 96, 36, 18, 18), width=self.W, line_height=3.6, padding=(0.7, 1),
                     text_align=("LEFT", "LEFT", "LEFT", "RIGHT", "RIGHT"),
                     borders_layout="HORIZONTAL_LINES", headings_style=cab, first_row_as_headings=True) as t:
            fila = t.row()
            for x in ("Código", "Causa", "Categoría", "Hallazgos", "%"):
                fila.cell(s(x))
            for f in filas:
                self._fila_de_causa(t, f, total)
            fila = t.row()
            for x in ("Total", "", "", str(total), "100%"):
                fila.cell(s(x), style=FontFace(emphasis="BOLD"))
        p.ln(2)


    # ── Los comentarios del auditor, al final y en azul ─────────────────────────────────
    def _comentarios(self, lista):
        """LAS NOTAS QUE EL AUDITOR DEJÓ COMO COMENTARIO (12-nov). Nadie las responde y no
        son hallazgo: van al final, en el azul de «información», para que se lean como lo
        que son."""
        from fpdf.enums import MethodReturnValue
        if not lista:
            return
        p, s = self.pdf, self._s
        ETQ, LH, PAD = 46, 3.6, 1.8
        wt = self.W - ETQ - 2 * PAD - 2

        def alto(c):
            p.set_font("Helvetica", "", 7.5)
            n = len(p.multi_cell(wt, LH, s(c["texto"]), align="L", dry_run=True,
                                 output=MethodReturnValue.LINES))
            return max(1, n) * LH + 2 * PAD

        if p.get_y() + 12 + alto(lista[0]) > self.PIE:
            p.add_page()
        p.set_font("Helvetica", "B", 10)
        p.set_text_color(*self.INFO)
        p.cell(0, 5, s("Comentarios del auditor"), new_x="LMARGIN", new_y="NEXT")
        p.set_font("Helvetica", "", 7)
        p.set_text_color(*self.GRIS)
        p.cell(0, 3.6, s("Notas generales de elemento. No son hallazgos: nadie las responde."),
               new_x="LMARGIN", new_y="NEXT")
        p.ln(1.5)
        for c in lista:
            h = alto(c)
            y = p.get_y()
            if y + h > self.PIE:
                p.add_page()
                y = p.get_y()
            p.set_fill_color(*self.INFO_FONDO)
            p.rect(self.X0, y, self.W, h, style="F")
            p.set_fill_color(*self.INFO)
            p.rect(self.X0, y, 0.9, h, style="F")
            p.set_xy(self.X0 + PAD + 1, y + PAD)
            p.set_font("Helvetica", "B", 7.5)
            p.set_text_color(*self.INFO)
            p.cell(ETQ, LH, s(c["donde"])[:34])
            p.set_xy(self.X0 + PAD + 1 + ETQ, y + PAD)
            p.set_font("Helvetica", "", 7.5)
            p.set_text_color(*self.TXT)
            p.multi_cell(wt, LH, s(c["texto"]), align="L", new_x="LMARGIN", new_y="NEXT")
            p.set_fill_color(255, 255, 255)
            p.set_xy(self.X0, y + h + 1.2)


# Cómo dice el estado la etiqueta de arriba a la derecha del informe.
ESTADO_INFORME = {"planificada": "PLANIFICADA", "en_curso": "EN CURSO", "enviada": "ENVIADA", "cerrada": "CERRADA"}


@router.delete("/auditorias/{auditoria_id}")
def borrar(auditoria_id: int, user=Depends(get_current_user)):
    """Borra una auditoría. Sólo si NADIE la revisó todavía: una auditoría con hallazgos
    es un registro de calidad y no se borra — si se levantó por error, se deja cerrada
    con su nota. Admin puede borrar igual."""
    email = user.get("email", "?")
    es_admin = user.get("role") in ("admin", "admin_calidad")
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT a.codigo, a.creada_por,
                          (SELECT COUNT(*) FROM auditoria_elementos e
                            WHERE e.auditoria_id = a.id AND e.hallazgo IS NOT NULL)
                     FROM auditorias a WHERE a.id = %s""", (auditoria_id,))
            fila = cur.fetchone()
            if not fila:
                raise HTTPException(status_code=404, detail="Auditoría no encontrada.")
            codigo, creada_por, revisados = fila
            if revisados and not es_admin:
                raise HTTPException(status_code=409,
                                    detail=f"Ya tiene {revisados} elemento(s) revisados: una auditoría con hallazgos no se borra.")
            if creada_por != email and not es_admin:
                raise HTTPException(status_code=403, detail="Sólo quien la creó o administración puede borrarla.")
            cur.execute("DELETE FROM auditorias WHERE id = %s", (auditoria_id,))
            audit(email, "auditoria_borrar", codigo, "auditoria", str(auditoria_id))
    return {"ok": True}
