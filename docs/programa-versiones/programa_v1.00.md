# Programa de Trabajo - ArmaHub

> **Estado:** VIGENTE (oficializado 2026-06-08). Reemplaza a la versión inicial de CODEX,
> archivada en `docs/archive/superseded/programa_v1.00_codex.md`.
>
> **Qué cambió respecto a la versión de CODEX:**
> 1. Estado real reconciliado con el código (no con los roadmaps obsoletos).
> 2. Infraestructura (Cloudflare + Supabase + R2) movida al inicio como base.
> 3. Calugas de obra redefinidas con nombres y públicos acordados (Programa de Obra, Cubicación, Mis Proyectos).
> 4. Barrido de pendientes reales arrastrados desde Roadmap.md y ROADMAP_RECLAMOS.md.
> 5. Sistema de correo unificado como pieza transversal (no duplicado por caluga).

**Plataforma operacional y documental para obras, cubicaciones, calidad, CRM, procedimientos, capacitación y terreno.**

**Objetivo v1.00:** dejar ArmaHub sobre una infraestructura final (fuera de Render) y avanzar por calugas completas, sin picotear tareas sueltas, partiendo desde el estado real verificado del repositorio.

**Stack actual:** FastAPI | PostgreSQL | Jinja templates | JavaScript modular | Auth JWT/RBAC

**Infraestructura objetivo:** Cloudflare (programa) + Supabase (PostgreSQL) + Cloudflare R2 (archivos) + workers para tareas pesadas (futuro).

---

## 0. Decisiones rectoras

### 0.1 Calugas objetivo

| # | Caluga | Público | Propósito |
|---|--------|---------|-----------|
| 1 | **Programa de Obra** | Interno (USC, cubicadores, jefatura) | USC planifica/programa la obra; cubicadores dan cumplimiento (automático si hay carga Detailer, manual + validación si no). Hitos, avance, secuencia. |
| 2 | **Cubicación** | Interno (cubicadores) | Módulo actual: cargas CSV, barras, pedidos, Bar Manager, exportación. No todas las obras se cubican con Detailer. |
| 3 | **Mis Proyectos** | Transversal (cliente: sus obras; interno/gerente: las que correspondan) | Expediente de obra. Cliente y armacero ven y **editan** según permisos: archivos, RDIs con respuesta, mailing a involucrados, avance, documentos, certificados. |
| 4 | Calidad / Reclamos | Interno + externo | Reclamos, no conformidades, acciones correctivas, certificados, PDF/envío, multi-origen. |
| 5 | CRM + Inteligencia Comercial | Interno comercial | Clientes, contactos, leads, oportunidades, seguimientos. |
| 6 | Procedimientos y Capacitación | Interno | Biblioteca, versiones, cursos, matriz cargo/procedimiento. |
| 7 | Administración del Sistema | Admin | Usuarios, roles, permisos, parámetros, plantillas, auditoría, integraciones. |
| + | App Terreno | Terreno | Cliente móvil/API: checklist, fotos, observaciones, firma, protocolos PDF. No es caluga web. |

**Relación entre calugas de obra:** una sola tabla raíz `obra` (hoy `proyectos`). Programa de Obra y Cubicación **escriben** datos operativos; Mis Proyectos es la vista/expediente compartido donde cliente y armacero interactúan según permisos.

### 0.2 Estrategia de implementación

- Implementar caluga por caluga; cada una cierra un flujo usable antes de abrir la siguiente.
- Flujo por caluga: discovery corto → modelo de datos → backend → UI → permisos → auditoría → smoke test → documentación.
- No crear módulos duplicados para el mismo proceso.
- No crear módulo USC/despacho inicial; consumir desde SAP/externo o integración futura.
- Calidad controla certificados; el expediente de obra (Mis Proyectos) los disponibiliza.

### 0.3 Decisión de infraestructura (FIJADA)

Salir de Render. Tres piezas a su destino final:

| Pieza | Hoy (Render) | Destino | Nota |
|-------|--------------|---------|------|
| Programa (FastAPI) | Render Web Service | **Cloudflare** (empaquetado en container/Docker) | Mismo proveedor que EZ Trader. |
| Base de datos | Render PostgreSQL | **Supabase** (PostgreSQL administrado) | Solo metadata/datos estructurados, NO archivos. |
| Archivos (imágenes hoy; PDF/DWG futuro) | Dentro de la BD (BYTEA) ❌ | **Cloudflare R2** | Saca el binario de la BD. Urgente antes de subir planos pesados. |

**Por qué R2 es estructural:** hoy las imágenes de reclamos viven como `BYTEA` dentro de PostgreSQL. Con 30–80 DWG por obra × ~100 obras/año, eso no puede vivir en la BD ni en el disco del container (efímero). R2 es el lugar correcto: datos en Supabase, archivos en R2.

**Un solo storage R2 con carpetas (FIJADO):** no se crean buckets/storages separados. Un único bucket R2 con separación lógica por carpetas cubre todas las necesidades (imágenes de reclamos registro/análisis, planos/documentos por obra, certificados, fotos de terreno), con permisos diferenciados por carpeta. Dos storages físicos solo se justificarían por aislamiento legal o escalas radicalmente distintas — no es el caso. Estructura prevista:

```
R2 (un solo bucket)
├── reclamos/registro/      ← evidencia inicial
├── reclamos/analisis/      ← material de análisis
├── obras/{id}/planos/      ← DWG y PDF por obra
├── obras/{id}/documentos/  ← antecedentes, RDI
├── certificados/           ← certificados de calidad
└── terreno/{obra}/fotos/   ← fotos de la App Terreno
```

**Validación antes de cortar Render:** probar que FastAPI con sus dependencias (`pandas`, `openpyxl`, `psycopg`, `fpdf2`) corre bien en Cloudflare y medir cold start. Solo tras smoke test exitoso se apaga Render.

### 0.4 Backend: un solo backend modular

**Mantener un backend FastAPI único y modular.** El sistema comparte usuarios, permisos, obras, documentos y auditoría; separar backends antes de tener fronteras maduras solo agrega costo. Hoy el backend ya está separado por dominio en archivos (`reclamos.py`, `barras.py`, `admin.py`, etc.); algunos son grandes (`reclamos.py` ~2150 líneas, `barras.py` ~1935) y se endurecen donde valga la pena, sin reescritura masiva. NO se migra a estructura `modules/` salvo que un dominio lo justifique (decisión: se descarta la propuesta de `modules/` del refactor-analysis por ahora).

### 0.5 Workers / tareas pesadas (futuro acotado)

Separar a worker solo cuando se cumpla un criterio fuerte (escala/dependencia/seguridad/costo distintos). Primer caso real previsto: **previsualización de DWG** (formato propietario, requiere servicio o librería pesada). Va a worker futuro, no al backend principal.

### 0.6 Previsualización de planos (FIJADA)

- **PDF:** preview en navegador en v1.00 (barato y viable).
- **DWG:** en v1.00 solo almacenar en R2 + descarga directa. Preview DWG = worker/servicio futuro (Autodesk APS u ODA), condicionado a costo razonable.

### 0.7 Sistema de correo: único y transversal

El mailing de Mis Proyectos (avisar involucrados ante RDI, etc.) y el envío de informes de Reclamos usan **un solo helper de correo reutilizable**. No se construyen dos sistemas de correo. Se implementa una vez en la fase de infraestructura/admin y lo consumen todas las calugas.

---

## Estado real verificado del repositorio (junio 2026)

Esto reemplaza lo que dicen los roadmaps obsoletos. Verificado contra el código:

**Ya hecho (no re-planificar):**
- Backend FastAPI por dominio + PostgreSQL + migraciones (van por ~52).
- Auth JWT/RBAC operativo; roles: admin, admin2, cubicador, usc, externo, cliente.
- **Refactor frontend modular COMPLETO**: `app.js` reducido de monolito a ~80 líneas. Estructura `app/`, `shared/` (9 archivos), `features/{reclamos,cubicacion,admin,portal,notifications}/`, `legacy/compat.js`.
- Cubicación madura: importación CSV con obra destino, Bar Manager (vista por elementos + heatmap cobertura), pedidos, exportación aSa, mover/reimportar cargas.
- Reclamos maduro: flujo completo, multi-imagen separada (registro/análisis), notificaciones in-app, correlativos año+número, modales, PDF de informe (`fpdf2`), roles afinados.
- Admin: usuarios, entidades, proyectos, auditoría, tab Roles y Permisos, notificaciones.

**Deuda / pendiente real confirmado (sin tocar aún):**
- Imágenes en `BYTEA` dentro de PostgreSQL → migrar a R2 (no existe storage externo en el código).
- No existe SMTP / envío de correo (solo notificaciones in-app).
- No existe ninguna entidad de programa/hitos/avance de obra.
- `MODELO_DE_DATOS.md` desactualizado (dice migraciones 28–32; el código va por ~52).
- `reclamos.py` y `barras.py` son archivos grandes.
- 231 commits locales sin pushear a origin/main.

---

## FASE 1 — Alineamiento y cierre documental

Objetivo: dejar un único programa oficial partiendo del estado real, no de los roadmaps obsoletos.

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 1.1 | Aprobar este programa reordenado y renombrarlo a `programa_v1.00.md` | ☑ | TÚ |
| 1.2 | Archivar `programa_v1.00.md` (versión CODEX) en `docs/archive/superseded/` | ☑ | YO |
| 1.3 | Clasificar `Roadmap.md` y `ROADMAP_RECLAMOS.md` como fuente histórica y archivar | ☑ | TÚ+YO |
| 1.4 | Cerrar decisión de `refactor-analysis.md`: backend se mantiene por dominio, NO migra a `modules/` | ☑ | YO |
| 1.5 | Cerrar decisión de `diseno_repositorios_imagenes.md`: storage va a R2, NO a filesystem local | ☑ | YO |
| 1.6 | Actualizar `MODELO_DE_DATOS.md` al estado real (migraciones hasta ~52, tablas vigentes) | ☑ | YO |
| 1.7 | Confirmar push de los 231 commits locales a origin/main (decisión de rama) | ☑ | TÚ+YO |

---

## FASE 2 — Auditoría de calidad y riesgos antes de migrar

Objetivo: saber qué se puede mover sin romper. No refactorizar todo; identificar riesgos.

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 2.1 | Revisar seguridad backend: auth, roles, ownership, campos editables, endpoints públicos | ☑ | YO |
| 2.2 | Revisar consistencia `ROLES_Y_PERMISOS.md` ↔ frontend ↔ backend | ☑ | YO |
| 2.3 | Detectar dependencias incompatibles con el container (rutas de archivo, /uploads local, etc.) | ☑ | YO |
| 2.4 | Inventariar todo acceso a archivos/imágenes que hoy use BYTEA o disco local | ☑ | YO |
| 2.5 | Smoke test funcional Reclamos (baseline pre-migración) | ⏭ diferido a Fase 3 | TÚ+YO |
| 2.6 | Smoke test funcional Cubicación (baseline pre-migración) | ⏭ diferido a Fase 3 | TÚ+YO |
| 2.7 | Smoke test funcional Admin (baseline pre-migración) | ⏭ diferido a Fase 3 | TÚ+YO |

> **Decisión (2026-06-09):** smoke tests baseline diferidos. No aportan valor corriendo aún en Render;
> se cubren con los smoke tests de la propia migración (3.8, 3.19). Render se mantiene en paralelo como
> respaldo y NO se apaga hasta que Cloudflare pase los smoke tests (cutover 3.20).
| 2.8 | Crear lista de riesgos bloqueantes antes de la migración → `docs/auditoria_fase2_riesgos.md` | ☑ | YO |

> **Resultado Fase 2 (ver `docs/auditoria_fase2_riesgos.md`):** migración de baja fricción (código ya
> trabaja en memoria, no escribe a disco). 3 hallazgos de seguridad: **H1** imágenes accesibles sin auth
> (ALTO, `reclamos.py:1671`), **H2** detalle de reclamo sin ownership/IDOR (MEDIO, `reclamos.py:960`),
> **H3** eliminar imagen sin ownership (MEDIO, ya en 6.1). Incorporados al programa abajo. Pendientes 2.2
> y smoke tests 2.5–2.7 requieren coordinación contigo (TÚ+YO).

---

## FASE 3 — Infraestructura: incorporar R2 (sin gasto, sin migrar hosting)

Objetivo: sacar las imágenes de la base de datos (hoy en BYTEA) y llevarlas a Cloudflare R2, manteniendo el programa donde ya corre. Lo urgente y de valor real es R2; el hosting se queda como está para no gastar.

> **Decisión de infraestructura (2026-06-09, FINAL):** se evaluó mover el programa a Cloudflare
> Containers y se DESCARTÓ por costo: Containers exige el plan Workers Paid ($5/mes) y, sobre la cuota
> gratuita, puede cobrar por uso — sin garantía de tope. Como ArmaHub es una iniciativa personal sin
> presupuesto hasta estar operativo, **el programa Python/FastAPI se mantiene en Render** (gratis). NO se
> reescribe a JS (sería rehacer meses de trabajo sin ganar calidad).
>
> **Arquitectura final v1.00 (TODA gratis, $0):**
> - Programa (FastAPI) → **Render** (donde ya corre; plan free).
> - Base de datos (PostgreSQL) → **Supabase** (plan free 500 MB, real y permanente; sin las imágenes
>   —que van a R2— entra cómodo). Migrar de Render a Supabase SÍ es parte del plan.
> - Archivos/imágenes → **Cloudflare R2** (plan free 10 GB; saca BYTEA de la BD).
>
> **Garantía de no-sorpresa (acordada con el usuario):** ninguna de estas 3 piezas arrastra otro servicio
> pagado ni se obligan entre sí. Supabase free no exige pagar Workers ni nada; R2 funciona desde Render.
> Si alguna pieza creciera más allá del free tier (improbable a escala inicial), se avisa ANTES con datos.
>
> Descartados los artefactos de Containers (Dockerfile, worker/, wrangler.toml, package.json) — se eliminan
> o quedan archivados, no se usan en esta arquitectura. `storage.py` y `boto3` SÍ se usan (son para R2).
> El cold start de Render se acepta por ahora; revisar plan de Render solo si molesta en producción.
>
> Estado adelantado: bucket R2 `armahub` creado; `storage.py` y `boto3` implementados y subidos.
> El usuario regenerará el API token R2 cuando toque (tarea 3.2).

### 3A. Conectar R2 al sistema actual (en Render)

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 3.1 | Eliminar artefactos de Containers no usados (Dockerfile, etc.) | ☑ | YO |
| 3.2 | Regenerar API token R2 (Object Read & Write, bucket `armahub`) y guardarlo seguro | ☑ | TÚ |
| 3.3 | Configurar env vars R2 en Render (validado con `/health/r2` → `storage:ok`) | ☑ | TÚ+YO |
| 3.4 | Refactor subida de imágenes de reclamos: guardar en R2, en BD solo `storage_key` (migración 53) | ☑ | YO |
| 3.5 | Refactor lectura de imágenes: servir desde R2 (presigned URL). **H1 CERRADO**: `ver_imagen` ahora exige auth + ownership | ☑ | YO |
| 3.6 | Validar upload/ver imágenes contra R2 — confirmado en producción (imágenes se ven) | ☑ | TÚ+YO |

### 3B. Migrar imágenes existentes a R2

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 3.7 | Migración one-shot: 28 imágenes BYTEA → R2 (endpoint temporal, no-destructivo, 28/28 OK) | ☑ | YO |
| 3.8 | Validar imágenes viejas desde R2 — confirmado (vistas en R2 y en los reclamos) | ☑ | TÚ+YO |
| 3.9 | Eliminar columna `data` (BYTEA) post-validación — migración 54 + código limpiado (2026-06-10) | ☑ | YO |

### 3C. Migrar base de datos a Supabase ✅ COMPLETADA

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 3.10 | Crear proyecto Supabase para ArmaHub (plan free, Session pooler) | ☑ | TÚ |
| 3.11 | Migrar datos de Render a Supabase (endpoint temporal con autodetección de tablas + verificación origen=destino; todas cuadran, 0 errores) | ☑ | YO |
| 3.12 | Cambiar `DATABASE_URL` en Render → Supabase (`?sslmode=require`) + validar | ☑ | TÚ+YO |
| 3.13 | Smoke test post-migración: login, proyectos, reclamos, crear reclamo de prueba — OK | ☑ | TÚ+YO |

> **Notas de la migración (2026-06-10):** se hizo vía endpoint temporal (ya retirado), no pg_dump (no
> había tools locales). Bugs depurados en el camino: auth pooler (usuario `postgres.{ref}` + contraseña sin
> símbolos), COUNT por tabla aislado, copiar solo columnas comunes (desfase `fecha_subida`/`fecha` en
> `reclamo_imagenes` y `proyecto_aliases` — esas columnas quedaron vacías en destino, dato secundario),
> TRUNCATE atómico (el CASCADE borraba `proyectos` ya copiada), INSERT ON CONFLICT DO NOTHING (idempotente).
> Render-Postgres se conserva como respaldo (no se apagó). BYTEA de imágenes también sigue como respaldo
> (tarea 3.9). Pendiente seguridad: rotar contraseña de BD (quedó visible en chat) y revocar token R2 viejo.

> **Orden sugerido:** hacer 3C (BD a Supabase) puede ir antes o después de 3A/3B (R2); son independientes.
> Conviene migrar la BD a Supabase ANTES de meter las imágenes a R2 NO es necesario — de hecho conviene
> sacar primero las imágenes pesadas (BYTEA→R2) para que el `pg_dump` a Supabase sea liviano. Sugerencia:
> 3A+3B (R2) primero, luego 3C (BD liviana a Supabase).

**Criterio de salida Fase 3:** imágenes en R2 (no BYTEA), BD en Supabase, programa en Render. Todo gratis. H1 cerrado.

> **Nota costo:** arquitectura $0 — Render free + Supabase free (500 MB) + R2 free (10 GB). Ninguna pieza
> arrastra otra pagada. Si algo creciera más allá del free tier, se avisa antes con datos. El dominio
> propio (Fase 15) es independiente. Salir de Render por el cold start = futuro, solo con presupuesto.

---

## FASE 4 — Arquitectura base de plataforma

> **Decisión (2026-06-10):** las tareas de diseño transversal (estados, permisos, modelo de documentos,
> convención frontend) se disuelven como bloque previo. El diseño se hace caluga por caluga — cada fase
> define sus propios flujos y estados. La armonización transversal queda como tarea explícita al final
> (ver tarea 4.X abajo), una vez que haya calugas concretas que armonizar.
> Solo se ejecutan ahora las piezas que desbloquean trabajo inmediato: correo (4.5+4.6) y docs (4.8).

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 4.1 | Definir modelo común de documentos/adjuntos versionados | ⏭ disuelto → se define en F9 (Mis Proyectos) | — |
| 4.2 | Definir contrato común de auditoría | ⏭ disuelto → se ajusta caluga a caluga | — |
| 4.3 | Definir convención de estados por entidad | ⏭ disuelto → cada caluga define sus estados | — |
| 4.4 | Definir criterio de permisos por rol, cliente, obra | ⏭ disuelto → se define en F7/F9 | — |
| 4.5 | Implementar helper único de correo (Resend API, mailer.py) reutilizable | ☑ | YO |
| 4.6 | Configurar RESEND_API_KEY en Render + health check /health → mail:ok | ☑ | TÚ+YO |
| 4.7 | Definir convención frontend para nuevas calugas | ⏭ disuelto → se define al arrancar F6 | — |
| 4.8 | Actualizar `armahub-protocolo.md` y `MODELO_DE_DATOS.md` | ☑ | YO |
| 4.X | **Armonización transversal:** revisar estados, permisos, modelo de docs y convención frontend una vez que F6+F7+F9 estén construidas — ajustar inconsistencias entre calugas | ☐ | TÚ+YO |

**Criterio de salida:** correo operativo y docs actualizados. Armonización (4.X) se ejecuta post-F9.

---

## FASE 5 — Calidad / Reclamos (hardening + cierre de pendientes)

> **Reordenamiento (2026-06-10):** Admin se movió después de Programa de Obra (nueva F10) porque
> el pool de requisitos de Admin se aclara recién cuando las calugas de obra estén construidas.
> CRM y Procedimientos se mueven al final. El orden de calugas queda:
> F5 Reclamos → F6 Discovery Obra → F7 Mis Proyectos → F8 Programa de Obra →
> F9 Cubicación integrada → F10 Admin → F11 CRM → F12 Procedimientos → F13 Terreno →
> F14 Automatizaciones → F15 Cierre.

Objetivo: endurecer Reclamos y cerrar los pendientes reales arrastrados.

### 5A. Hardening

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 5.1 | Validar ownership en acciones correctivas y al eliminar imágenes (**H3**: `DELETE /reclamos/{id}/imagenes/{img}` no valida ownership) | ☑ | YO |
| 5.2 | **H2** IDOR: aplicar filtro ownership/rol al detalle `GET /reclamos/{id}` — hoy cualquier autenticado lee cualquier reclamo por ID | ☑ | YO |
| 5.3 | Revisar política de acceso a imágenes en R2 y documentar — presigned URL 1h aceptado uso interno | ☑ | TÚ+YO |
| 5.4 | QA visual del PDF de reclamo (campos largos, sin acciones, sin validación) | ☑ | YO |
| 5.5 | FIX: cubicador externo sin botón "enviar a validar" + ocultar sección validación a no-admin | ☑ | YO |
| 5.6 | Optimizar query listado reclamos: LEFT JOIN + GROUP BY + índices para ORDER BY | ☑ | YO |
| 5.7 | Evaluar tamaño de `reclamos.py` y separar solo si la legibilidad lo exige | ⏭ diferido a F9 | YO |
| 5.18 | Refactorizar navegación de Calidad/Reclamos: convertir Dashboards y Procedimientos a tabs reales del shell (patrón Cubicación) — extrae HTML a `tabs/rec_dashboards.html` y `tabs/rec_procedimientos.html`, registra en `shell.js`, elimina `switchRecTab` para esos paneles | ☑ | YO |

### 5D. Módulo Matrices RCA + rediseño caluga (implementado en esta sesión)

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 5.19 | Renombrar caluga "Reclamos" → "Calidad / Reclamos" en registry | ☑ | YO |
| 5.20 | Separar áreas: Ventas C&D y Ventas MPEC (antes una sola "Ventas") — 11 áreas totales | ☑ | TÚ+YO |
| 5.21 | Migraciones 55–58: tablas `areas`, `area_usuarios`, `area_rca_categorias`, `area_rca_subcausas` + seed 11 áreas + matriz Ishikawa de Cubicaciones | ☑ | YO |
| 5.22 | Backend: endpoints `GET/PUT /admin/areas` y `GET/PUT /admin/areas/{id}/rca` | ☑ | YO |
| 5.23 | Editor Matrices RCA en tab Admin (por área, edición por categoría Ishikawa, colores por categoría) | ☑ | YO |
| 5.24 | Definir estructura de tabs: Nivel 1 (shell) = Reclamos / Dashboards / Procedimientos; Nivel 2 (sub-tabs internos) = Reclamos Clientes / Reclamos Internos / Matriz RCA / Presentaciones | ☑ | TÚ+YO |
| 5.25 | Editor Matrices RCA en Nivel 2 de Calidad/Reclamos (Jefes de Servicio editan su matriz) | ☑ | YO |
| 5.26 | Smoke test visual: tabs Nivel 1 y Nivel 2, editor RCA por área, dashboards | ☐ | TÚ |

### 5E. Pendientes Nivel 2 (sub-tabs internos)

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 5.27 | Implementar Reclamos Internos (área→área; tipo_origen, área destino, cliente opcional Armacero, responsable=jefe de área, flujo por flag) — probado 2026-06-13. | ☑ | YO |
| 5.52 | Ajustes post-prueba Internos: eliminar "Detectado por" (se infiere de creado_por), N° calidad serie independiente por tipo_origen, Cliente/Obra pasa a combobox buscable con "Armacero" por defecto, fecha detección prellenada con hoy (Externos e Internos) | ☑ | YO |
| 5.28 | Implementar 5 Por Qué como método RCA alternativo a Ishikawa (por reclamo, excluyente) — migración 68, selector radio, campos dinámicos hasta 5, guardar/cargar, visualización en Presentaciones | ☑ | YO |
| 5.53 | FIX: endpoint /reclamos/ishikawa lee desde BD por area_id (ya no devuelve hardcode de Cubicaciones a todas las áreas) | ☑ | YO |
| 5.29 | Rol Jefe de Servicio: activar en flujos de RCA y área — RESUELTO opción A (jefe_servicio + area_usuarios). Implementado en 5G. | ☑ | TÚ+YO |
| 5.54 | FIX flujo devolución desde Calidad: `devolverValidacionDesdeModal` usaba `en_revision` hardcodeado — ahora lee `area_tiene_revision` (ext) o `area_tiene_revision_interno` (int) para decidir destino | ☑ | YO |
| 5.55 | FIX refresh post-acción: `_refrescarTrasAccionFlujo`, `cerrarReclamo`, `guardarRespuesta`, `eliminarReclamo` ahora llaman `loadReclamosInternos()` para internos y `loadReclamos()` para externos | ☑ | YO |
| 5.56 | FIX cambiar "Aplica" ya no recarga el modal completo (no borra formulario RCA) — actualiza memoria + badge sin `verReclamo` | ☑ | YO |
| 5.57 | FIX `cerrarReclamo` incluye metodo_rca y cinco_por_que en el PATCH para no perder análisis RCA al cambiar estado | ☑ | YO |
| 5.58 | FIX listado Validación Calidad: filtro usaba `es_interno` (inexistente) → corregido a `tipo_origen === 'interno'` | ☑ | YO |
| 5.59 | FIX Proyecto editable en estado validación/revisión — `recDetailProyecto` ahora usa `puedeEditarSec1` | ☑ | YO |
| 5.60 | FIX nombre proyecto interno sin obra muestra "Armacero" (antes "Obra eliminada") — CASE en SQL por tipo_origen | ☑ | YO |
| 5.61 | Panel Áreas: columna "Flujo Revisión" con dos checkboxes Ext/Int independientes — migración 69 `tiene_revision_interno` | ☑ | YO |
| 5.62 | Label dinámico "Cubicador/Responsable área" en modal de reclamo según tipo_origen | ☑ | YO |
| 5.63 | Responsable en acciones: combobox (input+datalist) en vez de select fijo | ☑ | YO |
| 5.64 | Área responsable + Fecha análisis movidos fuera del bloque Ishikawa (visibles siempre independiente del método RCA) | ☑ | YO |
| 5.65 | Fecha análisis prefillada con hoy si está vacía al abrir el modal | ☑ | YO |

### 5F. Refactor roles + flujo de validación (iniciado sesión 2026-06-11)

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 5.30 | Renombrar rol `admin2` → `admin_calidad` en todo el sistema (código + migración 59 + docs + labels UI) | ☑ | YO |
| 5.31 | Reemplazar filtros desplegables de Aplica por botón toggle único en listado reclamos | ☑ | YO |
| 5.32 | Agregar estado `en_revision` al flujo de reclamos (migración 60 + constantes + labels + colores) | ☑ | YO |
| 5.33 | Botón dinámico: cubicador "Enviar a revisión", admin "Enviar a validación", admin "Aprobar para validación" cuando está en revisión | ☑ | YO |
| 5.34 | Mover sección Validación fuera del detalle de reclamo → sub-tab Validaciones | ☑ | YO |
| 5.35 | Sub-tab Validaciones: "Mi revisión" (Jefe Servicio — cola en_revision, botones Aprobar/Devolver con motivo) | ☑ | YO |
| 5.36 | Sub-tab Validaciones: "Validación Calidad" (admin_calidad — listas, panel de acción con datos reales, KPIs) | ☑ | YO |
| 5.37 | Devolución: Jefe Servicio devuelve en_revision → en_analisis con motivo (timeline); Calidad rechaza vía PA.5 | ☑ | YO |
| 5.38 | Smoke test flujo completo: cubicador → en revisión → aprobado → en validación → cerrado/devuelto | ☐ | TÚ |
| 5.39 | KPIs "Validación Calidad": Abiertos/Cerrados reales ahora. Devueltos y Tiempo prom. → diferidos a sección de reportes (5.40) | ◐ | YO |
| 5.40 | Sección de Reportes/Consultas de reclamos (devueltos por período, tiempos de respuesta, etc.) — diseño + implementación | ☐ | TÚ+YO |

**✅ DECISIÓN RESUELTA (2026-06-12) — Modelo de acceso por área:** opción **A** (rol único `jefe_servicio` + `area_usuarios`). Implementado en 5G. Flujo = uno con etapa de revisión OPCIONAL por área (flag `areas.tiene_revision`). Devolución desde validación rebota a `en_revision`. Detalle en `docs/PLAN_MODELO_AREAS.md` y memoria.

### 5G. Modelo de áreas + refactor detail.js + configurabilidad (sesiones 2026-06-12/13)

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 5.41 | Sección verde Validación = misma gráfica que ámbar (Devolver/Aprobar, explicación obligatoria, sin desplegable/tiempo) | ☑ | YO |
| 5.42 | Bloqueo read-only del formulario fuera de análisis (todos los roles); explicación obligatoria al aprobar/devolver | ☑ | YO |
| 5.43 | Modal context-aware robusto: secciones de flujo solo si sub-tab Validaciones visible (DOM, no variable pegada) | ☑ | YO |
| 5.44 | Listado ordenado por más nuevo arriba; botones de filtro reordenados; filtro Abiertos/Cerrados; limpieza console.log | ☑ | YO |
| 5.45 | **Refactor detail.js (1.290 líneas) → 4 archivos** (detail-render/permissions/flow/edit). Reutilizable para Internos | ☑ | YO |
| 5.46 | **Panel de gestión de Áreas en Admin** (CRUD áreas, flag tiene_revision, asignar usuarios por área con rol) — migración 63 | ☑ | YO |
| 5.47 | reclamos.area_id (FK) inferido del responsable; flujo decidido por flag tiene_revision (no heurística de texto) — migración 64 | ☑ | YO |
| 5.48 | "Área responsable" del modal pasa a solo-lectura (se infiere, no se elige) | ☑ | YO |
| 5.49 | Quién levanta reclamos CONFIGURABLE por rol (externo/interno) — tabla reclamo_crear_config + panel Admin — migración 65 | ☑ | YO |
| 5.50 | Visibilidad del formulario de creación según config (GET /reclamos/puedo-crear), no hardcode | ☑ | YO |
| 5.51 | Smoke test del flujo configurable (área con/sin revisión, flag manda, quién levanta) | ☐ | TÚ |

### 5H. Refactor de modelo de roles y panel Admin (sesión 2026-06-15)

> **Decisión de arquitectura (2026-06-15, APROBADA):** separar nivel de acceso (rol global) de pertenencia a área (rol_area). Roles globales quedan en 4: `admin`, `admin_calidad`, `miembro`, `cliente`. Los roles `cubicador`, `usc`, `externo` se deprecan como roles globales — pasan a ser `miembro` de un área con `rol_area` correspondiente. Permisos por rol de área serán configurables via tabla `area_rol_permisos` (mismo patrón que `reclamo_crear_config`). Ver análisis completo en conversación 2026-06-15.

> **RECONCILIACIÓN 2026-06-17 (auditoría código vs programa):** este bloque figuraba
> como 0% pero en realidad está **~85% hecho** — se implementó en sesiones de junio sin
> marcar. Estado real verificado leyendo el código abajo. Lo que queda es menor (5H.4
> helper nombrado, 5H.14 frontend por área, y smoke tests que validas con usuarios reales).

#### Fase A — BD: compatibilidad hacia adelante

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 5H.1 | Migración 70: quitar CHECK hardcodeado de `users.role` | ☑ | YO |
| 5H.2 | Migración 71: poblar `area_usuarios` (backfill roles legacy → área+rol_area) | ☑ | YO |
| 5H.3 | `miembro` en VALID_ROLES (`auth.py`) + formulario crea con 4 roles objetivo | ☑ | YO |

#### Fase B — Backend: lógica de permisos lee area_usuarios

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 5H.4 | Helper de rol por área en `reclamos.py` | ◧ | YO |
| 5H.5 | Tabla permisos configurables — migración 72 `area_rol_permisos`, luego migración 73 `role_permisos` (permisos por rol global) | ☑ | YO |
| 5H.6 | Checks de permiso leen `role_permisos` (`_rol_puede_crear`) + `area_usuarios` | ☑ | YO |
| 5H.7 | `/me` devuelve `areas` (`{area_id, area_nombre, area_slug}`) | ☑ | YO |
| 5H.8 | Smoke test backend (crear/responder/validar por rol) | ☐ | TÚ+YO (con usuarios reales) |

#### Fase C — Panel Admin: reorganización en 3 sub-tabs

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 5H.9 | Sub-tab "Organización" (áreas + usuarios) | ☑ | YO |
| 5H.10 | Sub-tab "Configuración" (quién levanta, permisos por rol, notificaciones, matriz roles) | ☑ | YO |
| 5H.11 | Sub-tab "Sistema" (estado BD, datos, reset) | ☑ | YO |
| 5H.12 | Smoke test panel Admin | ☐ | TÚ |

> **Decisión 2026-06-17 — dónde vive la configuración:** la config de **Calidad/Reclamos
> y avisos** se centraliza en el engranaje **Calidad → ⚙️ Configuración** (NO en Admin).
> Lógica: a futuro se habilitará a ciertos usuarios el acceso a esa zona SIN darles el
> panel de Administración completo. Admin queda para lo transversal (usuarios, áreas,
> sistema). Esto implica MOVER/replicar desde Admin→Configuración hacia Calidad→Config:
> quién levanta reclamos, permisos por rol, notificaciones de reclamos, plantillas de
> correo (ya está). Tarea: **5K** (abajo).

#### Fase D — Frontend: permisos basados en area_usuarios

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 5H.13 | Shell expone `currentAreas` vía `/me` | ☑ | YO |
| 5H.14 | `detail-permissions.js` por rol de área (`currentAreaRol`) en vez de rol global legacy | ☐ | YO |
| 5H.15 | Smoke test frontend permisos por rol | ☐ | TÚ |

### 5I. Mejoras UX formularios y listados reclamos (sesiones 2026-06-13/15)

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 5I.1 | Sub-tab "Datos maestros" en Admin (Constructoras, Calculistas, Gestión de Proyectos separados de Configuración) | ☑ | YO |
| 5I.2 | Label rol Externo: eliminar "(legacy)" en panel Admin | ☑ | YO |
| 5I.3 | Revisiones (sub-tab Validaciones): dos listas separadas Clientes / Internos, misma columna que Validaciones | ☑ | YO |
| 5I.4 | Modal externo: Proyecto/Obra y Cubicador Responsable como combobox buscable (input+datalist) | ☑ | YO |
| 5I.5 | Modal interno: Área responsable como combobox buscable; Responsable asignado eliminado (lo asigna el backend) | ☑ | YO |
| 5I.6 | FIX A1: `toggleNuevoInterno()` pasa a async, espera `initInternosForm()` antes de abrir modal | ☑ | YO |
| 5I.7 | FIX crítico: `var btn` no declarado en `_render5PQData` crasheaba todo reclamo con método 5 Por Qué | ☑ | YO |
| 5I.8 | Preselección método RCA: si área sin matriz → 5 Por Qué preseleccionado, Ishikawa deshabilitado | ☑ | YO |
| 5I.9 | Filtros "Mis Reclamos" y "Aplica" en listado internos (botones morados, ciclo de estados) | ☑ | YO |
| 5I.10 | Campo "Tiempo respuesta" eliminado de formulario análisis (queda hidden) | ☑ | YO |
| 5I.11 | USC Responsable: eliminado del formulario de creación externo (auto-asigna backend); reasignación solo desde header del detalle (admin/admin_calidad) | ☑ | YO |
| 5I.12 | Banner encabezado diferenciado: verde (#43a047) clientes, morado (#9c27b0) internos; texto blanco 15px | ☑ | YO |
| 5I.13 | Header detalle: Año y N° calidad convertidos a hidden (no editables desde ahí, se editan via form "Editar") | ☑ | YO |
| 5I.14 | FIX `_setRcaMetodo`: fuerza display de bloques directamente sin depender del :checked (evita bug con radio disabled) | ☑ | YO |
| 5I.15 | SVG Renderizador 2D (deseable futura versión): catálogo de figuras base de barras, renderizado escalado por dimensiones, exportación a imagen/PDF | ☐ | TÚ+YO |
| 5I.16 | FIX sesión 2026-06-16: matriz RCA — quitado toggle activo/inactivo de sub-causas (causaba matriz "verde con 0 causas" y modal Ishikawa vacío); causas siempre activas; matriz usable solo si tiene ≥1 sub-causa en alguna de las 6 M; badge verde solo con sub-causas reales; botón "Guardar cambios" movido arriba del editor | ☑ | YO |
| 5I.17 | FIX sesión 2026-06-16: sub-tabs Nivel 2 visibles de inmediato (flujo uniforme `REC_SUBTABS` para los 5); F5 mantiene posición exacta (hash `#mod&tab&sub`, restauración sin parpadeo); 3 sub-tabs restringidos nacen visibles en HTML (no-cacheable) y JS solo oculta por rol | ☑ | YO |
| 5I.18 | FIX sesión 2026-06-16: editar reclamo interno (TypeError `srcUsc.options` — `recAsignadoA` es input hidden, no select); reasignación interna por ÁREA (no usuario), recalcula Jefe de Servicio; editar internos sin campos de externo (Detectado por / Responsable ocultos); responsable externo = cualquier usuario (no filtrar por rol cubicador/externo); Obra en header siempre texto; selector reasignación quitado del header (solo vía Editar) | ☑ | YO |

#### 5I.19 — Separar la vista de Reclamos Internos de la de Externos (refactor anti-fragilidad) — PLANIFICADO, no ejecutar aún

**Motivación:** hoy el modal de reclamos (modo lectura = render del detalle, y modo edición = formulario) está compartido entre externos e internos vía `if (tipo_origen === 'interno')`. Esa bifurcación es el origen comprobado de la mayoría de los bugs de las sesiones 13-16 jun (USC en internos, campos de más al editar, obra como desplegable, responsable vacío, TypeError de Editar). Separar las vistas elimina esa clase de bug de raíz. **NO se toca la tabla BD** (single-table con discriminador `tipo_origen` + columnas nullable es un patrón válido; las inconsistencias venían de la UI, no de la BD — confirmado). No es framework genérico ni rediseño: es separar componentes manteniendo formatos, flujos y funcionamiento idénticos.

**Momento óptimo:** ahora internos tiene 0 reclamos válidos (solo pruebas). Cuanto más data, más caro separar.

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 5I.19.1 | **Inventario congelado (red anti-regresión).** `docs/programa-versiones/inventario_forms_reclamos.md`: estado actual de los 4 forms, render, cruces y checklist. Durante el inventario se detectó y corrigió bug latente: `area_id` faltaba en `ReclamoUpdate` (reasignación de área interna se descartaba en silencio). | ☑ | TÚ+YO |
| 5I.19.2 | Separar el **formulario de edición** de internos: `recEditFormInterno` propio (HTML + `toggleEditarReclamoInterno`/`guardarEdicionReclamoInterno`). `recEditForm` quedó puro externo; `toggleEditarReclamo` enruta por `tipo_origen`. Cero `if (esInterno)` en edición. | ☑ | YO |
| 5I.19.3 | **Render del detalle: NO se separa (decisión crítica).** Medido: quedaban solo 3 bifurcaciones triviales y sanas (label responsable, mostrar área-texto, ocultar selector USC). Separarlo duplicaría header/antecedentes/respuesta que comparten RCA/acciones/validaciones/PDF → menos limpio, más riesgo. Se comparte lo igual, se separa lo que diverge (form de edición, ya hecho). Se aprovechó para eliminar el label legacy "Cubicador" → "Responsable" (el rol cubicador ya no existe; hoy son miembros por área). | ☑ | YO |
| 5I.19.4 | Validar contra el inventario 5I.19.1: smoke test de los 4 formularios (crear/editar × externo/interno) + cruces RCA/5PQ/acciones/validaciones. Cero cambios de formato/flujo respecto al "antes". **Aprobado por el usuario 2026-06-16 (smoke test de flujos y formularios OK).** | ☑ | TÚ |

> **Reglas del refactor (no romper):** no cambia formatos, ni flujos, ni funcionamiento; solo mueve la lógica bifurcada a componentes separados. Cuidado con los cruces: matrices Ishikawa, método RCA (Ishikawa/5PQ), acciones correctivas, validaciones y PDF se comparten y NO deben alterarse. La tabla BD NO se separa.

### 5J. Depuración legacy del sistema (roles sin oficio) — PLANIFICADO

**Contexto:** la migración de roles-con-oficio (`cubicador`) a roles-con-nivel-por-área (`miembro`/`jefe_servicio`) está hecha a nivel de USUARIOS (verificado 2026-06-16: 0 usuarios con rol `cubicador`; roles vivos = admin, admin_calidad, cliente, miembro, externo). Pero el CÓDIGO arrastra **374 ocurrencias de "cubicador" en 33 archivos**. Hay que depurarlas de forma ordenada. Aprovechar para revisar/limpiar código en el camino.

**Análisis de riesgo (3 grupos, hecho 2026-06-16):**

| Grupo | Qué es | Riesgo | Acción |
|---|---|---|---|
| **A** | `cubicador` JUNTO a `miembro` en checks de permisos (ej. `("cubicador","externo","miembro","jefe_servicio")`) | Ninguno (los usuarios ya entran por `miembro`). Código muerto inofensivo. | Quitar `cubicador` (cosmético/limpieza). |
| **B** | `cubicador` SOLO, sin `miembro` | **BUG ACTIVO** — devuelve vacío hoy | Arreglar (ver 5J.2). |
| **C** | Nombres internos BD/API (`cubicador_asignado`, columnas) | Romper BD/contrato si se tocan | **NO tocar columnas.** Solo labels visibles. |

**Bug activo identificado (Grupo B):** queries de dashboards/KPIs filtran `WHERE role = 'cubicador'` y devuelven VACÍO desde la migración (KPIs por cubicador rotos). Ubicaciones: `reclamos.py:147,742,767,959,1189` (caché "ve todo" + queries de KPI). El fix correcto: contar a los **miembros del área Cubicaciones**, no el rol muerto.

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 5J.1 | **Inventario de residuales legacy** → `docs/programa-versiones/inventario_legacy_cubicador.md` (3 grupos, ubicaciones, orden, checklist). | ☑ | YO |
| 5J.2 | **FIX bug activo (Grupo B):** KPIs/listas que filtraban `role='cubicador'` (vacíos) → por respuesta_por sin filtro de rol; asistentes = miembros del área Cubicaciones; caché/acceso "ve todo" solo admin (no miembro). | ☑ | YO |
| 5J.3 | **Limpieza Grupo A + B.3:** quitado `'cubicador'` muerto de permisos (backend+frontend); acceso a Cubicación/Presentaciones/notif/borrar-obra dado a `miembro`; visibilidad reclamos (externo=propios, miembro=por área). **Bug 403 resuelto:** `initInternosForm` pedía `/admin/areas` (admin-only) → nuevo endpoint ligero `/reclamos/areas` para cualquier autenticado. Validado por usuario 2026-06-16. | ☑ | YO+TÚ |
| 5J.4 | **Labels visibles:** "Cubicador Responsable"→"Responsable" en forms/detalle (hecho 5I.19.3); títulos de gráficos "Por Cubicador Asignado"→"Por Responsable Asignado" y "Kilos (Cubicador)"→"(Responsable)". Opción "Cubicador" del campo "Detectado por" NO se toca: es taxonomía con data, va en tarea futura 5J.8. | ☑ | YO |
| 5J.5 | **Decisión rol `cubicador` en VALID_ROLES / ROL_MAP / registry:** definir si se retira el rol del catálogo (auth.py, admin.py, registry.js) o se deja como alias. Solo tras 5J.2–5J.4. | ☐ | TÚ+YO |
| 5J.6 | Validación final: smoke test de permisos por cada rol vivo (admin, admin_calidad, cliente, miembro, externo) + dashboards con datos. Cero regresión. | ☐ | TÚ |
| 5J.8 | **(FUTURO) Rediseñar campo "Detectado por"** (columna texto `detectado_por`, hoy valores: Constructora/USC/Cubicador/Producción). Es taxonomía de "quién detectó el problema", NO el rol — se usa solo como filtro estadístico, no afecta lógica/permisos. Decisión pendiente: ¿cambiar a Áreas? ¿qué se quiere medir realmente? Requiere migrar los registros existentes (valores guardados como texto). No urgente; el campo es opcional/"por si acaso". | ☐ | TÚ+YO |
| 5J.7 | **(FUTURO, tarea propia) Renombre de columna BD `cubicador_asignado` → `responsable_asignado`** para dejar el esquema coherente con el modelo sin oficio. NO se hace junto con 5J.1–5J.6 (riesgo distinto: toca BD + migración SQL + datos existentes + todas las queries + modelos API + frontend, sincronizado). Requiere su propio inventario, migración y validación. Solo cuando 5J.1–5J.6 estén cerrados y haya ventana para hacerlo con cuidado. | ☐ | TÚ+YO |

> **Regla:** la columna BD `cubicador_asignado` y claves API equivalentes se MANTIENEN durante 5J.1–5J.6 (renombrarlas es la tarea separada 5J.7, fuera del alcance de la limpieza de rol-muerto/labels). No es incorrecto renombrarlas — es un trabajo de mayor riesgo (migración de esquema) que se hace aparte. Ver memoria [[project-armahub-roles-sin-oficio]].

### Decisiones de arquitectura registradas (pre-producción, NO implementar ahora)
- **Producto vendible = SOLO módulo Reclamos/Calidad** (no todo ArmaHub). Configurabilidad = núcleo solo de ese módulo. (memoria: producto-vendible)
- **Rediseño de admin god-mode:** "configurar sistema" debe ser un rol (`config_sistema`), no un comodín con overrides `=== 'admin'`. NO selector de roles ni 2 logins. (memoria: rediseno-admin)
- **Identidad de usuario:** email = llave hoy; NO varios usuarios por correo; truco `+alias` ahora, login por username pre-producción. (memoria: identidad-usuario)
- **Combobox buscable:** mejora transversal documentada en `docs/TAREA_COMBOBOX_BUSCABLE.md` (levantamiento de dónde aplica). Sin impacto de rendimiento.

### 5B. Envío de informe por correo (arrastrado de PC.15)

> **Diseño acordado 2026-06-16** → ver `docs/programa-versiones/propuesta_correo_5B.md`.
> Envío MANUAL del informe validado: admin de calidad, reclamo en `cerrado`, PDF
> adjunto, destinatarios pre-cargados desde involucrados del proyecto (todos tildados,
> se pueden destildar) + correos manuales, cuerpo editable desde plantillas, marcador
> "enviado" + historial. Correos automáticos = caluga futura (panel en Calidad/Configuración).
>
> **Preparado por adelantado 2026-06-16 (no rompe nada, aditivo):**
> - Tab **Calidad → ⚙️ Configuración** (nivel 1, junto a Procedimientos; solo admin). `rec_settings.html` + `settings.js` registrados.
> - Migración **74**: tablas `correo_templates` (plantillas) + `reclamo_envios` (trazabilidad) + plantilla semilla `informe_validado`.
> - CRUD de plantillas: endpoints `/admin/correo-templates` (GET/POST/PUT/DELETE) + UI funcional en Configuración → Plantillas de correo.
>
> **Prerrequisito externo (TÚ):** verificar dominio en Resend (DNS de `armacero.cl` vía TI) o definir `MAIL_FROM` alternativo. Sin dominio verificado, Resend no envía a externos. NO bloquea construir; bloquea el envío real a clientes.

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 5.7a | Tab Calidad/Configuración + estructura plantillas (esqueleto) | ☑ | YO |
| 5.7b | Migración 74: `correo_templates` + `reclamo_envios` + CRUD plantillas | ☑ | YO |
| 5.7c | Verificar dominio Resend / definir MAIL_FROM (prerrequisito envío externo) | ☐ | TÚ |
| 5.8 | `mailer.py`: soporte de **adjuntos** (Resend `attachments` base64) | ☑ | YO |
| 5.8b | Extraer generación de PDF (`_ReclamoPDF`) a helper reutilizable (`_generar_pdf_reclamo`) | ☑ | YO |
| 5.9 | Endpoint `POST /reclamos/{id}/enviar-informe` (valida cerrado+admin, genera PDF, adjunta, envía, registra en `reclamo_envios`) | ☑ | YO |
| 5.9b | Endpoint `GET /reclamos/{id}/involucrados` (correos sugeridos desde `proyecto_usuarios`) | ☑ | YO |
| 5.10 | UI: envío de informe (mini-modal destinatarios + cuerpo desde plantilla, anti-reenvío "CONFIRMAR"). Vive en sub-tab "Cierre Reclamos" (5K.3), no en el detalle | ☑ | YO |
| 5.11 | Marcador "informe enviado" + historial de envíos (estado en lista de Cierre Reclamos + `reclamo_envios`) | ☑ | YO |
| 5.12 | Indicadores de envío en dashboard de Calidad | ☐ | YO |

### 5C. Calidad multi-origen

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 5.13 | Definir tipos (reclamo, no conformidad, observación, preventiva) y orígenes (cubicación, retail, planta) | ☐ | TÚ+YO |
| 5.14 | Agregar `origen` y `area` en reclamos — hecho vía `tipo_origen` (externo/interno) + `area_id` (5G) | ☑ | YO |
| 5.15 | Evaluar rol `admin_reclamos` | ☐ | TÚ+YO |
| 5.16 | UI: selector de origen; listado/detalle/dashboards segmentables por origen | ☐ | YO |
| 5.17 | Smoke test: reclamo → análisis → acciones → validación → PDF → envío | ☐ | TÚ+YO |

### 5K. Tab "Mailing" en Calidad (decisión 2026-06-17)

> El engranaje **Calidad → ⚙️ Mailing** (renombrado de "Configuración") centraliza el
> correo. Solo admin/admin_calidad. NO se mueven aquí los paneles de Admin (quién levanta,
> notificaciones in-app, permisos) — esos quedan en Admin. **Dos tipos de correo, separados:**
> (1) **informe de reclamo cerrado** = manual, con PDF, en sub-tab "Cierre Reclamos";
> (2) **avisos automáticos** = disparados por eventos, en sub-tab "Envío automático" (futuro).
> Tres sub-tabs: **Plantillas de correo** · **Cierre Reclamos** · **Envío automático**.

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 5K.1 | Tab Calidad/Mailing (engranaje nivel 1, solo admin/admin_calidad) | ☑ | YO |
| 5K.2 | Sub-tab "Plantillas de correo": CRUD (clave/nombre/asunto/cuerpo). Editor avanzado (campos seleccionables, destinatarios por tipo) = ampliación futura | ☑ | YO |
| 5K.3 | Sub-tab "Cierre Reclamos": lista de cerrados (filtro por año) + estado de envío + botón Enviar/Reenviar; anti-reenvío con confirmación "CONFIRMAR". Envío centralizado AQUÍ (se quitó el botón del detalle del reclamo) | ☑ | YO |
| 5K.4 | Sub-tab "Envío automático": placeholder (caluga futura — avisos por evento sobre matriz notificaciones) | ☑ | YO |

**Criterio de salida:** hardening cerrado, matrices RCA operativas, smoke test visual aprobado, correo de informe operativo, multi-origen definido, sub-tabs internos completos.

### 5L. Feedback de reclamos (sesión 2026-07) — auditado contra código

> Origen: feedback del usuario sobre el módulo de Reclamos. Cada tarea fue verificada
> contra el código real antes de listarla. Decisiones ya tomadas marcadas en la tarea.

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 5L.1 | FIX: quitar `<option>` "Cerrado" duplicado en desplegable de seguimiento — resuelto al eliminar el bloque completo (ver 5L.5) | ☑ | YO |
| 5L.2 | FIX zona horaria: convertir UTC→Chile (`America/Santiago`) en `shared/formatters.js` (formatDateTime/Short/Input) vía `Intl`, maneja los 3 formatos ISO + no toca fechas puras. Listados de reclamos migrados a `formatDateShort`. DECIDIDO: display-only | ☑ | YO |
| 5L.3 | Implementar edición de acciones en la UI. Botón ✏️ por acción → carga valores en el form (modo edición, con selector de estado) → PATCH. Permiso backend: creador de la acción o admin/admin_calidad | ☑ | YO |
| 5L.4 | FIX Ishikawa al cambiar responsable. La causa raíz responde al ÁREA: se limpia SOLO cuando `area_id` cambia de valor (externos: por responsable; internos: reasignación directa). Si el área se mantiene, NO se toca (antes se perdía siempre). Backend devuelve `ishikawa_limpiado_por_area`; frontend avisa con toast. DECIDIDO | ☑ | YO |
| 5L.5 | Eliminar input de "Agregar seguimiento" MANUAL del modal; mantener el timeline/historial automático de estados. Se limpió HTML + `agregarSeguimiento()` + registro + reset. DECIDIDO | ☑ | YO |
| 5L.6 | Ampliar categorías de error (externos + internos): agregadas Documentación, Stock, Programación, Diferencia de Kilogramos (ADICIONALES, no reemplazan). Migración 77 (CHECK) + `TIPOS_RECLAMO` + 5 selects (2 create, 2 edit, 1 filtro) + mapa central `_recTipoReclamoLabels`/`Colors` en constants.js (listado y detalle ya no muestran "Error" para categorías nuevas). Catálogo ampliable | ☑ | YO |
| 5L.6b | Dashboards de reclamos: el desglose por categoría (`por_usc`/`por_analista` en reclamos.py) tiene columnas fijas (errores/faltantes/atrasos/actualizaciones). Las categorías nuevas cuentan en `total` pero no se desglosan. Rediseñar el desglose (backend + charts frontend) para que sea dinámico por catálogo. Detectado al hacer 5L.6 | ☐ | TÚ+YO |
| 5L.7 | Agregar campo `fecha_fin_analisis` (diferenciar de fecha de análisis): migración 76 + Pydantic + updatable/nullable + input en modal + `_setIf` (guardar análisis y flujo). No se auto-rellena con hoy (se completa al terminar el análisis) | ☑ | YO |
| 5L.8 | Agregar columna "Resuelto" (días que tomó resolver) en listados Clientes e Internos, junto a "Días". Helper `_calcDiasResolucion`/`_diasResolucionBadgeHtml`; solo con reclamo cerrado (`fecha_cierre - fecha_creacion`); automática | ☑ | YO |
| 5L.9 | Verificar que en externos el área se reconozca correctamente según el responsable (ya se infiere en backend; validar tras migración de roles) | ☐ | TÚ+YO |
| 5L.10 | Mostrar el área al lado del responsable en el form de registro externo (read-only). `/users/dropdown` ahora expone area_id/area_nombre por usuario (mismo criterio que _area_id_de_usuario: prioriza jefe_servicio); el form la puebla al elegir responsable | ☑ | YO |
#### 5L.11 — Tab centralizado de Clientes (DISEÑO CERRADO, listo para implementar)

> Hallazgo clave: la única referencia real a un cliente es `proyectos.constructora_id`.
> `reclamos.cliente_id` se eliminó en migración 39 (columna rota, nunca usada) — los
> reclamos cuelgan de la obra, no del cliente directo. Reasignar una obra resuelve
> de una vez sus reclamos y kilos asociados. El backend CRUD (`constructoras.py`)
> ya existe casi completo, incluido `POST /proyectos/{id}/asignar-constructora`.

**Decisiones:**
- **Ubicación:** caluga propia "Clientes" en el menú principal (no sub-tab de Reclamos ni panel de Admin). Visible a admin/admin_calidad/usc.
- **Admin → Entidades** (parte clientes/constructoras): se retira. Un solo lugar oficial.
- **Permisos:** Crear = cualquiera del grupo (admin/admin_calidad/usc). Editar y Eliminar = el creador o admin/admin_calidad (un USC no toca lo de otro USC).
- **Eliminar con historial:** NO se construye flujo de reasignación masiva. El usuario ve qué tiene asignado el cliente (obras) y lo limpia MANUALMENTE con las herramientas que ya existen (editar obra → cambiar cliente, o eliminar la obra si fue error). Solo se puede eliminar el cliente cuando queda en 0 asociaciones. Se agrega el AVISO claro de qué falta limpiar.
- **Caso real detectado:** 2 reclamos huérfanos sin obra en validación final — reveló que el flujo NO exige `id_proyecto` antes de avanzar/cerrar un reclamo externo. Fix puntual (SQL a esos 2 registros) + cerrar el agujero con validación (ver 5L.11.6). Se descartó dar a admin un botón de "reasignar obra en cualquier etapa" (parche que se puede usar mal después).

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 5L.11.1 | FIX puntual: asignar obra a los 2 reclamos huérfanos (SQL). REC-051(id57)→PROY-D47634AE, REC-065(id74)→PROY-DB91C0B0. Aplicado y verificado en BD | ☑ | YO |
| 5L.11.2 | Migración 79: `constructoras.creado_por TEXT` (existentes NULL = solo admin los gestiona) | ☑ | YO |
| 5L.11.3 | Backend `constructoras.py`: permisos por ownership (`_require_gestion_clientes` admin/admin_calidad/usc; editar/eliminar solo creador o admin via `_puede_modificar_cliente`). GET expone `puede_gestionar`/`puede_modificar`. Endpoint `GET /constructoras/{id}/puede-eliminar` | ☑ | YO |
| 5L.11.4 | Backend: `DELETE /constructoras/{id}` = borrado REAL cuando 0 obras; 409 con mensaje claro si tiene obras (antes era soft-delete) | ☑ | YO |
| 5L.11.5 | Frontend: caluga "Clientes" (registry hubOrder 25, roles admin/admin_calidad/usc). `tabs/clientes.html` + `features/clientes/index.js`: tabla nombre/RUT/contacto/#obras/#kilos, modal crear/editar, botones editar/eliminar por `puede_modificar`, aviso de obras a limpiar antes de eliminar. Registrado en app.html/shell (tabLabels/tabLoaders)/bootstrap | ☑ | YO |
| 5L.11.6 | Cerrar el agujero: reclamo EXTERNO no avanza a en_revision/validación sin `id_proyecto` (validación en `_primer_envio`, mensaje claro). Internos exentos | ☑ | YO |
| 5L.11.7 | Retirar creación de cliente "al vuelo": quitados los mini-forms + botones "+ nueva constructora" del form crear-obra-desde-reclamo y del editar-obra (app.html). Los selectores solo listan existentes | ☑ | YO |
| 5L.11.8 | Retirar sección constructoras de Admin → Datos maestros: reemplazada por puntero "Ir a Clientes →". `editarCliente()` legacy de entidades.js eliminado (evita colisión con la caluga nueva); `loadClientes()` se mantiene (llena selectores) | ☑ | YO |
| 5L.11.9 | Smoke test: crear cliente (USC) → usar en obra → intentar borrar con obra asociada (bloqueado, aviso correcto) → limpiar → borrar OK. Editar/borrar cliente ajeno (bloqueado para USC no dueño). Reclamo externo sin obra no avanza a validación | ☐ | TÚ+YO |
| 5L.11.10 | ~~Vincular obras a constructora (tabla constructoras como entidad)~~ → **RE-ENFOCADO en 5L.11.13**. El modelo correcto: la OBRA es el registro, empresa/clasificación son atributos de la obra | ☑ | YO |
| 5L.11.11 | Renombrar caluga a "Constructoras / Clientes" (registry title, tabLabels, botón, títulos). Alinear con glosario | ☑ | YO |
| 5L.11.12 | ~~Campo tipo en constructoras~~ → reemplazado por `clasificacion` a nivel de OBRA (ver 5L.11.13). Migración 80 (constructoras.tipo) queda inerte, no molesta | ☑ | YO |
| 5L.11.13 | REWORK: la caluga gira en torno a la OBRA. Migración 81: `proyectos.clasificacion` (obra/tienda/otro) + `proyectos.empresa`. Caluga lista obras y edita su data. Endpoints `GET /proyectos` extendido + `PATCH /proyectos/{id}` extendido | ☑ | YO |
| 5L.11.14 | **Empresa como ENTIDAD propia + 2 sub-tabs + columna Reclamos.** Caluga "Clientes": **Obras / Tiendas** (edita clasificación + empresa —selector de entidad— + calculista + fecha; columna Reclamos con `n_reclamos` por obra) + **Empresas** (CRUD reactivando `constructoras`, borrado bloqueado si tiene obras). Obra→empresa por `constructora_id` | ☑ | YO |
| 5L.11.15 | Tercer sub-tab **Calculistas** en la caluga Clientes: CRUD (nombre/email) reutilizando `/calculistas` (POST/PATCH/DELETE admin-only; botón crear oculto a USC). Columna obras/kilos por calculista; borrado bloqueado si tiene obras. Base para la futura gestión ampliada de calculistas (5L.15: bitácora/KPIs) — este sub-tab se moverá a su caluga propia entonces | ☑ | YO |

#### 5L.12 — Control de plazos / SLA de reclamos (requiere diseño, NO implementar aún)

> DECIDIDO (2026-07): empezar con **1 plazo global de 2 días** (refinable a por categoría/área
> después). Semáforo en listados: en plazo / vencido según días transcurridos vs plazo.
> Depende de 5L.7 (fecha fin) y 5L.8 (días).

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 5L.12.1 | Definir plazos: global / por categoría / por área (decisión de negocio) | ☐ | TÚ |
| 5L.12.2 | Diseñar modelo de datos de SLA + indicador visual (en plazo / vencido) en listados | ☐ | YO |
| 5L.12.3 | Implementar cálculo y semáforo de cumplimiento | ☐ | YO |

#### 5L.13 — Tab de seguimiento/gestión de Acciones (requiere diseño, NO implementar aún)

> Hoy se ingresan acciones pero no hay seguimiento. Crear un tab para gestionarlas.
> La tabla `reclamo_acciones` ya tiene estado/responsable/fechas. Absorbe 5L.3.

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 5L.13.1 | Definir diseño y estructura del tab. DECIDIDO: ambas vistas por rol (Calidad/admin ven TODAS con toggle "Mis acciones"; resto solo las suyas) + foco v1 en vencimientos/estado (semáforo vencida/por vencer 7d/al día + cambio de estado inline). Prerrequisito elegido: opción A (responsable de acción como email estable) | ☑ | TÚ+YO |
| 5L.13.2 | Implementar tab de seguimiento de acciones. (A) Migración 78: `reclamo_acciones.responsable_email` + backfill por nombre contra users; POST/PATCH/detalle y form de acciones guardan display+email (mapa display→email). (B) Sub-tab "Acciones" (nivel 2, visible a todos; backend restringe datos): endpoint `GET /reclamos/acciones` (antes de `{reclamo_id}`), KPIs clicables, filtros estado/vencimiento/búsqueda, cambio de estado inline (PATCH mantiene fecha_completada coherente), clic en fila abre el reclamo. PATCH ampliado: creador, responsable asignado o admin pueden editar | ☑ | YO |

#### 5L.14 — [DIFERIDO a sesión dedicada] Rol admin_calidad como jefe de servicio de su área

> Problema: cada usuario tiene UN rol global. "Jefe de servicio de área" = `role='jefe_servicio'`.
> Una `admin_calidad` no puede ser además jefa formal del área Calidad/USC → al crear reclamo
> interno hacia esa área no encuentra jefe y no autoasigna responsable.
> Opciones: (A) reactivar `rol_area` en `area_usuarios` (desacopla rol de área — limpia);
> (B) fallback a Jefa de Calidad si el área no tiene jefe. El usuario decidió decidir después.
> Conecta con el "fallback destinatario faltante" del plan de mailing (5B).

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 5L.14.1 | DECIDIDO: Opción B (fallback). Solo afecta reclamos INTERNOS (crear/reasignar/aviso). Helper `_responsable_area`: jefe del área o, si no hay, la Jefa de Calidad (admin_calidad, única). Aplicado en los 3 puntos. Evita reclamos internos sin responsable (ej. área Calidad). La Opción A (rol_area) queda descartada por ahora | ☑ | YO |
| 5L.14.2 | (Opcional) Backfill de reclamos internos existentes sin responsable (cubicador_asignado NULL) hacia áreas sin jefe → asignar Jefa de Calidad. Solo si hay alguno | ☐ | TÚ+YO |

#### 5L.15 — [DISEÑO PENDIENTE] Inteligencia de Calculistas (bitácora + vistas embebidas)

> Surgió al construir la caluga Clientes (2026-07). Objetivo del usuario: "estudiar a los
> proyectistas" para que el cubicador tenga feedback cuando entra una obra de un calculista
> conocido. HOY existe: tabla `calculistas` (nombre, email) + CRUD en Admin + KPIs
> cuantitativos (`GET /calculistas/kpis`: kilos, PPI, PPB, diámetro ponderado). NO existe
> nada cualitativo (comentarios/recomendaciones) ni vistas embebidas.
>
> **Dirección propuesta (a validar en discovery):** Calculista es entidad TÉCNICO-PRODUCTIVA
> distinta de Constructora (comercial) — amerita **caluga propia**, no sub-tab de Clientes.
> Tres capas: (1) datos duros/KPIs [existen], (2) bitácora cualitativa [comentarios con
> fecha+autor], (3) **vistas embebidas** del resumen en Cubicación y en Programa de Obra
> (F8), donde el cubicador lo consume al abrir una obra de ese calculista. El "protocolo de
> cubicaciones" (hoy en Excel) NO va aquí — va en Programa de Obra (F8), es cosa distinta.

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 5L.15.1 | Discovery: definir alcance de la bitácora (quién comenta, privacidad, si afecta asignaciones), ficha ampliada de calculista, y puntos de visualización embebida. Actualizar SPECS §7/nueva sección | ☐ | TÚ+YO |
| 5L.15.2 | Implementar caluga Calculistas (mover gestión desde Admin) + bitácora + vistas embebidas. Solo tras discovery | ☐ | YO |

#### 5L.16 — [INFRAESTRUCTURA] Directorio de migraciones (registro ordenado, estilo Tekplan)

> Objetivo simple (aclarado por el usuario): crear un **directorio de migraciones** donde
> cada migración FUTURA se guarde como su propio archivo, para que vaya quedando registro
> ordenado — igual que en Tekplan. Hoy todas viven amontonadas en un array dentro de `db.py`.
> Las migraciones existentes (1–81) se dejan donde están; a partir de ahora las nuevas van
> al directorio, numeradas y en su archivo. El sistema sigue registrando por número en
> `schema_migrations` (eso no cambia). Sin plan complicado.

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 5L.16.1 | Directorio `armahub/migrations/` + cargador (`_load_file_migrations`/`_split_sql_statements` en db.py) que lee archivos `NNN_desc.sql`, respeta bloques `DO $$`, y aplica contra el mismo `schema_migrations`. Legacy 1–81 en db.py sin tocar; 82+ como archivos. README + SPECS §9.1 actualizados. Parser testeado | ☑ | YO |

#### 5L.17 — Sensación rápida: actualización optimista tras guardar (transversal)

> Directriz en SPECS §2.4 (2026-07). El lag viene del antipatrón "guardar → recargar TODO".
> Fix: al confirmar el PATCH/POST/DELETE, actualizar el item en la caché en memoria y
> re-renderizar solo la vista local (sin viaje de red). Piloto en caluga Clientes.
>
> **Auditoría 2026-07 (mapa del lag, priorizado por gravedad):** las recargas HEAVY son las
> que re-piden listas con agregación DB (kilos/counts/joins) o el detalle completo con
> imágenes/relaciones. Referencia del patrón correcto: `toggleAreaRevision` (areas.js:84)
> — actualiza `_areasCache` en memoria, solo recarga en el path de ERROR para revertir.
>
> **Regla de conversión:** en éxito, mutar el objeto en el array/`_reclamoActual` + re-render;
> mantener el reload SOLO en el path de error (revertir) o cuando el dato dependa de un
> cálculo que el front no puede derivar. `verReclamo(id)` completo tras editar un campo es
> el peor patrón (re-pide detalle + imágenes + acciones).

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 5L.17.1 | Piloto: caluga Clientes — optimistic update en `guardarObraData`/empresa/calculista (no recarga `/proyectos`) | ☑ | YO |
| 5L.17.2 | **Reclamos — acciones (prioridad 1, más frecuente).** `refreshAccionesList` (detail-edit.js:721) re-pide el DETALLE COMPLETO del reclamo (`GET /reclamos/{id}`) solo para redibujar la sub-lista de acciones. Convertir a mutar `_recAccionesCache` + `renderAcciones()` local, en: `agregarAccion` (:648), `_guardarEdicionAccion` (:714), `eliminarAccion` (:746). También `cambiarEstadoAccionSeguimiento` (acciones.js:152, tab global) que recarga todo para refrescar KPIs | ☐ | YO |
| 5L.17.3 | **Reclamos — PATCH de 1 campo (prioridad 2).** Cada uno hace `verReclamo(id)` + `loadReclamos()` (2 HEAVY) por un solo campo: `guardarAnioNumeroCalidad` (detail-edit.js:383), `cambiarProyectoReclamo` (:398), `cambiarAsignadoAReclamo` (:411). Mutar `_reclamoActual` + fila del listado en memoria | ☐ | YO |
| 5L.17.4 | **Reclamos — flujo/RCA (prioridad 3, 3 HEAVY c/u).** `guardarRespuesta` (detail-edit.js:557) y el helper `_refrescarTrasAccionFlujo` (detail-flow.js:159) que dispara verReclamo + loadReclamos/Internos + loadRecLanding. Callers: aprobar/devolver validación/revisión, `reabrirReclamo`. Terminar también `cambiarAplicaReclamo` (ya es medio-optimista: quitar los `loadReclamos`/`loadRecLanding` finales). Ojo: el cambio de estado sí puede necesitar refrescar el landing (KPIs) — evaluar cuáles se pueden derivar en memoria | ☐ | TÚ+YO |
| 5L.17.5 | **Reclamos — imágenes.** `_uploadFilesWithTipo` (detail-edit.js:830) y `eliminarImagen` (:843) hacen `verReclamo` completo para reflejar thumbnails. Mutar la lista de imágenes en memoria + re-render del bloque de imágenes | ☐ | YO |
| 5L.17.6 | **Cubicación — cargas (prioridad 4, cadenas de 5 reloads).** `eliminarCargasSeleccionadas` (obras.js:1021, 5 reloads), `deleteCarga` (:975), `eliminarCargasSeleccionadasModal` (:741), `moverCargasSeleccionadasModal` (:768). Todas disparan `loadProyectos`+`loadInicio`+`loadMiActividad`(+`loadCargasProyecto`). Mutar la carga/obra en memoria; los totales de kilos sí pueden requerir recálculo — evaluar derivar localmente restando los kilos de la carga borrada | ☐ | TÚ+YO |
| 5L.17.7 | **Cubicación + Admin — editar obra (doble agregación).** `guardarEditObra` (obras.js:1176) y `editarProyectoAdmin` (proyectos.js:250) editan metadata de UNA obra pero recargan `/proyectos` completo (agregado) — el de admin lo hace DOS veces (`loadAdminProyectos`+`loadProyectos`). Mutar la fila en memoria | ☐ | YO |
| 5L.17.8 | **Admin — single-field (prioridad menor).** Calculista rename (`editarCalculista` entidades.js:196 → recarga lista agregada), y usuarios: `guardarRolUsuario`/`toggleActivoUsuario`/`editarNombreUsuario`/`asignarAreaInline`/`quitarAreaUsuario` (index.js) que recargan la tabla users+areas completa por un campo. Mutar fila en memoria (referencia: `toggleAreaRevision`) | ☐ | YO |

> **LIGHT (no urgente, baja prioridad):** pedidos (pedidos.js), plantillas de correo
> (settings.js), áreas (areas.js excepto lo ya optimista), autorizados por obra. Recargan
> listas chicas — el lag es marginal. Convertir solo si sobra tiempo.

#### 5M — Edición de barras + Catálogo Armacero (sistema por fases)

> DISEÑO CERRADO (2026-07). Objetivo: que el cubicador corrija data de barras desde el Bar
> Manager sin re-exportar desde ArmaDetailer, con validación de figura (evita corromper la
> geometría), bloqueo, auditoría, y aviso ante re-import. Base: caluga "Catálogo Armacero"
> (data maestra de figuras, portada de `typology_catalog.py`). Ver SPECS §4.5 y §4A.
>
> **Decisiones fijadas:** catálogo = tabla editable (no módulo estático). Bloqueo = toggle UI
> candado con warning; guardar-al-cerrar. Permisos edición barra = cubicador dueño de obra +
> admin. Resaltado en rojo del dim que sobra (borrado manual). Re-import = aviso en preview.
> Marca = `editado_por`/`editado_fecha`. Editor de figuras (F8) = dibujo paramétrico guiado
> (no CAD libre), acceso restringido. Render (F7) = SVG en navegador (sin imágenes). Sin fase
> de imágenes (descartada). Caluga "Catálogo Armacero" (ícono barra), ampliable a lectura de
> otros formatos / config técnica / multi-catálogo.
>
> **Fases ordenadas por facilidad + urgencia + dependencia. Lo urgente = F1–F4 (editar masivo
> con figura protegida).**

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 5M.1 | **Fase 1 — Catálogo a tabla.** Migración 082 (archivo, estrena directorio): `figuras_catalogo` + `tipologias_catalogo` + `tipologia_figuras`. `catalogo.py`: seed idempotente portado de typology_catalog.py (63 figuras, 38 tipologías, 167 relaciones, cero refs rotas) corrido en `_init_db_once`; endpoints `GET /figuras-catalogo` + `GET /tipologias`. Caluga "Catálogo Armacero" (registry hubOrder 15, roles admin/admin_calidad/miembro) con sub-tabs Figuras/Tipologías (solo lectura; edición UI en F8) | ☑ | YO |
| 5M.2 | **Fase 2 — Filtros por figura/tipología en Bar Manager.** Filtros `figura` y `marca` en `GET /barras` + `GET /barras/elementos` + `_buildFilterParams`. Endpoint `GET /barras/facetas` (figuras/tipologías PRESENTES en la obra, no el catálogo entero) puebla los selectores al elegir proyecto (`loadFacetasDropdown`). Solo lectura (navegar). Manejado en reset/proyecto-change | ☑ | YO |
| 5M.3 | **Fase 3 — Edición de campos simples + toggle + auditoría (habilita edición YA).** Migración 083 (`editado_por`/`editado_fecha`). `PATCH /barras/{id}` (permiso dueño de obra + admin via `_puede_editar_proyecto`; 403 claro; recalcula peso; marca edición; audita `editar_barra`). `GET /barras/ediciones` (panel). `GET /barras` ahora trae `id` + marca de edición. Frontend: candado 🔒 con warning (`barmanager_edit.js`), inputs inline en φ/cant/largo en modo edición, celdas resaltadas, guardar-al-cerrar, barras editadas marcadas (✏️/borde), panel de ediciones recientes de la obra. Tipología NO editable (ligada a figura). Reset del modo al cambiar de obra | ☑ | YO |
| 5M.4 | **Fase 4 — Edición de geometría con validación (el corazón).** `PATCH /barras/{id}` acepta figura/dim_a..i/ang1..4/radio. `validar_geometria` (catalogo.py): la figura exige valor en SUS slots (parciales), vacío en los demás; slots no contiguos OK (201A→B,G,H). Incoherente → 409 con slots_sobran/slots_faltan. **DECIDIDO: NO se guarda geometría incoherente (sin `forzar`)** — la data siempre queda buena. Frontend: en modo edición figura (input+datalist catálogo)/dims/ángulos/radio son editables; al 409 se RESALTAN en ROJO los lados que sobran/faltan; el usuario los corrige (borrar el que sobra = enviar null) y reintenta; las barras buenas del lote sí se guardan, las malas quedan pendientes | ☑ | YO |
| 5M.4b | **Fixes 5M.4 (feedback smoke test):** (1) validación ahora incluye ÁNGULOS y RADIO (no solo dims); un slot que no va con valor incl. 0 → sobra (para eliminarlo hay que dejar VACÍO, no 0). (2) Largo NO editable → se auto-calcula como suma de los lados usados (`largo_desde_lados`, backend) y recalcula peso. (3) Botón "💾 Guardar cambios" explícito (antes solo se guardaba al cerrar candado, se quedaban atrapados). Candado = "Salir de edición". (4) Scroll: contenedor con alto acotado (60vh) en modo edición para que la barra de scroll horizontal quede accesible. (5) Resaltado rojo llega a ang/R. Validación re-testeada (0-cuenta, ángulos, radio) | ☑ | YO |
| 5M.5 | **Fase 5 — Aviso en re-import.** El import hace DELETE+reescribe los (eje,piso,ciclo) del CSV → las barras editadas a mano se ELIMINAN (no se "modifican"). El preview cuenta esas barras (`editado_por`): `editadas_replace` por piso + `total_editadas_a_reemplazar` + `editadas_a_reemplazar` (detalle quién/cuándo/marca). Front: warning rojo por bloque ("Se ELIMINARÁN N barras editadas a mano… omite si no quieres perderlas"), columna ✏️ Editadas por piso, contador en el resumen. **Auditoría del borrado:** el DELETE del import usa `RETURNING` para capturar las editadas que borra; tras el commit se escribe una línea `reimport_borro_editadas` en audit_log (conteo + detalle marca/ubicación/quién editó, hasta 15 muestras) — rastro del evento destructivo. | ☑ | YO |
| 5M.6 | **Fase 6 — Color en matrices.** `/dashboard/sectores` expone `editadas` por celda (COUNT FILTER editado_por). Aplicado a **las 3 matrices constructivas** que reusan ese endpoint: exportación (`exportacion.js`), detalle de obra (`obras.js:buildObraDetailMatriz`) y matriz constructiva del dashboard (`dashboards.js:loadMatriz`, heatmap kg). En todas: **borde marrón izquierdo + badge ✏️** (marrón #8d6e63, igual que "editado" en Bar Manager), ORTOGONAL al rosado de re-import / al heatmap. Leyendas actualizadas en las 3 (+ exportacion.html). | ☑ | YO |
| 5M.7 | **Fase 7 — Render SVG.** Dibujo de la figura en el navegador desde geometría + dimensiones de la barra. Vectorial, liviano, sin imágenes. **DECISIÓN (invertir orden F7↔F8):** el catálogo NO tiene la dirección de los dobleces (solo parciales/ángulos), así que el render solo no basta → primero se hace el EDITOR (F8), que GENERA la geometría, y con eso se puebla/regulariza el catálogo; el render sale del mismo motor. Arquitectura: **motor SVG propio** (no librería — el problema es geometría 2D de polilíneas, trivial; Fabric/Konva sobredimensionados, Three.js solo para 3D). Modelo `geometria` JSON `{dim:"2D", tramos:[{lado,giro,sentido}]}`, **giro LIBRE**. 3D: declarado en `dim`, NO implementado ahora (las menos). Homologación catálogo real↔figuras dibujadas = posterior. | 🔄 | TÚ+YO |
| 5M.8.4 | **Diseñador — requisitos finos (Eugenio 23-jul), planificados.** (a) **Convención ángulo aSa Studio (ACLARADO):** un doblez de 90° NO se cuenta como α1/α2/α3/α4 → queda 0/implícito en la data. Solo los ángulos "especiales" (45, 135, etc.) van a la lista `angulos`. **Confirmado que la data se define por el CATÁLOGO, no por la barra:** la validación al editar barras usa `_catFiguras[figura]` (parciales + n° de ángulos que dicta el catálogo de esa figura). → El diseñador, al guardar, NO debe agregar los 90° a `angulos`; solo los especiales. (b) **Máximo 4 ángulos (α1-α4):** el modelo de barra soporta 4. Si se dibuja una figura con más dobleces, el diseñador debe AVISAR y no permitir guardar algo que no cabe (poco recurrentes, no urgente). (c) **Letras de lado renombrables libres:** figuras con curva/gancho 180° usan parámetros distintos que el software de fabricación lee en columnas específicas → el usuario debe poder renombrar cada letra para que la medida quede en la columna correcta (ya hay input por lado; asegurar que el nombre libre se respete dibujo→guardado→Bar Manager→exportación). (d) **Nombrar ángulos como las tablas** + IDEAL verlos en el render con su nombre. HECHO: etiquetas α1/α2… en los vértices del lienzo (rojo especiales, gris 90°). (f) **Etiquetas de lado desplazadas perpendicular** a la línea (con fondo blanco) para que no queden tapadas por la barra. FUTURO deseable: poder ACOMODAR manualmente la posición de cada letra (arrastrar) para casos donde el auto-posicionamiento no basta. (e) **FIX click REAL:** el SVG se recreaba en cada mousemove → el click caía sobre nodo destruido; ahora SVG persistente + capa dinámica (commit 40bb3d4). | 🔄 | TÚ+YO |
| 5M.8.6 | **Diseñador — FIX figura se rotaba al guardar + ángulos dentro del vértice.** (1) BUG RAÍZ: `geometriaAPuntos` reconstruía desde `heading=0` (siempre "hacia la derecha") → una figura dibujada con el primer lado vertical se guardaba/renderizaba ROTADA 90°; por eso unas rotaban y otras no (según la dirección del 1er lado). FIX: la geometría ahora guarda los PUNTOS reales (normalizados, Y hacia arriba) y el render los usa tal cual → WYSIWYG, idéntico al lienzo. Fallback a tramos para figuras viejas. (2) Etiqueta de ÁNGULO ahora va en la BISECTRIZ del vértice (entre los dos segmentos), no fuera. (3) El render guardado ahora TAMBIÉN dibuja los ángulos (α1…/90°), antes se perdían. Etiquetas de lado desplazadas perpendicular (no encima). | ☑ | YO |
| 5M.8.7 | **Diseñador — modo CURVAS (2D) + etiquetas manuales + drag de nodos (DEFINIDO, EN CURSO).** DEFINICIONES: control de radio = **slider** (Eugenio: lo más simple/liviano; 2 clicks extremos + slider curva). Params curva = radio/altura de cuerda/desarrollo, ingresas 2 y calcula el 3º. **Etiquetas manuales:** botón que abre modo etiquetas (dibujo limpio), agregar medida(cota libre)/letra/ángulo; letra y ángulo DEBEN ser de los disponibles en la data (no libre). **Drag de nodos:** arrastrar vértices para modificar la figura (Eugenio pidió; factible por SVG persistente). Modelo: `tramos` con `tipo:"recto"\|"arco"`; `etiquetas:[{tipo,texto,x,y}]`. Tareas: A1 modelo arco ☑, A2 motor (path SVG comando A) ☑, A3 UI slider ☑, A4 params 2→3 (→ va en Bar Manager, NO diseñador: la figura es solo FORMA/plantilla, las medidas mm las aporta la barra concreta — decisión Eugenio), A5 etiquetas manuales ☑, A6 drag nodos ☑. **A5 hecho:** botón toggle "🏷️ Etiquetas manuales" (para figuras raras; oculta las auto, las simples siguen con el esquema). Agregar etiqueta tipo medida (cota libre)/letra (A-I de la data)/ángulo (α1-α4 de la data) → click en el lienzo la coloca; arrastrables; se guardan en `geometria.etiquetas`. Pendiente menor: mostrar etiquetas manuales también en el render de miniaturas (hoy solo en el editor). | 🔄 | YO |
| 5M.8.8 | **Integración editor ↔ catálogo (PENDIENTE — orden acordado con Eugenio).** SECUENCIA: (1) Eugenio termina de diseñar TODAS sus barras. (2) Eugenio pasa el listado de ángulos del catálogo anterior que están AL REVÉS (alimentó mal esa info originalmente) → YO corrijo esos ángulos en el catálogo (data). (3) RECIÉN ahí la integración consciente: ver qué tiene el catálogo vs. qué se dibujó y decidir, no pisar a ciegas (editar el catálogo DESDE el editor). NO integrar antes de que el catálogo esté coherente. Hoy: dibujar pisa (asumido en el levantamiento). Fase propia, requiere discovery. | ☐ | TÚ+YO |
| 5M.8.5.2 | **Diseñador 3D — completo (Etapas B/C + extras).** Editor 3D real (no visor): espacio con grilla + ejes XYZ rotulados, rotable. **Dibujo por CLICKS sobre plano de trabajo** (Piso XZ / Frontal XY / Lateral YZ; raycasting al plano; distingue click de arrastre) + **modo ORTO** (fuerza tramos a 90° en el plano, default ON). **Panel de parámetros 3D** (lado/largo/dirección por tramo). **Preview** en columna propia al lado del canvas (2D: SVG del motor; 3D: snapshot). **Snapshot 3D FIJABLE** ("📸 Fijar vista": congela el ángulo que se verá/guardará). **Etiquetas manuales** sobre la vista 2D isométrica (reutiliza el sistema del 2D). **GUARDAR (Etapa C):** `disenadorGuardar` bifurca por vista; en 3D → `_guardarFigura3d` (mismo POST/catálogo, `dim:"3D"`, nodos + tramos con dir/largo + puntos iso 2D + snapshot). Galería muestra badge "3D" + la imagen del snapshot (o el SVG iso si no hay). NO se hizo refactor de etiquetado unificado (2D sobre lienzo, 3D sobre vista iso — ya etiquetan sobre "lo que se verá"; el preview 2D se mantiene porque muestra la miniatura ACHICADA real). Pendiente: arcos 3D; el snapshot infla la BD (aceptable para pocas 3D). | ☑ | YO |
| 5M.8.5.1 | **Diseñador 3D — Etapa 1: visor Three.js on-demand + barra rotable.** Botones 2D/3D en el diseñador. En 3D: se carga Three.js ON-DEMAND (CDN jsdelivr, mismo que Chart.js; solo al activar 3D → no pesa el resto) y se muestra un visor con la barra como `TubeGeometry` (tubo de radio Ø siguiendo una polilínea 3D), ROTABLE con arrastre del mouse. Etapa 1 = barra de PRUEBA (U con profundidad en Z) para validar que el 3D anda. NO toca el 2D (los controles 2D se ocultan en modo 3D). `disenador3d.js` nuevo, cargado en bootstrap. Etapa 2 (siguiente): definir la forma por tramos 3D (largo+giro+plano). Etapa 3: guardar/cargar geometría 3D. | ☑ | YO |
| 5M.8.5 | **Diseñador 3D (toggle 2D/3D) — HECHO.** Toggle 2D/3D. Espacio Three.js on-demand con grilla + ejes XYZ rotulados, rotable. **Dibujo por CLICKS** sobre plano de trabajo (Piso XZ/Frontal XY/Lateral YZ; raycasting; badge del plano activo) + **ORTO** (snap a múltiplos de 45° dentro del plano, igual que 2D) + **drag de nodos** (raycast a esferas). Panel de parámetros 3D. **Snapshot FIJABLE** (📸 Fijar vista). **Guardar** (`_guardarFigura3d`, `dim:"3D"`, mismo POST; galería con badge 3D + imagen snapshot). Etiquetado sobre canvas grande (compartido 2D/3D). NOTA: se decidió dibujo por clicks (no por parámetros, más intuitivo). **PENDIENTE: arcos/curvas 3D** (la "patita" final). | 🔄 | YO |
| 5M.8.9 | **Preview + canvas de etiquetado GRANDE (unificado 2D/3D) — HECHO.** El etiquetado manual se hace en un canvas GRANDE (reemplaza el área de dibujo al activar "Etiquetas"), no sobre la miniatura (era incómodo). Preview chico = solo ver. Etiquetas con halo blanco (no caja sólida). `disenador_preview_etiq.js`. FIX incluido: curva del arco se veía invertida en el render (sweep NO debe invertirse; tx() ya invierte la Y). Etiquetas viven en `geometria.etiquetas_preview`. | ☑ | YO |
| 5M.8.10 | **Render 3D vectorial (SVG iso) + UX del editor (PLANIFICADO 27-jul, ver SPECS §4A.4.3).** (A) **Migrar preview/render 3D de FOTO→SVG isométrico paramétrico:** el modelo 3D ya guarda `nodos`+`puntos` iso; alimentar el motor SVG del 2D (`dibujarFigura`) con los puntos iso → dibujo vectorial. Resuelve: paramétrico (escalar a dim real A=115), deformación diagonal del PNG, badge/cotas integrados, y **la cota de arco 3D pasa a funcionar** (hay curva vectorial real). El editor 3D interactivo SIGUE con Three.js; solo el preview/catálogo pasa a SVG. El etiquetado YA es SVG (solo el fondo es foto hoy) → se hereda tal cual. NO otra librería 3D. (B) Botón **"Nueva figura/Limpiar"** siempre visible + banda **"✏️ Editando X"** al cargar. (C) Barra de etiquetado con **botón por tipo** (6) + **avance automático** de letra/ángulo (no dropdown). (D) **Salir del etiquetado 3D** (hoy no hay forma — bug). (E) Cota de arco 3D resuelta por (A). **APROBADO por Eugenio: B y C. Pendiente decidir A (el grande).** | ☐ | YO |
| 5M.8.2 | **Diseñador — fix click, terminar dibujo, galería (editar/eliminar).** (1) Fix enganche: el snap ya no colapsa al punto anterior → el click SIEMPRE agrega un lado (avance mínimo 1 grilla). (2) "✓ Terminar figura" apaga el rubber band (antes seguía proponiendo un lado infinitamente) + "✎ Retomar dibujo" lo reactiva; estado `_dibujando`. (3) Galería de figuras YA dibujadas (con render) bajo el lienzo: miniatura SVG + nombre; **click = editar** (carga la geometría al lienzo, `disenadorEditar`), **✕ = borrar** (`DELETE /figuras-catalogo/{codigo}`, solo admin, audita). Guardar/borrar recargan el catálogo y refrescan la galería. Editar carga como "terminada" (Retomar para seguir). Nota: al editar, izq/der puede invertirse por la conversión de Y — el usuario lo ve y ajusta. | ☑ | YO |
| 5M.8.1 | **Diseñador de figuras — crear por lienzo (clicks).** Investigación previa (a conciencia): ACI 315 = shape-codes con dims letradas (igual al catálogo, no cambia); BVBS describe la barra por secuencia (largo, ángulo±) SIN nombres de figura → confirma que el diseñador trabaja con GEOMETRÍA, el nombre es etiqueta; render 3D real viable con Three.js `TubeGeometry` (barra = tubo de radio Ø siguiendo la polilínea), liviano si se carga on-demand — NO existe lib rebar-3D, no hace falta. **Construido:** editor por LIENZO en la caluga Catálogo (reemplaza el visualizador de solo-lectura del Paso 1). El usuario dibuja con clicks; snap a ángulos limpios (45/90/135°) + grilla; cada segmento = un lado (A,B,C… reasignables); **nombre lo pone el usuario** (no autogenera); panel lateral de parámetros en vivo (lados/largos/ángulos). Guardar → `POST /figuras-catalogo` (UPSERT por código, solo admin): crea figura nueva O puebla la geometría de una existente (el trabajo de render 1×1). Migración 084 (`geometria JSONB`). `GET /figuras-catalogo` devuelve `geometria`. Modelo preparado (NO construido) para: Ø→grosor de trazo, radio_doblado→esquinas, dim:"3D"→TubeGeometry, multi-catálogo (geometría=verdad, nombres=etiquetas mapeables), export BVBS. | ☑ | YO |
| 5M.7.1 | **Paso 1 — Motor de geometría + render SVG (base, reemplazado por 5M.8.1 en UI).** El motor (`geometriaAPuntos`/`svgDesdePuntos`/`dibujarFigura`) se conserva y reutiliza; la UI de solo-lectura del Paso 1 se reemplazó por el editor de lienzo. `disenador.js`: `geometriaAPuntos` (tramos+dims→puntos, avanza y gira rumbo; izq=+/der=−) + `svgDesdePuntos` (escala/centra en viewBox, invierte Y, polilínea + vértices + etiquetas de lado) + `dibujarFigura`. Motor expuesto en `disenadorMotor` para reusar en el editor. Tab "🎨 Diseñador" en la caluga Catálogo: selector de figura del catálogo (dibuja si tiene geometría, si no aviso) + selector de figuras DEMO (geometrías de prueba: recta/L/U/marco/135°/Z-giro-libre) que validan el motor. Cargado en bootstrap.js. | ☑ | YO |
| 5M.8 | **Fase 8 — Editor de figuras + HOMOLOGACIÓN de catálogos externos.** Dibujo paramétrico guiado (arma la figura por tramos → SVG auto), acceso restringido. Homologación: el catálogo Armacero es ÚNICO (fuente de verdad); F8 agrega un motor para traer data de catálogos externos (otros formatos) y mapearla/homologarla al Armacero (integración 1-a-1 por catálogo, con su tab de config). NO son catálogos paralelos: el resultado final siempre es Armacero. Requiere discovery propio | ☐ | TÚ+YO |
| 5M.9 | **Vista PLANA al filtrar por figura/tipología/diámetro (edición eficiente).** Cuando hay filtro de nivel-barra activo (figura, tipología o diámetro), el Bar Manager muestra una TABLA ÚNICA de todas las barras del filtro (sin desplegables de agrupación), editable, PAGINADA. Columnas + ubicación (piso/sector/ciclo/eje). Sin esos filtros, vista agrupada normal (intacta). Render de fila compartido (`_bmFilaBarraHTML`). **Optimistic update:** el PATCH devuelve la barra actualizada; el front muta memoria + re-render local sin re-pedir la lista. FIX incluido: get_figura reventaba con 500 sobre cursor dict_row. **El candado de edición también re-renderiza la vista plana** (bmReRenderVistaActual). **Descartar cambios** (solo la sesión de edición actual) + avisos de cambios sin guardar (cambio de sección, cerrar/recargar navegador, logout). | ☑ | YO |
| 5M.11 | **Edición MASIVA de barras (operación por lote con preview).** Para corregir cientos de barras (cambiar figura + desplazar dimensiones) sin editar una por una. **DECISIÓN:** operación masiva por lote, NO copiar/pegar tipo Excel (pegado ciego = alto riesgo de desalinear/corromper data; la transformación repetida encaja mejor con lote). **PRINCIPIO (fijado por Eugenio):** si la transformación deja ALGUNA barra incoherente → se avisa cuáles y por qué, y NO se aplica nada hasta que el usuario corrija la operación; nunca se excluye en silencio ni se guarda algo incoherente (coherente con 5M.4). Salvaguardas planificadas: preview obligatorio (antes→después en la tabla) + deshacer último lote. Aplica sobre el filtro/selección actual. Bug arreglado de paso: filtro de faceta pegado (localStorage) dejaba la tabla vacía sin error (`_valorFiltroValido`). | 🔄 | YO |
| 5M.11.1 | **Paso 1 — Selección múltiple (sin tocar datos).** En la vista plana + modo edición: checkbox por fila + "seleccionar todas", estado `_seleccion` (Set de ids). La selección se limpia al: cambiar de obra, salir de edición, re-buscar. Persiste entre páginas (por id). | ☑ | YO |
| 5M.12 | **Operar columnas: copiar / intercambiar (masivo).** Dentro de la barra de Modificación masiva (mismo flujo: marcar barras con checkbox), controles para operar entre columnas de las marcadas: "Operar columnas: [Copiar/Intercambiar] de [origen ▾] → [destino ▾] [Aplicar]". Copiar = origen pisa destino (origen queda). Intercambiar = origen ↔ destino. Columnas operables: lados A-I, ángulos α1-α4, φ, cantidad. Lee el valor EFECTIVO (cambio pendiente o memoria), escribe vía `_aplicarCambioBarra` (marca amarillo + valida geometría por fila → rojo si incoherente; nada malo se guarda, backend 409). Toast con el resumen. Resuelve el "desplazar dimensiones" masivo (ej. copiar B→A, C→B al cambiar figura). Flecha →/↔ según la operación. | ☑ | YO |
| 5M.11.2 | **Paso 2 — Modificación MASIVA en tándem (diseño de Eugenio).** Botón "🔁 Modificación masiva" (solo en modo edición). Al activarlo aparecen los checkboxes (no antes → tabla limpia en edición normal). Con el modo ON: marcas barras y al editar UNA celda de una marcada, ese valor se copia a TODAS las marcadas (misma columna) — reutiliza la edición celda-por-celda existente, sin panel/endpoint nuevo. La validación en rojo corre por fila (celda incoherente → roja); NADA incoherente se guarda (backend 409, regla 5M.4). Flujo: cambiar figura masivo → se pintan rojas → luego limpiar/ajustar la columna que sobra en las marcadas → guardar. Barra azul con contador + instrucción en pantalla. Toast "aplicado a N barras". Nota: la réplica pinta/valida solo las barras visibles de la página; las marcadas en otra página igual reciben el cambio y el backend las valida al guardar. Seguridad: la réplica SOLO ocurre con el modo masivo ON y sobre barras marcadas (sin accidentes en edición normal). | ☑ | YO |
| 5M.10 | **Orden de filtros del Bar Manager (iteración 1).** 2 grupos por significado: UBICACIÓN (proyecto + sector/piso/ciclo/eje) y TIPO DE BARRA · Vista plana (figura/tipología/**φ diámetro** nuevo). **Diámetro implementado** (backend: `diam` en /barras + /barras/elementos + `diametros` en /barras/facetas, poblado con los φ presentes en la obra). Proyecto = buscador-desplegable en un control (input+select fusionados). Plano/Carga/Origen → **Filtros avanzados** plegable (bajo uso). **Búsqueda libre eliminada** (sin valor). **Persistencia selectiva en refresh (F5):** recuerda la OBRA + figura/tipología/diámetro (vuelve a la vista en que estabas); NO recuerda ubicación/avanzados (evita resultados "fantasma"). | ☑ | YO |
| 5M.8.3 | **Bar Manager: mini-render de figura (seguro).** En la celda de figura (solo lectura), muestra el dibujo SVG junto al código si la figura tiene geometría (del Diseñador). Carga perezosa `/figuras-catalogo`; usa `window.disenadorMotor`. **Degrada a solo texto** si no hay geometría o el motor no cargó → cero riesgo para el Bar Manager. Paso intermedio antes de un render más rico. | ☑ | YO |
| FIX 5M.11 | **Filtro Eje/Losa NO aplica al elegir + reaparece sugerencia de contraseña de Chrome.** **CAUSA RAÍZ (auditada 2026-07-30, 6 subagentes):** eran DOS bugs distintos, ninguno del tipo de campo. (1) *No filtra:* la vista agrupada usa `GET /barras/elementos`, cuyo endpoint **no acepta el parámetro `eje`** (`barras.py:225`) → FastAPI descarta el `eje` en silencio y nunca aplica `AND eje=%s`. (2) *Pide clave:* hay un `<input type="password">` real de crear-usuario (`admin.html:37`) en el MISMO DOM de `/ui` (app de una sola página) → Chrome marca TODOS los text inputs como credenciales; el blindaje por-campo no puede ganarle. **Solución FINAL (validada por usuario 2026-07-30):** eje = **input de texto BUSCABLE** (input+datalist), clonado EXACTO del buscador de obra que sí funciona — porque una obra puede tener ~140 ejes y un `<select>` es inservible. Se probó `<select>` en el camino y se descartó por eso. Funciona porque se arregló la RAÍZ: FIX 5M.12 (backend filtra eje) + FIX 5M.13 (password fuera del DOM → ya no pide clave). Patrón estandarizado en SPECS §2.4. Commits `a8c6307`, `5599114`, `20ec3b5`. | ☑ | YO |
| FIX 5M.12 | **Backend: `GET /barras/elementos` acepta y aplica el filtro `eje`** (`barras.py`, `eje` en la firma + `AND TRIM(eje)=TRIM(%s)`). Aplicado también en `/barras` (vista plana) para que ambos endpoints filtren idéntico. El TRIM blinda el bug latente de espacios del CSV (`24(A-E)` vs `24 (A-E)`). | ☑ | YO |
| FIX 5M.13 | **Quitar el `<input type="password">` persistente del DOM de `/ui`** (`admin.html`, crear-usuario): arranca `type="text"` (+`-webkit-text-security:disc` para verse con puntos) y se promueve a `password` por JS solo mientras el form "Nuevo usuario" está visible (`admin/index.js` `toggleNuevoUsuario`). Sin password en reposo, Chrome deja de tratar los filtros de texto como credenciales. Transversal. | ☑ | YO |
| 5M.14 | **Refactor Bar Manager (anti-fragilidad) — EN CURSO, por etapas.** Diagnóstico (auditoría 2026-07-30): es "pescado con hombros" — no hay objeto de estado (el DOM es la fuente de verdad; cada acción re-lee 11 selects) y la lista de IDs de filtros estaba duplicada ~9×. **Etapa (a) HECHA:** UNA constante `BM_FILTROS` (`filtros.js`, `window.BM_FILTROS`) con flags (grupo/param/persiste/limpiaProy/snapshot/esFoco/sanea/activaVistaPlana); 8 listas antes duplicadas ahora se DERIVAN de ella (verificado 1:1 por subagente, comportamiento idéntico); de paso se corrigió el bug latente de `filtroOrigen` (no se limpiaba al cambiar de obra). Pendiente: **(b)** objeto de estado `bmEditState`; **(c)** partir `barmanager.js` (~1040 líneas) en render/datos/cobertura; opcional: unificar `_buildFilterParams` facetas con flag `sanea`, limpiar el `q` muerto. **Regla:** funciones con handler inline en `bar_manager.html` o llamadas desde obras/admin/reclamos NO se renombran sin alias (los renames se silencian por `typeof`). Una etapa = un commit verificable, comportamiento idéntico. | 🔄 | YO |

---

## 5N — "AGREGAR CUBICACIÓN" (ingreso manual de barras) — DISEÑO CERRADO 2026-07-28

> Tab **"Agregar Cubicación"** (entre Bar Manager y Pedidos). Título de sección: **"Formulario
> de Cubicación"**. Panel de ALTA de barras manuales. Reutiliza el motor del catálogo/diseñador.
> **Detalle de diseño completo:** SPECS §4.7 + `docs/programa_agregar_cubicacion.md` (referencia
> extendida de este bloque, no programa aparte). Pedidos de cliente (futuro): SPECS §4.7 +
> `docs/programa_pedidos_cliente.md`.
>
> **MENTALIDAD (Eugenio):** REDISEÑAR para código óptimo, NO parchar. Producción activa →
> migraciones aditivas/idempotentes, NUNCA borrar/perder data, ediciones preservan procedencia.
> **DECISIONES ya cerradas — no re-preguntar:** todos los requerimientos están definidos (ver
> tareas). Decisiones abiertas menores (nombre UI del lote, formato id_unico, tabla lotes propia
> vs imports, config peso columna vs tabla, sector_estado tabla) NO bloquean: se toman los
> defaults recomendados del programa detallado y se avanza.

### 5N-A — Rediseños de fondo (backend + migraciones) — LO MÁS CRÍTICO PRIMERO

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 5N.1 | **Rediseño A — Canales de datos independientes (invariante).** Cada canal (`origen` csv/manual/pedido) solo tiene autoridad sobre SUS barras. La importación CSV opera SOLO sobre `origen='csv'`: sus DELETE de reemplazo (`importer.py:654-684`, por `(eje,piso,ciclo)` y `plano_code`) llevan `AND (origen IS NULL OR origen='csv')`, centralizado en UNA guardia (no repetir el filtro). Barras `manual`/`pedido` sobreviven SIEMPRE a cualquier reimport. **Brecha real hoy:** el DELETE no mira `origen` → mata las manuales. Es rediseño (invariante), no parche por DELETE. | ☑ | YO |
| 5N.2 | **Aviso en preview de reimport.** El preview (`/import/armadetailer/preview`) informa "N barras manuales/pedido en estos sectores se CONSERVARÁN" (cuenta por `origen IN ('manual','pedido')`, distinto del conteo por `editado_por` de 5M.5). Transparencia; no las borra. | ☑ | YO |
| 5N.3 | **Rediseño B — Estado del sector constructivo como entidad (`sector_estado`).** Migración ≥086: tabla `sector_estado(id_proyecto, sector, piso, ciclo, estado, actualizado_fecha/por, exportado_fecha, modificado_fecha)`, UNIQUE (proyecto,sector,piso,ciclo), estado ∈ `pendiente`/`exportado`/`modificado`. Actualizada por EVENTOS (helper `marcar_sector_*`): crear/editar/eliminar barra, reimport con cambios, exportar. **Cierra la brecha:** hoy `editar_barra` no toca `fecha_carga` (`barras.py:1434`) → editar barra NO marca el sector modificado (matriz sigue verde=mentira). Migrar datos desde `DISTINCT(sector,piso,ciclo)` + estado derivado actual. `version_mod`/`version_exp` = columnas muertas, se dejan quietas. | ☑ | YO |
| 5N.4 | **Migrar lectores del dirty-flag a `sector_estado` (en paralelo, verificado).** `export-history` (`export.py:255`) y el cálculo frontend (`exportacion.js:193`, `obras.js:577`) leen `sector_estado` en vez de restar fechas. El mecanismo viejo se mantiene hasta verificar el nuevo, luego se retira. `export_log` se conserva (histórico/kilos). | ☐ | YO |
| 5N.5 | **Rediseño C — Lote de ingreso manual (`lote_id`).** Migración: tabla `lotes(id, id_proyecto, tipo='manual', estado borrador\|terminada, creado_por/fecha, terminado_fecha, n_barras)` + columna `lote_id` en `barras` (aditiva, NULL para CSV). Trazabilidad de la tanda (provenance, gemelo de `import_id`); no afecta agrupación constructiva. Endpoints `POST /lotes`, `POST /lotes/{id}/terminar`. | ☑ | YO |

### 5N-B — Backend creación de barras

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 5N.6 | **Rehabilitar creación (parte del modelo de canales).** `POST /barras/crear` (hoy 403, `barras.py:1502`) + alta MASIVA transaccional (array de barras del lote). `id_unico` = patrón de lámina + **letra prefijo** (marca "creado en plataforma"; no colisiona con CSV). Setear `origen='manual'`, `import_id=NULL`, `lote_id`, `fecha_carga=now`, `editado_por=user`. Ampliar modelo con dims/ángulos/radio/mult (hoy `BarraManualCreate` está incompleto). Permisos: cualquier cubicador cualquier proyecto (validado en backend). Nunca crea `origen != 'manual'`. Actualiza `sector_estado`. | ☑ | YO |
| 5N.7 | **`largo_total` automático + hook figuras raras.** Largo = suma de dims parciales (radio NO suma; sin desarrollo de dobleces). Cálculo aislado en `_largo_desde_figura` para ampliar a barras redondas/estribos circulares sin tocar el resto. | ☑ | YO |
| 5N.8 | **Config de peso por obra (factor global).** Factor default **0%** sobre el peso teórico (`_calcular_peso`, `barras.py:1297`). Persistir por proyecto. Aplica en creación (× cant × factor) y en el recálculo. | ☑ | TÚ+YO |

### 5N-C — Frontend: Formulario de Cubicación (grilla)

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 5N.9 | **Tab + grilla estilo planilla.** Sub-tab entre Bar Manager y Pedidos. Grilla: filas=barras (etiqueta+mult+cant), navegación matricial con flechas, **pegar desde Excel**, copiar-fila-abajo (Ctrl+D), fila plantilla con defaults heredables. | ☑ | YO |
| 5N.10 | **3 modos de vista.** Agrupar (colapsable) · Filtro plano · **Agrupación visual** (todas visibles, pintadas por bandas de color por elemento, SIN colapsar → resuelve agregar en 2 ejes sin desagrupar). Toggle de renders (apagar para ver más barras). | ☑ | YO |
| 5N.11 | **Ubicación en cascada + calidad de datos (ejes parecidos).** Proyecto→Piso→Ciclo→Sector→Eje autopoblado (`sectores-nav`) + "＋nuevo". NO bloquear; autocompletar agresivo; **advertencia SUAVE** por similitud (distancia de edición sobre normalizado trim+espacios+minúsculas); guardar el texto TAL CUAL (apóstrofes/tildes importan). Nunca fusión automática. | ☑ | YO |
| 5N.12 | **Figura + dims dinámicas + render en vivo.** Selector de figura del catálogo → pide solo las dims que usa. Render con `disenadorMotor.dibujarFigura` **ajustado a las medidas** ingresadas. Diámetro lista fija (8,10,12,16,18,22,25,28,32,36). Marca por filtro de texto. cant+mult, cant_total derivado. Peso en vivo (con factor obra). | ☑ | YO |
| 5N.13 | **Replicar en pisos.** Modal de selección de pisos → copia la barra, queda editable en el form (preview) antes de confirmar → al confirmar se reparte en sus agrupaciones. "Guardar y crear otra" (mantiene ubicación). Terminar lote → bloqueo. | ☑ | YO |

### 5N-D — Bar Manager (integración)

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 5N.14 | **Badge + filtro de barras `manual`** en Bar Manager (columna existe, filtros la respetan). Se ven separadas o integradas en la agrupación estándar. | ☑ | YO |
| 5N.15 | **Edición por estado.** Barras `terminada` se editan SOLO desde Bar Manager (formulario = alta masiva; Bar Manager = corrección puntual; mismo motor, permiso por estado). Editar PRESERVA procedencia (`origen`/`lote_id`, suma `editado_por/fecha`) y marca el sector `modificado`. En "Agregar Cubicación" NUNCA se editan barras de otro canal. | ☑ | YO |

### 5N-E — Limpieza y posproceso

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 5N.16 | **Borrar la tercera matriz MUERTA** (confirmado huérfana, no en DOM ni navegación): `dashboards.js` + `tabs/dashboards.html` + 3 no-ops en `filtros.js:200-202`. CONSERVAR endpoints `/dashboard/sectores` y `/sectores-nav` (los usan las 2 matrices vivas: Exportación y ficha Obra). | ☑ | YO |
| 5N.17 | **Herramienta de HOMOLOGACIÓN de datos (posproceso) — botón en Bar Manager.** Depurar grafías duplicadas de campos de texto de la obra (Eje/Piso/Sector/Ciclo): agrupa sospechosos, el usuario SELECCIONA a mano cuáles son el mismo, define el nombre canónico, preview de N barras afectadas, confirma. NO normaliza automático. Transaccional, preserva procedencia, marca sectores `modificado`, auditoría. Empezar por Eje, mecanismo genérico para sumar los demás. (En el CREADOR: solo advertencia suave al escribir §6.3, no fusiona.) Fase aparte, no bloqueante. | ☐ | TÚ+YO |
| 5N.18 | **Homologación catálogo (arrastrada de la 5N vieja).** Cruzar figuras dibujadas con las del catálogo detailer; panel para asociar/confirmar. Base para multi-catálogo (ver `docs/programa_multicatalogo.md`). No bloqueante. | ☐ | TÚ+YO |

### 5N-F — CABLEADO del creador v2 (rediseño de interfaz, reemplaza el frontend v1)

> Frontend NUEVO (`agregar_cubicacion2.html`, maqueta aprobada) cableado al backend YA existente
> (F1/F2 hechos: lotes, sector_estado, /lotes, cálculo peso/largo/PROD en backend). Diseño de UI
> en `docs/diseno_editor_cubicacion.md`. Backend a consumir SIN prefijo `/api/v1` para /lotes.
> **Decisiones cerradas (2026-07-30):** (1) Tipología (subtabs MH/MV/TR/EC/TC/CB) = campo `marca`
> (mismo dato, doble nombre por herencia CAD); a futuro más valores + campo abierto, no ahora.
> (2) Check "Revisada" DEBE PERSISTIR con trazabilidad (usuario+fecha) → nueva columna en `barras`;
> terminar lote EXIGE todas las barras revisadas (regla dura backend). (3) NO hay "Eliminar lote"
> suelto (se entra al lote; borrar = función Admin futura). (4) Contexto arriba = Obra · **Ciclo**
> (faltaba, agregar entre Obra y Eje, sugerido o crear nuevo) · Eje/Losa; Sector ya viene; PISOS
> se asignan automático al agregar barras (＋barras M ya trae pisos), no cascada manual.
> **Componentes:** usar `shared/combobox.js` (textoLibre para eje/marca/ciclo; resuelve-id para
> obra) — NO el datalist nativo (bug Chrome). NO tocar el Bar Manager. Portar del v1 SOLO lo sano
> (guardado `_acExpandir`/`acGuardar`, cargas maestras, cálculos `_acLargoBarra`/`_acPesoBarra`,
> render `_acMiniFigura`); NO reciclar su input+datalist ni su render por innerHTML completo.

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 5N.19 | **Check `revisada` con trazabilidad.** Migración 091 (aditiva): `revisada`/`revisada_por`/`revisada_fecha`. `POST /lotes/{id}/revisar` marca/desmarca 1..N barras del lote (trazabilidad, limpia traza al desmarcar, 409 si terminado). `terminar_lote`: 409 si lote vacío o con barras sin revisar (regla dura). Editar una barra INVALIDA su revisión (vuelve a sin-revisar). Validado por subagente, desplegado. | ☑ | YO |
| 5N.20 | **Cableado sub-paso 1 — Contexto real.** Comboboxes Obra (BuscadorObra) · Ciclo (Combobox textoLibre, nuevo) · Eje (Combobox textoLibre) con `/filters`; al elegir obra cargar ejes/ciclos/figuras. Subtabs de tipología ↔ `marca`. Estado en JS. Componente BuscadorObra extraído (usado por Bar Manager Y creador). | ☑ | YO |
| 5N.21 | **Cableado sub-paso 2 — Grilla editable.** Shape backend (dim_a..i/marca), celdas φ(select)/cant/mult/dims/áng/R inputs, figura(datalist catálogo); re-render GRANULAR (mutación directa; figura re-pinta su fila; estructura re-render completo); dims dinámicas por `parciales/angulos/radio`. Handlers +barra/+barras M/copiar/duplicar/quitar. FIX: en TODOS la barra nace SIN tipología (no MH forzado). | ☑ | YO |
| 5N.22 | **Cableado sub-paso 3 — Cálculos + render vivos.** Largo (Σ parciales) + peso (con factor obra) al editar; render de figura real con `disenadorMotor.dibujarFigura(geometria, dims)`. Portados del v1. | ☐ | YO |
| 5N.23 | **Cableado sub-paso 4 — Validación en vivo.** Celda roja según regla del catálogo (figura exige valor en sus slots, vacío en el resto). Refleja la validación del backend. | ☐ | YO |
| 5N.24 | **Cableado sub-paso 5 — Guardado real + lote + "Crear Eje".** 💾 `ac2Guardar`: crea lote (`POST /lotes`) si no existe → `POST /lotes/{id}/barras` (solo barras completas y válidas; contexto sector/ciclo/eje estampado; el check "revisada" VIAJA con cada barra — nuevo campo `revisada` en `BarraManual`+INSERT+trazabilidad). Las guardadas quedan en la grilla marcadas `_guardada` (para revisar/terminar), no se re-insertan. 🏁 `ac2ToggleTerminado` real: `POST /lotes/{id}/terminar` (backend exige todas revisadas + lote no vacío, 5N.19; muestra 409). ✕ descarta lo no guardado. ＋Crear Eje fija el eje de la tanda. Al cambiar de obra se resetea el form (lote guardado queda en BD). **Pendiente:** listado de lotes por obra (backend no tiene GET /lotes?proyecto), retomar lote en avance. | ☑ | YO |
| 5N.24b | **FILA 2 — Sector + Estructura + tipologías dinámicas + bloqueo (se saltó en 5N.24).** Sector (chips fijos FUND/ELEV/VCIELO/LCIELO) y Estructura (MURO/LOSA/VIGA/COLUMNA/FUNDACION/GENERAL) seleccionables → guardan `AC2.sector`/`AC2.estructura`. **Tipologías DINÁMICAS por estructura** (desde `/tipologias`, no hardcodeadas a MURO). Sector+Estructura se BLOQUEAN al elegir; desbloqueo solo si el lote no tiene barras. Crear barras solo con sector+estructura elegidos. | ☐ | YO |
| 5N.25 | **Etapa 6 — Reemplazo del v1.** Verificar paridad; borrar `agregar_cubicacion.html/.js` + rastro (include/loader/bootstrap). Backend intacto. | ☐ | YO |
| 5N.26 | **Panel "⚙ Configuración de obra" (modal en el creador, botón junto a Crear Eje). DISEÑO CERRADO 2026-07-31.** Config guardada POR OBRA, persiste entre lotes. Secciones: **(1) Pisos** — lista = DERIVADOS de barras (lo que ya existe) + PLANTILLA configurable (default S2,S1,P1..P10,SM); el usuario solo AGREGA los que falten; NO se puede borrar un piso con barras (para eso se limpia la data). Alimenta el desplegable de piso de la grilla. **(2) Ciclos** — igual que pisos. **(3) Ejes** — derivados + AGREGAR nuevos; NO se editan aquí (editar eje = Bar Manager, lo más cercano a la fuente; se descartó homologación automática por riesgo de error). **(4) Factor de peso** — % por obra (columna `proyectos.factor_peso` YA existe; falta endpoint GET/PATCH). **(5) Valores por defecto** — factor extremos (10×φ) y largo intermedio (100), editables por obra. MODELO: la config es "plantilla de opciones", NO compite con lo derivado de barras (una sola fuente de verdad = barras; la plantilla solo sugiere opciones para elegir al crear). Evita el problema que hizo revertir `obra_ejes`/`obra_losas` en la migración 49. **Precisiones (2026-07-31):** el piso de la grilla pasa a `<select>` combinado (derivados+plantilla). **＋barra** → nace en el piso MÁS BAJO configurado, ya poblado. **＋barras M** → una línea por piso seleccionado, cada una con SU piso poblado. Default de pisos (S2,S1,P1..P10,SM) SOLO si la obra está limpia; si ya tiene pisos, toma los existentes y el usuario agrega. | ☐ | YO |
| 5N.29 | **Restricciones en el creador (FUTURO — diseño más adelante, solo andamiaje ahora).** Sección "Restricciones" en el panel de config con selector de qué regla aplica: **Normativa / Fabricación / Particulares Barras**. Las reglas generan BLOQUEOS en la grilla según lo elegido (ej. límites de largo/φ por normativa o por máquina). Las "Particulares Barras" se DEFINEN en el Catálogo (tab tipologías). **Override:** casos específicos donde producción autoriza una medida especial. Ver SPECS §4.7. No bloqueante; solo dejar el lugar en el menú por ahora. | ☐ | TÚ+YO |
| 5N.27 | **Radios con propiedades geométricas reales (DEUDA, futuro ambicioso).** Hoy la "R" de una figura con radio es solo una letra con un valor; no tiene semántica geométrica → el render NO re-escala esas figuras y hay que etiquetar a mano. Darle a los radios propiedades reales (radio/cuerda/desarrollo) permitiría render exacto y evitar el etiquetado manual. Ver SPECS §4.7. No bloqueante. | ☐ | TÚ+YO |
| 5N.28 | **Factor del largo por defecto de lados EXTREMOS = 10×diámetro** (confirmado por el usuario 2026-07-30). Parametrizado en `AC2_FACTOR_EXTREMO`. | ☑ | TÚ |
| 5N.30 | **BUG edición masiva inconsistente (2026-07-31).** Al editar φ con varias filas marcadas a veces cambiaba solo esa fila. Causa: la selección vivía en los checkboxes del DOM y el re-render de una fila borraba el `checked`. Fix de diseño: la selección pasa a estado JS (`AC2.seleccion={id:true}`); la fila se pinta desde ese estado, no al revés. | ☑ | YO |
| 5N.31 | **Orden/agrupación de la grilla (2026-07-31).** Toggle de 3 valores **Creación / Piso / Tipología**, visible en subtabs Y en TODOS (`ac2SetOrden`, `AC2.orden`). Creación = orden de inserción sin agrupar + separador visual sutil entre filas de distinto piso. Piso/Tipología = agrupado con header por grupo. Al agrupar por PISO, cada header trae flechas ▲▼ para reordenar el grupo en la grilla (`ac2MoverGrupo`, orden manual en `_ac2PisosOrden`). El `data-grp` de cada fila refleja el campo de agrupación vigente para que el maestro del grupo marque a sus hijos. | ☑ | YO |
| 5N.32 | **Acciones masivas — 2º nivel de duplicado (2026-07-31).** Barra de acciones masivas reorganizada en dos niveles. Nivel 2: **duplicar +piso** (clona las marcadas y las sube un piso: P1→P2), **duplicar -piso** (las baja), **duplicar seleccionados** (mismo piso). `ac2DuplicarPiso(dir)` mueve el piso una posición en `_ac2Pisos` (índice 0 = más bajo). Warning si la obra no tiene pisos configurados o si las barras ya están en el tope/piso más bajo. **Ordenado:** las copias se insertan JUNTAS tras la última original (no intercaladas), en orden, y quedan SELECCIONADAS para encadenar +piso repetido. | ☑ | YO |
| 5N.33 | **FUND siempre al fondo del orden de pisos (2026-07-31).** `_piso_order` (barras.py + obra_config.py, fuente única): FUND/FUNDACIÓN → −1000000 (bajo todo), SM/PM → 9999 (sobre todo), subterráneos S2\<S1, luego P1..Pn. Confirmado con el usuario: SM siempre arriba, FUND siempre abajo; el resto lo define el orden del usuario (texto libre futuro). | ☑ | YO |
| 5N.34 | **Límite a lados chicos en el render de figura (2026-07-31).** Si un lado es enorme y otro diminuto, el motor escalaba todo al viewport y el chico se perdía. Ahora ningún lado se dibuja menor a `AC2_MIN_LADO_REL` (28%) del lado más grande. Se sacrifica algo de proporción realista (aceptado por el usuario) a cambio de que todos los lados sean visibles. | ☑ | YO |
| 5N.35 | **Check macro "Todas" + duplicados pre-seleccionados (2026-07-31).** (a) Check MACRO en la barra de acciones masivas que marca/desmarca TODAS las barras visibles sin importar el grupo/piso (`ac2SelTodo`), con estado todas/algunas/ninguna. (b) `ac2SelGrupo` compara contra el campo de agrupación vigente (piso o marca) → el maestro de grupo también funciona agrupando por piso (antes solo por marca). (c) Los duplicados (`+piso`/`-piso`/`seleccionados`) quedan PRE-SELECCIONADOS para editarlos en masa sin marcar nada. (d) `ac2Render` re-sincroniza contador/maestros/macro desde el estado. | ☑ | YO |
| 5N.36 | **Filtro de obra lista TODAS las obras (2026-08-03).** El buscador de obra (`/filters`, creador + Bar Manager) sacaba la lista de un `SELECT DISTINCT id_proyecto FROM barras` → omitía obras sin barras (no elegibles en el creador). Fuente correcta = tabla `proyectos` (todas las obras autorizadas). El importer siempre registra ahí el proyecto, así que ninguna con barras se pierde y se suman las vacías. | ☑ | YO |
| 5N.37 | **Datalist de figuras vacío tras re-montaje (2026-08-03).** El datalist de figuras solo se poblaba en `loadAgregarCubicacion2`; `_ac2Init` no cargaba figuras, y el guard de `_ac2CargarFiguras` retornaba temprano dejando el datalist re-inyectado vacío (visible en obras sin barras). Fix: separar descarga (una vez, cacheada) de poblar el datalist (`_ac2PoblarDatalistFiguras`, en cada montaje); `_ac2Init` carga figuras+tipologías. | ☑ | YO |
| 5N.38 | **Crear lote explícito + ubicación obligatoria + eliminar lote (2026-08-03).** Rediseño de flujo (fin de "lotes corruptos"). (a) **Crear lote** es un paso EXPLÍCITO y previo (`ac2CrearLote`): exige Obra + **Ciclo** + **Eje** (ambos obligatorios). Sin lote creado, Sector/Estructura y +barra están BLOQUEADOS (`ac2Bloqueado` incluye `!loteId`). (b) Se reconcilia el TEXTO de los comboboxes ciclo/eje al estado antes de crear/guardar (`_ac2LeerContexto`) → se acaba la carrera del blur que perdía lo escrito (causa raíz del lote sin ciclo/eje). (c) Validación dura en **backend** (`agregar_barras` rechaza barras sin sector/ciclo/eje). (d) **Eliminar lote** (`ac2EliminarLote` + `DELETE /lotes/{id}`): única forma de borrar un lote, pide escribir ELIMINAR, aplica INCLUSO a terminados/bloqueados (única acción posible ahí); borra lote + barras manuales + marca sectores modificados. (e) Cabecera dinámica (`ac2ActualizarCabecera`): sin lote → botón Crear lote (pintado vivo si ubicación completa); con lote → Guardar/Terminar/Descartar/Eliminar; terminado → solo Eliminar. Alinea con `diseno_editor_cubicacion.md` §146-171. | ☑ | YO |
| 5N.39 | **Botón Crear lote unificado (2026-08-03).** El botón "＋ Crear Eje" (junto a los campos de contexto) pasa a ser "Crear lote" (`ac2_crearLoteBtn`), se pinta vivo al completar Obra+Ciclo+Eje. Se elimina el botón Crear lote extra de la cabecera y la función muerta `ac2CrearEje`. El pintado es robusto: relee las 3 fuentes del DOM + listener nativo `input` en obra/ciclo/eje. | ☑ | YO |
| 5N.40 | **BANDERA no reconocía revisadas (2026-08-03).** El check "Rev" vivía solo en el front; la BD no se enteraba → terminar veía "N con ticket = N sin revisar". Fix: `ac2ToggleRev` persiste al instante (`/revisar`) si la barra ya está guardada; `ac2ToggleTerminado` guarda avance primero + sincroniza revisada de TODAS las guardadas antes de terminar. `agregar_barras` devuelve los ids de BD y `ver_lote` incluye `id` → el front asocia `_dbid` a cada barra. | ☑ | YO |
| 5N.41 | **Flechas de reorden de piso (2026-08-03).** `ac2MoverGrupo` parte siempre del orden visible actual (swap consistente aunque `_ac2PisosOrden` esté vacío). Las flechas ▲▼ son botones claros con etiqueta "mover piso" en el header del grupo, solo en modo agrupado por piso. | ☑ | YO |
| 5N.42 | **Columna Multiplicador + Cant.T + Sufijo de tipología (2026-08-03).** (a) Columnas **Mult** (editable) y **Cant.T** (=cant×mult, solo lectura) entre Cant y Largo. El peso ya usaba cant×mult (no se toca → sin doble conteo); `cant_total`/`mult` ya viajaban de punta a punta (auditado). (b) **Sufijo de tipología** (`suf_tipo`, migración 093): campo de texto a la derecha de Tipología que se CONCATENA a MARCA **solo al exportar a aSa** (`export.py`); la tipología interna (`marca`) NO cambia → dashboards sin inconsistencias. Persiste en `agregar_barras`, se restaura al retomar, viaja en payload. | ☑ | YO |
| 5N.43 | **Foco de la grilla + navegación por teclado (2026-08-03).** `ac2ReRenderFila` recibe `focoCol` EXPLÍCITO (no deduce de `document.activeElement`, que en select/`input list` ya perdió el foco) → figura/φ dejan de perder el cursor. Selects φ/marca/sufijo ahora navegables (`ac2nav`+`data-col`+`onkeydown`); `ac2NavKey` incluye selects; Enter hace `preventDefault` aunque no haya fila destino. Check de selección separado visualmente de la columna Piso (borde+padding). Botón Acciones masivas AZUL estilo Bar Manager; layout reordenado (acciones a la izquierda, visualización a la derecha). | ☑ | YO |
| 5N.44 | **Botón "＋ Crear obra" en tab Clientes (2026-08-03).** Tras limpiar la plataforma no había forma de crear obras desde la UI. Botón + modal (nombre*, clasificación, empresa, calculista, descripción) en el sub-panel Obras/Tiendas → `POST /proyectos` (endpoint existente). Gate admin/admin_calidad, anti-duplicado por nombre. | ☑ | YO |

| 5N.46 | **Render muestra el VALOR del lado, no la letra (2026-08-03).** El modo escalable (letra→medida) se excluía si la figura tenía CUALQUIER etiqueta, aunque fuera decorativa → una figura simple recreada con etiqueta residual (ej. 101A) mostraba "A" en vez de "10". Ahora solo las figuras etiqueta-manda o con radio caen al dibujo original; al escalar se limpian las etiquetas decorativas. Fallback de "sin geometría" muestra "sin dibujo · CÓDIGO" (no el código crudo). | ☑ | YO |
| 5N.47 | **Orden asc/desc de pisos + guardar/X + correlativo por obra (2026-08-03).** (a) Iconos ▲/▼ en el ENCABEZADO de la columna Piso, visibles en las 3 vistas (`ac2OrdenarPisos`, `_ac2PisoDir`); al presionarlos fuerzan orden por piso. Distinto de las flechas "mover piso" por-grupo. (b) **El disquete NO limpia** (guardar avance seguido sin perder info); **la X limpia** el formulario y vuelve a crear lote (`_ac2ResetTanda`); no borra de la BD las barras guardadas. (c) **Correlativo de lote POR OBRA** (`num_obra`): "Lote #1, #2…" por obra, no el id global. | ☑ | YO |
| 5N.47b | **Correlativo FIJO + lápida al eliminar lote (2026-08-03).** `num_obra` se asigna UNA vez al crear (`MAX(num_obra)+1` por obra, columna en migración 094) y NUNCA se recalcula ni reusa — antes se derivaba de la posición (ROW_NUMBER) → borrar un lote renumeraba los siguientes (bug de referencia). Al **eliminar**, el lote NO se borra: se marca `estado='eliminado'` + snapshot (n_barras/kg/sector/ciclo/eje) + quién/cuándo (LÁPIDA); las barras sí se borran. El histórico muestra la lápida en gris/tachado, sin link, con quién la eliminó. El número queda como hueco (como factura anulada). Backend: crear/eliminar/listar/ver actualizados; front pinta la lápida. | ☑ | YO |
| 5N.45 | **Figura sin `parciales` → "geometría inválida" falsa (2026-08-03).** Causa raíz: el Diseñador podía guardar una figura con `parciales=[]` (modo etiquetas etiquetando solo un ángulo/radio, sin lados) y el seed usa `ON CONFLICT DO NOTHING` → no la corrige. Sin `parciales`, la validación de barras marca la figura inválida (le "sobran" las medidas). Caso real: 101A (1 lado A) quedó con `parciales` vacío → "A sobra". **Fix de RAÍZ (no defensas):** (1) DATO — `reparar_parciales_vacios` corre en el arranque y corrige en BD toda figura con `parciales` vacío + geometría presente (deriva de `geometria.tramos`), idempotente; (2) ORIGEN — en el Diseñador los lados (`parciales`) salen SIEMPRE de los tramos dibujados, las etiquetas solo aportan ángulos/radio (lógica reescrita limpia). Se QUITARON las defensas provisionales de `get_figura`/`ac2DimsDeFigura`. Además: fila inválida resaltada (rojo tenue) + tooltip con cuál barra y qué revisar. | ☑ | YO |

| 5N.48 | **Duplicar despiece + descartar vacío + resalte masiva + varios (2026-08-04).** (a) **Duplicar despiece** (`POST /lotes/{id}/duplicar` + botón en el histórico + popup ciclo/eje): crea un despiece nuevo con toda la data del origen (piso/sector/tipología/figura/dims/cant/mult/sufijo), solo cambia ciclo/eje; funciona también desde lápida (snapshot). (b) **Descartar despiece vacío** (`DELETE /lotes/{id}/vacio`): un despiece creado y nunca guardado (0 barras) se borra físicamente al abandonarlo (X, cambiar obra, retomar/crear otro, terminar) → no ensucia el histórico y libera su `num_obra`. (c) **Resalte azul** de fila seleccionada en edición masiva (creador y Bar Manager). (d) Bug figura→figura de menos lados dejaba slots pegados (ahora `ac2AplicarDefaults` limpia los que la nueva figura no usa). (e) Foco en masiva (Enter ya no lo pierde). (f) Enter avanza a la derecha (como Tab). (g) Sector↔Estructura: al elegir sector, se deshabilitan estructuras no válidas (ELEV→MURO/COLUMNA/GEN, LCIELO→LOSA/GEN, VCIELO→VIGA/GEN, FUND→FUNDACION/GEN). (h) Barra eliminada de un despiece guardado se borra también en BD (endpoint `DELETE /lotes/{id}/barras/{bid}`). (i) Ver despiece eliminado en solo-lectura (snapshot `snap_barras` JSONB, migración 095). | ☑ | YO |
| 5N.49 | **Nomenclatura Items vs Barras físicas (2026-08-04).** Estándar: **items** = nº de entradas/filas (`COUNT`); **barras** = barras físicas (`Σ cant_total` = cant×mult). Aplicado en: Bar Manager (KPIs agrupada/plana + detalle ciclo), creador (rollup), histórico de despieces (columnas Items/Barras), `/stats` (`total_barras_fisicas`), constructoras, calculistas, `get_proyectos`, obras, clientes. `mult` nunca queda vacío (creador vuelve a 1; Bar Manager sincroniza cant/mult al editar cant_total con trazabilidad; migración 096 backfill mult NULL). | ☑ | YO |
| 5N.50 | **KPIs de productividad incluyen cubicación manual (2026-08-04).** El importador ahora estampa `creado_por` en cada barra CSV (antes solo en `imports`); migración 097 backfill de barras CSV viejas desde `imports.usuario`. KPIs migrados de `imports`→`barras` (por `creado_por`, `fecha_carga`): `stats/cubicadores`, `cubicacion-mensual`, `timeline`, `mi-actividad`, `landing/cubicado_semana`. Ahora incluyen CSV + manual; "barras" = Σ cant_total, "cargas" (nº CSV) sigue de `imports`. | ☑ | YO |
| 5N.51 | **Partir limpio al re-entrar + rename a "Despiece" (2026-08-04).** (a) Al (re)entrar al tab (volver de otra sección) el formulario parte LIMPIO (resetea despiece a medias; descarta el vacío; conserva la obra). (b) Rename SOLO de textos VISIBLES `lote/cubicación`→**Despiece** (tab "Agregar Despiece", "Despiece de Cubicación", "Nuevo Despiece", botones/badges/alerts, histórico "Despieces de la obra", "Despiece #N"). El código interno (tabla `lotes`, endpoints `/lotes`, `loteId`) NO se toca — decisión: la capa de datos no cambia por una etiqueta de UI. | ☑ | YO |

### PENDIENTES (documentados, orden acordado con el usuario 2026-08-04)

El usuario definió este ORDEN para retomar (tras 5N.51): **(P5) Bar Manager mejoras → (P3) restricciones creador → (P4) radios geometría real → (P6) multi-catálogo/BVBS**. Además una idea nueva a explorar: **obtener data desde un CAD** (el usuario la explicará al terminar P3).

| P1 | **Volver de otra sección → partir limpio.** ✅ HECHO en 5N.51. | ☑ | YO |
| P2 | **Nombre de "lote" → "Despiece".** ✅ HECHO en 5N.51 (textos visibles). | ☑ | YO |
| P3 | **Restricciones en el creador (5N.29).** Implementación SENCILLA primero, con posibilidad de expandir: bloqueos por normativa/fabricación (límites de largo/φ). Se define y arma tras 5N.51. Ver SPECS §4.7. | ☐ | TÚ+YO |
| P4 | **Radios con propiedades geométricas reales (5N.27, deuda).** Hoy el radio es solo un valor sin semántica → el render no re-escala esas figuras. Darle radio/cuerda/desarrollo reales. Después de P3. | ☐ | TÚ+YO |
| P5 | **Bar Manager — mejoras varias.** Orden por piso (con `_piso_order` lógico: FUND abajo, SM arriba, S2\<S1; desempate sector→eje→ciclo), más filtros de orden (piso/tipología), y otros. Investigación previa hecha (vista agrupada ya ordena por piso simplificado; vista plana no). Congelado hasta que el usuario entre a editar. Va ANTES de P3/P4 según el usuario. | ☐ | TÚ+YO |
| P6 | **Multi-catálogo / conversores BVBS (`docs/programa_multicatalogo.md`).** Visión futura, ya planificado; revisar DESPUÉS de P4. NO implementar aún. | ☐ | TÚ+YO |
| P7 | **Obtener data desde un CAD (NUEVO, a explorar).** El usuario quiere una función que apunte a extraer data de un CAD. La explicará al terminar P3. Solo anotado. | ☐ | TÚ+YO |

**PENDIENTE (datos, no código):** subtab MV (y cualquiera) muestra "letras" en el render cuando la figura elegida NO tiene geometría poblada en el catálogo → cae al fallback que dibuja el código. El render es agnóstico a la tipología; MH y MV comparten figuras. **Acción:** poblar la geometría de esas figuras desde el Diseñador (tab Catálogo).

---

## FASE 6 — Discovery del dominio Obra (modelo común)

Objetivo: definir el modelo de obra/expediente ANTES de construir Mis Proyectos y Programa de Obra.
Sin este discovery, ambas calugas se construyen sobre supuestos que luego hay que rehacer.

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 6.1 | Definir ficha de obra: cliente, constructora, responsables, estados, fechas, metadata | ☐ | TÚ+YO |
| 6.2 | Definir estados de obra y semáforos | ☐ | TÚ+YO |
| 6.3 | Definir estructura documental por obra: planos (vigente/obsoleto, por entrega), RDI, certificados, antecedentes | ☐ | TÚ+YO |
| 6.4 | Definir nomenclatura de planos, versiones por entrega y aprobaciones | ☐ | TÚ+YO |
| 6.5 | Definir RDI: campos, estados, adjuntos, responsables, flujo de respuesta del cliente | ☐ | TÚ+YO |
| 6.6 | Definir qué ve/edita el cliente vs el interno en el expediente | ☐ | TÚ+YO |
| 6.7 | Definir flujo hermético de alta de obra/cliente/constructora (hoy se crean dispersamente) | ☐ | TÚ+YO |
| 6.8 | Definir modelo de programa de obra: hitos, tareas, fechas, responsables, cumplimiento auto vs manual | ☐ | TÚ+YO |

**Criterio de salida:** modelo de datos de obra acordado → permite construir F7 y F8 sin retrabajo.

---

## FASE 7 — Caluga Mis Proyectos (expediente, cliente + interno)

> **19-nov:** F7 y F8 se unen en una caluga «Obras», el panel de cada obra (SPECS §5). El
> orden de construcción vigente es el de §8.13; estas tablas quedan como inventario de tareas.

Objetivo: expediente de obra donde cliente y armacero ven y editan según permisos.

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 7.1 | Crear tablas: documentos de obra versionados por entrega, planos, RDI (modelo de F6) | ☐ | YO |
| 7.2 | Backend: CRUD documentos/planos/RDI sobre R2 + metadata | ☐ | YO |
| 7.3 | Backend: preview PDF; DWG solo almacenar + descargar | ☐ | YO |
| 7.4 | Backend: flujo RDI con respuesta del cliente | ☐ | YO |
| 7.5 | Backend: mailing a involucrados ante RDI/eventos (usa mailer 4.5) | ☐ | YO |
| 7.6 | Crear caluga Mis Proyectos en registry | ☐ | YO |
| 7.7 | UI: ficha de obra + resumen | ☐ | YO |
| 7.8 | UI: documentos, planos por entrega (vigente/obsoleto), RDI con respuesta | ☐ | YO |
| 7.9 | UI: cliente aporta antecedentes y responde RDI | ☐ | YO |
| 7.10 | Permisos: cliente solo sus obras y docs autorizados | ☐ | TÚ+YO |
| 7.11 | Mostrar certificados de Calidad cuando existan | ☐ | YO |
| 7.12 | **Mini-revisión de seguridad** antes de abrir acceso a clientes externos (ownership por obra, aislamiento) | ☐ | TÚ+YO |
| 7.13 | Smoke test: interno crea obra → sube doc → versiona plano → crea RDI → cliente responde → recibe correo | ☐ | TÚ+YO |

> **Nota:** Mis Proyectos es la primera caluga con acceso a clientes externos. La tarea 7.12 es
> una mini-revisión acotada de seguridad justo antes del primer cliente real — no esperar a F15.

**Criterio de salida:** cliente puede ver su expediente de obra, responder RDIs y recibir correos.

---

## FASE 8 — Caluga Programa de Obra (interna)

Objetivo: USC programa la obra; cubicadores dan cumplimiento (auto o manual + validación).

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 8.1 | Crear tablas: programa/hitos/tareas + estados de cumplimiento (modelo de F6) | ☐ | YO |
| 8.2 | Backend: CRUD de programa y tareas | ☐ | YO |
| 8.3 | Backend: cumplimiento automático — carga Detailer ligada a tarea marca avance | ☐ | YO |
| 8.4 | Backend: cumplimiento manual → estado pendiente de validación | ☐ | YO |
| 8.5 | Backend: validación de cumplimiento manual por USC/jefatura | ☐ | YO |
| 8.6 | Crear caluga Programa de Obra en registry (roles internos) | ☐ | YO |
| 8.7 | UI: vista de programa (hitos/tareas/semana), edición por USC | ☐ | YO |
| 8.8 | UI: marca de cumplimiento del cubicador + indicador auto/manual/validado | ☐ | YO |
| 8.9 | Permisos: USC edita, cubicador cumple, jefatura valida | ☐ | TÚ+YO |
| 8.10 | Conectar avance del programa a la vista de obra en Mis Proyectos (F7.7) | ☐ | YO |
| 8.11 | **Protocolo de cubicaciones**: migrar el protocolo que hoy vive en Excel a un módulo dentro de Programa de Obra (checklist/pasos de cómo se cubica una obra). Distinto de la bitácora de calculistas (5L.15). Definir estructura con el usuario | ☐ | TÚ+YO |
| 8.12 | Consumir el resumen/feedback del calculista (5L.15) en la vista de administración de obra, como antecedente para el cubicador | ☐ | YO |
| 8.13 | Smoke test: USC programa → cubicador cumple (auto y manual) → jefatura valida | ☐ | TÚ+YO |

**Criterio de salida:** USC puede programar una obra y ver su avance real.

### 8.11 Protocolo de cubicaciones: propuesta (18-nov, por validar)

El usuario, 18-nov: «una herramienta de uso de los cubicadores con el cliente. En esta el
cubicador deja por escrito y le saca la firma al cliente de los criterios que logró entender
del plano, viendo especificaciones técnicas. Acá el desafío estará en construir bien una base
de conocimientos técnicos que puedas transformar en un algoritmo… el chat agéntico que
creemos podrá ayudarnos a finalizar la tarea».

**Qué es hoy.** El Excel «Protocolo 2025» (ArmaScanner/entrada), hoja «Protocolo 2024»,
versión 3.0, título «ACTA DE INICIO DE CUBICACIONES»: datos de la obra (pisos, m², toneladas,
ciclos con fecha de entrega); detalles de losas (trabas de muro por espesor con φ, α, β, b y
unidades por m²; reparticiones; soportes por piso y espesor); detalles de muros por croquis
(MH en muro simple, encuentros en L y en T, remates superiores e inferiores de MV, cambio de
espesor), cada uno con 2 a 4 tipos para marcar; un check list de 15 criterios (empalmes 60φ+10,
lado mínimo 10φ, trabas de 8 mm o del φ de la malla, recubrimientos por elemento, estribos
verticales piso a piso…); notas; firmas de Obra, Cubicador y USC.

**Dónde va.** Dentro de la obra (tabla `proyectos`), como una pestaña «Protocolo» de la
caluga de la obra, junto al programa. Una obra tiene un protocolo vigente con versiones
(se firma la 1; un cambio acordado después es la 2, con lo que cambió). No va en Calculistas.

**El corazón: cada criterio es un dato, no un texto.** Cada pregunta del protocolo es un
criterio con nombre, opciones y valor por defecto, y cada opción dice qué cambia en la
cubicación. Ejemplos:

| Criterio | Opciones | Lo usa |
|----------|----------|--------|
| Empalme de mallas | 60φ+10 (defecto) · otro k·φ+c | ArmaScanner (MV, MH), modelador (`_empalme_auto`) |
| Empalme con cambio de φ | el del φ menor · el del mayor | ídem |
| Trabas de muro | φ de la malla · siempre 8 mm; abrazan H y V · sólo V; unidades por m² por espesor | TR |
| MH en muro simple | tipo 1 · tipo 2 (croquis) | figura de la MH |
| Encuentro en L / en T | tipo 1–4 | figura en el encuentro |
| Remate superior / inferior de MV | tipo 1–4 / 1–3, perimetral o interior | coronación y arranque de MV |
| Recubrimientos | por elemento (muro perimetral ≠ interior, losa, fundación, pilar, viga) | todo |
| Estribos de elementos verticales | piso a piso · doble altura · alturas del cliente | EC, cabezales |
| Lado mínimo | 10φ · NCh 211 · criterio cliente | regla `lado_corto` (chequeos.py) |
| Barras variables | criterio de ajuste a cm | losas |
| MV: arranque, intermedios y cierre (19-nov) | intermedios siempre con empalme hacia arriba si el muro sigue; cierre arriba simétrico (defecto, ayuda a fabricar) · asimétrico | ArmaScanner (elevaciones) |
| MH: figura (19-nov) | 104B (defecto) · condición especial para muros largos / perimetrales | ArmaScanner (elevaciones) |
| Trabas de muro: cantidad (19-nov) | 6 por m² (defecto, editable); se descuenta el muro que cruza y las capas de cabezales | TR |
| Soportes de losa | por piso y espesor: un/m², a, b, c | soportes |

Así el mismo protocolo firmado alimenta tres cosas: (1) las reglas de ArmaScanner
(elevaciones: `CRITERIOS` en elevaciones.py; losas), (2) el modelador y su asistente, y (3) la
revisión automática (chequeos), que puede marcar una barra que no cumple el protocolo de
SU obra. Hoy los mismos valores viven repetidos y a veces se contradicen (60φ en el
conocimiento del asistente y 60φ+10 en el código y el protocolo; gancho 6φ en el documento y
10φ en el motor): el protocolo pasa a ser la única fuente por obra, y lo de la empresa queda
como el valor por defecto.

**Flujo.**
1. El cubicador abre el protocolo de la obra: viene con los valores por defecto de la empresa.
2. Con los planos y las especificaciones técnicas, marca lo que entendió. El asistente
   (chat) propone respuestas leyendo las especificaciones y las notas de los planos, siempre
   con la fuente («EETT punto 5.3», «nota del plano 409»), y el cubicador confirma.
3. Reunión con el cliente: se revisa en pantalla, se anotan acuerdos y se firma en la misma
   pantalla (firma dibujada, como el protocolo de terreno M5.5) o se envía un enlace para firmar.
4. Sale el PDF (fpdf2, como el informe de reclamos), queda en R2 y se manda por correo.
5. Los criterios firmados quedan disponibles para ArmaScanner (por la licencia, con la obra)
   y para la revisión.

**Base de conocimientos → algoritmo.** Cada criterio tiene: la pregunta, las opciones, el
croquis, la norma o fuente, el valor por defecto y la regla que lo aplica. Se arma de a poco:
cuando un reclamo cae en «MD02 Criterios de cubicación no estandarizados» o «MD03 Falta
información en protocolo», el análisis agrega o afina un criterio. Así los reclamos alimentan
el protocolo.

**Respuestas del usuario (19-nov).**
- Va en el panel de la obra (caluga «Obras», SPECS §5), pestaña Protocolo, donde también
  entra el cliente y aprueba. Ese panel une programa, protocolo, planos, pedidos y terreno.
- Firma: por ahora valida el cubicador tras la reunión de obra y envía el informe PDF por
  correo. Con el dominio pagado, el cliente valida por enlace. Sin firma electrónica pagada.
- Sin maqueta: se construye directo en la página.
- Los detalles de elevaciones (cierre de MV, MH, encuentros, trabas) se definen desde aquí
  (filas del 19-nov en la tabla de arriba).

**Estructura (20-nov), a partir de lo que ingresa el usuario en el Excel** [Usuario: «debes armar la
estructura del protocolo pensando en que todo es editable, entonces no me sirve que pongas valores
fijos. Toma como referencia las cosas que ingresa el usuario… Algunos campos no serán necesarios
cuando se cubique con ArmaScanner porque ya trae datos de piso, metros cuadrados»].

1. **Plantilla de la empresa** (tabla `protocolo_plantilla`, versionada, la edita el administrador):
   secciones → criterios. Cada criterio: clave, texto, tipo de respuesta (número con unidad · texto ·
   una opción · varias opciones · casilla · tabla con filas y columnas), opciones con su croquis,
   ayuda, origen («sistema» si lo sabe ArmaHub: se muestra y no se pide) y orden. Nada fijo en el
   código: agregar un criterio o un tipo de encuentro es editar la plantilla.
2. **Protocolo de la obra** (tabla `protocolos`): obra, versión, plantilla usada, respuestas (JSON por
   clave), notas, firmantes (Obra: nombre y cargo · Cubicador · USC), estado (borrador · revisado con
   el cliente · cerrado), cerrado por / el, PDF en R2. Un cambio después de cerrado abre otra versión.
3. **Lo que trae el Excel**, sección por sección:
   - Datos de la obra: ID, ubicación, administrador de obra, profesional de terreno, jefe de oficina
     técnica; subterráneos (un), pisos torre (un), metros construidos (m²), toneladas proyectadas;
     ciclos constructivos de subterráneo y de torre con fecha de entrega. Del sistema: obra, cliente y
     código (aSa), pisos, ciclos y fechas (programa). Se piden sólo los demás.
   - Losas: trabas de muro por espesor (6 filas: espesor, un/m², φ, α, β, b; abrazan H y V o sólo V);
     reparticiones (φ; según geometría; barras de 12 m); soportes por piso y espesor (6 filas: un/m²,
     a, b, c).
   - Muros, cada uno una opción entre croquis: MH muro simple (2; ángulos de gancho α, β), MH
     encuentro en L (4), MH encuentro en T (4), remate superior de MV (4), remate inferior de MV
     perimetral (3) e interior (3), disminución de espesor concéntrica (3) y excéntrica (3).
   - Lista de chequeo: 15 criterios (escalas; empalmes en vigas y pata; elementos adicionales;
     recubrimientos por elemento; estribos de verticales; lado mínimo 10φ; cabezales; empalme de
     mallas 60φ+10 u otro; nacientes; postensado; refuerzos de shaft y nervios; traba según φ o 8 mm;
     traba abraza H y V o sólo V; barras variables; empalme con cambio de φ), cada uno con su respuesta
     (sí/no/criterio y texto).
   - Notas y observaciones; firmas.
4. **Flujo:** el cubicador lo llena en la plataforma → reunión con el cliente compartiendo la pantalla
   (modo reunión: sólo el protocolo, letra grande) → se cierra → PDF → correo al cliente. Después, el
   cliente entra con acceso sólo lectura y aprueba desde ahí.

**Decisiones abiertas.**
1. ~~¿Pestaña de la obra o módulo propio?~~ Pestaña del panel de la obra (19-nov).
2. ~~¿Firma en pantalla o por enlace?~~ Aprobación con el usuario del cliente (19-nov).
3. ¿Quién firma: Obra, Cubicador y USC como hoy, o también el calculista?
4. ¿Se mantienen los 15 criterios del check list tal cual o se ordenan por elemento?
5. ¿El cliente puede ver el protocolo después (portal Mis Proyectos)?
6. ¿Un cambio de criterio después de firmado obliga a una nueva firma?

Primer paso: la pestaña Protocolo directo en la página (sin maqueta, 19-nov), con los
criterios del Excel como datos.

### 8.12 ArmaScanner en ArmaHub: caluga, distribución y pedido (19-nov)

**Decidido por el usuario (19-nov).**
- Caluga **ArmaScanner** en el inicio, visible sólo para quien tiene licencia: instalar y
  actualizar, novedades, mis equipos; el administrador ve además usuarios, KPIs de uso y
  versiones. Maqueta: `armahub/static/demo/armascanner.html`.
- **El pedido llega siempre a ArmaHub** (no un CSV suelto) y va **antes de seguir con las
  elevaciones**. Entra por la lógica de despieces de hoy (importación de A Detailer:
  `imports` + `barras.import_id`, reemplazo por eje|piso|ciclo), marcado con su origen
  (ArmaScanner, plano, ciclo, versión, equipo).
- Máximo **2 equipos por licencia**, liberables por el administrador — **hecho** (a93f896,
  mig 166).
- Sin firma de código por ahora (Windows avisará «editor desconocido» al instalar).
- Seguridad: la de la propuesta (ejecutable compilado, licencia firmada por el servidor,
  cupo de equipos, el pedido en el servidor); los usuarios iniciales son de confianza.
- Licencia **por usuario**; **3 días sin conexión** (después no deja trabajar hasta validar;
  con internet valida solo, sin clave). Sin maquetas en adelante: directo en la página.
- **Carga de planos por arrastre** (D5 decidido): el cubicador arrastra los DWG al menú
  inicial, ArmaScanner los ordena y registra solo; la obra viene de ArmaHub (de aSa).
- Planos trabajados en ArmaHub: subir, tomar, aviso de versión, una sola copia, vista previa
  PDF (SPECS §5.4).

**Instalar «desde la página» sin descargar un archivo:** no se puede con un programa de
escritorio (el navegador no instala programas; lo que lo permite —MSIX/App Installer—
exige firma de código). La primera vez se descarga y abre un instalador; desde ahí, las
versiones nuevas se instalan con el botón «Actualizar» dentro de ArmaScanner.

**Etapas.**
| Etapa | Qué | Estado |
|---|---|---|
| D1 | Pedido de ArmaScanner → ArmaHub (envío, obra destino, reemplazo por ciclo, origen) | Diseño |
| D2 | Caluga y página ArmaScanner (SPECS §13), directo en la página | Falta |
| D3 | ArmaScanner empaquetado (Nuitka) + instalador por usuario; datos en Documentos | Falta |
| D4 | Descarga con enlace temporal (R2) y botón «Actualizar» (versión en la validación) | Falta |
| D5 | Carga de planos por arrastre, con registro y versiones automáticos | Falta |
| D6 | Planos en ArmaHub: subir, tomar, aviso de versión, respaldo, vista previa PDF (SPECS §5.4) | Falta |

### 8.13 Orden de construcción: ArmaScanner + panel de la obra (19-nov, 2ª vuelta)

Diseño en SPECS §5 (Obras) y §13 (ArmaScanner). Nombre de la caluga «Obras»: aprobado.

Lista de tareas (la que se pega al pedir «avance»: ☑ hecho, ☐ por hacer).

**Objetivo antes de las elevaciones (usuario 20-nov, 2ª vuelta):** «terminemos de pulir todos estos detalles de uso, de trabajo colaborativo, pero con almacenamientos en cada computador, sincronización, bloqueos… Visualización de los PDF y control del avance a través de la plataforma. Posteriormente (pero anda avanzando), implementación del protocolo». Orden: **6.11–6.14** (ciclo de trabajo) → **7** (Obras: pestaña Planos = avance + PDF) → **8** (Protocolo) → **5** (Elevaciones). El protocolo: el cubicador lo llena en la plataforma, lo revisa con el cliente compartiendo la pantalla, se cierra, sale el PDF y se envía; después el cliente lo ve con acceso sólo lectura. Diseño del ciclo en SPECS §5.4 (esperando D1–D3 del 20-nov).

| # | Tarea | Estado |
|---|---|---|
| **1** | **Subir plano desde ArmaScanner** | |
| 1.1 | ArmaHub: lista de obras para el filtro de texto (`GET /armascanner/obras`; todas, como el selector de obras del portal) | ☑ |
| 1.2 | ArmaScanner: vincular la obra local con la obra de ArmaHub (filtro de texto, se recuerda) | ☑ |
| 1.3 | ArmaHub: migración — estado de revisión por barra (aprobada · con duda · sin revisar) y origen de la carga (ArmaScanner, versión, equipo, plano) — mig 167 | ☑ |
| 1.4 | ArmaHub: recibir el plano con la ficha de licencia y cargarlo por la importación de despieces, reemplazando sólo las barras de ese plano (y de sus escaneos anteriores). Puede subir quien puede importar en el portal (usuario interno) con licencia; la asignación por obra llega con la caluga Obras | ☑ |
| 1.5 | ArmaScanner: botón «Subir a ArmaHub» en la ventana de planos (uno o varios), con segundero y resultado; estado «En ArmaHub» / «Cambios sin subir» | ☑ |
| 1.6 | ArmaHub: exportación bloqueada mientras la carga tenga barras sin aprobar o con duda, con aviso | ☑ |
| 1.7 | Tests: `tests/test_armascanner.py` + prueba de punta a punta con base simulada (envío, reemplazo, revisión, pendientes) y preparación con barras de prueba | ☑ |
| 1.8 | Prueba del usuario con un plano real: el 215 de Martín de Solier aparece en Mis obras (19-nov) | ☑ |
| **2** | **Caluga ArmaScanner limpia (skill armacero-ui)** | |
| 2.1 | Caluga visible por licencia (no por rol) + administrador (`/me` → licencias; registry `licencia`) | ☑ |
| 2.2 | Mis obras: filtro de obra y una línea por carga de elemento constructivo (plano, elemento, piso, ciclo, ítems, kg, estado, subido por, fecha) + KPIs y elemento con botones | ☑ |
| 2.3 | Instalar: mi licencia y mis equipos ☑; «Descargar» queda apagado hasta el instalador (paso 3) | ☑ |
| 2.4 | Licencias: buscar usuario existente y agregar, vencimiento, equipos con «Liberar», quitar | ☑ |
| 2.5 | Quitar la columna ArmaScanner de Gestión de usuarios | ☑ |
| 2.6 | Uso (KPIs) y Versiones (publicar el ZIP, retirar, obligatoria; mig 168) | ☑ |
| 2.7 | Borrar la maqueta static/demo/armascanner.html | ☑ |
| **3** | **Instalador sin administrador y «Actualizar»** | |
| 3.1 | Empaquetar ArmaScanner (ejecutable, sin Python) con escaneo, lectores y reglas de A Detailer — Nuitka, `ArmaScanner/empaquetar/construir.py`; el escaneo corre dentro (`--tarea`) | ☑ |
| 3.2 | Datos del usuario fuera de la carpeta del programa: el equipo anota su carpeta de obras y la comparten el instalado y la copia de desarrollo (las obras no se copian ni se mueven); sin nada anotado, Documentos\ArmaScanner. «Instalar» muestra la carpeta y cuántas obras tiene, y deja cambiarla | ☑ |
| 3.3 | Instalación por usuario en %LOCALAPPDATA%, sin administrador: se reparte un ZIP y ArmaScanner se instala solo al abrirlo (accesos, Aplicaciones, desinstalar). El instalador de un solo .exe lo borra Trend Micro (19-nov) | ☑ |
| 3.4 | Versión publicada en R2 (pestaña Versiones) y descarga con enlace temporal desde la caluga | ☑ |
| 3.5 | Botón «Actualizar a …» en la ventana de planos: baja el ZIP, el nuevo se instala encima y se reabre | ☑ |
| 3.6 | Prueba en el equipo de otro usuario: aviso de Windows y políticas de la empresa | ☐ |
| 3.7 | Publicar la versión desde el equipo de desarrollo: `ArmaScanner/empaquetar/publicar.py` (correo y clave del administrador en una ventana; la clave no se guarda) | ☑ |
| 3.8 | **Instalación corregida (2026-11-20.4).** El ejecutable compilado entrega su ruta en formato corto de Windows (`…\Programs\ARMASC~1\app`) y `instalado()` la comparaba como texto: el ArmaScanner instalado no se reconocía y volvía a ofrecer instalar («le vuelve a pedir instalar», «dice que instala pero no instala nada», «ArmaScanner sigue abierto»). Ahora compara la carpeta misma (`os.path.samefile`). Las pruebas no lo veían porque instalaban en una carpeta de nombres cortos: desde hoy la prueba es la instalación real en este equipo (instalar, abrir el instalado, abrir el descargado otra vez, actualizar) y se deja el equipo como estaba | ☑ |
| 3.9 | La 2026-11-20.3 se retira: con lo anterior, el instalado se reabría a sí mismo sin fin y Apex One lo bloqueó. Fuera también el cierre forzado de otros ArmaScanner (un programa que cierra a otros es lo que bloquea el antivirus). Diagnóstico en texto plano (`%LOCALAPPDATA%\Programs\ArmaScanner\diagnostico.txt`): instalación, arranque y errores; un error al abrir se muestra en vez de quedar sin ventana | ☑ |
| 3.10 | Aviso «Windows protegió su PC» (SmartScreen) al abrir el descargado: no se quita con código; exige firma de código (pagada) o una excepción de TI. Sale una vez: el instalado ya no hereda la marca de descarga y «Actualizar» no pasa por el navegador. **En pausa (usuario 2-dic):** los usuarios pueden usar la herramienta con el aviso; no se paga la firma por ahora | ⏸ |
| 3.11 | **2026-11-20.5.** Soltar planos cerraba la aplicación sin mensaje, siempre: el procedimiento que recibe los archivos de Windows llamaba a Tk desde dentro (`escritorio.aceptar_archivos`); ahora sólo anota las rutas y la ventana las recoge en su ciclo. El 19-nov se marcó hecho sin un arrastre real: la prueba ahora manda el mismo mensaje que el Explorador (WM_DROPFILES), también al programa instalado. Los cierres inesperados quedan en el diagnóstico (`instalacion.vigilar_fallas`) | ☑ |
| 3.12 | GStarCAD sin versión fija: los objetos que se le piden (color, lector de DWG) llevaban «.26» (GStarCAD 2026) escrito; con otra versión, crear un ciclo respondía «Ocurrió una excepción». Ahora se pide el de la versión instalada (`escritorio.objeto_cad`). Probado con GStarCAD 2026 real y con otras versiones simuladas; **falta saber qué versión tienen los usuarios y su confirmación**. Los errores de GStarCAD se dicen con palabras (`escritorio.motivo`) y su detalle queda en el diagnóstico — confirmado con el diagnóstico de Emilio (20-nov 12:34: el error era `GetInterfaceObject` del color «.26»); su versión de GStarCAD no es 2026 | ☑ |
| 3.13 | **Escaneo vigilado (2026-11-20.6).** Cada paso es un proceso vigilado (`tareas.escanear_plano`): su salida llega en vivo, sus tiempos y cómo terminó quedan en el diagnóstico (un cierre de golpe nombra al antivirus). Si un paso no da señales (180 s; 600 s dibujando) la ventana del plano lo dice y ofrece «Seguir esperando», «Cancelar escaneo» (cierra sólo ese proceso) y «Enviar reporte». Antes se esperaba sin fin («Preparando el plano… 1926 s» en el equipo de Emilio; causa todavía sin confirmar: falta su reporte) | ☑ |
| 3.14 | **«Enviar reporte»** (esquina de la ventana de planos y aviso de bloqueo; con confirmación y comentario): diagnóstico del equipo, registro del escaneo y bitácora del plano en un ZIP a ArmaHub (`POST /armascanner/reportes`, mig 172); el administrador los ve y descarga en ArmaScanner › Planos. Al abrir, ArmaScanner compara sus archivos con el manifiesto del paquete (`manifiesto.json`) y avisa si el antivirus borró o cambió alguno. Un botón que falla lo dice en la barra de estado (`piezas.fallo`) | ☑ |
| 3.15 | El instalado ya no comparte la carpeta de desarrollo (`instalacion.carpeta_anotada` la ignora): parte limpio en Documentos\ArmaScanner; las obras de prueba de Eugenio no aparecen | ☑ |
| 3.16 | **2026-11-20.7.** Abrir un plano que este equipo cargó en ArmaHub sin copia de trabajo fallaba (bajaba su paquete y buscaba la copia de trabajo: «WinError 2»); ahora no se vuelve a bajar lo que este equipo cargó y un paquete sin trabajo no exige copia. La copia de desarrollo y la instalada ya no chocan (marca de «una sola vez» propia; cada una reconoce sólo sus ventanas; la de desarrollo abierta no impide instalar). La nota del plano en su columna. La carga a ArmaHub dice «k de n» (112 planos toman minutos). El error al abrir queda en el diagnóstico | ☑ |
| 3.17 | **2026-11-20.7 (cierre).** El escaneo de Emilio se queda en el paso 1 («Preparando el plano») sin señales; causa sin confirmar. Descartado con datos: GStarCAD como administrador (no hay permisos) y carpeta de confianza del LISP (GStarCAD no tiene SECURELOAD ni TRUSTEDPATHS). Hecho: cada etapa del paso (conectar, abrir, cargar el LISP, pedido, limpieza sin LISP) imprime, y el aviso de bloqueo deja en el diagnóstico lo último que dijo; conexión a GStarCAD en un solo lugar (`escritorio.conectar_gstarcad`); los reportes se leen desde desarrollo con la ficha del administrador (`GET /armascanner/reportes-ficha`). Versión nueva avisada en un minuto; la obligatoria se instala sin preguntar. Falta el reporte de Emilio con la .7 | ☐ |
| 3.18 | **Carpeta de obras fija y copia local apoyada en ArmaHub (hecho: .10 y .13).** Las obras viven en `%LOCALAPPDATA%\ArmaScanner` (fuera de OneDrive). Desde la 2026-11-20.13, al cerrar ArmaScanner o al «Liberar», la copia de trabajo de cada plano que ArmaHub tiene en esa misma versión (y que no cambió desde que se guardó ni está abierta) pasa a `<obra>\papelera` por 30 días (`planos.limpiables`, `limpiar_copia`, `vaciar_papelera`); al abrir el plano se trae de ArmaHub, y sin conexión no se parte del original. Mientras se trabaja no se limpia nada. Usuario 20-nov: «garantizando que quede en armahub… cuando cierre la app o libere manualmente, para que no sea un culo cambiar entre planos mientras trabajas en una sesión» | ☑ |
| 3.19 | **2026-11-20.8.** Emilio usa GStarCAD 2027. Antes de cargar el LISP, ArmaScanner agrega su carpeta a TRUSTEDPATHS si la versión las tiene y anota SECURELOAD (`Cad.confiar_carpeta`, `Cad.cargar_lisp`). El LISP de limpieza deja rastro antes de cada operación (`.traza`) y, si GStarCAD se detiene adentro, ArmaScanner corta y dice dónde. Publicada con la ficha del administrador (`publicar.py --ficha`). Falta el resultado en el equipo de Emilio | ☐ |
| 3.20 | **Causa del escaneo detenido en «Preparando el plano» (2026-11-20.9).** No era GStarCAD 2027: el antivirus (Apex One) bloquea a ArmaScanner.exe cuando se lanza a sí mismo, y cada paso del escaneo era otro ArmaScanner.exe oculto (medido en el equipo de desarrollo: «Acceso denegado» en 2 de 8 lanzamientos, con aviso de Apex One). El paso no partía, el hilo moría y la ventana esperaba sin fin; sólo en la versión instalada (en desarrollo el paso lo corre python.exe, firmado, como en A Detailer). Ahora los tres pasos corren dentro del mismo proceso, un hilo por paso (`tareas.escanear_plano`), con un solo camino para desarrollo e instalado, y el hilo siempre termina avisando. Probado con un escaneo real completo en GStarCAD oculto. Falta la confirmación de Emilio y Eugenio con la versión instalada | ☐ |
| 3.21 | **2026-11-20.10 — actualización segura.** El 20-nov una actualización copió los archivos, apartó la versión anterior y Windows negó mover la nueva a su lugar (antivirus revisando lo recién copiado): el equipo quedó sin programa y un descargado viejo instaló una versión antigua. Ahora el instalador reintenta (hasta 150 s) y, si no se puede, la versión anterior vuelve a su lugar (`instalacion._mover`); abrir el instalado y lanzar el instalador reintentan; una obra repetida en una carpeta de antes se guarda aparte (`anteriores/`). ArmaHub compara las versiones por número (`clave_version`): como texto «.10» quedaba antes que «.9». Falta la confirmación en los equipos | ☐ |
| 3.22 | **2026-11-20.11 — empaquetado como A Detailer.** ArmaScanner.exe es el Python oficial firmado (pythonw 3.12.9 con ese nombre) y los módulos van compilados uno a uno (.pyd); `arranque.py` abre el programa, `sitecustomize.py` cubre el doble clic sin argumentos y las órdenes de instalar, actualizar y abrir pasan por `instalacion.orden`. `empaquetar/construir.py` recompila sólo lo que cambió (2 min en vez de 15). Probado en el equipo de desarrollo, con Apex One activo: instalar, abrir (acceso directo y doble clic) y actualizar encima, sin bloqueos. **Se instala a mano una vez**: las versiones anteriores lanzan el instalador con argumentos que el Python oficial no acepta. Falta confirmarlo en los equipos de Emilio y José | ☑ |
| 3.23 | **Lector «Delporte» (Revit Path Reinforcement) y viñeta por código (2026-11-20.11).** `lectores.py`: las 169 barras del plano de Playa Peñuelas, con la cantidad y el largo de su etiqueta (169 de 169); los otros planos de prueba se leen igual que antes. `planos.vineta_por_codigo`: número (`EST-203`), revisión y título de las láminas que traen el código del archivo como texto. De paso, `Cad._abrir` pasa al modelo un plano ya abierto en una presentación (los de Revit abren en «Layout1» y lo dibujado caía en el papel). Escaneo completo probado en un GStarCAD oculto | ☑ |
| 3.24 | **Pendientes del lector Delporte.** (1) Cantidad directa desde la etiqueta en `cubicar`: hoy el lector arma una distribución de (n − 1) · separación y corre 3 cm las que comparten recorrido para que la cuenta dé la del plano. (2) Figura de las barras con dobleces (salen «105A» por la regla genérica). (3) Las 4 etiquetas de la escalera («Structural Rebar Tags») no se leen. (4) La losa se asigna por cercanía: el plano no trae el contorno de cada losa. **Hecho 2-dic (a91f0f2, 54b524a):** cantidad desde la etiqueta (169 iguales una a una), figura desde los dobleces dibujados, escalera leída (4 barras con duda, «ver plano escalera»); (4) sin cambio. Sin publicar; falta el clic real | ☑ |
| 3.25 | **2026-11-20.12 — viñeta al tomar un plano de otro usuario.** Playa Peñuelas salió «(sin viñeta)» en el equipo de Eugenio aunque el lector nuevo la lee: el plano lo cargó José con la .10 y, al tomarlo, su registro (sin viñeta) pisó la leída en el equipo; al guardar subió «(sin viñeta)» como título. Ahora la viñeta del paquete no reemplaza una mejor leída del mismo archivo (`planos.mejor_vineta`) y a ArmaHub nunca va un aviso de la lista como título (`planos.titulo_leido`). El plano de Peñuelas en ArmaHub conserva «(sin viñeta)» hasta que se vuelva a guardar | ☑ |
| 3.26 | **Planos eliminados en ArmaHub salen de los equipos (2026-11-20.13).** La lista de planos de una obra confirma la obra (`obra_id`); un plano que el equipo tenía en ArmaHub y ya no está lo eliminó un administrador: su DWG pasa a `planos\eliminados` y lo trabajado a `trabajo\respaldo` (nada se borra), salvo que tenga cambios sin guardar o esté abierto. Lo guardado en el mismo minuto de la consulta no cuenta. El 20-nov se borraron en ArmaHub 110 planos de prueba de Los Lilenes (quedan el 301 y el 307, tomados por Eugenio) | ☑ |
| **4** | **Carga de planos por arrastre y ventana de planos** | |
| 4.1 | Soltar DWG sobre la ventana de planos («Arrastra planos aquí» en la lista vacía) y «Agregar planos». 20-nov: zona punteada siempre a la vista («Arrastra aquí los planos DWG / o haz clic para seleccionar»; alta y en verde cuando no hay obra); soltar planos o una carpeta sin obra crea la obra con esos planos (sólo se escribe el nombre) | ☑ |
| 4.2 | Copia a la carpeta propia de la obra (planos/), lectura de número y revisión y registro como siempre; el mismo nombre con otro contenido guarda el anterior y marca «Original modificado» | ☑ |
| 4.3 | Revisiones: vigente y anteriores, sin editar a mano — número y revisión salen de la viñeta; la más nueva es la vigente y las otras quedan «Versión anterior» y no pasan a trabajo (prueba con obra simulada, 19-nov) | ☑ |
| 4.4 | Hojas repetidas: el mismo modelo (huella del dibujo) se marca «Mismo modelo que …» y «Agregar» deja pasar una sola; en «Por elemento» se ve el estado de cada hoja | ☑ |
| 4.5 | Ventana de planos: botones por elemento con contador sobre las dos listas actuales | ☑ |
| 4.6 | Mover planos entre elementos: vista «Por elemento» (un cuadro por elemento; se arrastran de uno a otro) o arrastrando sobre el botón del filtro; salen el desplegable y «Mover a» | ☑ |
| 4.7 | «Nueva obra» elige la obra de la lista de aSa Studio (filtro de texto): no se escribe el nombre ni se asigna carpeta; queda vinculada a su obra de ArmaHub. Soltar planos sin obra abre esa elección y después entran. Salen «Cambiar carpeta» y «Agregar planos» (la zona hace lo mismo); las obras de antes siguen leyendo su carpeta (usuario 20-nov) | ☑ |
| 4.8 | Botón «Asignar elemento»: los planos seleccionados pasan al elemento elegido con un botón (FUND, ELEV, VCIELO, LCIELO, Sin elemento); arrastrar sigue sirviendo (usuario 20-nov: «no sé cómo asignar un plano») | ☑ |
| 4.9 | **Obras sólo de aSa (2026-11-20.6).** «Cargar obra de aSa» (ex «Nueva obra») elige de la lista de aSa; el desplegable muestra las obras de este equipo y las que ya tienen planos en ArmaHub (al elegir una se crea acá). Las obras creadas a mano no se muestran (`planos.obras_validas`). Salen «Obra en ArmaHub», «Abrir carpeta», el «Actualizar» de la lista, la ruta y el texto «Alcance»; «Actualizar versión» con aviso al abrir | ☑ |
| 4.10 | **Planos disponibles = registro de antecedentes:** N°, título, revisión, cuándo y quién lo cargó (`planos.anotar_carga`), estado en ArmaHub («No cargado» · «Cargado vN»). Sin filtro de elemento (el filtro y «Asignar elemento» son de los planos de trabajo). «Eliminar» (a planos/eliminados; confirma si tiene trabajo o está en ArmaHub). Los recién cargados quedan marcados a la vista | ☑ |
| 4.11 | **Carga a ArmaHub de los antecedentes:** al cargar y leer se pregunta «¿Cargar en ArmaHub ahora?»; «Cargar ahora» para los seleccionados; al cerrar ArmaScanner se carga todo lo pendiente (ventana de avance; sin conexión queda pendiente). Un plano sólo cargado entra en etapa «cargado» (`planos_obra.etapa`, mig 172): a la vista de todos, disponible, no en edición; se toma con «Planos en ArmaHub › Descargar». Botones apagados sin selección. El administrador elimina planos desde ArmaHub › Planos (con o sin sus barras) | ☑ |
| 4.12 | **Trazabilidad de revisiones (hecho 2026-11-20.13, mig 173).** Al cargar una revisión nueva de un plano que ya está en la obra (mismo número, revisión más nueva), ArmaScanner pregunta «Reemplaza a la rev. X» o «La complementa» (`piezas.elegir`, `planos.por_relacionar`); lo que complementa deja las dos vigentes. Viaja en el paquete y a ArmaHub (`planos_obra.relacion`, `relacion_de`); en ArmaHub › Planos la tarjeta dice «Reemplaza a…» o «Complementa a…», y las reemplazadas van aparte («Reemplazados»). Falta detectar qué barras cambiaron (3.2) | ☑ |
| **5** | **Elevaciones (respuestas del 19-nov)** | |
| 5.1 | Ciclo del muro desde la planta, editable por piso; fundación con el eje | ☐ |
| 5.2 | MV en 3 etapas, cierre simétrico por defecto; MH 104B | ☐ |
| 5.3 | Trabas 6/m² editable, con descuentos por encuentros y cabezales | ☐ |
| 5.4 | Vanos por la silueta del hormigón (MH en dos paños, MV partida) | ☐ |
| 5.5 | Fachadas: muros separados y nombre por ejes; hojas sin niveles | ☐ |
| 5.6 | Vigas: estribo con varias distribuciones en una barra | ☐ |
| 5.7 | Dibujo en el plano con línea de distribución para validar cantidades; revisión | ☐ |
| 5.8 | Subir plano ELEV a ArmaHub | ☐ |
| **6** | **Colaboración y vista previa** | |
| 6.1 | ArmaHub: planos en línea por obra (tabla `planos_obra` + R2, una copia vigente por plano; mig 169) | ☑ |
| 6.2 | Subir plano también guarda la copia de trabajo y su estado (ciclos, revisión, elemento, bitácora); el PDF va con 6.3 | ☑ |
| 6.3 | **PDF del plano (hecho 22-nov).** Se genera al «Terminar», con el plano abierto en GStarCAD: A0, fondo blanco, calculista en gris, barras y ciclos en color oscuro, texto buscable (3 a 9 s, 0,3 a 2,3 MB medidos el 21-nov). Sube con el plano y se ve en ArmaHub con «Ver plano» (`visor.js`); en el equipo nunca se abre. Falta la prueba del usuario | ☑ |
| 6.4 | ~~Tomar plano y «Soltar»~~ → **planos sin bloqueo (22-nov, mig 174, ArmaScanner 2026-11-22.2 obligatoria):** nadie toma un plano; se sube al «Terminar» (todas las barras validadas); una entrega por plano y, si otro ya lo subió, reemplazo pedido que el autor acepta o rechaza (o un administrador en la web). Fuera tomar/soltar, guardados intermedios, vigilancia cada minuto y papelera al cerrar la app. Arregla además: el archivo bueno que se borraba de R2, el registro de la obra que se podía perder, el 409 al segundo cubicador que carga el mismo DWG, «Cargar ahora» que rebajaba un plano con trabajo, «Eliminar» de la web que no eliminaba. Revisión crítica del flujo: 21-nov | ☑ |
| 6.5 | Aviso de versión más nueva («Hay versión nueva» en la lista, pregunta al abrir) y «Tomar» la trae; ArmaHub rechaza subir una copia vieja | ☑ |
| 6.6 | Respaldo con entrega nueva o a pedido | ☐ |
| 6.7 | Sólo si el PDF no basta: probar conversor gratuito ODA + ezdxf | ☐ |
| 6.8 | Todos los usuarios con licencia ven y toman los planos de todas las obras; Mis obras sin filtro por usuario (usuario 20-nov) | ☑ |
| 6.9 | Prueba real: el 215 de Martín de Solier subido con su paquete (v1), tomado desde otro equipo simulado con su avance (171 barras, 5 aprobadas, 3 ciclos) y soltado (20-nov) | ☑ |
| 6.10 | ~~Prueba del usuario: Emilio instala ArmaScanner, toma el 215 y lo termina~~ → sin «tomar» desde 6.4; la prueba es 6.15 | — |
| 6.11 | Separar «Guardar en ArmaHub» (el plano con su avance, terminado o no, también sin barras) de «Enviar pedido» (las barras entran como carga desde la versión en línea; desde ArmaScanner o desde la plataforma). Sale «Subir a ArmaHub» — hecho 20-nov: `POST /armascanner/planos/guardar` y `/pedido` (mig 171); botón «Enviar pedido» | ☑ |
| 6.12 | «Abrir plano» toma el plano (queda a tu nombre mientras trabajas); no abre uno tomado por otro; si hay versión más nueva la trae antes de abrir (la copia vieja al respaldo) — hecho 20-nov (espera corta: 12 s; sin respuesta se sigue como sin conexión) | ☑ |
| 6.13 | Cerrar el plano = ArmaScanner lo guarda, imprime el PDF, lo cierra en GStarCAD y lo guarda en ArmaHub (sigue a tu nombre). «Soltar» en la lista de planos: guarda antes si hay cambios; cierra en GStarCAD si está abierto — hecho 20-nov salvo el PDF (6.3): guardado automático y sin confirmación al cerrar, en segundo plano; «Liberar» con confirmación | ☑ |
| 6.14 | Sin internet: abrir sólo lo que ya estaba a tu nombre; lo pendiente se guarda en ArmaHub al volver la conexión — hecho 20-nov; además se consulta a ArmaHub cada minuto (lista y plano abierto) y se avisa de inmediato | ☑ |
| 6.15 | Prueba del usuario del modelo sin bloqueo: terminar un plano (PDF en ArmaHub con «Ver plano»), pedir y aceptar un reemplazo entre dos equipos, avisos al abrir. Las pruebas automáticas de la ventana de planos quedaron desactualizadas (`prueba_ciclo_ui`, `prueba_6`, `prueba_respaldo_revisiones`, `prueba_soltar_real`; `prueba_subir` sobra): se rehacen después, a pedido del usuario | ☐ |
| 6.16 | **Revisión de código (hecho 20-nov).** `ventana_planos.py` (1.994 líneas en una función) quedó en una clase `VentanaPlanos` repartida por tema: `planos_ventana`, `planos_obras`, `planos_lista`, `planos_armahub`, `planos_en_armahub`, `planos_acciones`, `planos_comun` (`ventana_planos.py` queda de entrada, 68 líneas, misma `abrir()`); un solo ayudante «hilo + espera» (`piezas.en_hilo`, 9 copias menos); un solo envío multipart en `licencia.py` (3 copias menos, cuerpo idéntico byte a byte); las pruebas al repositorio (`ArmaScanner/pruebas/`, `correr.py`: 12 sin GStarCAD, 6 con GStarCAD propio a mano). De paso: «Cerrando ArmaScanner» ya no queda colgada si algo falla. Quedan: el patrón de hilo repetido 2 veces en `app.py`, y `armascanner.py` de ArmaHub sin revisar (no hay con qué probarlo en este equipo) | ☑ |
| 6.17 | **ArmaScanner en git (20-nov):** repositorio local en `ArmaScanner/` (sin remoto), con `core.autocrlf false` para no tocar los fines de línea de cada archivo; fuera: `construccion/`, `dist/`, `proyectos/`, `entrada/`. Base para la revisión de código 6.16 | ☑ |
| 6.18 | **Pendientes que dejó la revisión crítica (21-nov):** `con_sesion` no avisa si se cancela el inicio de sesión; ruta portal `GET /armascanner/planos` sin obra devuelve todas las obras; SPECS §5.4 antiguo por depurar; columnas `barras`/`aprobadas`/`kg` repiten `resumen`. (Los dos generadores de pedido: resuelto, «Generar pedido» local quitado en 2026-11-22.3). **Cerrado 23-nov:** al cancelar el inicio de sesión se dice «Inicio de sesión cancelado» (2026-11-23.4); `GET /armascanner/planos-linea` exige la obra (749dc45); SPECS §5.4 depurado (97fa398); las columnas `barras`/`aprobadas`/`kg` se quedan mientras haya equipos con versiones que las leen | ☑ |
| 6.19 | **Chat del cubicador, etapa 1 + motor de barras nuevas (publicado 23-nov: ArmaHub 447707e con mig 175; ArmaScanner 2026-11-22.4, no obligatoria).** En la ventana de revisión, botón «Chat»: el cubicador pide en palabras (aprobar, quitar aprobación, observar, quitar observación, excluir, incluir, fabricación de variables, consultar, crear barra); la IA (ArmaHub `POST /armascanner/chat`, modelo elegido en un selector: Sonnet 5.5 por defecto, Opus 5.5, Haiku 5.5 — Fable salió el 23-nov, 28e8d66 y ArmaScanner 2026-11-23.3, usuario: «al chat no lo vamos a dejar acceder a Fable»; tope 150/día) sólo arma el criterio; el programa elige las barras (`revision.seleccionar`), propone, el cubicador aplica o cancela y al aplicar se recalcula (todo o nada). Registro en ArmaHub (mig 175, `/armascanner/chat/resultado`). **Motor de barras** (`crear_barras.py` + `reglas_barras.json`): especificación → reglas de la casa como datos (sólo tocan lo no dicho y avisan; 106A, 103B con gancho NCh 211) → estándar de la ficha → barra pendiente; se ubica con 2 clics y se dibuja con la rutina de las escaneadas. Una barra por propuesta, sólo LOSA (muros, después). Sin probar: la ventana en pantalla, la API real y todo lo de GStarCAD. Pregunta abierta: traslapo de la casa 60φ + 10 cm (6·φmm + 10) | ☑ |
| 6.20 | **Ventana de revisión (hecho 22-nov, ArmaScanner 2026-11-22.3 obligatoria, 0d93ca6).** «Observar» reemplaza a «aprobar con observación»: la observada queda con su nota, sin aprobar, y bloquea «Terminar» (no se sube nada con observadas); se resuelve corrigiéndola y aprobándola, o excluyéndola; «Editar observación» cambia o quita la nota. Indicador «Observadas» en lugar de «Con aviso»; un solo filtro «Mostrar» (Todas · Pendientes · Aprobadas · Observadas · Con duda · Con aviso); «Observaciones (N)» abajo, único botón de la lista (copiar / correo), siempre a la vista. «Terminar» siempre a la vista, apagado mientras falte algo (el clic dice qué); pone al día las tablas del plano antes del PDF. Fuera «Generar pedido» (y «Generar PDF», desde 2026-11-22.2). Se quedan «Ocultar trazos», «Ocultar distribuciones» y «Vista compacta» hasta usarlo en producción. Incluye el arreglo de los clics acumulados (b29729e), los m² al terminar (377072f) y el piso y sector de cada barra (26e6f73) | ☑ |
| 6.21 | **Obras primero en ArmaHub (hecho 23-nov, ArmaHub 91eb7c6 + mig 177; ArmaScanner 2026-11-23.1).** «Agregar obra» en Mis obras (cualquier cubicador) busca en las obras de aSa Studio y la agrega; ArmaScanner muestra sólo las agregadas (las ven todos) y las reconoce solo, sin «Cargar obra de aSa». El administrador «Limpia» una obra (sus planos, archivos y barras en despieces) o la «Elimina» (además sale de Mis obras y de ArmaScanner), escribiendo la palabra. Carga automática de antecedentes («cargado») en pausa: abrir o tener un plano no sube nada; ArmaHub lo recibe al «Terminar» (vuelve cuando se defina la aprobación del cliente). Obras iniciales: Peñuelas (con su 203), Lilenes, Zañartu y Santolaya. Siguiente: protocolo de cubicación por obra (llenarlo antes de trabajar), chat y elevaciones | ☑ |
| 6.22 | **Desarrollo (hecho 23-nov, ArmaHub 9dc3ad6 + mig 178; ArmaScanner 2026-11-23.2).** Si el escaneo no reconoce ninguna barra, ArmaScanner ofrece «Enviar a desarrollo» (plano original + lo que ve cada lector); un plano leído a medias va con «Enviar reporte» › «El plano no se lee bien». Pestaña «Desarrollo» (administrador): casos con estado (Nuevo → En estudio → Resuelto con versión | Descartado), aviso en la campana al administrador al llegar y al cubicador al resolverse; los reportes salieron de Uso. Oficinas de cálculo con el lector que lee sus planos (base de conocimiento). Al abrir ArmaScanner, el administrador ve cuántos casos nuevos hay. El agente los baja con `empaquetar/traer_desarrollo.py` (ficha de administrador). Además: las versiones ≤ 2026-11-20.10 no pueden instalar la nueva solas; sus notas de actualización dicen cómo hacerlo a mano (2713a7a). **Ajuste del mismo día (28e8d66, 5e53fe4):** el caso es el plano (sus envíos son el historial; si vuelve a llegar se reabre) — «es saber que ese plano ya se resolvió»; Desarrollo es sólo de lecturas y sólo para mirar: los estados los cambia el agente (`traer_desarrollo.py --marcar`, `--resolver ID VERSIÓN`, `--descartar ID MOTIVO`) — «esos botones son más para ti… apunta a resolver lecturas, no a resolver bugs»; los reportes de errores vuelven a Uso | ☑ |
| 6.23 | **Chat adosado a la ventana de revisión (decidido 23-nov).** El chat deja de ser una ventana aparte: panel a la derecha dentro de la ventana de revisión, que se muestra y oculta con el botón «Chat» — usuario: «mejor que se adose a la ventana para no tener otra ventana más volando por ahí». Hecho en ArmaScanner 2026-11-23.4 (obligatoria): «Chat» / «Ocultar chat»; sin maximizar, la ventana se ensancha y vuelve a su tamaño al ocultarlo; no se ve en la vista compacta; se va con el panel si éste se rehace. Falta probarlo en uso real | ☑ |
| 6.24 | **Revisión de código del módulo ArmaScanner en ArmaHub (23-nov, ca57312, publicado).** «Terminar» ya no agrega obras: exige la obra en Mis obras (409 «agrégala ahí»; una obra eliminada no vuelve). Desarrollo: el caso es obra + plano. Limpiar/Eliminar obra, todo o nada. Fuera rutas que nadie llama (entrega/eliminar, reemplazo/anular, planos/eliminar con ficha, planos-linea/liberar, enviar-pedido); `tomado_*` y tomar/soltar se quedan para las versiones viejas. Archivos de R2 que no quedan sueltos (reportes, versiones). Chat bajo 120 s. Fechas de licencia y tope del chat en hora de Chile. El pedido se anota sólo si el plano no cambió mientras se importaba. Fuera la etapa «en_trabajo» en el pedido y en la página (no quedaba ninguno) **ArmaScanner (2026-11-23.4, obligatoria):** instalar o actualizar no se interrumpe (la X y Esc no cortan); la ventana del plano no se cierra con un escaneo o un pedido de clics en curso; los JSON de trabajo se escriben de una vez (`planos.escribir_json`: un corte de luz no los rompe); la licencia ya no queda «Validando…»; los errores que se tragaban quedan en el diagnóstico y «Terminar» dice el motivo real; fuera restos de «Generar pedido» y código sin uso; una sola regla para emparejar obras (`planos.misma_obra`). Quedan para después: liberar COM, el límite del PDF, el estado global del escaneo, partir `panel_revision.py`, `cubicar_losas.py` y `armascanner.py`, y el pedido en una sola transacción | ☑ |
| 6.25 | **Lector René Lagos (Plaenge Ópera, hecho 23-nov, ArmaScanner 2026-11-23.5 y .6).** El EST 202 traía el EST 102 entero pegado como bloque (17 mil entidades): la lectura tardaba más de media hora y el escaneo parecía colgado; un bloque de más de 2.000 entidades ya no se abre (60-72 s). Lector nuevo `rene_lagos` (barra = polilínea en `fe`, rótulo «%%C8a17i L=465» a lo largo, distribución = cota con círculo, lados junto a cada tramo, R.L./R.L.D.): 202-I 182 barras / 2.418 kg (180 de 180 rótulos), 202-S 209 barras / 4.690 kg (204 de 209; 5 con duda); viñeta NUMERO/TITULO1/TITULO2/PROYECTO leída. **Respuestas del usuario (23-nov):** alternadas = cada una cuenta la cota completa (hecho, instructivo 3.5.1); R.L. del I se cubican sólo en el S (así está); R.L.D. = puntos por revisar en el plano (propuesto); «+E» = 106A con medidas propuestas como consulta (propuesto); 9 lados = 109A de aSa, sin homologar en ArmaHub ni A Detailer. **Antes:** leer muros del plano de fondo (hoy 105 + 32 barras sin paño), alternadas que comparten cota (instructivo 3.5), R.L. del I = F=F' del S, R.L.D., «+E φ8a17», figuras de dobleces rebatidos y de 9 lados. **Al 2-dic:** R.L.D., trabas, shafts, «+E» y puntos por revisar ya están (instructivo §11); quedan las preguntas de «Pendiente de definir» del instructivo. **Respuestas del usuario (2-dic), a pasar al instructivo:** (a) R.L.D. con vano < 90: «depende del plano y el proyecto» → se propone igual donde el plano marca R.L.D., con duda; (b) «+4T Ø8a30» = trabas cada 30, figura 103A (confirmado); (c) shaft mayor que el típico: buscar la regla en el mismo plano; si no hay, punto por revisar; (d) VAR empalmadas sin borde (Ópera 202-I): parejas, con el largo de la más larga del conjunto y consulta para que el cubicador ingrese el borde variable; (e) 9 lados / 109A: mostrarle la barra al usuario en el plano antes de decidir. Idea anotada: pedirle al chat «R.L.D. en toda la planta» (hoy crea una barra por pedido). **Hecho 2-dic (570d7a5):** (a)-(d) aplicadas; shafts mayores: el plano no trae regla (8 puntos por revisar); barras sin paño 137 → 14; alternadas y R.L. del I resueltos; 109A = 3 barras del 202-I (5AC0D, 5AC21, 5ACB8). Quedan: dobleces rebatidos (¿105A como aSa?), 5AB02/5AB1A con regla (d), escalera de Peñuelas en este plano o no. Sin publicar | ▶ |
| 6.26 | **Calidad del código (23-nov).** Estándar en PROTOCOLO_GENERAL_REP §10 (ISO/IEC 25010, ISO/IEC 5055, McCabe ≤ 10 de NIST SP 500-235; lógica separada de pantalla, CAD y BD) — usuario: «antes de escribir reglas, confírmame que es lo correcto… me parece excelente la investigación». Medidor `empaquetar/calidad.py` con base: `construir.py` no construye si empeora. Hecho: ventana de revisión partida en `interfaz/revision_*.py` + `ficha.py` + `lista_barras.py` (arnés diferencial 0 diferencias en 121 pasos; 2026-11-23.7), `revision.py` dentro del límite: 151 → 130 funciones sobre el límite. Motor de lectura partido (`cubicar_losas.py` → `cad.py`, `cubicacion.py`, `catalogo.py`, `largo_variable.py`, `dibujo.py`, `tablas.py`…; `cubicar` 114 → ≤ 10) y COM en un solo lugar (`cad.con_com`): arnés sin GStarCAD 0 diferencias en 6.216 barras y escaneo real de Ópera con pedido idéntico (2026-11-23.8). Calidad: 151 → 108 funciones sobre el límite, código muerto 3 → 0. Lo de ArmaHub se trabaja desde su chat (prompt entregado) | ☑ |
| 6.27 | **Calidad del código de ArmaHub (23-nov).** Por bloques, uno a la vez, mismo comportamiento y mismas pruebas antes y después, push una vez verificado (usuario: «hazlo por partes para que no nos volvamos locos»; «siempre sube los commits cuando estemos ok… lo importante es que estemos seguros de que no introduciremos errores»). **0 · Medidor ☑:** `scripts/calidad/calidad.py` (McCabe Python + regla `complexity` de ESLint 10.15.0 para JS, pyflakes, duplicados, capas = traer de un módulo de rutas algo que no es dependencia de `Depends`, o fastapi fuera de un módulo de rutas); una función que sólo se muda de archivo no cuenta como nueva. Base (HEAD): 580 funciones sobre el límite (161 Python, 419 JS), muerto 28, duplicados 0, capas 76. Gancho `scripts/hooks/pre-push` (`git config core.hooksPath scripts/hooks`): mide el commit que se sube y no deja publicar si empeora. **1 · ArmaScanner ☑ (23-nov):** `armascanner.py` → paquete `armascanner/` (rutas: obras, planos, reemplazos, pedido, desarrollo, versiones, uso; sin rutas: acceso, comun, datos, reglas, kpis) y `index.js` → un archivo por pestaña (comun, obras, obra, planos, asa, instalar, licencias, uso, desarrollo, versiones, index); todas sus funciones y las del chat con complejidad ≤ 10. Mismo comportamiento: pruebas iguales (169 + 55 + 18), tabla de rutas y OpenAPI idénticos, las funciones puras iguales a las de antes en 35.000 casos al azar, el chat en 34 casos de error de la API, y la caluga en un banco headless de 103 pasos con el mismo HTML y las mismas llamadas. Pendientes de la revisión: b (respaldos del Ø y del kg por piso: no quedaba ningún plano viejo) y d (ramas sin uso de _recalcular, «base», «en_trabajo») hechos; a (el pedido en una sola transacción) pasa al bloque 4, porque pide partir `import_armadetailer` (complejidad 159); c (DROP de `tomado_*` y de la columna `base`) espera que nadie use la 2026-11-20.x (el 23-nov aún entró una 20.6). Base nueva: 545 sobre el límite (134 Python, 411 JS), capas 75 · **2 · Modelador**, en tres partes: **2.1 · figura_puntos.js ☑ (24-nov):** sus 24 funciones sobre el límite (la peor, 37) quedan en ≤ 10, y lo repetido en un solo lugar (giro con signo de un tramo, lado longitudinal y su marco, reserva φ/2 de los codos). Mismo comportamiento: las 69 pruebas JS con la misma salida, y 56.517 llamadas reales grabadas en las pruebas + variantes al azar + barrido por figura, comparadas con la versión anterior con el catálogo de pruebas, el real de producción (67 figuras con geometría) y figuras inventadas: 2,9 millones de casos iguales. Base nueva: 521 (134 Python, 387 JS) · **2.2 · reglas.js ☑ (30-nov):** sus 44 funciones sobre el límite (la peor, distribuidorArreglo con 73; normalizarComponente 64, _dimsEfectivas 60, distribuidorLayered 58, _baseDeComponente 55) quedan en ≤ 10, sin partir el archivo; layered y arreglo comparten un solo camino para el 'auto' de la capa k, el anidado y la comprobación del anillo, y _bboxPuntos/_bboxLista la misma caja. Mismo comportamiento: las 74 pruebas JS y test_asistente_backend.py con la misma salida, y 769.395 casos iguales a la versión anterior (26.189 llamadas reales grabadas en las pruebas + variantes al azar, con el catálogo de pruebas, el real y el real con figuras inventadas, más 219.426 casos sintéticos), comparando también lo que el motor publica sin enumerar (_dims, _pose, _migracion…); mismo tiempo de motor. Base nueva: 477 (134 Python, 343 JS) · **2.3 · template_editor.js + render2d.js ☑ (30-nov):** sus 98 + 9 funciones sobre el límite (las peores: el mousedown de las vistas 2D con 59, _dibujarCotasLados 55, _dimRow 50, _iniciarDragMarco 44, _compDesdeClick 43, el keydown 42; en render2d trazos 32 y plan 30) quedan en ≤ 10, sin partir los archivos (funciones chicas con nombre junto a la que sirven). Mismo comportamiento: las 74 pruebas JS y las Python del modelador con la misma salida; el editor viejo contra el nuevo corriendo el mismo guion al azar sobre jsdom + three r160 (abrir templates y despieces, gestos de ratón en las vistas 2D y el 3D, botones, campos, teclado, guardar, cargar al despiece, gestor de templates), comparando tras cada paso el DOM entero con las propiedades propias de cada nodo y sus listeners, el estado completo del editor con lo no enumerable, la escena 3D, los lienzos, la consola, la red y el localStorage: 70 corridas de 300-400 pasos iguales, más llamadas directas a 77 funciones internas con sus argumentos reales y variantes (y mutaciones de control cazadas por el comparador); render2d igual a la versión anterior en 1.591 llamadas grabadas + variantes (más de 40.000 casos). Base nueva: 370 (134 Python, 236 JS) · **3 · Auditorías y reclamos ☑ (30-nov):** las 156 funciones sobre el límite de sus módulos quedan en ≤ 10, sin partir archivos: `reclamos.py` 16 (la peor, `actualizar_reclamo` con 165, la mayor de todo el repo, ahora pasos nombrados y un acumulador de cambios; `get_reclamo_optimizado` 38, `crear_reclamo` 28), `auditorias.py` 32 (`detalle` 65, `lote_items` 43, `tejas_informe` 35, `cobertura` 32), `chequeos_api.py` 8, `chequeos.py` y `chequeos_elementos.py` 7, el JS de Reclamos 44 (`_applyReclamoDetailPermissions` 84, `guardarEdicionReclamo` 33) y el de Auditorías 49 (`pintarResumen` 49, `pintarDetalle` 36, `fila` de hoja_barras 33); `deep_audit.py` y `control_auditorias.py` no tenían ninguna. Mismo comportamiento: Python comparado contra el commit anterior con una base falsa (cada SQL con sus parámetros, respuesta o error HTTP, avisos, audit, correo, R2; ~140.000 casos iguales con cobertura total de las funciones viejas y mutaciones cazadas; el PDF de reclamos byte a byte); JS con el código real sobre jsdom (reloj, azar, red y diálogos deterministas; DOM completo con listeners, variables de módulo también no enumerables, consola, red, localStorage), reclamos 42 funciones × 8 semillas × 60 ensayos y auditorías 600 escenarios de 50 pasos + 140 funciones internas llamadas directo, con mutaciones cazadas; la batería completa con los mismos códigos de salida y la misma salida que antes (cuatro pruebas Python no corren sin `.env` y `test_control_auditorias` tiene un XX previo del router `/api/v1`: igual antes y después). Cuatro pruebas de texto (`test_reclamos_fin_analisis`, `test_auditorias`, `test_chequeos`) se ajustaron sólo de ubicación del literal. Base nueva: 214 (71 Python, 143 JS), muerto 28, duplicados 0, capas 75 (el resto es del bloque 4). Lo anotado sin arreglar, resuelto ☑ (30-nov, 10 puntos): (1) `_avisar_auditoria_nueva` sin la `cab` que no se usaba; (2) `_es_vieja` (de `detalle_revision`) sin el `except ValueError` inalcanzable: `visto_primero` es siempre un isoformat de la base; (3) `mis_items` con una sola `cc_nuevo`: era la MISMA columna pedida dos veces, así que se quitó la repetida del SELECT y la clave queda con su valor y en su lugar; (4) los tres avisos «muerto» de `reclamos.py` (más el f-string sin marcadores de la cobertura de auditorías); (5) el UPDATE de `actualizar_reclamo` recorre `CAMPOS_ISHIKAWA` como tupla, en orden fijo (el SQL ya no depende de la semilla de hash); (6) `_Cambios` guarda pares columna/valores y `_proteger_causa_sin_reemplazo` saca la columna con sus valores (`quitar`), no por índice; (7) `senales` y `mios` arman la fila con la misma `_fila_senal` y las mismas columnas `_COLS_SENAL`; (8) la figura de la revisión de barras lee el código con la misma función que la auditoría (`global.audLeerCodigoAsa`); (9) `_ReclamoPDF` usa `_codigo_de_calidad`; (10) decisión del usuario: la auditoría valida siempre contra aSa, la fuente oficial («ahí queda lo que se fabricará»): fuera la rama de obras de ArmaHub de `crear`, su sorteo (`_sortear`), la vista previa `/auditorias/muestra` y el alcance sector/piso/ciclo del formulario; regla en SPECS §13A. Mismo comportamiento en 1-9: base falsa contra el commit anterior, reclamos 51.520 casos iguales (los 405 de `actualizar_reclamo` que difieren son sólo el orden de las `x = NULL` de Ishikawa, que ahora es fijo: con otra semilla de hash el SQL nuevo sale igual), auditorías y chequeos 44 escenarios iguales, `mis_items` 3.000 casos iguales con el orden de las claves; JS de Auditorías sobre jsdom, 600 escenarios de 50 pasos; la batería con los mismos resultados (tres pruebas de texto pasaron a probar el comportamiento: `cubico` de la señal, la lectura por código y el fin del sorteo de ArmaHub). Muerto 28 → 21. Anotado sin arreglar: el 403 de `actualizar_reclamo` por campos bloqueados los nombra desde un `set` (`enviados & REGISTRO_FIELDS`), así que el orden del texto varía con la semilla de hash (inofensivo; el SQL ya no) · **4 · Resto ☑ (30-nov):** en 7 partes paralelas, cada una con su comparador viejo contra nuevo (Python con base falsa: SQL+parámetros, respuesta, audit, R2, correo; JS sobre jsdom con DOM, listeners y estado), mutaciones de control cazadas y la batería con los mismos códigos de salida: importación (`import_armadetailer` 159 → ≤ 10, el filtro `_ORIGEN_CSV` intacto en todos los DELETE; `importAllFiles` 65; 10.023 casos), barras y Bar Manager (28 funciones, `_editar_barra_impl` 56), asistente y Modelador (35, `_normalizar_ficha` 52), cubicación JS (48, Despiece 30), catálogo y diseñador (40), resto Python (19: lotes, programación, export a aSa con el Excel comparado celda a celda, asa_sync, pedidos, licencias, constructoras, /health) y resto JS (37: shell, compartidos, programación, clientes, admin, portal, notificaciones). **Base nueva: 0 funciones sobre el límite**, muerto 16, duplicados 0, capas 74. Bugs que vio y ya se arreglaron (30-nov): «Editar» de la ficha de una obra no abría (3719198e); el chat del asistente decía «no se pudo conectar» ante un timeout y nunca mostraba el aviso de respuesta cortada (90be5e08); los avisos del reloj de aSa en Programación nunca se veían (5e35c86b). Anotados sin arreglar: errores tragados en silencio (`marcar_sector_modificado` en editar barra y eliminar instancia, `lotes._factor_peso`, `asa._pedir`); export a aSa con datos legados no textuales revienta y PesoKg vacío sale «» (→ programa maestro T4, barra sin peso); `procesar_pedido` con peso_unitario 0 deja None; tipo de cliente inválido ignorado sin 422; `figura_asa._vectores` con ShapeDims no-diccionario; CSV con más columnas que la cabecera en la primera fila da 500 sin mensaje; ramas muertas (`dec1` del export, rama `externo` de alertas en landing, `_x_de_capa`); 8 avisos «muerto» de imports en barras.py. Pendiente a del bloque 1 (el pedido en una sola transacción) sigue abierto. | ☑ |
| 6.28 | **Revisión con diseño limpio (24 y 25-nov, ArmaScanner 2026-11-24.5 → 2026-11-25.9).** En 8 pasos: tres indicadores, grupo «En el plano», filtros de la lista, pie y menú «Más», ficha (la forma primero, Ø y cantidad sobre el dibujo, panel Distribución), leyenda de teclas y mensajes de una línea, controles propios. La barra elegida en naranja con la letra y la medida de cada lado; Alt = recorridos; chat con ícono de IA, adosado a la ventana, que también aprueba barras | ☑ |
| 6.29 | **Ciclos (25-nov, 2026-11-25.2 y .3).** Mínimo un ciclo; «Editar ciclos» desde la revisión (obliga a volver a escanear; nada se borra hasta escanear); ángulos editables en la ficha | ☑ |
| 6.30 | **Exportar cubicación y pedido por ciclo (25 al 27-nov; ArmaScanner 2026-11-25.10 y 2026-11-27.2; ArmaHub 77ad30b + fc9d3fb, mig 183).** Un solo botón «Exportar cubicación»: el plano completo o sus ciclos (un ciclo, cuando todas sus barras están revisadas); ArmaHub reemplaza el pedido de ese ciclo. Candado en la lista para el plano exportado (no se vuelve a escanear por error) y barra aprobada en sólo lectura | ☑ |
| 6.31 | **Ventana de planos (25-nov, 2026-11-25.11).** Abre con la lista de obras (filtro de texto, sin desplegable); planos recién agregados en verde suave; viñetas leídas en vivo; RVC: número de lámina | ☑ |
| 6.32 | **Barras a mano (26 y 27-nov, 2026-11-26.1 → 2026-11-27.4).** «+ Barra» crea una barra recta al final de la lista, sin ubicar (no se exporta); «Ubicar» pide la barra y su distribución en la misma acción (Enter = puntual); «+ Otra losa…», «⇄ Invertir», pasar de largo fijo a variable y de vuelta (Límite). Usuario 27-nov (Emilio no encontraba cómo agregar una barra): «que cree una barra recta por defecto al final del listado para que el usuario la ingrese» | ☑ |
| 6.33 | **Lectores (24 al 27-nov).** Los Lilenes: desglose «(220+30)» y rótulos sueltos; Martín de Solier: cuantía de Revit por cercanía y refuerzos S-RBAR barra a barra (2026-11-27.1); René Lagos: barras variables medidas con los bordes (2026-11-24.1) | ☑ |
| 6.34 | **Conexión a GStarCAD (27-nov, 2026-11-27.3).** Un equipo con dos versiones de GStarCAD instaladas (EURO San Pablo) no conectaba: ahora usa la abierta; si no conecta, aviso con la causa y «Enviar reporte» de un clic | ☑ |
| 6.35 | **Textos de cada barra y novedades (27-nov, 2026-11-27.4).** Cada lector anota lo que usó cada barra: con «Solo esta losa» el texto sigue a su barra (Ópera 202-I: textos de la losa 103 que caían dentro de la 100). Al instalar una versión nueva se muestra una lista corta de mejoras | ☑ |
| 6.36 | **2-dic, ArmaScanner 2026-12-02.1.** Alt derecho mantenido: esconde todo lo que ArmaScanner ya etiquetó y quedan a la vista los textos sin barra (el cuelgue que lo tenía apagado venía de la prueba, no de la tecla; soltar ahora espera a GStarCAD y no escribe en medio de un comando); selector «Puntual \| Repartida \| Variable» con palabras; repartida sin distribución: «Ingresar» resaltado y aprobar la pide en el plano; plantas de fundaciones de SCAD (caso Desarrollo #5, RVC 2018-032-SA-V2-09-M3: 0 → 406 barras, resuelto); pruebas automáticas al día (21 de 21, sin ventanas a la vista; destaparon «Descargar» caído en «Planos en ArmaHub») | ☑ |
| 6.37 | **Pendiente.** Ópera 202-I: dos textos sin barra («600», «(50)»): ¿barras que faltan? | ☐ |
| 6.38 | **«Solo aprobadas» (2-dic, ArmaScanner 2026-12-02.2).** Casilla en «En el plano»: de ArmaScanner se ven sólo las barras aprobadas y la elegida; cada barra aparece al aprobarla (con «Solo esta losa», sólo las de esa losa). El PDF, exportar y cerrar, siempre con todas a la vista. Usuario: «así el cubicador va "agregando" las barras al dibujo en el proceso de revisión». Va con los lectores Delporte (cantidad desde la etiqueta) y René Lagos (respuestas del 2-dic) | ☑ |
| **7** | **Caluga Obras** | |
| 7.1 | ~~Caluga Obras: lista de obras con filtro; nace con dos pestañas, Planos y Protocolo~~ → reemplazada por «Mis obras» de la caluga ArmaScanner (7.6, decisión 22-nov); el protocolo se abre desde la ventana de la obra | — |
| 7.2 | ~~Resumen con KPIs~~ → en Mis obras (7.6) | — |
| 7.3 | Pedidos (cargas con su origen), en la ventana de la obra de Mis obras | ☐ |
| 7.4 | Planos: avance por plano (estado, barras, aprobadas, kg, versión, quién lo tiene, última actividad), PDF en modal, «Soltar» (administrador), «Enviar pedido» — hecho 20-nov como pestaña «Planos» de la caluga ArmaScanner (sin PDF todavía); pasa a Obras con 7.1 | ☑ |
| 7.5 | **Planos de ArmaHub por obra, en tarjetas (hecho 20-nov, 3d376ee).** Sin obra elegida, una tarjeta por obra (planos, en trabajo, en edición, con consulta, avance, kg); elegida, sus planos en tarjetas pequeñas, «En trabajo» y «Cargados», con filtro de elemento, «Buscar plano», acciones visibles cuando aplican y el detalle al pasar el mouse (SPECS §13). Revisado con datos de ejemplo en el navegador; falta verlo con los datos reales | ☑ |
| 7.6 | **Mis obras (hecho 22-nov, ff0510c).** La pestaña «Mis obras» de la caluga ArmaScanner es el listado de obras del cubicador (sólo cubicadores; los clientes tendrán su sección propia) con KPIs (kg, m² de losa, kg/m², PPI = kg/ítems, Ø prom = Σφ·kg/Σkg); cada obra abre una ventana con Planos (Ver PDF, Descargar DWG, Ver barras, reemplazos, Enviar pedido), aSa (por plano: % de sus kg con CC y sus CC; cruce por sector+piso+ciclo leídos de la descripción de la CC; el cruce exacto queda para después), Protocolo (de cubicación, por hacer) y Terreno (llegada del camión, protocolo de lo instalado, certificados; por hacer). Fuera la pestaña Planos | ☑ |
| 7.7 | **Por piso (hecho 22-nov, ddff068 + c208a54).** Cada barra cuenta en el piso de su etiqueta (losa, vigas y elevación en columnas separadas); fundaciones aparte; kg/m² del piso = kg del piso / m² de losa del piso, sólo donde hay m²; el de la obra, con los pisos que tienen m². ArmaScanner manda piso y sector de cada barra y los m² al terminar (desde 2026-11-22.3). «Ver PDF» siempre a la vista en la ventana de la obra, apagado sin PDF (f4fea17) | ☑ |
| 7.8 | **Caluga Obras propia (3-dic; rehecha 4-dic, SPECS §5).** Obras (suministro: C&D, y secciones de pre-armado y mallas) y Proyectos (detallamiento/BIM, futura) son calugas distintas. El 3-dic Mis obras se mudó de ArmaScanner a Obras por error; el 4-dic volvió a ArmaScanner tal como estaba y sin protocolo. Obras = buscador + «Agregar obra» desde aSa (mig 191 `obras_registro`, la obra es el trabajo de aSa) con el estado global por obra en toneladas: ArmaScanner · A Detailer · Despieces · Despieces 3D · Solo aSa · Total en aSa · Barras (gemelo B, aparte) · Protocolo; ficha con Resumen y Protocolo; pestaña Plantilla sólo administración. La rama `protocolo` del 22-nov se rescató por piezas (JSON del Excel, 28 croquis, mig 176, lógica en protocolo.py y rutas en protocolo_api.py, tests) | ☑ |
| 7.9 | **Obras en bloques y producción en aSa (4-dic, 5d6f8c7f).** Lista: Cubicación · aSa · Protocolo · Producción en aSa con los estados de aSa tal cual (Open · Processed · Shipped · Incomplete sólo si alguna obra lo tiene), título por bloque y línea entre bloques; KPI Shipped. Ficha en 4 tarjetas: Obra, Cubicación, Producción (próxima entrega y último despacho, con el gemelo «- BARRAS») y Gestión (protocolo). Sin kg/m² hasta que ArmaScanner sea la única forma de trabajo. Revisadas las columnas con datos reales: cuadran (lo de ArmaHub = lo exportado a aSa) | ☑ |
| 7.10 | **ArmaHub con versiones fijas (6-dic, 8ef651de).** El 4-dic una pieza nueva de FastAPI (opentelemetry-api 1.46.0) tumbó todas las páginas al publicar; arreglado en 3eae6cc2. requirements.txt fija ahora las 48 versiones con que corre producción; para subir una, probar en un entorno limpio antes | ☑ |
| **8** | **Protocolo** | |
| 8.1 | Plantilla de la empresa, editable por el administrador: secciones, criterios, tipo de respuesta, opciones con croquis (los 28 del Excel «Protocolo 2025», ya extraídos), sin valores fijos en el código. **Hecho 3-dic:** pestaña Plantilla de Obras, versiones borrador · vigente · anterior, «Cargar plantilla inicial» (la hace el administrador con el botón: la base de producción todavía no tiene plantilla). 7-dic: se llama «Protocolo de cubicación (base)», en la pestaña Protocolos, con figura del Catálogo Armacero opcional por criterio y opción | ☑ |
| 8.2 | Protocolo por obra: lo que el sistema ya sabe se muestra y no se pide (obra y cliente de aSa; pisos, ciclos y fechas del programa); lo demás editable; versiones; estados borrador · revisado con el cliente · cerrado. **Hecho 3-dic:** pestaña Protocolo de la ficha de la obra (caluga Obras, 4-dic); lo edita cualquier interno; guardado no destructivo; bitácora en audit. **Por revisar con el usuario (4-dic: «no quedó bien lo que se implementó»)**. **Rehecho 7-dic (c30fb8ae):** pestaña Protocolos (sólo obras con protocolo, «Agregar protocolo», «Llenar protocolo» desde Obras), formato Cursos con «Datos de la obra» primero, croquis legibles y figuras (SPECS §5) | ▶ |
| 8.3 | Modo reunión (pantalla limpia para compartir con el cliente) y cierre. **Hecho 7-dic:** pantalla completa, una sección, letra grande; el cierre ya estaba (estados) | ☑ |
| 8.4 | PDF (fpdf2) y envío por correo; después, acceso del cliente sólo lectura. **PDF y correo con registro de envíos hechos 7-dic (mig 193)**; falta el acceso del cliente | ▶ |
| 8.5 | ArmaScanner lee los criterios de la obra | ☐ |
| 8.6 | **Detalle de armadura (9-dic, SPECS §5.3).** Componente común que dibuja hormigón y barras con el motor del Modelador y deja elegir la figura de cada barra (soluciones sugeridas o «Especial»). Reemplaza los croquis «Tipo 1-4» de Muros por 6 casos mínimos obligatorios; criterios obligatorios que bloquean «revisado» y «cerrado». **Bloque A hecho (599e7761):** componente, casos MH 1-3, elección, obligatorios y base v2 en borrador (mig 194; la publica un administrador). **Bloque B hecho (cdefd0b0):** trabas y soportes dibujados fila por fila (mig 195, columnas con `lados`), PDF con las láminas vectoriales de la pantalla (POST …/pdf, revisadas en protocolo_laminas.py); casos MV como están (una lámina con arriba y abajo). Por confirmar: sugeridos de cada caso, traba 103B y soporte 105A | ☑ |
| **9** | **Programa en la obra** | |
| 9.1 | Pestaña Programa (tareas_programacion de la obra) | ☐ |
| 9.2 | Subir plano marca la tarea como cubicada | ☐ |
| **10** | **Cliente** | |
| 10.1 | Dominio de ArmaHub pagado y correo propio (usuario) — armahub.cl y notificaciones@armahub.cl operativos 30-nov; falta que TI de Armacero deje pasar el correo | ☑ |
| 10.2 | Validación del cliente por enlace | ☐ |
| 10.3 | Revisión de seguridad antes del primer cliente | ☐ |
| 10.4 | Pestaña Terreno (protocolo de entrega) → App | ☐ |

### 8.14 Otros frentes y cursos (2-dic)

Se pega junto con §8.13 al pedir «avance». Un chat por frente (PROTOCOLO_GENERAL_REP §11):
☐ por hacer · ▶ en curso · ☑ hecho.

| # | Frente | Quién | Estado |
|---|---|---|---|
| A | Seguridad, parte del usuario: Supabase Pro (respaldos), doble factor en GitHub/Render/Supabase/Cloudflare/NIC, cuentas UptimeRobot y Sentry | Usuario (guiado) | ☐ |
| B | Seguridad, parte de Claude: fijar versiones de librerías (con las de producción) + pip-audit; política de contenido (CSP) | Claude | ☐ |
| C | Ley 21.719 (tarea C.5): DPA de los 5 proveedores, política de privacidad, procedimiento de filtraciones | Ambos | ☐ |
| D | Correo: respuesta de TI (Cisco / subdominio) y revisión del protocolo de mailing | TI → ambos | ☐ |
| E | Barra sin peso: bloquearla en todas las entradas (T4) | Claude | ☐ |
| F | Deep Audit: elegir las reglas C1 | Usuario | ☐ |
| G | Bugs anotados en 6.27 + guardar el pedido en una sola transacción | Claude | ☐ |
| H | Design System: KPIs y paletas (pasos 6 y 7) | Claude | ☐ |
| I | Presentación: correcciones del usuario + versiones ejecutiva y directiva | Ambos | ☐ |
| J | Palena (Belfi): pedir programa, proyecto definitivo, TDR y si usan ACC | Usuario | ☐ |
| L | Caluga Proyectos (SPECS §19): modelo IFC + visor + punchlist BCF + complemento de Revit «Publicar en ArmaHub»; primer caso Palena. Después de Obras/Protocolo | Claude | ☐ |
| L | Revisión de accesos: qué ve hoy cada usuario (rol + áreas) en cada caluga y cómo debería ser | Ambos | ☐ |

| # | Cursos (SPECS §17) | Estado |
|---|---|---|
| K1 | Pantalla Cursos, evaluaciones y seguimiento sólo admin | ☑ |
| K2 | Fundamentos de BIM para hormigón armado (9 unidades, 35 láminas, 69 preguntas) | ☑ |
| K3 | Prueba del usuario del curso BIM y correcciones | ☐ |
| K4 | Curso «Fundamentos de puentes» | ☐ |
| K5 | Curso «Cálculo, cubicación y especificaciones técnicas» | ☐ |
| K6 | Curso «Armaduras: de la norma a la planilla» | ☐ |
| K7 | Curso «La obra pública en Chile» | ☐ |
| K8 | Curso «Revit para armaduras» | ☐ |
| K9 | Decidir si el estándar de cursos (§17.1) se vuelve skill | ☐ |

| # | Programa C&D (SPECS §18) | Estado |
|---|---|---|
| P1 | Versión 1: Programa, Cambios, Pedidos, Capacidad y Reportes desde los espejos de aSa | ☑ |
| P2 | Traer el historial «+ 10 días» y los días especiales de diciembre desde la planilla | ☑ |
| P3 | Reunión con Planificación (2-dic): capacidad diaria de la planta con validación | ☑ |
| P4 | Capacidad rehecha: tabla día × diámetro (7 grupos, t), pegar desde Excel, validar (§18.5) | ☑ |
| P7 | Pestaña de trabajo: capacidad contra lo programado y elegir el CC a programar (por diseñar) | ☐ |
| P8 | Margen de seguridad en toneladas | ☐ |
| P9 | Guardar el catálogo completo de endpoints de aSa en docs/asa_campos.md (pedirlo al usuario) | ☐ |
| P5 | Aviso por correo al cubicador en «Revisar» (espera filtro de correo, fila D) | ☐ |
| P6 | Programado vs fabricado: pedir a aSa el servicio de producción | ☐ |

---

## FASE 9 — Cubicación: consolidar y conectar con Obra

Objetivo: conectar Cubicación (ya funcional) al programa y expediente de obra.

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 9.1 | Confirmar selector de obra como fuente única de destino (ya implementado, validar) | ☐ | YO |
| 9.2 | Conectar carga Detailer con tarea de programa de obra (cumplimiento auto F8) | ☐ | YO |
| 9.3 | Trazabilidad entre carga, plano, pedido, reclamo y exportación | ☐ | YO |
| 9.4 | Bar Manager con trazabilidad de plano/versión (de F7) | ☐ | YO |
| 9.5 | Revisar permisos cubicador/cliente/admin por obra | ☐ | YO |
| 9.6 | Smoke test: obra → carga CSV → cumplimiento auto en programa → Bar Manager → pedido → exportación | ☐ | TÚ+YO |

**Criterio de salida:** una carga CSV actualiza automáticamente el avance en el Programa de Obra.

---

## FASE 10 — Administración del Sistema

> Movida post-F8 (2026-06-10): el pool de requisitos de Admin se aclara una vez que las calugas
> de obra están construidas. Aquí se consolida, no se diseña en el aire.

Objetivo: consolidar la base administrativa con el conocimiento real de las calugas ya construidas.

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 10.1 | Consolidar gestión de usuarios y roles (incluye roles nuevos surgidos de F6–F9) | ☐ | YO |
| 10.2 | Implementar editor central de obras/clientes/constructoras con flujo hermético (definido en F6.7) | ☐ | YO |
| 10.3 | Cerrar creación "al vuelo" de obras desde reclamos/import CSV | ☐ | YO |
| 10.4 | Actualizar matriz de permisos completa (post-F9, cuando todas las calugas existen) | ☐ | TÚ+YO |
| 10.5 | Implementar vista de matriz de permisos en Admin | ☐ | YO |
| 10.6 | Auditoría global: ajustar contrato de audit_log a todas las calugas | ☐ | YO |
| 10.7 | Gestión de parámetros del sistema y plantillas (correos, certificados) | ☐ | YO |
| 10.8 | Armonización transversal (4.X): estados, permisos, modelo de docs entre calugas | ☐ | TÚ+YO |
| 10.9 | Smoke test Admin: crear usuario → asignar obra → verificar permisos por caluga | ☐ | TÚ+YO |

**Criterio de salida:** Admin refleja el estado real del sistema completo.

---

## FASE 11 — CRM + Inteligencia Comercial

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 11.1 | Definir diferencia entre cliente, constructora, contacto, empresa y obra (post-F9, con contexto real) | ☐ | TÚ+YO |
| 11.2 | Revisar tabla `constructoras` y decidir migración a modelo CRM | ☐ | YO |
| 11.3 | Crear modelo cuentas/clientes, contactos, leads/oportunidades, seguimientos | ☐ | YO |
| 11.4 | Crear caluga CRM en registry con tabs | ☐ | YO |
| 11.5 | Permisos comerciales por rol | ☐ | TÚ+YO |
| 11.6 | Smoke test: cliente → contacto → oportunidad → seguimiento → obra vinculada | ☐ | TÚ+YO |

---

## FASE 12 — Procedimientos y Capacitación

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 12.1 | Definir tipos de procedimiento, versionado, vigencia y matriz cargo/procedimiento | ☐ | TÚ+YO |
| 12.2 | Crear tablas de procedimientos/versiones/aprobaciones y capacitaciones/evaluaciones | ☐ | YO |
| 12.3 | Crear caluga con biblioteca documental (búsqueda/filtros) | ☐ | YO |
| 12.4 | Vista de matriz de cumplimiento + flujo de evaluación simple | ☐ | YO |
| 12.5 | Smoke test: subir procedimiento → aprobar versión → asignar cargo → evaluar usuario | ☐ | TÚ+YO |

---

## FASE 13 — App Terreno

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 13.1 | Definir casos iniciales: checklist, fotos, observaciones, firma, protocolo PDF | ☐ | TÚ+YO |
| 13.2 | Decidir offline en v1 o futuro | ☐ | TÚ+YO |
| 13.3 | Autenticación de app y permisos por obra | ☐ | YO |
| 13.4 | Endpoints API: obras asignadas, checklist, evidencias (fotos a R2) | ☐ | YO |
| 13.5 | Generación de protocolo PDF desde datos de terreno | ☐ | YO |
| 13.6 | Decidir tecnología app (PWA, React Native/Expo) + prototipo mínimo | ☐ | TÚ+YO |
| 13.7 | Smoke test: usuario terreno → checklist → fotos → firma → protocolo PDF en obra | ☐ | TÚ+YO |

---

## FASE 14 — Automatizaciones, reportes e IA opcional

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 14.1 | Definir cola de trabajos (emails masivos, PDFs pesados, previews, reportes, IA) | ☐ | YO |
| 14.2 | Worker de correos / reportes pesados | ☐ | YO |
| 14.3 | **Worker de preview DWG** (Autodesk APS u ODA) — condicionado a costo | ☐ | TÚ+YO |
| 14.4 | Definir e implementar casos de IA solo si aprobados y medibles | ☐ | TÚ+YO |
| 14.5 | Dashboards por jefatura, cliente, calidad, ventas | ☐ | TÚ+YO |
| 14.6 | Monitoreo de workers y fallos | ☐ | YO |

---

## FASE 15 — Seguridad, performance y cierre de versión

| N° | Descripción | Realizado | Quién |
|----|-------------|-----------|-------|
| 15.1 | Política de contraseñas, MFA/SSO futuro y sesiones | ☐ | TÚ+YO |
| 15.2 | Auditoría de seguridad formal: OWASP Top 10 en endpoints críticos | ☐ | YO |
| 15.3 | Revisar ownership y aislamiento por obra/cliente en todas las calugas | ☐ | YO |
| 15.4 | Performance de queries sensibles + índices | ☐ | YO |
| 15.4b | Verificar que el patrón "actualización optimista tras guardar" (ver 5L.17 y SPECS §2.4) esté aplicado en todas las calugas antes del cierre | ☐ | YO |
| 15.5 | Backup/restore documentado de Supabase y R2 | ☐ | YO |
| 15.6 | Configurar dominio propio (DNS) | ☐ | TÚ+YO |
| 15.7 | Checklist de release por caluga | ☐ | YO |
| 15.8 | Actualizar docs finales (protocolo, modelo, permisos, arquitectura) | ☐ | YO |
| 15.9 | Congelar `programa_v1.00.md` y crear siguiente versión | ☐ | TÚ+YO |

---

## Backlog futuro no bloqueante

| N° | Descripción | Estado |
|----|-------------|--------|
| BF.1 | Integración SAP solo lectura | Futuro |
| BF.2 | Preview DWG avanzado | Condicionado a costo |
| BF.3 | Búsqueda semántica documental | Futuro |
| BF.4 | IA resumen/clasificación automática | Condicionado |
| BF.5 | SSO corporativo | Futuro |
| BF.6 | Offline completo App Terreno | Condicionado |
| BF.7 | SLA por origen/categoría + escalamiento automático (reclamos) | Futuro |
| BF.8 | Permisos granulares `user_permissions` (vs RBAC + ownership) | Si se justifica |

---

## Resumen del reordenamiento (vs programa CODEX)

| Cambio | Antes (CODEX) | Ahora (2026-06-10) |
|--------|---------------|---------------------|
| Estado de partida | Casi todo en ☐, ignora trabajo hecho | Estado real reconciliado con el código |
| Infraestructura | Fase 3, container completo, bloqueante | F3 R2→Supabase→Render; todo gratis $0 |
| Orden de calugas | Admin antes de obra | F5 Reclamos → F6 Discovery → F7 Mis Proyectos → F8 Prog. Obra → F9 Cubicación → F10 Admin |
| Admin | Fase 5, antes de todo | F10, post-F8: se consolida con contexto real de calugas |
| CRM y Procedimientos | Intercalados | Al final (F11–F12): no bloquean nada operativo |
| Discovery de obra | Mezclado con implementación | F6 explícito antes de F7/F8: evita retrabajo |
| Diseño transversal | Bloques previos abstractos | Caluga a caluga; armonización en F10.8 cuando hay algo concreto |
| Calugas de obra | "Administrador de Obra" única, Cubicación antes que Obra | Programa de Obra (interno) + Mis Proyectos (cliente+interno) + Cubicación; discovery de obra (F7) antes de construir |
| Cumplimiento programa | No contemplado | Auto (Detailer) + manual con validación (F8) |
| Correo | Disperso (Reclamos + futuro) | Helper único transversal (F4.5), consumido por Reclamos y Mis Proyectos |
| Preview DWG | Ambiguo | PDF en v1; DWG almacenar+descargar, preview a worker futuro |
| Pendientes Reclamos (PC.15 envío, multi-origen) | No arrastrados | Arrastrados a F6B/6C |
