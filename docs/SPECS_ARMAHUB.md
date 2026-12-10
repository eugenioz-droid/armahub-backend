# SPECS ARMAHUB — Especificaciones Funcionales

> **Propósito:** mapa funcional vivo de ArmaHub. Documenta flujos, permisos y decisiones de
> diseño por caluga. Se actualiza cada vez que cambia un flujo, rol o comportamiento. No es
> un roadmap — para eso está `docs/programa-versiones/`.
>
> Última actualización: 2026-06-11 · Infraestructura: Render (FastAPI) + Supabase (PostgreSQL) + Cloudflare R2
>
> **Discovery Reclamos v2 (2026-06-10):** diseño de áreas, flujos multi-área y RCA documentado. Pendiente de implementación.
> **Validaciones (2026-06-11):** flujo `en_revision` + sub-tab Validaciones implementados (estados reales: `en_revision`/`validacion`). Rol `admin2` renombrado a `admin_calidad`. Modal reutilizado por contexto (`_recModalOrigen`); acciones de flujo solo desde Validaciones. PATCH no destructivo (respeta `__fields_set__`). Ver 3.3.1–3.3.3. Filtro por área del Jefe de Servicio pendiente (Plan 2).

---

## ÍNDICE

0. [Glosario / terminología](#0-glosario--terminología)
1. [Roles y permisos globales](#1-roles-y-permisos-globales)
2. [Infraestructura y almacenamiento](#2-infraestructura-y-almacenamiento)
3. [Caluga: Reclamos](#3-caluga-reclamos)
4. [Caluga: Cubicación](#4-caluga-cubicacion)
4A. [Caluga: Catálogo Armacero](#4a-caluga-catálogo-armacero)
5. [Caluga: Obras — panel de cada obra](#5-caluga-obras--el-panel-de-cada-obra-diseño-19-nov-por-validar)
6. [Caluga: Programa de Obra (absorbida por §5)](#6-caluga-programa-de-obra)
7. [Caluga: Admin](#7-caluga-admin)
8. [Caluga: CRM](#8-caluga-crm)
9. [Servicios transversales](#9-servicios-transversales)
10. [Decisiones de diseño globales](#10-decisiones-de-diseño-globales)

---

## 0. GLOSARIO / TERMINOLOGÍA

> Fijado 2026-07. Términos rectores para evitar la ambigüedad histórica entre "cliente",
> "obra" y "constructora". Usar estos términos en código, UI y documentación.

| Término | Qué es | Tabla | Ejemplo |
|---------|--------|-------|---------|
| **Constructora** | La empresa que encarga las obras. Nivel corporativo: una constructora tiene MUCHAS obras. Es la entidad que agrupa para métricas corporativas. | `constructoras` | "DLP" |
| **Obra** (= Proyecto) | El proyecto específico que se cubica. Pertenece a UNA constructora. | `proyectos` | "Edificio Talca 2 Sur" |
| ~~Cliente~~ | **Término AMBIGUO — evitar en lo técnico.** Históricamente se usó tanto para la constructora como para la obra. En la UI la caluga se rotula "Clientes" por costumbre comercial, pero conceptualmente gestiona **Constructoras**. | — | — |

**Modelo (fijado 2026-07):** dos niveles. La **OBRA** (`proyectos`) es el registro de
trabajo; la **EMPRESA** (`constructoras`) es una entidad propia que la obra referencia.

| Nivel | Tabla | Qué es | Campos clave |
|-------|-------|--------|--------------|
| **Obra / Tienda** | `proyectos` | La unidad que se cubica. Registro principal de trabajo. | `clasificacion` (obra/tienda/otro), `constructora_id` (→ empresa), `calculista_id`, kilos, reclamos |
| **Empresa** | `constructoras` | Constructora o retail. Entidad con ficha propia. | `nombre`, `tipo` (constructora/retail/otro), `rut`, `contacto`, `email`... |

**Caluga "Clientes"** (nombre global — engloba obras y tiendas). Dos sub-tabs:
- **Obras / Tiendas** (primario): lista las obras existentes, edita su data (clasificación, empresa —selector de entidad—, calculista, fecha, descripción). Columnas incluyen Kilos y **Reclamos** (indicador de carga asignada). Filtros por clasificación/empresa/sin-empresa.
- **Empresas** (secundario): CRUD de empresas (ficha con RUT/contacto). Conteo de obras por empresa. Borrado bloqueado si la empresa tiene obras asignadas.

**Notas de terminología:**
- El `nombre_proyecto` histórico es texto compuesto `Empresa - Obra` (ej. `"DLP - Edificio Talca 2 Sur"`). El prefijo está embebido por cómo se ingresa en el sistema de procesamiento (Detailer). Se deja tal cual; limpiar el prefijo es tarea futura.
- La obra→empresa es `proyectos.constructora_id` (FK a `constructoras`). `proyectos.empresa` (texto, mig 81) quedó INERTE al reactivar la empresa como entidad.
- Una **Empresa** (constructora/retail) NO es lo mismo que un **Calculista** (quien diseña la obra, `calculistas`). El modelo unificado completo de cliente/CRM sigue siendo Fase 11.

---

## 1. ROLES Y PERMISOS GLOBALES

### 1.1 Roles globales del sistema

| Rol | Descripción |
|-----|-------------|
| `admin` | Acceso total. Jefe de Servicio de Cubicaciones. Cierre final de reclamos. |
| `admin_calidad` | Jefa de Calidad. Validación final en todos los flujos. Puede saltarse jerarquía si jefe no disponible. (Antes `admin2`.) |
| `cubicador` | Analista de Cubicaciones — responde reclamos asignados a él. |
| `externo` | Cubicador externo — mismas funciones que cubicador en sus reclamos. |
| `usc` | Operador USC — levanta reclamos externos, no analiza ni valida. |
| `miembro` | Usuario de cualquier área — puede levantar reclamos internos. |
| `cliente` | Acceso de solo lectura; sin acceso a reclamos. |

> Los roles `cubicador` y `externo` son legacy del módulo original. En el modelo de áreas,
> el poder de análisis y validación viene de `area_usuarios.rol_area`, no del rol global.
> Se mantienen por compatibilidad durante la transición.

### 1.2 Áreas de la empresa

Las áreas son entidades en la BD. Un usuario puede pertenecer a múltiples áreas con distinto rol por área.

| Área | Slug |
|------|------|
| USC C&D | `usc_cd` |
| USC MPEC | `usc_mpec` |
| Producción C&D | `produccion_cd` |
| Producción MPEC | `produccion_mpec` |
| Producción Prearmado | `produccion_prearmado` |
| Cubicaciones | `cubicaciones` |
| Logística | `logistica` |
| Ventas | `ventas` |
| Calidad | `calidad` |
| Planificación | `planificacion` |

### 1.3 Roles por área (area_usuarios)

| Rol área | Descripción |
|----------|-------------|
| `miembro` | Pertenece al área, puede levantar y analizar reclamos internos según flujo |
| `jefe_servicio` | Valida reclamos donde su área es responsable (o analiza, según flujo del área) |

Un jefe puede serlo de más de un área. La tabla es M:N: `area_usuarios(area_id, user_id, rol_area)`.

### 1.4 Roles por obra (proyecto_usuarios)

Un usuario puede tener un rol distinto por obra: `admin · usc · cubicador · externo · cliente`.
Aplica al módulo de Cubicación — complementario al modelo de áreas.

### 1.5 Reglas generales de ownership

- **admin / admin_calidad:** acceso total a todo el sistema.
- **admin_calidad (Jefa de Calidad):** validación final en todos los flujos; puede actuar como fallback de cualquier jefe de servicio.
- **jefe_servicio:** valida (o analiza, según área) los reclamos donde su área es responsable.
- **cubicador / externo:** solo ven y editan sus propios reclamos asignados.
- **usc / miembro:** solo ven y editan donde son `creado_por` o `asignado_a`.
- **cliente:** solo lectura, sin acceso a reclamos.
- El ownership se valida **en backend**, no solo en frontend.

### 1.6 Matriz de acceso — quién entra a dónde (TABLA VIVA)

> Fuente de verdad de permisos por rol × tab. Editar aquí cuando cambie un acceso.
> `✓` = acceso completo · `propio` = solo sus reclamos · `RO` = solo lectura · `—` = sin acceso.

| Tab / Módulo | admin | admin_calidad | jefe_servicio | miembro / usc | cubicador | externo | cliente |
|---|---|---|---|---|---|---|---|
| Reclamos (listado Clientes) | ✓ | ✓ | área | propio | propio | propio | — |
| Reclamos — Validaciones | ✓ | ✓ | su área | — | — | — | — |
| Reclamos Internos *(futuro)* | ✓ | ✓ | su área | área | — | — | — |
| Matrices RCA | ✓ | ✓ | su área | — | — | — | — |
| Cubicación | ✓ | — | — | por obra | por obra | propio | RO |
| Admin / Gestión (botón «Administración» del banner, 10-dic) | ✓ | — | — | — | — | — | — |
| Administración › Mailing (10-dic) | ✓ | — | — | — | — | — | — |
| Calidad › Cierre Reclamos (envío del informe PDF) | ✓ | ✓ | — | — | — | — | — |
| Dashboards | ✓ | ✓ | RO | RO | — | — | — |

Notas:
- **jefe_servicio** y **miembro** son roles **por área** (`area_usuarios.rol_area`), no globales. "su área" = las áreas donde el usuario tiene ese rol.
- **cubicador externo:** es un miembro del área Cubicaciones con acceso restringido — solo el tab Reclamos y solo sus propios reclamos. No tiene otro acceso.
- **admin_calidad (Jefa de Calidad):** validación final en todas las áreas; fallback de cualquier jefe.
- Cambios de acceso futuros (ej. mover el panel del flag de revisión a Calidad) se reflejan primero acá.

---

## 2. INFRAESTRUCTURA Y ALMACENAMIENTO

### 2.1 Stack

| Componente | Servicio | Notas |
|-----------|----------|-------|
| Backend | Render (FastAPI, free tier) | ~30s cold start aceptado |
| Base de datos | Supabase (PostgreSQL) | Session pooler, `?sslmode=require` |
| Archivos | Cloudflare R2 | Sin BYTEA — todo archivo va a R2 |
| Email | Resend API | `mailer.py`, helper único compartido |

### 2.2 Acceso a archivos (R2)

**No hay URLs públicas permanentes.** El flujo es:

```
Usuario autenticado → GET /reclamos/{id}/imagenes/{img_id}
                            ↓
                    Backend valida JWT + ownership
                            ↓
                    Backend genera presigned URL (temporal)
                            ↓
                    Browser redirige → R2 (acceso directo)
```

**Política vigente:** presigned URL de 1 hora. El usuario autenticado nunca ve la URL real de R2 — solo hace la petición al backend, que redirige. Si se comparte la URL cruda, expira en 1 hora.

> Decisión pendiente (5.3): evaluar bajar expiración a 15 minutos vs mantener 1 hora. No cambia la seguridad conceptual, solo el tiempo de exposición si alguien extrae la URL directa.

### 2.3 Email (mailer.py)

- Helper único: `send_email(to, subject, html, reply_to=None)`.
- Biblioteca: `resend` — configurada con `RESEND_API_KEY` + `MAIL_FROM`.
- Reutilizable desde cualquier módulo. No duplicar helpers de correo.
- **`MAIL_FROM` (remitente) es configurable por env var** → cambiar el dominio NO
  toca código. Para enviar a destinatarios externos, el dominio de `MAIL_FROM` debe
  estar **verificado en Resend** (registros DNS DKIM/SPF en el DNS del dominio).
  Sin dominio propio verificado, Resend solo entrega de forma fiable a la cuenta
  dueña de la API key (modo prueba). Plan: usar un dominio ya disponible para
  pruebas y cambiar `MAIL_FROM` al definitivo (`armacero.cl`) cuando esté verificado.

### 2.4 Convenciones de UI (transversal — NO romper)

Reglas de prolijidad gráfica que aplican a TODA caluga, para mantener consistencia:

- **Estructura de tabs de dos niveles** (patrón shell estándar, ej. Calidad/Reclamos):
  1. **Nivel 1** = botones de tab en la barra superior (`switchTab`).
  2. **Nivel 2** = sub-tabs DENTRO del tab. La **barra de sub-tabs va PRIMERO**,
     inmediatamente bajo los tabs de nivel 1. Estilo estándar: contenedor
     `display:flex; padding-top:4px; border-bottom:1px solid #f0f0f0; background:#fafafa;`
     y botones con la clase **`.subtab`** de `app.css` (desde 30-nov; sin estilos a mano):
     la activa lleva `.activa` (raya verde `--arm-green`, texto `--arm-green-ink`) y el
     switch del módulo sólo pone o quita `.activa`. Prueba: `tests/test_homologacion_subtabs.py`.
     Excepción: las sub-tabs de Auditorías siguen en azul de marca.
  3. **El título de cada sección va DENTRO de su panel**, como `<h3>`/`<h4>` de una
     `card` (con `border-top`/`border-left` de color). **NUNCA** un rectángulo de
     título suelto entre los tabs de nivel 1 y la barra de nivel 2 — rompe la línea.
- **Referencia canónica:** `templates/tabs/reclamos.html` (sub-tabs `recSubTabNav` +
  cards con título dentro). Replicar ese patrón al crear cualquier tab nuevo.

#### Sistema de Diseño Armacero (desde 2026-11-11 — LEER ANTES DE TOCAR PANTALLAS)

- La fuente es `docs/ARMACERO_DESIGN_SYSTEM/`: `DESIGN_RULES.md` (reglas), `tokens.json` (valores,
  mandan sobre las láminas), `armacero-theme.css` (opt-in con `.arm-ds`, sólo vistas nuevas) y las
  4 láminas de `manuales/`. **Leer `DESIGN_RULES.md` antes de crear o tocar cualquier pantalla.**
- En la app los tokens viven como variables `--arm-*` en `:root` de `static/css/app.css`. Todo
  color nuevo sale de ahí; no se inventan colores.
- Decisiones ya tomadas por el usuario: verde oficial `#7EBA27` (reemplazó a `#8BC34A`); **texto
  oscuro (`--arm-on-green`) sobre fondo verde**, nunca blanco; verde de TEXTO `--arm-green-ink`;
  el azul `#104F9E` es de marca y vale como variante corporativa (sub-tabs de Auditorías).
- Botones (paso 4, 30-nov): primario verde con texto oscuro; `button.secondary` blanco con borde
  gris; `button.danger` borde y texto `--arm-danger` (no relleno). Mismos valores que `.arm-button`
  y el borde va por dentro (`box-shadow: inset`) para no cambiar tamaños. El editor de templates
  usa `--te-on-acero` (#172408) para el texto sobre su verde.
- La homologación de lo existente va **por pasos, sin cambiar funcionalidad**: no se tocan ids,
  handlers ni textos, y cada paso se prueba en la web antes del siguiente.

#### Carga de datos por tab y navegación (estándar — NO romper)

Reglas para que la navegación sea uniforme y la restauración tras F5 funcione sola:

- **La carga de datos de un tab vive en un loader centralizado, NO en el `onclick`.**
  `shell.js` tiene un mapa `tabLoaders = { tab: 'nombreFuncionGlobal' }`; `switchTab`
  invoca ese loader al activar el tab. Los botones solo llaman `switchTab('x')` — sin
  `; loadXxx()` pegado. Así, activar un tab por clic O por restauración carga sus datos
  igual. Antipatrón: poner la carga en el `onclick` (queda fuera del flujo de F5).
- **Los loaders deben ser idempotentes** o tener guard (ej. `if (_loaded) return;`) para
  no recargar de más cuando se invocan varias veces.
- **Navegación = una sola fuente de verdad en el hash** (`#mod=...&tab=...&sub=...`).
  `switchModule`/`switchTab`/`switchRecSubTab` escriben el hash; el init de `app.js` lo
  lee tras `loadMe()` y restaura la posición.
- **Restaurar abre DIRECTO el destino, sin pasar por el default.** `switchModule(mod, tab)`
  acepta el tab destino como 2º parámetro y lo activa en vez del `defaultTab` — evita el
  "carga el default y luego salta" (parpadeo). Mecanismo global: vale para cualquier
  módulo/tab, sin condiciones especiales por panel.
- **Referencia:** `shell.js` (`switchModule`, `switchTab`, `tabLoaders`, `updateNavHash`)
  + `app.js` (init que restaura desde el hash).

#### Sensación rápida — actualización optimista tras guardar (estándar — NO romper)

> Directriz transversal (2026-07). El portal debe sentirse instantáneo al editar. El
> antipatrón que genera lag: **"guardar → recargar TODO del servidor"**.

- **Al guardar un cambio, NO recargar toda la lista desde el servidor.** Si el backend
  confirmó (`data.ok`), el frontend ya sabe qué cambió: actualizar el objeto en la caché
  en memoria (el array que ya tiene el listado) y **re-renderizar solo la vista local**.
  Sin viaje de red extra → respuesta instantánea.
- **Patrón:** `PATCH` → `if (data.ok) { actualizar item en el array local; render(); }`.
  Recargar del servidor (`loadXxx()`) solo si el cambio afecta datos que el frontend NO
  puede calcular (ej. un total del backend que no se puede derivar localmente) — y aún así,
  evaluar si vale el lag.
- **Por qué:** el caso típico malo es recargar un endpoint pesado (que recalcula kilos de
  todas las barras, hace joins, etc.) tras editar UN campo de UNA fila. Editaste una cosa,
  no el universo.
- **Datos derivados en memoria:** si un campo editado alimenta un selector/autocompletado
  (ej. lista de empresas), incorporar el valor nuevo al array local en vez de re-pedirlo.
- **Referencia (piloto):** `features/clientes/index.js` (`guardarObraData` → optimistic
  update de `_obrasData` + `renderClientesLista()`, sin recargar `/proyectos`).
- **Pendiente:** propagar este patrón a los módulos que aún hacen "guardar → recargar todo"
  (Reclamos, Cubicación, Admin). Ver tarea en el programa.

#### IDs de HTML únicos en TODO el DOM (estándar — NO romper)

> Regla nacida de un bug real (2026-07): el buscador de obra del Bar Manager dejó de cargar
> data porque su `id="proyectoSearchInput"` **ya existía** en el tab Obras. Como TODOS los
> tabs se incluyen en la misma página (`{% include %}`) y coexisten en el DOM, un id repetido
> hace que `document.getElementById(id)` devuelva **el primero en el DOM** (el de otro tab),
> normalmente vacío → el filtro lee el elemento equivocado → falla en silencio, sin error.

- **Cada `id` debe ser único en TODA la app, no solo dentro de su tab.** Los tabs no están
  aislados: conviven en el mismo documento. No hay "scope por tab".
- **Convención:** prefijar los ids de controles con el tab/caluga cuando el nombre es genérico
  y podría chocar (`bmProyectoSearchInput`, `recFiltroEstado`, `catFigBusqueda`…). Nombres
  genéricos sin prefijo (`proyecto`, `sector`, `q`, `buscar`) son la trampa.
- **Filtros con texto (input + `<datalist>` o input que controla un `<select>` oculto):** el
  patrón depende de `getElementById` para leer el input y fijar el valor; un id duplicado lo
  rompe callado. Aplica al buscador de obra y al de Eje (Bar Manager) — y a cualquier filtro
  nuevo de este tipo. Si agregas uno, **dale id único con prefijo**.
- **Verificación (correr al tocar plantillas de tabs):**
  ```
  py -c "import re,glob,collections,os; ids=collections.defaultdict(set)
  [ids[m].add(os.path.basename(f)) for f in glob.glob('armahub/templates/tabs/*.html')
   for m in re.findall(r'\\sid=\"([^\"]+)\"', open(f,encoding='utf-8').read())]
  [print(k,'->',sorted(v)) for k,v in sorted(ids.items()) if len(v)>1] or print('sin duplicados cross-tab')"
  ```
  Debe imprimir "sin duplicados cross-tab". Si lista alguno, renómbralo con prefijo.
- **Referencia del bug:** commit `b406ffc` (id duplicado `proyectoSearchInput` bar_manager↔obras).

#### Filtro de texto BUSCABLE (input + datalist) — patrón estándar (NO reinventar)

> Nació de ~5 días de bugs (2026-07) intentando arreglar el filtro de Eje del Bar Manager. La
> lección: los 3 problemas que perseguíamos NO eran del campo, y se arreglan en la raíz. Este es
> el patrón que quedó funcionando; **reutilizarlo para cualquier filtro donde el usuario deba
> ESCRIBIR para buscar** (obra, eje, y futuros con muchas opciones — un `<select>` no sirve
> cuando hay decenas/cientos de valores, p.ej. una obra con ~140 ejes).

**Cuándo usarlo:** filtro sobre una lista con muchas opciones donde conviene teclear. Si son pocas
opciones fijas (sector, piso, ciclo, φ), usar `<select>` normal — más simple.

**Las 3 causas raíz que hacían fallar estos campos (y su fix DEFINITIVO, ya aplicado):**
1. **"Pide clave" / ícono de llave de Chrome.** NO es del input. Chrome escanea TODO el documento;
   si existe UN `<input type="password">` en el DOM (aunque esté `display:none`), trata los demás
   text inputs como credenciales. Fix transversal: **no dejar ningún `type="password"` en reposo**
   — el de crear-usuario (admin) arranca `type="text"` (+`-webkit-text-security:disc` para verse
   con puntos) y se promueve a `password` por JS solo mientras su form está abierto. Con eso, los
   blindajes por-campo (`autocomplete=off`, etc.) dejan de ser necesarios para el síntoma de clave.
2. **"No filtra al elegir."** Era el BACKEND, no el front: el endpoint de la vista por defecto
   (`GET /barras/elementos`) no declaraba el parámetro y FastAPI lo descartaba en silencio. Regla:
   **si un filtro manda un query param, el endpoint DEBE declararlo y aplicarlo** (`AND col=%s`).
   Al agregar un filtro, revisar los DOS endpoints (agrupado `/barras/elementos` y plano `/barras`).
3. **`readonly` rompía el filtro.** Se había puesto `readonly` como defensa anti-Chrome, pero un
   `<input readonly>` NO dispara `oninput` → el filtro no se aplicaba. **Nunca usar readonly** en
   estos campos (ya no hace falta: la clave se resolvió por la causa 1).

**Anatomía del patrón (clon del buscador de obra `bmProyectoSearchInput`, que es el de referencia):**
- HTML: `<input type="text" id="<prefijo>Xxx" list="<prefijo>XxxDatalist" name="..." autocomplete="off"
  autocapitalize="off" autocorrect="off" spellcheck="false" data-lpignore="true" data-form-type="other"
  oninput/onchange/onblur="onXxxInput()">` + `<datalist id="<prefijo>XxxDatalist">`. **Sin readonly.**
  Id único con prefijo de tab (ver sección anterior).
- JS: una fn `_fill<Xxx>Datalist(lista)` que puebla el `<datalist>` (escapando `"`), y un handler
  `onXxxInput()` con **debounce corto (~200ms)** que dispara la búsqueda. Los 3 eventos
  (input/change/blur) apuntan al MISMO handler idempotente.
- **Dos variantes:** (a) *texto libre* (eje) → lo escrito ES el valor del filtro, se lee
  `getElementById('eje').value` directo, sin nada que resolver. (b) *resuelve a id* (obra) →
  `<select>` oculto + fn que resuelve texto→id (exacto → prefijo único → fallback). Elegir la
  variante según si el valor final es el texto o un id.

**COMPONENTES REUTILIZABLES (usar estos; NO reescribir el patrón cada vez):**

- **`shared/buscador_obra.js` → `BuscadorObra`** — buscador de OBRA (input + `<datalist>` +
  `<select>` oculto que guarda el id). Resuelve texto→id (exacto → prefijo único → fallback),
  idempotente. **Es EL componente para el filtro/selector de obra; lo usan el Bar Manager Y el
  creador v2** (misma UX, un solo código). API:
  `BuscadorObra.crear({ inputId, datalistId, selectId, onElegir(idProyecto) })` →
  `{ setProyectos([{id,nombre}]), getId(), limpiar(), resolver() }`. El HTML necesita el trío
  `<input list=X>` + `<datalist id=X>` + `<select id=Y style="display:none">`. Cada vez que se
  necesite un filtro de este tipo (elegir una obra existente), REUTILIZAR este componente.

- **`shared/combobox.js` → `Combobox`** — buscador de texto genérico con lista propia de `<div>`
  (sin `<datalist>`). Filtra por "contiene", `onSelect` entrega el item completo, soporta
  `textoLibre:true` (crear valores nuevos, ej. ciclo/eje del creador), teclado, pie "N de M".
  API: `Combobox.crear(input, {items, onSelect, onInput, getLabel, getSub, textoLibre, placeholder})`.
  Úsalo para campos donde se pueda ESCRIBIR un valor nuevo (ciclo, eje, marca en el creador).

- El Bar Manager sigue usando `<datalist>` nativo para eje/ciclo/etc. (funciona, no se toca).
  Regla: para OBRA → `BuscadorObra`; para campos de texto libre nuevos → `Combobox`.

**Referencia:** commits `a8c6307` (fix backend eje + password fuera del DOM), `5599114` (eje Bar
Manager como input buscable), + mejoras del combobox (pie "N de M", panel más alto) en el creador.

---

## 3. CALUGA: RECLAMOS

### 3.1 Propósito

Ticketera de calidad de Armacero. Gestiona dos tipos de reclamos:

- **Externos:** levantados por USC cuando un cliente reporta un problema. El área responsable analiza y responde.
- **Internos:** levantados por cualquier área contra otra área. El cliente no se entera — es gestión interna de calidad.

Incluye análisis de causa raíz (Ishikawa o 5 Por Qué), acciones correctivas, validación por jerarquía y cierre con PDF.

### 3.2 Tipos de reclamo

| Tipo | Quién levanta | Asociado a |
|------|--------------|------------|
| `externo` | Roles configurables (hoy: admin/admin_calidad/usc) | Cliente / Proyecto |
| `interno` | Roles configurables (hoy: todos menos externo) | Cliente OPCIONAL (puede no tener cliente) |

**Quién levanta reclamos es CONFIGURABLE** (tabla `reclamo_crear_config(accion, rol, activo)`,
panel en Admin → Áreas). Se separa por `externo`/`interno`: se tilda qué roles pueden
crear cada tipo. `admin`/`admin_calidad` siempre pueden (no se desmarcan). El backend
valida contra esta config (`_rol_puede_crear`), no por rol hardcodeado. Mismo mecanismo
servirá al formulario de internos tildando los roles que correspondan.

**Diferencias internos vs externos (a resolver al construir la sección):**
- Internos pueden NO estar asociados a un cliente (externos sí lo están).
- Flujo interno hoy: el área responsable analiza y va a validación (igual que externo).
  Si se quiere, se puede reusar el flag `tiene_revision` por área. Cambios de UI
  pendientes; singularidades se resuelven al construir Internos.

### 3.3 Flujos de estados

> **Estados reales en BD** (constraint `reclamos_estado_check`): `abierto`, `en_analisis`, `en_revision`, `validacion`, `cerrado`, `rechazado`. (Migración 60 agregó `en_revision`.)

#### Flujo A — Cubicaciones (doble validación interna)

```
  ABIERTO ──► EN_ANALISIS ──► EN_REVISION ──► VALIDACION ──► CERRADO
                  ▲                │               │
                  │                ▼               ▼
                  └──── (devolver con motivo) ◄────┘
```

| Estado | Quién actúa |
|--------|-------------|
| `abierto` | Reclamo creado, esperando análisis |
| `en_analisis` | Cubicador asignado trabaja el análisis. Botón "Enviar a revisión" → `en_revision` |
| `en_revision` | Jefe de Servicio (admin) revisa la respuesta del intermediario. Solo existe en áreas con etapa de revisión activada (ver nota de flujo). Aparece en sub-tab Validaciones → "En revisión". Aprobar → `validacion`; Devolver → `en_analisis`, explicación obligatoria |
| `validacion` | Jefa de Calidad (`admin_calidad`) valida. Aparece en "Validación Calidad". Aprobar → `cerrado`; Devolver → `en_revision` (rebota al Jefe de Servicio que aprobó) |
| `cerrado` | Cierre formal |
| `rechazado` | Rechazo definitivo |

#### Flujo B — Resto de áreas (validación directa a Calidad)

```
  ABIERTO ──► EN_ANALISIS ──► VALIDACION ──► CERRADO
                  ▲               │
                  │               ▼
                  └──── (devolver con motivo)
```

| Estado | Quién actúa |
|--------|-------------|
| `abierto` | Reclamo creado, esperando análisis |
| `en_analisis` | Jefe de Servicio del área responsable analiza. "Enviar a validación" → `validacion` (NO pasa por `en_revision`) |
| `validacion` | Jefa de Calidad (`admin_calidad`) valida y cierra |
| `cerrado` | Cierre formal |
| `rechazado` | Rechazo definitivo |

> **¿Qué determina el flujo?** Que el área tenga o no **etapa de revisión**. Por diseño, el flujo correcto es: **por defecto todas las áreas van directo a validación** (Flujo B) — el Jefe de Servicio responde y pasa a Calidad, asumiendo que tiene criterio suficiente y que no hay un rol previo. La **etapa de revisión** (Flujo A) es la **excepción configurable**: solo se activa en áreas donde el Jefe de Servicio antepone un intermediario que responde el reclamo (ej. Producción con un cubicador/analista previo).
>
> **Estado actual (heurística temporal):** hoy se decide por texto sobre `area_aplica` ("Cubicación…") o por `cubicador_asignado`. Esto es un hardcode a reemplazar.
>
> **Plan 2 — flag de revisión por área (modular):** un flag `tiene_revision` (bool) **por área**, no por usuario (la pregunta "¿este servicio revisa?" es del servicio). Tabla/columna propia (`areas_config` o similar), un endpoint GET/PATCH, y un panel de checkboxes. **Ubicación inicial:** Admin → Gestión. **Migrable a Calidad/Reclamos** después para que lo administre la Jefa de Calidad (al estar aislado en su propio panel/endpoint, mover dónde se renderiza es trivial). El flujo entonces se decide por `area.tiene_revision`, no por el nombre del área. Incluye también el modelo `area_id` real + `area_usuarios` para filtrar la cola "En revisión" por el área de cada Jefe de Servicio.

> **Reasignación:** si un reclamo fue asignado al área equivocada, quien lo creó puede reasignarlo mientras está en `abierto` o `en_analisis`. Si ya pasó a validación, solo admin/admin_calidad pueden reasignar.

### 3.3.0 Asignación del responsable (IMPORTANTE)

Quién "trabaja" un reclamo se define distinto según el tipo:

- **Externos (Reclamos Clientes):** el **Responsable** lo elige USC (o quien crea el reclamo) y puede ser **CUALQUIER usuario** del sistema — normalmente un **miembro** o **jefe de servicio** de un área, pero no se restringe por rol. Se guarda en `cubicador_asignado` (email) + `responsable` (nombre). El `area_id` del reclamo se infiere del área de ese responsable.
  - **Implicancia técnica:** los `<select>` de Responsable (form de creación y de edición) y el filtro "Cub. Resp." se pueblan con **todos** los usuarios activos (`/users/dropdown`), **sin filtrar por rol**. Filtrar por `cubicador`/`externo` es un error: deja fuera responsables con otros roles (p.ej. tras migrar un usuario de `cubicador` a `miembro`) y el select aparece vacío aunque el responsable exista.
  - **Reasignación:** solo `admin`/`admin_calidad` (o el USC propietario mientras está `abierto`), entrando a **Editar**. No hay selector de reasignación en el header del detalle.

- **Internos (Reclamos Internos):** NO se elige usuario. Se elige el **ÁREA destino**; el responsable se asigna automáticamente al **Jefe de Servicio de esa área** (`_jefe_servicio_de_area`). Reasignar = cambiar el área (vía Editar), lo que recalcula el jefe de servicio.

> **Nota de roles:** los roles legacy con oficio (`cubicador`, `externo`) están siendo reemplazados por roles con nivel que pertenecen a áreas (`miembro`, `jefe_servicio`). Por eso ninguna lógica de asignación de responsable debe asumir un rol concreto. Reclamos creados antes de una migración de rol pueden tener un responsable cuyo rol ya cambió: sigue siendo válido (la identidad es el email, no el rol).

### 3.3.1 Sub-tab Validaciones — arquitectura (IMPORTANTE)

El sub-tab **Validaciones** (dentro de Calidad/Reclamos) es una **vista de trabajo**, igual que Presentaciones: trae reclamos por estado y permite avanzarlos, pero **no es el listado oficial**. Reglas de diseño que NO se deben romper:

1. **El listado oficial es "Reclamos Clientes".** Muestra TODOS los reclamos en cualquier estado, siempre. Ningún estado los oculta. Es la fuente de verdad.

2. **El sub-tab Validaciones tiene dos secciones:**
   - **🔍 En revisión** (sección ámbar): cola de reclamos en estado `en_revision`. Visible solo para `admin` (Jefe de Servicio). KPIs: En revisión / Abiertos / Cerrados.
   - **✅ Validación Calidad** (sección verde): cola de reclamos en estado `validacion`. Visible para `admin` y `admin_calidad`. KPIs: Pendientes / Abiertos / Cerrados / Tiempo (este último pendiente, tarea 5.40). Dos listas: Clientes / Internos (Internos hoy placeholder).
   - Acceso: `admin` ve ambas; `admin_calidad` solo Validación Calidad.

3. **Las filas de ambas colas** usan el formato compacto de la lista oficial (`_renderColaReclamos` en dashboards.js): N° · Título · Proyecto · Aplica. Clic en la fila → abre el **modal de detalle** (`verReclamo(id, {origen:'validaciones'})`). Sin botones en la fila.

4. **El modal de detalle se reutiliza** (no se recrea). Vive en el DOM dentro de `recSubClientes`, que se oculta al cambiar de sub-tab; por eso al entrar a Validaciones se **reparenta** a `tab-reclamos` con `_ensureModalFueraDeSubpaneles()` (dashboards.js), para que flote sobre cualquier sub-tab.

5. **Las acciones de flujo viven DENTRO del modal**, en secciones de color según estado, y **solo se muestran si el sub-tab Validaciones está visible** (se deriva del DOM: `recSubValidaciones` con `display !== 'none'`, en `detail-permissions.js`). NO se usa una variable de estado (la antigua `_recModalOrigen` se eliminó por frágil: se quedaba pegada entre aperturas). Ambas secciones tienen **la misma gráfica y disposición**: un campo de explicación + dos acciones (Devolver / Aprobar). Sin desplegables ni campos extra.
   - Estado `en_revision` → sección **ámbar**: "Aprobar" (→ validacion) o "Devolver" (→ en_analisis). Explicación **obligatoria** para ambas (`recRevisionComentario`).
   - Estado `validacion` → sección **verde**: "Aprobar" (→ cerrado, vía `validacion_resultado='aprobado'`) o "Devolver" (→ en_revision, rebota al Jefe de Servicio). Explicación **obligatoria** para ambas (`recValidacionComentario`).
   - **Sin `prompt()`:** el motivo es el campo en pantalla. Si está vacío, warning bloqueante (no deja avanzar). No se pide la explicación por segunda vía.
   - **Desde el listado oficial (Reclamos Clientes) estas secciones NUNCA aparecen.** El modal ahí es solo lectura/registro.

6. **El botón "Enviar a revisión/validación"** (sección 1 del modal, `recCerrarContainer`) aparece cuando el reclamo está en `abierto`/`en_analisis` y el usuario es el responsable o admin. Es el cierre del análisis, no una acción de validación. Al enviar, persiste TODO el análisis del form junto con el cambio de estado (no exige "Guardar análisis" previo).

7. **El formulario de datos queda READ-ONLY fuera de la etapa de análisis.** Mientras el reclamo está en `abierto`/`en_analisis` es editable (por el responsable/admin); una vez en `en_revision`/`validacion`/`cerrado`/`rechazado` **se bloquea para TODOS los roles, admin incluido** — está en otra etapa. Aplica a: edición de datos (sección 1), selector Aplica, respuesta/análisis (sección 2) y acciones. Para volver a editar hay que **Reabrir** (admin), que devuelve el reclamo a `en_analisis`. Las únicas acciones disponibles fuera de análisis son las de flujo (Aprobar/Devolver, regla 5).

#### Estructura de archivos JS del modal (refactor 2026-06-12)

El antiguo `detail.js` (1.290 líneas) se dividió en 4 archivos por responsabilidad. Todos son file-scope global (window), cargados en paralelo por `bootstrap.js` y reutilizables por cualquier listado (Clientes, Internos):

| Archivo | Responsabilidad |
|---|---|
| `detail-render.js` | Render de la ficha (header, antecedentes, respuesta, assets) + helpers (acciones/imágenes/timeline) + captura/restauración del borrador de análisis |
| `detail-permissions.js` | Visibilidad y read-only del modal según rol, estado y contexto (deriva el contexto Validaciones del DOM) |
| `detail-flow.js` | Navegación del modal (verReclamo, prev/next) + acciones de flujo (enviar, aprobar/devolver en revisión y validación, reabrir) |
| `detail-edit.js` | Edición de datos, respuesta/análisis, aplica, acciones (medidas), uploads, seguimientos, ishikawa, eliminar, PDF |

Los datos compartidos (`_reclamoActual`, `_reclamosListaIds`, `_ishikawaSelection`) viven en `constants.js` (carga primero). Las funciones se exponen vía el orquestador `index.js`.

#### Reclamos Internos (sub-tab Internos)

Reclamo **área → área** (gestión interna de calidad / oportunidades de mejora). **Recicla EXACTAMENTE el diseño de Reclamos Clientes**: mismas 3 secciones (Mi Resumen / Nuevo reclamo / Lista+filtros), mismos colores, mismos botones, mismo modal de creación elevado (`openReclamoModal` sobre la card, NO un form embebido aparte) y el mismo modal de ficha. Solo cambian las diferencias funcionales de abajo.

**Estructura visual (idéntica a Clientes):**
1. **Mi Resumen** — 3 charts mismo formato (datos filtrados a internos).
2. **Nuevo reclamo** — card con botón "+ Registrar reclamo" que **eleva la card a modal** (igual que externos), con el mismo form y colores. Botón rojo "Registrar reclamo".
3. **Lista + filtros** — mismos botones (Mis Reclamos / Aplica / Abiertos-Cerrados / búsqueda) y tabla.

**Diferencias funcionales (lo ÚNICO que cambia):**
- **Tipo:** `reclamos.tipo_origen = 'interno'`. Separa las dos listas; `/reclamos` filtra por `tipo_origen`.
- **Área destino en vez de Cubicador Responsable:** se elige el ÁREA responsable; el responsable se asigna automáticamente al **Jefe de Servicio de esa área** (`_jefe_servicio_de_area`). Sin selección manual de usuario.
- **Cliente/Proyecto opcional:** puede no tener cliente. Los clientes se gestionan con la **lógica central de clientes/obras** (NO hay cliente "Armacero" hardcodeado/sembrado; si se quiere un cliente interno, se crea con el método normal de clientes).
- **Año/N° calidad:** se mantienen igual que externos (el correlativo de calidad aplica a ambos).
- **Flujo:** idéntico, gobernado por el flag `areas.tiene_revision` del área destino. Se valida desde el sub-tab Validaciones igual que los externos.
- **Quién levanta:** configurable (`reclamo_crear_config` acción `interno`).
- El "área origen" (quién reclama) NO es campo: se obtiene de `creado_por` → su área, para estadísticas.

**Implementación correcta:** reusar `toggleNuevoReclamo`/`crearReclamo`/`openReclamoModal` parametrizados por tipo, NO funciones separadas. El modal de ficha se abre con `verReclamo(id, {origen:'internos'})`.

### 3.3.2 Integridad de datos — PATCH no destructivo (REGLA CRÍTICA)

El endpoint `PATCH /reclamos/{id}` (`actualizar_reclamo` en reclamos.py) **solo escribe los campos que vinieron en el JSON** (`body.__fields_set__`). Un campo ausente del request NUNCA se toca. Esto evita que el formulario, al reenviar campos vacíos, borre datos que el usuario no editó (bug histórico de meses, resuelto 2026-06-11).

- `"" → NULL` solo para campos `nullable_fields` **enviados explícitamente vacíos** (borrado intencional).
- La regla `aplica="no"` que borra Ishikawa **solo corre en la transición explícita** (aplica vino en el JSON, valor "no", y antes no era "no").
- El frontend (`guardarRespuesta`, `cerrarReclamo`) construye el body **omitiendo campos vacíos** (helper `_setIf`).
- **Para cualquier endpoint PATCH nuevo: seguir este patrón.** Nunca mandar el form completo en cada guardado; nunca escribir campos no enviados.

### 3.3.3 Validaciones de completitud al enviar

Al **enviar** un reclamo hacia adelante por primera vez (`abierto`/`en_analisis` → `en_revision` o `validacion`), el backend exige: Aplica marcado (sí/no, no "pendiente"), explicación/justificación (`respuesta_texto`) no vacía, y al menos 1 acción. Estas son obligatorias (filtro de calidad del análisis).

Al **aprobar** o **devolver** en revisión o validación, NO se re-exige el análisis completo (ya se validó al enviar), pero **SÍ es obligatoria una explicación** del revisor/validador: tanto para aprobar como para devolver, en ambas secciones (ámbar y verde). Es la justificación de la decisión y queda en el timeline de seguimiento. Si el campo está vacío, warning bloqueante en el front.

### 3.4 Análisis de causa raíz (RCA)

El método RCA se elige al crear o iniciar el análisis del reclamo. No pueden coexistir ambos en el mismo reclamo.

| Método | Cuándo usar | Campos |
|--------|-------------|--------|
| **Ishikawa** | Si el área tiene su matriz RCA cargada | Categoría + sub-causa + código causa |
| **5 Por Qué** | Si no hay matriz Ishikawa disponible o se prefiere | Por qué 1→5, causa raíz identificada |

- **El método lo decide el área, no el usuario (02-dic):** si el área tiene matriz Ishikawa, sólo Ishikawa;
  si no, sólo 5 Por Qué (método de respaldo). Abrir 5 Por Qué donde hay matriz deja causas que no se pueden
  tabular. La pantalla muestra sólo el método del área y el servidor rechaza `metodo_rca = '5_por_que'` en un
  área con matriz (`_exigir_ishikawa_si_hay_matriz`). Sin área rige la matriz general. Ese día se pasaron a
  Ishikawa 5 reclamos de Cubicaciones marcados 5 Por Qué sin ningún «por qué» escrito.

#### Matrices RCA por área

Cada área puede cargar y editar su propia matriz RCA desde el sistema (categorías y sub-causas Ishikawa). Esto reemplaza el hardcoding actual de causas en el código.

> Pendiente de implementación: módulo de gestión de matrices RCA por área (Admin/Jefe de Servicio edita la matriz de su área).

### 3.5 Áreas de la empresa en reclamos

El flujo de cada área NO se decide por su nombre, sino por el flag `areas.tiene_revision`:
- `tiene_revision = TRUE` → el área tiene **etapa de revisión** (análisis → revisión → validación).
- `tiene_revision = FALSE` → directo (análisis → validación). Es el nivel base.

| Área | tiene_revision | Quién analiza | Revisa | Valida final |
|------|----------------|--------------|--------|--------------|
| Cubicaciones | **TRUE** | Miembro del área (cubicador) | Jefe de Servicio del área | admin_calidad (Calidad) |
| USC C&D / MPEC | FALSE | Jefe de Servicio | — | admin_calidad |
| Producción C&D / MPEC / Prearmado | FALSE | Jefe de Servicio | — | admin_calidad |
| Logística | FALSE | Jefe de Servicio | — | admin_calidad |
| Ventas C&D / MPEC | FALSE | Jefe de Servicio | — | admin_calidad |
| Calidad | FALSE | Jefe de Servicio | — | admin_calidad |
| Planificación | FALSE | Jefe de Servicio | — | admin_calidad |

> Hoy solo Cubicaciones está en TRUE. El flag se administra desde Admin (ver [PLAN_MODELO_AREAS.md](PLAN_MODELO_AREAS.md)).
> Un jefe puede ser Jefe de Servicio de más de un área (M:N en `area_usuarios`).
> `admin` es fallback total; puede actuar en cualquier paso de cualquier área.

### 3.6 Modelo de datos de áreas

**YA IMPLEMENTADO** (migraciones 55-58): tablas `areas` (11 áreas sembradas),
`area_usuarios` (M:N usuario↔área), `area_rca_categorias`/`area_rca_subcausas`
(matriz Ishikawa por área).

```sql
areas                          -- ✅ implementada (mig. 55, seed 58)
  id          BIGSERIAL PK
  nombre      TEXT NOT NULL
  slug        TEXT UNIQUE NOT NULL   -- 'cubicaciones', 'usc_cd', etc.
  activo      BOOLEAN DEFAULT TRUE
  tiene_revision BOOLEAN DEFAULT FALSE   -- ⬜ pendiente (PLAN_MODELO_AREAS Fase A)

area_usuarios                  -- ✅ implementada (mig. 56)
  id          BIGSERIAL PK
  area_id     BIGINT FK→areas
  user_id     BIGINT FK→users
  rol_area    TEXT  -- 'miembro' | 'jefe_servicio'
  UNIQUE(area_id, user_id)

area_rca_categorias            -- ✅ implementada (mig. 57)
  id          BIGSERIAL PK
  area_id     BIGINT FK→areas
  slug        TEXT
  nombre      TEXT NOT NULL  -- ej: 'Mano de obra'
  orden       INTEGER
  UNIQUE(area_id, slug)

area_rca_subcausas             -- ✅ implementada (mig. 57)
  id           BIGSERIAL PK
  categoria_id BIGINT FK→area_rca_categorias
  codigo       TEXT          -- ej: 'MO01'
  descripcion  TEXT NOT NULL
  activo       BOOLEAN DEFAULT TRUE
  orden        INTEGER
```

**Pendiente** (ver [PLAN_MODELO_AREAS.md](PLAN_MODELO_AREAS.md)): columna `tiene_revision`
en `areas`, y conectar el reclamo a su área real (`area_id`, inferido del usuario)
para reemplazar la heurística de texto sobre `area_aplica`.

Columnas nuevas en `reclamos`:

```sql
ALTER TABLE reclamos ADD COLUMN tipo_origen TEXT DEFAULT 'externo';  -- 'externo' | 'interno'
ALTER TABLE reclamos ADD COLUMN area_responsable_id BIGINT REFERENCES areas(id);
ALTER TABLE reclamos ADD COLUMN metodo_rca TEXT;  -- 'ishikawa' | '5_por_que'
ALTER TABLE reclamos ADD COLUMN cinco_por_que JSONB;  -- [{n:1, pregunta, respuesta}, ...]
```

### 3.7 Permisos por sección (estado actual — v1)

> Esta sección refleja el estado implementado hoy. Se actualizará al implementar v2 con áreas.

#### Ver listado

| Rol | Qué ve |
|-----|--------|
| admin / admin_calidad / cubicador | Todos los reclamos (toggle Todos/Mis reclamos) |
| usc | Propios por defecto (toggle para ver todos en lectura) |
| externo | Solo propios, sin toggle |
| cliente | Sin acceso |

#### Ver detalle

| Rol | Acceso |
|-----|--------|
| admin / admin_calidad / cubicador | Cualquier reclamo |
| usc | Solo donde es `creado_por` o `asignado_a` |
| externo | Solo donde es `cubicador_asignado` o `respuesta_por` |
| cliente | Sin acceso |

#### Sección 1 — Registro

| Acción | admin/admin_calidad | usc (propio) | cubicador | externo | cliente |
|--------|:---:|:---:|:---:|:---:|:---:|
| Ver | ✅ | ✅ | ✅ | ✅ | — |
| Editar | ✅ | ✅ (estado=abierto) | — | — | — |

#### Sección 2 — Análisis

| Acción | admin/admin_calidad | usc | cubicador (propio) | externo (propio) | cliente |
|--------|:---:|:---:|:---:|:---:|:---:|
| Ver | ✅ | ✅ | ✅ | ✅ | — |
| Editar | ✅ | — | ✅ | ✅ | — |
| Enviar a validación (morado) | ✅ | — | ✅ | ✅ | — |

#### Sección 3 — Validación

| Acción | admin/admin_calidad | resto |
|--------|:---:|:---:|
| Ver sección | ✅ | — |
| Editar | ✅ | — |

#### Imágenes

| Tipo | Sube | Elimina |
|------|------|---------|
| ImagenesRegistro | admin/admin_calidad/usc | admin/admin_calidad + usc (propios) |
| ImagenesAnalisis | admin/admin_calidad/cubicador/externo | admin/admin_calidad + cubicador/externo (propios) |

#### Acciones correctivas

| Acción | admin/admin_calidad | usc (propio) | cubicador (propio) | externo (propio) |
|--------|:---:|:---:|:---:|:---:|
| Agregar | ✅ | — | ✅ | ✅ |
| Editar | ✅ | ✅ | ✅ | ✅ |
| Eliminar | ✅ | ✅ | ✅ | ✅ |

#### PDF e informe por correo

| Acción | admin/admin_calidad | usc (propio) | cubicador (propio) | externo |
|--------|:---:|:---:|:---:|:---:|
| Exportar PDF | ✅ | ✅ | ✅ | — |
| Enviar por correo | ✅ | ✅ | — | — |

### 3.8 Pendientes funcionales

| # | Descripción | Estado |
|---|-------------|--------|
| 5.3 | Política presigned URL — 1 hora, aceptado | ☑ |
| 5.4 | QA visual PDF | ☑ 2026-06-10 |
| 5.6 | Optimizar query listado | ☑ 2026-06-10 |
| 5.7 | Evaluar split reclamos.py | ☑ Posponer a cierre F9 |
| 5.8–5.12 | Envío de informe por correo | ☐ |
| 5.13–5.17 | Multi-origen / multi-área (v2) | ☐ Discovery completado 2026-06-10 |
| 5.18 | **Deuda 2027 (acordada 03-12-2026, sin cambios al módulo este año).** Análisis del reclamo: (1) verificación de eficacia de la correctiva: criterio, fecha y resultado (eficaz / no eficaz → otra acción); hoy «completada» se confunde con «eficaz» (ISO 9001 §10.2.1 d); (2) tres preguntas del estándar antes de elegir la sub-causa (¿existe? ¿al día? ¿se cumplió?) que orientan Método vs Mano de obra; (3) aviso de sub-causa repetida en el área = falla crónica, la toma jefatura/Calidad. Origen: revisión del QUA-013 de Gerdau; el curso 2 ya lo enseña (láminas 3.4 y 5.4). Recordatorio: aviso en el formulario de reclamo nuevo desde el 01-01-2027, sólo rol admin (`_mostrarDeuda2027`, form.js); borrarlo al implementar | ☐ 2027 |

### 3.9 Decisiones de diseño

- **Un solo helper de correo** (`mailer.py`) reutilizado por todas las calugas.
- **Sin BYTEA:** toda imagen en R2 desde migración 54.
- **Cache:** deshabilitado para usc/externo — activo solo para admin/admin_calidad/cubicador.
- **Correlativo de calidad:** `anio_calidad` + `numero_calidad`, display "2026-003".
- **RCA:** Ishikawa o 5 Por Qué por reclamo — excluyentes. Método elegido al iniciar análisis.
- **Matrices RCA:** gestionadas por área desde el sistema — no hardcodeadas en el código.
- **Flujo por área:** determinado por `area_responsable_id` del reclamo. Cubicaciones = Flujo A, resto = Flujo B.
- **Ventas:** un solo pool por ahora (constructoras + retail). Se evalúa separar en v3.
- **Cliente/Proyecto:** un proyecto = un cliente. Sin abrir más por ahora. Retail sin proyecto → asociado a cliente directo.
- **Reasignación:** permitida por quien creó el reclamo mientras esté en `abierto`/`en_analisis`. Después solo admin/admin_calidad.

---

## 4. CALUGA: CUBICACIÓN

### 4.1 Propósito

Gestión de barras de acero por obra: importación desde CSV ArmaDetailer, visualización, filtros, exportación y pedidos. Núcleo productivo del portal.

### 4.2 Flujo de importación CSV

```
Usuario sube CSV ArmaDetailer
          │
          ▼
  Backend parsea y valida
          │ error → devuelve detalle de errores
          ▼
  Asigna import_id + barras al proyecto
          │
          ▼
  Barras visibles en obra (filtros: sector/piso/ciclo/eje)
```

**Modos de reemplazo (migración 50):**
- `ninguno`: agrega sin tocar las existentes.
- `parcial`: reemplaza barras del mismo scope (ej: mismo plano).
- `total`: elimina todas las barras previas del proyecto antes de importar.

Las cargas supersedidas se registran en `imports.supersedida_por`.

### 4.3 Flujo de pedidos

```
Cubicador selecciona barras
          │
          ▼
  Crea pedido (borrador)
          │ tipo: generico o especifico
          ▼
  Agrega items (diam, largo, cantidad, sector...)
          │
          ▼
  Envía pedido [borrador → enviado]
          │
          ▼
  Admin procesa → [en_proceso → completado]
          │
          ▼
  Items procesados crean barras con origen='pedido'
```

### 4.4 Permisos

| Acción | admin/admin_calidad | cubicador | usc | externo | cliente |
|--------|:---:|:---:|:---:|:---:|:---:|
| Ver obra completa | ✅ | ✅ | ✅ | ✅ | ✅ (lectura) |
| Importar CSV | ✅ | ✅ | — | — | — |
| Eliminar carga | ✅ | ✅ (propia) | — | — | — |
| Crear pedido | ✅ | ✅ | — | — | — |
| Bar Manager (mover/editar) | ✅ | ✅ | — | — | — |
| Exportar | ✅ | ✅ | ✅ | ✅ | ✅ |

### 4.5 Edición de barras desde la plataforma (5M — en construcción)

> Objetivo: que el cubicador corrija data de una barra sin re-exportar desde ArmaDetailer.
> Ver programa sección 5M (fases). Diseño fijado 2026-07.

**Modelo de geometría de la barra:** `figura` (código) + `dim_a..dim_i` (9 slots de
dimensión) + `ang1..ang4` (4 ángulos) + `radio`. Los slots que usa cada figura pueden ser
NO contiguos (ej. figura 201A usa B, G, H). La semántica de qué slots/ángulos usa cada
figura vive en el **Catálogo Armacero** (§4A), no en las barras.

> **⚠ DEUDA / UPGRADE FUTURO — ampliación de parámetros de barra (transversal).**
> El modelo actual de parámetros (9 dims + 4 ángulos + radio) es FIJO y probablemente se
> quedará corto. A futuro habrá que **ampliar los parámetros** de una barra (más slots, o
> tipos de parámetro nuevos: pesos, recubrimientos, tipos de acero, ganchos, etc.). Esto es
> **TRANSVERSAL** y toca varios sistemas a la vez, hay que considerarlo al construir features
> nuevas para no cablear el número/tipo de parámetros en cada lugar:
> - **Editores** (diseñador de figuras 2D/3D, `disenador.js`/`disenador3d.js`): las etiquetas
>   letra/ángulo/radio que definen los parámetros de una figura.
> - **Catálogo Armacero** (§4A): `parciales`/`angulos`/`radio` de cada figura → debería poder
>   crecer sin migración destructiva.
> - **Bar Manager / edición de barras**: columnas `dim_a..i`/`ang1..4`/`radio` en la tabla
>   `barras` y en el form de edición (hoy hard-coded a 9+4+1).
> - **Cubicación manual** (§4.7), **exportaciones/matrices**, **PDF/pedidos**, **validación**
>   (`validar_geometria`, `largo_desde_lados` en catalogo.py).
> **Dirección recomendada al implementar:** modelar los parámetros como una lista
> extensible/JSONB (no columnas fijas) o un catálogo de "tipos de parámetro", para que agregar
> uno nuevo sea dato/config y no un cambio de esquema + toque en N archivos. NO abordar hasta
> que haya un requerimiento concreto; solo tenerlo presente para no cablear más el 9+4+1.

**Edición segura (reglas de diseño):**
- **Bloqueo:** botón candado 🔒 en Bar Manager, con warning al activar el modo edición.
  Por defecto solo lectura; se abre a propósito. Solo UI (no persiste). Al cerrar el candado,
  si hay cambios sin guardar → pregunta "¿Guardar cambios?". Celdas editadas se resaltan.
- **Permisos (actualizado 2026-07-24):** editar barras = **miembro del área 'cubicaciones'**
  (`area_usuarios.rol_area='miembro'`, `areas.slug='cubicaciones'`) O admin/admin_calidad.
  NO depende de la obra (cualquier obra). Ni USC, jefe_servicio, cubicador-global, cliente,
  externo. Función backend `_puede_editar_barras` (separada de `_puede_editar_proyecto`, que
  controla editar proyectos/autorizar usuarios). Antes exigía estar en `proyecto_usuarios` de
  la obra → causaba 403 en cada guardado a cubicadores no asignados.
- **Validación de figura:** al editar geometría, el backend valida contra el catálogo: la
  figura exige valor en SUS slots (`parciales`) y no en otros. Incoherente → rechaza.
- **Resaltado del dato que sobra:** al cambiar a una figura con menos lados, el sistema pinta
  en ROJO el/los dim(s) que sobran; el usuario los borra MANUALMENTE (control humano). No
  se borra solo.
- **Marca de edición manual:** columnas `editado_por`/`editado_fecha` en `barras`. Distingue
  la edición-plataforma de la data del CSV.
- **Auditoría:** acción `editar_barra` al `audit_log` central + panel de ediciones recientes
  al final del Bar Manager (vista de conveniencia por obra).
- **Re-import:** al subir un CSV que reescribiría barras con `editado_por`, el preview del
  import AVISA qué barras/campos se reescribirían antes de confirmar.
- **Color en matrices de exportación:** una celda editada en plataforma se pinta con color
  DISTINTO al rojo de "re-import pendiente" (`exportacion.js`), para distinguir visualmente.

### 4.6 Pendientes funcionales

> Detalle en programa F8-F9. Esta sección se completa durante el trabajo de esas fases.

### 4.7 "Agregar Cubicación" — Ingreso manual de barras (DISEÑO CERRADO 2026-07-28)

> Tab **"Agregar Cubicación"** (entre Bar Manager y Pedidos). Título de sección: **"Formulario
> de Cubicación"**. Panel de **alta** de barras (no consulta). Programa detallado en
> `docs/programa_agregar_cubicacion.md`. Reemplaza al viejo `programa_panel_creacion_barras.md`.
> Incluye 3 REDISEÑOS de fondo (no fixes). Producción activa → todo aditivo, nunca borrar data.

**Vocabulario:**
- **Lote** (`lote_id`): tanda de barras ingresadas juntas manualmente (gemelo del `import_id` del
  CSV; procedencia/provenance). Estado del lote: `borrador` → `terminada` (bloqueo). Nombre UI a
  decidir (Planilla/Ingreso/Tanda/Carga).
- **`origen`** ∈ `csv`|`manual`|`pedido`: canal de datos de la barra.

**REDISEÑO A — Canales de datos independientes (invariante):** cada canal solo tiene autoridad
sobre SUS barras. La importación CSV opera solo sobre `origen='csv'` (sus DELETE de reemplazo
llevan `AND origen='csv'`, centralizado en una guardia). Barras `manual`/`pedido` sobreviven
SIEMPRE a cualquier reimport. El preview de reimport AVISA "N barras manuales/pedido se
conservarán". (Antes: el DELETE por `(eje,piso,ciclo)`/`plano_code` en importer.py NO miraba
origen → las manuales se borraban. Era brecha real.)

**REDISEÑO B — Estado del sector constructivo como entidad (`sector_estado`):** el dirty-flag
verde/rojo hoy es un hack por fechas (`MAX(fecha_carga) > MAX(export_log.fecha)`) y tiene una
BRECHA: `editar_barra` no toca `fecha_carga` → editar una barra NO marca el sector como
modificado (sigue verde = mentira). Rediseño: tabla `sector_estado(id_proyecto, sector, piso,
ciclo, estado, ...)` con estados explícitos `pendiente`/`exportado`/`modificado`, actualizada por
EVENTOS (crear/editar/eliminar barra, reimport con cambios, exportar). Aditivo y en paralelo: el
mecanismo viejo se mantiene hasta verificar el nuevo; los lectores (`export-history`,
`exportacion.js`, `obras.js`) migran a leer `sector_estado`. `version_mod`/`version_exp` son
columnas MUERTAS (nadie las lee) — se dejan quietas, no forman parte del diseño.

**REDISEÑO C — Lote (`lote_id`):** tabla `lotes` + columna `lote_id` en `barras` (aditiva, NULL
para CSV). Trazabilidad de la tanda; no afecta la agrupación constructiva.

**MODELO DE INGRESO — "GRUPOS por elemento + estampado en pisos" (rediseño 2026-07-28, tras
smoke test; reemplaza la grilla plana inicial que no reflejaba cómo cubica el usuario).** El
cubicador NO piensa en barras sueltas; piensa por ELEMENTO constructivo y el PISO es el eje de
replicación masiva (una losa tipo se repite en 15 pisos = 15 items idénticos salvo el piso).
- **Contexto GLOBAL (arriba, común a todos los grupos):** Obra · Ciclo · Sector (elemento
  constructivo: ELEV/LCIELO/VCIELO/FUND, selector FIJO — es enum validado, NO texto libre). Ej.
  "ELEV · C1". Cambiar de ciclo/sector = nueva tanda de trabajo.
- **GRUPOS de barras (unidad de cubicación):** cada grupo define **Eje** + **Nombre de plano**
  (texto libre, de dónde sacó las barras — POR grupo/elemento) + **selector de PISOS** (P3,P4,P5…)
  + sus **barras**. Se pueden tener varios grupos abiertos (distintos ejes del mismo ciclo/sector).
- **Estampado en pisos (la eficiencia):** el grupo se define UNA vez y se aplica a los pisos
  elegidos → al guardar genera **1 item por (barra × piso)**. `cant` es POR PISO (cant=4 en 5
  pisos = 4 barras en cada uno). Herramientas: duplicar grupo, pegar desde Excel (barras), copiar
  barra-abajo.
- **Barras de un grupo (grilla):** Marca (desplegable con texto dinámico de las marcas existentes)
  · Figura (del catálogo → pide solo las dims que usa + **render en vivo** ajustado a las medidas)
  · φ (lista fija 8,10,12,16,18,22,25,28,32,36) · dims · Cant · Mult (doble/triple malla).
- **PROD (cod_proyecto):** NO se pide en el editor. Se deriva del DIÁMETRO en el backend con el
  mapa `_DIAM_COD_MAP` (importer.py) reutilizado en `lotes.py`. Va a la BD y a la exportación.
- **Eje:** texto libre autopoblado (`/filters`), NO bloquear, **advertencia suave** por similitud
  (normalizado solo para comparar; guardar tal cual). Merge posterior = fase aparte.
- **`largo_total` y peso AUTOMÁTICOS** (suma de dims de la figura; radio no suma; peso × factor
  obra). Hook `_largo_desde_figura` para barras redondas futuras.
- **Vista:** las barras creadas se agrupan por ELEMENTO real (piso+sector+eje), como el Bar
  Manager, con rollups Σcant/Σlargo/Σkg por grupo.

**Backend creación:** rehabilitar `POST /barras/crear` como parte del modelo de canales. Barra:
`origen='manual'`, `import_id=NULL`, `lote_id=<lote>`, `fecha_carga=now`, `editado_por=user`,
peso = `_calcular_peso` × cant × **factor_obra**. `id_unico` = patrón de lámina + **letra prefijo**
(marca "creado en plataforma"; no colisiona con CSV). Alta masiva transaccional. Permisos:
cualquier cubicador en cualquier proyecto (revisar set después). Valida en backend; nunca crea
`origen != 'manual'`.

**Bar Manager (integración):** badge + filtro de barras `manual`. Edición de barras `terminada`
SOLO desde Bar Manager (formulario = alta masiva; Bar Manager = corrección puntual; mismo motor,
permiso por estado). **Procedencia SE PRESERVA** al editar (conserva `origen`/`lote_id`, suma
`editado_por/fecha`). Editar marca el sector `modificado`. En "Agregar Cubicación" NUNCA se editan
barras de otro canal.

**Config de peso por obra:** factor global (default **0%**, no altera nada hoy) sobre el peso
teórico. Persistir por proyecto.

**Sufijo de tipología (`suf_tipo`, 5N.42):** campo de texto libre por barra, a la derecha de la
Tipología en la grilla. Se **CONCATENA a la columna MARCA solo al exportar a aSa Studio** (marca +
suf_tipo, en `export.py`); la tipología interna (`marca`) NO se modifica, para que los dashboards y
agrupaciones no se rompan por inconsistencias. Columna `barras.suf_tipo` (migración 093), nullable.
Viaja en el payload de `agregar_barras`, se restaura al retomar el lote.

**Multiplicador en la grilla (5N.42):** columnas **Mult** (editable, ocultable con un checkbox) y
**Cant.T** (=cant×mult, solo lectura, informativa) entre Cant y Largo. Coherente con el importador
(CANT del CSV = total, cant_total = cant×mult, peso sobre cant_total). El peso YA incluye ×mult →
Cant.T es solo display (no re-multiplicar el peso, sería cant×mult²). `mult` nunca queda vacío.

**Nomenclatura "Items" vs "Barras" (5N.49):** en TODA la plataforma, **items** = nº de entradas/filas
(`COUNT`); **barras** = barras físicas (`Σ cant_total` = cant×mult). Una fila con cant=20/mult=2 es
**1 item** y **40 barras**. Aplicado en Bar Manager, creador, histórico, /stats, constructoras,
calculistas, obras, clientes.

**"Despiece" = nombre visible del "lote" (5N.51):** en la UI se llama **Despiece** (tab "Agregar
Despiece", "Despiece de Cubicación", "Despiece #N"). Internamente sigue siendo `lote` (tabla `lotes`,
endpoints `/lotes`, `loteId`): la capa de datos NO cambia por una etiqueta de UI. El despiece es el
átomo de carga manual (gemelo del import CSV).

**Despiece — reglas cerradas (5N.38, 5N.47b, 5N.48):**
- **Crear** es explícito y previo: exige Obra + Ciclo + Eje (obligatorios). Sin despiece creado,
  Sector/Estructura/+barra bloqueados.
- **num_obra** (correlativo por obra, "#N") es FIJO: se asigna una vez al crear (`MAX+1`) y no se
  reusa ni recalcula. Un despiece **vacío** (nunca guardado, 0 barras) se descarta físicamente al
  abandonarlo y libera su número.
- **Eliminar** deja LÁPIDA (estado `eliminado` + snapshot del resumen y del detalle de barras en
  `snap_barras` JSONB); las barras se borran de la tabla. La lápida es visible en el histórico (gris)
  y clickeable para VER su contenido en solo-lectura. Pide escribir ELIMINAR; aplica incluso a
  terminados. Es la ÚNICA forma de borrar un despiece.
- **Duplicar** (botón en el histórico): crea un despiece nuevo con toda la data del origen; el usuario
  elige Ciclo y Eje; el resto (piso/sector/tipología/figura/dims/cant/mult/sufijo) se copia. Funciona
  también desde una lápida.
- **Disquete** guarda avance y NO limpia; **la X** limpia el formulario y vuelve a crear despiece.
- **Sector↔Estructura**: combinaciones válidas ELEV→MURO/COLUMNA/GEN, LCIELO→LOSA/GEN, VCIELO→VIGA/GEN,
  FUND→FUNDACION/GEN (GEN sirve para todos). Las no válidas se deshabilitan en la UI.

**Limpieza:** borrar la tercera matriz MUERTA (`dashboards.js` + `tabs/dashboards.html` + 3
no-ops en `filtros.js:200-202`; confirmado sin uso, no enlazada). Endpoints `/dashboard/sectores`
y `/sectores-nav` SE CONSERVAN (los usan las 2 matrices vivas).

**Pedidos de cliente:** el motor se RECICLA para `origen='pedido'` (portal externo separado,
misma API, bandeja → USC valida/forward → cubicador → aSa Studio). SOLO PLANIFICADO — ver
`docs/programa_pedidos_cliente.md`. Condiciona hoy solo: `origen`/`estado`/`lote` parametrizables.

**VALORES POR DEFECTO al crear barra (creador v2, 2026-07-30):** rellenan solo celdas vacías.
Al elegir FIGURA: ángulos = los del catálogo (`f.angulos`), lados INTERMEDIOS = 100 cm. Al elegir
DIÁMETRO: lados EXTREMOS (1º y último parcial) = `AC2_FACTOR_EXTREMO`(**10**) × diámetro (confirmado
por el usuario). RADIO no se rellena.

**RENDER paramétrico — límite y DEUDA:** el dibujo se re-escala con las medidas ingresadas SOLO
donde cada letra está bien asociada a un lado recto. En figuras con RADIO, la "R" es hoy solo una
letra con un valor (no un radio geométrico con propiedades), y en figuras etiquetadas a MANO el
motor no re-escala. **DEUDA:** dar a los radios propiedades geométricas reales (radio/cuerda/
desarrollo) para render exacto y evitar el etiquetado a mano. Ambicioso — futuro. Mientras: el
render vale como referencia de forma; largo/peso SÍ son paramétricos (se calculan con las medidas).

---

## 4A. CALUGA: CATÁLOGO ARMACERO

> Caluga en construcción (programa 5M Fase 1). Centro técnico de data maestra: catálogo de
> figuras/tipologías de fierro, y a futuro configuración de lectura de catálogos y cargas
> en otros formatos, homologación multi-empresa, y motor de render.

### 4A.1 Propósito

Data maestra transversal de figuras de fierro. La consumen: Bar Manager (edición/validación
/filtros de barras), la validación de geometría, y a futuro el render SVG y el multi-catálogo.
Es una entidad de referencia propia (como Clientes/Calculistas), no un apéndice de Cubicación.

### 4A.2 Modelo (portado de `typology_catalog.py` de ArmaPilot)

- **Figura:** `codigo` (ej. 105A), `parciales` (slots dim que usa, ej. A,B,C,D,E), `angulos`
  (lista, ej. 45,135 — **convención CERRADA 18-ago: es el ÁNGULO DEL VÉRTICE**, el que queda entre los
  dos tramos de fierro; ver 4A.4), `radio` (bool),
  descripción. Mapea directo a los slots de la barra (A→dim_a...). Fuente: `FIGURE_CATALOG`.
- **Tipología / tipo de estructura:** MURO/LOSA/VIGA/COLUMNA/FUNDACION/GEN → tipos (MH, MV,
  Fi, ES, CB...). Fuente: `TIPOS_*`.
- **Relación tipología → figuras aplicables:** qué figuras valen para cada tipología. Fuente:
  `FIGURAS_POR_TIPO`.
- **Tabla en BD editable** (no módulo estático), catálogo **ÚNICO** (Armacero). No hay
  multi-catálogo paralelo: el catálogo Armacero es la fuente de verdad. Lo que viene a futuro
  (F8) es un motor de **homologación** — traer data de catálogos externos (otros formatos) y
  mapearla al Armacero.

### 4A.3 Sub-tabs (previstos)

- **Figuras:** lista/creación/edición del catálogo de figuras.
- **Tipologías:** tipologías y sus figuras aplicables.
- (Futuro) **Homologación / Integraciones:** por cada catálogo externo, un tab de config que
  define cómo su formato se mapea al catálogo Armacero (integración 1-a-1). El resultado
  siempre queda homologado al Armacero.

**Tab de templates del Catálogo — rediseño DEFINIDO 18-ago** (detalle en
`docs/programa_modelador_3d.md` §DEF-18ago puntos 1 y 6):
- La tarjeta **"Nuevo template"** pasa a ser **"Configuración"** — se van los botones de tipo de
  elemento y quedan **4 botones que abren modales**: *Figuras por tipología* · *Reglas de largos* ·
  *Recubrimientos* · *Por figura*. Esa configuración **aplica al Template Editor**; la configuración
  por obra (Enfierrador) queda **en standby**.
- Debajo, el **Gestor de templates**: nombre + **Crear template**, **buscador**, y **lista clickeable**
  ordenable **por tipo de elemento** con **toggle a fecha**, con **KPIs referenciales** (peso estimado,
  diámetro promedio y los típicos).
- **Reparto de roles (cerrado):** el **Template Editor** (aquí, en Catálogo) **solo crea templates** —
  nada de lo que hace queda almacenado como barra. El **Enfierrador 3D** (desde el Fabricator) llama un
  template, **crea las barras reales** del despiece (las que ve el Bar Manager) y guarda la instancia
  del elemento como algo **único de esa obra**. Los pesos que muestran ambas herramientas son
  **aproximados**; el peso definitivo lo asigna el backend al crear la barra en el despiece.

### 4A.4 Diseñador de figuras (IMPLEMENTADO — `disenador.js`)

Sub-tab "🎨 Diseñador". El usuario **dibuja la figura por clicks** en un lienzo con grilla;
snap a ángulos limpios (45/90/135°). Cada segmento = un lado (A,B,C… reasignables). **El
nombre lo pone el usuario** (no autogenera). Guardar → `POST /figuras-catalogo` (UPSERT por
código): crea figura nueva O **puebla la geometría de una existente** (esto ES la homologación
por nombre — dibujar con el nombre del catálogo pega la geometría a esa figura). Galería de
figuras dibujadas (editar/borrar). Etiquetas α1/α2… en los vértices (convención aSa: 90° no
cuenta como α, solo los especiales van a `angulos`).

**Convención del campo `angulos` — CERRADA POR EL USUARIO EL 18-ago: es el ÁNGULO DEL VÉRTICE.** El
número que se guarda en `angulos` y que se **exporta a aSa** (`ang1..4` → `"<135"`, sin convertir:
`export.py`) es el ángulo que queda **entre los dos tramos de fierro** que concurren en el doblez: en
la **102B es 135**. El **"recorrido del doblado"** (cuánto se desvía el tramo respecto de seguir recto)
es **180 − ese número** = 45 en la 102B, y **no se guarda**. **Los valores del catálogo están BIEN:** no
hay migración de datos ni conversión que agregar al export.
- **Lo que está MAL ROTULADO es el Diseñador de figuras:** muestra "Ángulo prev. 45°" y "α1=45" para la
  102B cuando debería mostrar **135** (la tabla del catálogo sí muestra 135). Es la ETIQUETA, no el
  dato. **Se arregla más adelante** — pendiente anotado, no en la iteración actual.
- *Redacción anterior (17-ago), corregida por lo de arriba:* se describía la columna como "el GIRO del
  doblez" y la convención como pendiente ("¿aSa espera 135 o 45?"). El número almacenado no cambia;
  cambiaba el nombre. La duda queda **cerrada: 135, el ángulo del vértice**.
- **Detalle histórico que sigue en pie:** las figuras dibujadas en el Diseñador **antes del 14-ago**
  quedaron con el complemento por la migración 085 (guardaba 180−giro) y nadie las reconcilió; se
  detectan porque `angulos[k] + giro_k = 180`. El SVG del catálogo no las delata (dibuja desde
  `geometria.puntos`), pero el trazador del modelador sí lee `angulos` (`figura_puntos.js:1208-1210`) y
  el export manda ese número a aSa. Revisarlas queda **pendiente sin urgencia**.
Detalle en `docs/programa_modelador_3d.md` §DEF-18ago punto 5.

**Modelo de geometría** (campo `geometria` JSONB de `figuras_catalogo`):
```
{ dim:"2D"|"3D",
  tramos:[ {tipo:"recto",  lado, giro, sentido},              // línea
           {tipo:"arco",   lado, radio, barrido, sentido} ],  // curva (Plan curvas)
  puntos:[{x,y}...],          // WYSIWYG: render reproduce el dibujo exacto (no rota)
  etiquetas:[{tipo:"medida"|"letra"|"angulo", texto, x, y}] } // manuales (Plan curvas)
```
- **WYSIWYG:** `puntos` se guardan tal cual se dibujaron; el render los usa directo (no
  reconstruye desde heading=0, que rotaba la figura). Fallback a tramos para figuras viejas.
- El motor (`geometriaAPuntos`/`svgDesdePuntos`/`dibujarFigura`) es compartido por lienzo,
  galería, catálogo y Bar Manager. Vive en `window.disenadorMotor`.

**Render (antes "Fase 7"): HECHO.** El SVG se dibuja en el Diseñador, catálogo (tabla) y Bar
Manager (celda Figura). Vectorial, liviano, sin imágenes ni servidor. Estilo unificado
(90×72, pad proporcional, centrado).

### 4A.4.1 Curvas 2D + etiquetas + drag de nodos (HECHO)

- **Curvas 2D:** tramo `tipo:"arco"` (radio + sweep) → `<path>` SVG comando `A` (nativo).
  Control del radio = **slider**; botón **"Invertir lado"** (sweep 0↔1). Los vértices junto a
  un arco NO generan ángulo α (la curva ES el doblez). Guardado: `tipos_seg`/`radios_seg`/
  `sweeps_seg`. Params radio/cuerda/desarrollo NO van en el diseñador (la figura es solo FORMA;
  las medidas mm las aporta la barra concreta en Bar Manager).
- **Etiquetas manuales:** botón "Etiquetas" → abre un **canvas GRANDE** (reemplaza el área de
  dibujo) con la figura de fondo; se colocan/arrastran etiquetas de **medida (cota libre),
  letra (A-I de la data), ángulo (α1-α4)**. Halo blanco sutil. `disenador_preview_etiq.js`.
  Guardado: `geometria.etiquetas_preview`. Preview chico = solo ver.
- **Drag de nodos:** 2D (SVG) y 3D (raycast a esferas) — arrastrar vértices para modificar.

### 4A.4.2 Editor 3D (toggle 2D/3D) (HECHO — falta arcos 3D)

- **Activación:** botones **2D / 3D**. Three.js ON-DEMAND (solo al activar 3D).
- **Espacio 3D:** grilla + ejes XYZ rotulados (sprites), rotable con el mouse.
- **Dibujo por CLICKS** sobre un **plano de trabajo** (Piso XZ / Frontal XY / Lateral YZ;
  raycasting al plano; badge del plano activo). Se decidió clicks (no parámetros — más
  intuitivo). **ORTO:** snap a múltiplos de 45° dentro del plano (igual que 2D). **Drag de
  nodos** (raycast a esferas). **Snapshot FIJABLE** ("📸 Fijar vista": congela el ángulo que
  se verá/guardará). Panel de parámetros 3D (lado/largo/dirección).
- **Guardado:** `dim:"3D"` con nodos + tramos (lado/largo/dir) + puntos iso 2D + snapshot.
  Galería: badge "3D" + imagen del snapshot. Backend sin cambios (geometría es JSONB).
- **PENDIENTE: arcos/curvas 3D** (la "patita" final). Modelo ya contempla `tipo:"arco"`.

### 4A.4.3 Render 3D vectorial + mejoras de UX del editor (PLANIFICADO 2026-07-27)

**A) Migrar el preview/render 3D de FOTO (snapshot PNG) → SVG isométrico paramétrico.**
Hoy la miniatura de una figura 3D es una foto del canvas Three.js. Problemas: (1) no es
paramétrico — no puede escalar proporcional a las dimensiones reales (A=115) ni mostrar la
figura al tamaño que se fabricará; (2) deformación diagonal (antialiasing del PNG WebGL);
(3) el badge "3D" y las cotas quedan pegados sobre una foto, no integrados; (4) la cota de
arco 3D no funciona (no hay curva real que seguir, solo una foto).
**Solución (sin reinventar):** el modelo 3D YA guarda `nodos` (coords 3D) + `puntos` (proyección
isométrica 2D). Alimentar el **motor SVG del 2D** (`dibujarFigura`) con los puntos isométricos
→ dibujo vectorial de la figura 3D, igual criterio que el 2D. El **etiquetado ya es SVG** (letras/
ángulos/cotas/radios se dibujan sobre el lienzo con el registro; solo el FONDO es foto hoy) →
al cambiar el fondo de foto a SVG iso, el etiquetado se hereda tal cual Y la **cota de arco 3D
pasa a funcionar** (hay curva vectorial real). El editor 3D interactivo SIGUE con Three.js
(ahí se quiere rotación/perspectiva); solo el preview/catálogo pasa a SVG. Matiz aceptado: las
cotas acotan la VISTA isométrica (ángulo fijo estándar de dibujo técnico), no el 3D real — es
lo correcto para un catálogo/plano de fierro. **NO** buscar otra librería 3D (Babylon, etc.):
no aporta, ya tenemos los datos; el problema es solo usarlos. Descartar `SVGRenderer` de Three.js
(más pesado que la proyección iso que ya calculamos).

**B) Flujo de editor real (2D y 3D):** botón **"Nueva figura / Limpiar"** siempre visible +
banda/indicador **"✏️ Editando 305A"** al cargar una figura (hoy al cargar una 3D no hay forma
de vaciar ni señal de que se está editando algo cargado).

**C) Barra de etiquetado con botones (no desplegables):** un **botón por tipo** (6: cota, arco,
radio, diámetro, letra, ángulo) en vez del `<select>` de tipo. Para **letra/ángulo: avance
automático** (colocas → siguiente letra/ángulo libre; corregible). Más fluido que elegir en
dropdown cada vez. (Campo de texto libre descartado de primera: propenso a error; el avance
automático da el 90% del beneficio.)

**D) Salir del etiquetado en 3D:** hoy NO hay forma de salir del modo etiquetado en 3D (bug).
El botón "Etiquetar barra" debe alternar entrar/salir (o botón "Terminar etiquetado").

**E) Cota de arco 3D:** queda resuelta por (A) — con SVG iso hay curva real → la cota de arco
con offset funciona como en 2D. Sin (A), en 3D sería manual (2 clicks sobre la foto).

### 4A.4.4 Especificación TÉCNICA de A (render 3D vectorial) — para implementar sin iterar

> Estado: B/C/D aprobados y en curso. **A aprobado en concepto; esta spec detalla el CÓMO.**
> Objetivo: que quede a la primera. Implementar A de forma AISLADA (rama/commit propio).

**A.1 — Qué es la vista y cómo se genera.**
- El editor 3D interactivo (dibujar/rotar/clickear nodos) **SIGUE con Three.js, sin cambios**.
- El **preview + render de catálogo/galería/Bar Manager + (futuro) formulario de cubicación**
  pasa a ser un **SVG generado por proyección isométrica** de los nodos 3D. NO es foto.
- Función base ya existe: `_iso(p)` en disenador3d.js = proyección iso a 30°: `x=(px−pz)·cos(a)`,
  `y=py−(px+pz)·sin(a)`. El modelo ya guarda `geometria.puntos` = nodos proyectados con `_iso`.
- El motor SVG del 2D (`svgDesdePuntos`/`dibujarFigura`) debe aceptar esos puntos iso y dibujar
  la polilínea + arcos + nodos IGUAL que una figura 2D. Es el mismo motor; solo cambia el origen
  de los puntos (proyección de 3D vs figura plana).

**A.2 — Ángulo isométrico configurable por figura (DECIDIDO: selector 30/35/40 con preview).**
- Guardar en `geometria.iso_angulo` (grados; default 30). **Selector simple 30°/35°/40°** al
  crear/guardar la figura 3D. **Al presionar una opción, el PREVIEW se actualiza en vivo** para
  que el usuario vea cómo queda el render con ese ángulo antes de fijarlo. Ese ángulo queda
  guardado para TODAS las visualizaciones de esa figura en toda la plataforma (preview, catálogo,
  cubicación). Futuro (si las funciones de edición operan bien): permitir re-editar el ángulo;
  por ahora se fija al crear.
- `_iso` toma el ángulo de la figura en vez de la constante 30. Costo: nulo (un parámetro).

**A.3 — Paramétrico (lo que vale ORO para cubicación).**
- El SVG iso se dibuja desde los `nodos` (coords 3D). Si se pasan DIMENSIONES reales (A=115,
  B=80…), los nodos se ESCALAN proporcional a esas medidas antes de proyectar → la figura se ve
  al tamaño/proporción que se fabricará. Esto es lo que el formulario de cubicación (§4.7) usará:
  el cubicador ingresa medidas y ve la figura real. Con foto era imposible.
- La figura del catálogo es la PLANTILLA (forma); las medidas mm las aporta la barra concreta
  (misma lógica que el 2D — decisión ya tomada en 5M.8.7 A4).

**A.4 — Etiquetado: modelo AUTOMÁTICO (redefinido con Eugenio 2026-07-27, aplica 2D Y 3D).**
El motor SVG es compartido → esto se implementa una vez y sirve a ambos. Reglas:
- **Letras de lado: AUTOMÁTICAS siempre** (A, B, C…), con ajuste manual opcional (reordenar/
  renombrar, útil en curvas). La LETRA representa la cota del lado recto → **los lados rectos NO
  llevan cota de medida** (redundante). Ya existe en 2D (`svgDesdePuntos` dibuja las letras).
- **Ángulos:** sin cambios — convención aSa (solo especiales ≠90 en la bisectriz del vértice).
- **ARCO → 4 COTAS AUTOMÁTICAS** (un arco es 1 segmento pero requiere 4 dimensiones para quedar
  definido): (1) **proyección horizontal** = recta entre los dos nodos extremos, (2) **proyección
  vertical** = sagita del arco (medio cuerda→guata) dibujada AL COSTADO, (3) **desarrollo** = curva
  paralela al arco con offset, (4) **radio** = medio cuerda→arco inclinado 45°. Se generan solas
  cuando hay un segmento curvo, derivando de la geometría del arco (NO se dibujan a mano). El
  "problema de la elipse" NO existe: la cota del arco COPIA la línea del arco YA proyectado (con
  offset), sea círculo o elipse en la proyección — sigue lo que está dibujado.
- **Modo etiquetado MANUAL:** queda solo para casos que lo necesitan (reordenar parámetros en
  curvas, ajustar posición de una letra). No es el flujo principal — la mayoría queda automático.
- Coords: las etiquetas manuales se colocan sobre el SVG iso (no sobre foto), coords relativas a
  ese espacio (como el 2D relativo a p0). El registro de etiquetas no cambia.

**A.4.1 — Ganancia:** esto SIMPLIFICA la creación de barras. Con figuras 3D sin arco (las más),
el usuario dibuja y ya tiene letras + geometría sin etiquetar nada. Con arco, las 4 cotas salen
solas. El etiquetado manual pasa de "obligatorio" a "excepcional".

**A.4.2 — Las cotas del arco SIEMPRE se dibujan (aclarado Eugenio 2026-07-27).**
Las 4 cotas del arco se DERIVAN de la geometría del segmento curvo → se dibujan SIEMPRE, en
cualquier modo (normal o etiquetado manual). No viven en `_etiquetas`, se recalculan del dato del
arco. Por eso NUNCA se pierden y el usuario NO tiene que volver a dibujarlas — que era la
preocupación. Lo ÚNICO que el modo etiqueta-manda oculta/gestiona son las LETRAS (para que el
usuario ponga las suyas). NO se reordenan letras, NO se "materializa" nada — era una confusión
mía. Regla simple: cotas de arco = siempre automáticas y persistentes; letras = automáticas con
override manual; el arco dibujado (con sus cotas) es intocable por el etiquetado.

**A.5 — Data 3D existente: DESCARTADA (decisión Eugenio).** Solo hay 1 barra 3D de prueba; el
usuario la elimina. Empezamos limpio con SVG iso — sin migración ni fallback de snapshot para
data vieja. (El `snapshot` puede conservarse en el modelo por si se quiere una foto de respaldo,
pero el render pasa a ser SVG iso para todas.)

**A.6 — Qué se conserva y qué se elimina.**
- CONSERVAR `snapshot` en el modelo (fallback + no romper data vieja). No es obligatorio generarlo
  para figuras nuevas si el SVG iso lo reemplaza, pero mantenerlo no cuesta.
- El editor 3D Three.js, el fijado de vista, el encuadre: se mantienen (para dibujar).
- Se elimina la DEPENDENCIA del preview/catálogo respecto a la foto (pasa a SVG).

**A.7 — Alcance del cambio (archivos).**
- `disenador3d.js`: exponer `nodos`/`puntos` iso + el `iso_angulo`; punto de entrada al etiquetado
  sobre SVG iso en vez de sobre foto.
- `disenador.js`: `svgDesdePuntos`/`dibujarFigura` — asegurar que dibujan bien los puntos iso
  (arcos incluidos); el modo etiquetado usa SVG iso de fondo (no `_fondoImagen` foto).
- `index.js` (catálogo) + galería + Bar Manager mini: usar `dibujarFigura(puntos_iso)` para las 3D
  en vez de la `<img>` del snapshot.
- Registro etiquetas: sin cambios (ya es agnóstico al fondo).

**A.8 — Riesgos / casos borde.**
- **Arco proyectado (RESUELTO, no era problema):** el arco de la barra se dibuja en el SVG iso con
  la forma que tenga (círculo o elipse según la proyección). Las cotas del arco (cuerda/vert/horiz/
  radio) se derivan de la geometría y se dibujan sobre esa curva ya proyectada. No hay que "resolver
  la elipse" — se copia lo dibujado. Descartada la preocupación inicial.
- **Las 4 cotas del arco (definición final, Eugenio 2026-07-27):**
  (1) **proyección horizontal** = recta que conecta los DOS NODOS extremos del arco (la cuerda
  directa entre extremos, NO bounding box);
  (2) **proyección vertical** = la sagita/flecha del arco (del medio de la cuerda a la guata,
  perpendicular a la cuerda), pero DIBUJADA AL COSTADO del arco (desplazada lateralmente), no al
  centro;
  (3) **desarrollo** = curva paralela al arco con offset (copia el arco ya proyectado);
  (4) **radio** = del medio de la cuerda al arco, inclinado ~45° (para no confundirse con la vertical).
  Todas se calculan en 3D y se proyectan con `_iso` (nunca se reconstruyen con SVG 'A' en 2D, que
  se descalibra). Probar que se posicionan legibles — el ángulo iso configurable (A.2) ayuda.
- Figuras muy "planas" o con nodos superpuestos en la proyección: no es error, solo visual; el
  ángulo configurable mitiga.
- **Orden de implementación sugerido:** (1) render SVG iso de figuras RECTAS + letras automáticas
  (el 90% de casos, prueba el núcleo); (2) selector de ángulo iso con preview en vivo; (3) las 4
  cotas automáticas del arco; (4) etiquetado manual sobre SVG iso; (5) enganchar catálogo/galería/
  Bar Manager a `dibujarFigura(iso)`. Cada paso verificable.

### 4A.5 Permisos

- **Ver catálogo:** admin + miembros (rol `miembro`; lo consumen para editar/filtrar barras).
- **Crear/editar figuras (Diseñador):** admins + editores extra por email (`_FIGURAS_EDITORES_EXTRA`
  en catalogo.py — override para cubicadores que ayudan a poblar, ej. Nicolás López). **Eliminar:
  solo admins.** Pendiente "bien hecho": permiso configurable en Admin.

---

## 5. CALUGA: OBRAS — el panel de cada obra (DISEÑO 19-nov, por validar)

> Reemplaza los borradores «Mis Proyectos» (F7) y «Programa de Obra» (F8): eran la misma obra
> vista dos veces. Origen: usuario 19-nov, respuestas 14 y 17–19: *«tenemos que ir pensando en
> la caluga que tenemos definida de programaciones de obra… después queremos agregar
> programaciones, control de documentos… conviene un control de documentos trabajados con la
> herramienta… Esta caluga es donde creo debe poder meterse el cliente, capaz las aprobaciones
> del cliente las hacemos en este mismo panel. Así como disponibilizar un tab (que después pueda
> enviarse a una APP) para que el cliente pueda ir a hacer sus revisiones en terreno».*
> Sin maqueta: se construye directo en la página (usuario 19-nov, respuesta 16).

> **Obras y Proyectos son dos calugas distintas (decisión 3-dic).** [Usuario 3-dic: «el proyecto no
> debiera aplicar si es solo C&D, ese es como nuestro servicio de línea… Proyecto es para el servicio de
> detallamiento, BIM o donde creamos planos por los que cobramos… son 2 calugas distintas, proyectos y
> obras. En obras va el protocolo»; «el protocolo no ha cambiado» (Excel 20250326 - Protocolo 2025)]
> - **Obras** = el suministro: corte y doblado (la línea base), y se amplía con secciones de pre-armado y
>   mallas cuando la obra los lleva (en el pre-armado los planos no se cobran). Es la obra de aSa. Aquí van
>   el **protocolo de cubicación** (lo primero), planos, pedidos, y después aprobaciones del cliente
>   (cubicaciones, recepción de material, protocolos de instalación) y control documental. «Mis obras»
>   **sigue** en la caluga ArmaScanner (el control de lo que se sube con la herramienta); Obras muestra el estado
>   global de cada obra agregada (usuario 4-dic). La ven cubicadores y USC; el cliente, partes, más adelante.
>   El protocolo lo llena el cubicador desde esta caluga, proyectándolo en la reunión con el cliente; el
>   registro de acuerdos alimenta después al escáner de muros.
> - **Proyectos** (futura) = servicios donde se cobran los planos: detallamiento, BIM. Control documental
>   y modelo con incidencias (IFC + BCF, CDE simplificado según ISO 19650). Puede apuntar a una obra.
> - **CRM** (futura) = oportunidades; una ganada pasa a obra (suministro) o a proyecto, según el servicio.
> - Nombre en la base: la tabla `proyectos` guarda **obras** (aSa); la caluga Proyectos usará otra tabla.

> **Construido (3-dic; rehecho 4-dic, programa 7.8, 8.1 y 8.2).** La caluga **Obras** (registry `obras`,
> `tabs/obras_registro.html`, `features/obras_registro/`) la ven los usuarios internos (admin, admin_calidad,
> jefe_servicio, miembro, cubicador, usc, externo); el cliente, no. **No es Mis obras de ArmaScanner**: el 3-dic se
> mudó Mis obras acá por error; el 4-dic volvió a su caluga tal como estaba (el control de lo que se sube con
> ArmaScanner) y sin protocolo. [Usuario 4-dic: «la caluga de armascanner es para controlar lo que se sube con
> armascanner, NO TIENES QUE SACARLO»; el protocolo «NO DEBE IR en armaScanner, aunque ArmaScanner debe poder
> consultarlo»] Pestañas:
> - **Obras**: buscador y «Agregar obra» (de las obras de aSa; cualquier usuario interno; entra por
>   `programacion.adoptar_obra`). Sólo se ven las obras agregadas (mig 191, `obras_registro`; la obra es el
>   **trabajo de aSa**, no una fila de `proyectos`: un trabajo puede tener varias obras en ArmaHub, San Pablo son
>   tres, y se suman). Columnas, en toneladas: **ArmaScanner** (csv subido por ArmaScanner) · **A Detailer** (csv del
>   resto) · **Despieces** (`manual`) · **Despieces 3D** (`enfierrador`/`template`) · **Solo aSa** · **Total en aSa**
>   · **Barras** · Protocolo (sin protocolo, el botón «Llenar protocolo», 7-dic). [Usuario 4-dic] **Total en aSa** = lo cubicado en aSa, sin cancelados ni eliminados y
>   sin el gemelo «- BARRAS»; **Barras** = el gemelo (mismo código con B), al lado del total, nunca dentro; **Solo
>   aSa** = Total en aSa − lo de ArmaHub (lo ingresado directo en aSa; aSa no guarda de dónde vino cada pedido, así
>   que es una resta por obra). Si ArmaHub tiene más que aSa, Solo aSa queda en 0 y la diferencia se marca «por
>   pasar a aSa». Sin borradores. Medido el 4-dic: San Pablo 596,7 t en aSa, 86,0 t por ArmaHub, 510,7 t solo aSa,
>   20,5 t de Barras; lo de ArmaHub coincide con lo exportado a aSa (`export_log`) en las 8 obras revisadas.
>   **En bloques** [usuario 4-dic: «separaciones que permiten mejorar la visualización»], con título por bloque y
>   línea vertical entre bloques: Obra · **Cubicación (t)** (las 4 herramientas y Solo aSa) · **aSa (t)** (Total y
>   Barras) · Protocolo · **Producción en aSa (t)**, a continuación del protocolo, con los **estados de aSa tal cual**
>   [usuario 4-dic]: Open · Processed · Shipped (con su % del total) · Incomplete (la columna sólo si alguna obra lo
>   tiene); sin cancelados ni el gemelo «- BARRAS». KPIs: Obras · Total en aSa · Shipped (% del total) · Solo aSa
>   (% del total) · Protocolos cerrados. Sin kg/m² por ahora (usuario 4-dic: llegará cuando ArmaScanner sea la única
>   forma de trabajo).
>   Al pie, la fila **Total** (10-dic, usuario: «un resumen con los totales cubicados con cada sistema»): cada columna
>   sumada sobre las obras a la vista (sigue a la búsqueda) y, bajo cada sistema, Solo aSa y Shipped, su % del total
>   en aSa («< 1 %» si no llega a uno).
> - **Estado de obra** (clic en la fila; 7-dic, antes «ficha» y su pestaña «Resumen»): la ventana de la obra. Su
>   primera pestaña, **Estado de obra**, lleva KPIs (Total en aSa · Solo aSa · Pasó por ArmaHub · Barras) y 4
>   tarjetas: **Obra** (estado en aSa, quién la agregó, código de Barras, obras de ArmaHub del trabajo),
>   **Cubicación** (por herramienta, con % de aSa), **Producción en aSa** (próxima entrega = fecha prometida más
>   cercana desde hoy de lo no despachado; último despacho = la fecha de despacho más reciente; tabla por estado de
>   aSa de la obra y de Barras) y **Gestión** (el protocolo, con «Ver protocolo» o, si no tiene, «Llenar protocolo»:
>   los dos llevan a la pestaña Protocolos con la obra abierta; después control documental).
>   Debajo, el **Edificio** [usuario 7-dic: «una matriz con tejas y con sus estados… como se ven en la auditoría…
>   acá no queremos ver hallazgos ni errores, pero sí el desglose de los CC, sus estados»]: el **Edificio de obra
>   (componente común, §16.1)**, el mismo edificio en corte de Deep Audit, no una copia: `shared/edificio_obra.js`
>   lo pinta en las dos pantallas y `edificio_obra.edificio_vivo` (con `leer_ccs` y `en_su_lugar`, los mismos de la
>   auditoría) lo arma. Se lee de aSa
>   **en vivo** al abrir la ventana (la obra y su «- BARRAS»; no hace falta auditar), con el estado con palabra, el
>   detalle al pasar el mouse y abajo la lista (Reposiciones · Adicionales · Barra en punta · Sin piso o ciclo en el
>   nombre). Sin hallazgos, sin «Reubicar» y sin ventana del CC; lo reubicado a mano en Deep Audit (§16.5) se ve donde
>   se puso. Mientras lee: «Leyendo aSa…»; si la lectura falla: «No se pudo leer aSa.» con «Reintentar»; si pasan
>   60 s sin respuesta: «aSa no responde.» con «Reintentar» (ver **Tiempo máximo**, abajo).
>   **Por cubicador** (7-dic, segunda tanda) [usuario: «reflejar de alguna forma qué cubicador cubicó qué cosa»]:
>   - «Color: Estado · Cubicador», junto a la leyenda; por omisión, Estado. Por cubicador, un color por persona, la
>     misma función de Deep Audit (`edificio_obra.js colorCubicador`; la paleta, en §16.1); sin DetailPerson en aSa,
>     «—» en gris propio. La ficha va teñida con el color de quien la cubicó (el fondo, además del borde); la pastilla
>     de estado no cambia.
>   - Debajo del edificio, antes de las listas, la tabla **Por cubicador**: Cubicador · CC · kg · % de la obra, el de
>     más kilos primero (`edificio_obra.cubicadores_obra`, que reusa `por_cubicador`, el de los indicadores de Deep
>     Audit). En «Color: Cubicador» cada fila lleva su punto de color.
>   - **El nombre de la persona** (7-dic, cuarta tanda), no el usuario de aSa: el de toda ArmaHub (`nomCub`,
>     shared/cubicadores.js, con el mapa de `GET /cubicadores/nombres`: jrodriguez → J Rodriguez, HMONDACA → H Mondaca),
>     en la leyenda, la tabla y el detalle al pasar el mouse. El Estado de obra no lo pedía y mostraba el login tal cual.
>   **Velocidad y tope** (7-dic): el 7-dic HOSPITAL ILLAPEL (aSa 2010159, 438 CC con su «- BARRAS») tardó 59 s en
>   producción. Las 4 consultas a aSa (resumen y planta de la obra y de su «- BARRAS») iban en fila: ahora van a la
>   vez (`edificio_obra.leer_ccs`) y lo leído se guarda 5 minutos por obra (`edificio_obra.leer_edificio`; lo reubicado
>   se lee siempre de la base, un error no se guarda). Medido desde fuera de Render contra aSa y la base reales: en
>   fila 5,1 s, a la vez 2,2 s, al volver a abrir 0 s. Cada respuesta trae cuánto tardó cada parte (cabecera
>   Server-Timing: base, aSa o guardado, armar) y queda en el log. aSa no da más de 500 filas por consulta: la planta
>   se pide por páginas de 500 hasta 5.000 filas por obra; si una obra pasa, el edificio dice «Despacho incompleto: aSa
>   tiene más filas de planta de las que se leen.».
>   **Tiempo máximo** (7-dic, cuarta tanda): la primera vez después de un despliegue la ventana quedó más de 9 minutos
>   en «Leyendo aSa…». La lectura no tenía tope: la consulta agregada espera hasta 150 s (la espera de una carga de
>   año) y se reintenta una vez (unos 5 minutos); cada página de planta, 20 s y su reintento (unos 43 s, hasta 10
>   páginas); y la pantalla esperaba sin límite. Ahora la pantalla deja de esperar a los 60 s («aSa no responde.» y
>   «Reintentar»; si lo leído llega después, se pinta igual). El servidor lee con tope de 90 s
>   (`edificio_obra.LIMITE_EDIFICIO`): cada consulta espera a lo más lo que queda, la planta no pide otra página pasado
>   el tope y a los 90 s se corta (502); si lo leído llega antes, queda guardado y «Reintentar» lo
>   trae al tiro. «Reintentar» mientras el servidor sigue leyendo esa obra espera esa misma lectura, sin pedirle todo
>   de nuevo a aSa. Deep Audit lee sin tope, como siempre. La ventana ya no tiene pestaña Protocolo (7-dic: el protocolo vive en un
>   solo lugar, la pestaña Protocolos). «Quitar de Obras» (administración) no borra nada: protocolo y barras quedan.
> - Rutas `/obras/registro` (obras_registro_api.py; lógica en obras_registro.py). `GET /obras/registro/{job}/edificio`:
>   el edificio (interno, como la ventana; 404 si la obra no está en Obras, 502 si aSa no responde; aSa se lee sin
>   conexión a la base abierta). Tests: test_obras_registro.py y test_edificio_obra.js.
> - **Protocolos** (7-dic; reemplaza la pestaña «Plantilla» y la pestaña Protocolo de la ventana de la obra). [Usuario
>   7-dic: «No debe llamarse plantilla, debe llamarse protocolo de cubicación… Usemos el mismo formato de los cursos…
>   con las distintas secciones del protocolo. Siendo la primera la data general de la obra… tenía demasiadas cosas en
>   un formato que no entendí y no vi imágenes. Deberíamos renderizar las barras donde necesitemos explicitar el tipo
>   de barra… me parece bien tener el tab de protocolos, ahí no agregamos obras. Solo podemos agregarle protocolo a
>   las obras que están disponibles y sin este… mostramos listado solo de las obras que tienen protocolo»] Para todos
>   los usuarios internos; el protocolo vive sólo acá. Tres vistas en la pestaña (`protocolos.js`):
>   - **La lista**: KPIs Protocolos · Borrador · Revisados con el cliente · Cerrados (siguen a la búsqueda); buscador;
>     tabla sólo con las obras que tienen protocolo: Obra (cliente · aSa) · Estado (etiqueta) · Versión · Avance
>     (barra y «n de N») · Actualizado (lo último entre creado, guardado, revisado y cerrado) · Abrir. A la derecha,
>     «Protocolo de cubicación (base)» (sólo admin y admin_calidad) y «Agregar protocolo» (primario).
>   - **Agregar protocolo**: ventana con buscador (§2.4, nunca un desplegable largo) entre las obras de la pestaña
>     Obras que no tienen protocolo (Obra · Cliente · Código aSa · «Agregar»). Elegir una crea la versión 1, en
>     borrador, desde la base vigente, y la abre. Sin base publicada lo dice. No se agregan obras acá.
>   - **Un protocolo**, en el formato de Cursos (§17): cabecera «← Todos los protocolos» · obra (cliente · aSa) ·
>     barra de avance; la barra de acciones a la vista (estado, versión, «Base vN · sello», versiones, Actualizar a la
>     base vN, Marcar revisado, Guardar, Volver a borrador, Cerrar protocolo, Nueva versión); a la izquierda el índice
>     de secciones con «respondidos/total» y ✓ cuando está completa; a la derecha **una sección a la vez** («Sección n
>     de N», título, criterios, Anterior · n / N · Siguiente; también las flechas del teclado cuando no se escribe).
>     La primera sección es siempre **Datos de la obra**: lo que ArmaHub y aSa ya saben (obra, cliente, constructora
>     si es otra, código aSa, pisos y ciclos del programa con su primer despacho, protocolo creado), que no se
>     edita, junto con los criterios de la sección de la base que se llame así; si la base no la tiene, la sección
>     sólo muestra lo del sistema. El filtro «Ver Todos · Pendientes» se quitó: el índice dice qué falta en cada
>     sección. Los protocolos que ya existían se abren igual.
>   - **«Datos de la obra» como formulario compacto** (8-dic, `formulario.js`; reemplaza el recuadro gris «De ArmaHub
>     y aSa» y los criterios uno bajo otro). [Usuario 8-dic: «Te falta diseño. Los datos de la obra debieran ser un
>     formulario compacto (como una UI) no líneas sobre líneas»; y seguir el acta del Excel «Protocolo 2025», hoja
>     «Protocolo 2024», filas 3-14.] Un acta en dos columnas, cada campo en una fila «rótulo · respuesta ·
>     Observación»: a la **izquierda** lo que identifica la obra (Obra, Código aSa, Cliente y Constructora del
>     sistema; después los criterios de texto: Ubicación, Administrador de obra…); a la **derecha** las cifras (los
>     criterios de número, con la unidad como sufijo del campo) y después Pisos, Ciclos y Protocolo creado del
>     sistema. **Debajo**, una fila cada uno: el sí / no (botones segmentados) con su complemento al lado y las
>     opciones cortas; la tabla y lo que lleva croquis o figura, a lo ancho. Lo del sistema va en el mismo formato,
>     en gris y sin control. Nada fijo por clave, sólo reglas sobre lo que dice la base (iguales en `formulario.js`
>     y en `protocolo.acta_de_la_obra`, que arma el PDF): **campo** = texto, número, sí / no, fecha o pocas
>     opciones (≤ 40 caracteres entre todas), sin croquis ni figura; texto a la izquierda, número a la derecha, lo
>     demás abajo; **complemento** = el criterio cuyo texto repite el del anterior seguido de dos puntos («Ciclos
>     constructivos torre: fecha de entrega» tras «Ciclos constructivos torre») va en la misma fila, rotulado con lo
>     que sigue («Fecha de entrega»). La observación: un botón pequeño «Observación» al final de la fila; abierta o
>     escrita, una línea en cursiva bajo el campo. Bajo 900 px, una columna; en el teléfono, el rótulo arriba. En el
>     modo reunión, rótulo de 220 px y letra de 18 px. El título «Acta de inicio de cubicaciones» y los encabezados
>     del Excel no se repiten: la sección ya se llama «Datos de la obra». Las demás secciones no cambian.
>   - **La base** («Protocolo de cubicación (base)», antes «Plantilla»; sólo admin y admin_calidad): el mismo formato
>     (índice de secciones con cuántos criterios tiene cada una y «Agregar sección»; la sección a la vista con su
>     título, Subir · Bajar · Quitar sección y sus criterios con «Editar»). Versiones borrador · vigente · anterior;
>     tipo de respuesta (una opción · varias · sí/no · número · fecha · texto · tabla); «Guardar» deja borrador,
>     «Publicar» la deja vigente, «Descartar borrador». **Fecha** (8-dic): el control de fecha del navegador; se
>     guarda AAAA-MM-DD y se muestra dd-mm-aaaa (pantalla y PDF). En «Datos de la obra», sobre los criterios, la
>     **vista previa** del formulario como lo verá el protocolo, al día mientras se edita. Sin base, «Cargar base
>     inicial» sube el Excel «Protocolo 2025» (`armahub/data/protocolo_2025.json`, 6 secciones, 48 criterios, 28
>     croquis a R2 en `protocolo/croquis/inicial/`; desde el 8-dic las dos fechas de entrega de los ciclos son
>     Fecha). **Producción** tiene vigente la v1 cargada el 3-dic, con esas dos entregas como texto: se ven igual
>     en el acta (la regla del complemento no depende del tipo), pero para el control de fecha hay que publicar una
>     v2 con esos dos criterios en «Fecha» y después «Actualizar a la base v2» en cada protocolo en borrador.
>     Nada del contenido vive en el código. En la base y en los avisos del servidor ya no dice «plantilla»; las rutas
>     y las tablas conservan el nombre.
> - **Croquis y figuras** (7-dic): los croquis se ven a tamaño legible: el del criterio a 200 px de alto; cada opción
>   es una tarjeta (croquis de 190 px, la figura y el nombre) y el croquis muy apaisado (más de 3 a 1, la malla de un
>   muro entero) ocupa la fila completa. La opción elegida lleva borde verde y la etiqueta «Elegida». **Figura**:
>   campo opcional `figura` en cada criterio y en cada opción de la base: el código de una figura del Catálogo
>   Armacero, en mayúsculas, que se dibuja con el render de ArmaHub (`figura.js` sobre `_bmFiguraSvg` de
>   barmanager.js, el mismo de Bar Manager y Auditorías; nunca una imagen) junto al croquis, con su código debajo.
>   En la base se escribe en «Figura» (con la lista de códigos del catálogo al escribir) y se dibuja al lado
>   mientras se escribe. Al guardar, un código que no está en el catálogo se rechaza («No están en el Catálogo
>   Armacero: …») y uno con espacios o «~» (la marca de las figuras retiradas) no es un código. Sin figura no se
>   dibuja nada. La base vigente no se tocó: **propuesta de figuras por confirmar** (sacada de los croquis): Trabas
>   de muro 103B · Soportes de losa 105D · MH muro simple T1 104B, T2 105C · MH encuentro L T1 102A, T2 103A, T3
>   103A, T4 103D · MH encuentro T T1 102A, T2 103A, T3 103D, T4 103D · MV remate superior T1 103A, T2 102A, T3 103D,
>   T4 103D · MV remate inferior perimetral T1 103A, T2 103D, T3 103D · MV remate inferior interior T1 102A, T2 103D,
>   T3 103D · Disminución de espesor concéntrico y excéntrico T1 103D, T2 103A, T3 102A.
> - **Desde Obras**: en la lista, la columna Protocolo muestra «Llenar protocolo» en la obra sin protocolo (con base
>   publicada): lleva a Protocolos, crea la versión 1 y la abre. Las que tienen protocolo muestran su estado como
>   antes. En la ventana de la obra, Gestión: «Ver protocolo» / «Llenar protocolo», al mismo lugar.
> - **Modo reunión, PDF y Enviar** (7-dic, programa filas 8.3 y 8.4): tres botones en la barra del protocolo, para
>   cualquier versión y estado. El PDF y el correo llevan lo guardado: lo escrito se guarda antes.
>   - **Modo reunión**: el protocolo a pantalla completa (la del navegador si la da; si no, la vista fija sobre toda
>     la ventana), una sección a la vez, sin índice ni «← Todos los protocolos», con letra grande (criterio 21 px,
>     título 34 px), croquis más altos (300 px el del criterio, 270 px el de la opción) y la figura un tamaño más
>     grande. Se sigue respondiendo y guardando, y se pasa de sección con Anterior / Siguiente o las flechas. Sale con
>     «Salir del modo reunión», con Esc o al dejar el protocolo.
>   - **PDF** (`protocolo_pdf.py`, la hoja de los informes: `hoja_pdf.HojaPDF`): se abre en otra pestaña. Cabecera
>     «Protocolo de cubicación», la obra (cliente · aSa) y el estado en etiqueta de color (borrador ámbar, revisado
>     azul, cerrado verde); versión y base, avance («n de N criterios respondidos») y los sellos creado · guardado ·
>     revisado · cerrado. Después las secciones como en pantalla. «Datos de la obra» primero, como el acta (8-dic):
>     dos columnas rótulo · valor (la izquierda y la derecha de la pantalla, con lo de ArmaHub y aSa), debajo cada
>     campo con su complemento al lado y la observación en cursiva bajo el valor; lo que no es campo, como los demás
>     criterios. En las otras secciones, cada criterio con su número, su texto, la respuesta en texto (las tablas
>     como tabla; sin respuesta, «Sin respuesta» en ámbar), la figura por su código («103B (Catálogo Armacero)»: el dibujo es del render web),
>     la observación y el croquis del criterio y el de la opción elegida (36 mm de alto; el muy apaisado, al ancho de
>     la hoja). Un criterio no se separa de su croquis entre hojas. Un croquis que no se pudo leer dice «No
>     disponible». Nombre: «Protocolo de cubicación - <obra> - v<n>.pdf».
>   - **Enviar**: ventana «Enviar protocolo» con la obra, la versión, su estado y «PDF adjunto»; «Para» (correos
>     separados por coma, punto y coma o espacio; hasta 10; parte con los del último envío de la obra), «Mensaje
>     (opcional)» y «Enviar»; debajo, **Envíos**: Fecha · Versión · Para · Envió, el último primero («Sin envíos.»
>     si no hay). Sale por el correo de ArmaHub (mailer.py, el de siempre) con el PDF adjunto; la respuesta del
>     cliente vuelve a quien lo mandó (reply-to). Asunto «Protocolo de cubicación · <obra> · versión n»; el cuerpo:
>     la obra, el mensaje y «Se adjunta el protocolo de cubicación de la obra, versión n (estado), en PDF». Sin
>     correo configurado dice que no lo está (503); un correo mal escrito se rechaza diciendo cuál (400); si el
>     envío falla, lo dice (502) y no queda anotado.
> - Estados borrador → revisado con el cliente → cerrado (de revisado se vuelve a borrador); sólo el borrador de la
>   última versión se edita; cerrado, «Nueva versión» hereda las respuestas que sigan valiendo; «Actualizar a la
>   base vN» pasa el borrador a la base vigente. Guardado no destructivo (sólo los criterios enviados) y bitácora en
>   `audit_log` (crear, guardar, estado, nueva versión, actualizar base, publicar, carga inicial, PDF, envío). Lo edita cualquier
>   usuario interno (no hay rol «cubicador»).
> - Datos: mig 176 (`protocolo_plantillas`, `protocolos`) y mig 193 (`protocolo_envios`: id_proyecto, versión,
>   estado al enviarla, para, asunto, enviado_por, enviado_el; sólo crea). Rutas `/protocolo/...` (protocolo_api.py;
>   lógica en protocolo.py; el PDF en protocolo_pdf.py). `GET /protocolo/obras` trae por obra su estado, versión,
>   avance, nombre, cliente, código y actualizado; `GET /protocolo/obra/{id}` trae también el registro de envíos
>   (`envios`). `GET /protocolo/obra/{id}/pdf?version=n` y `POST /protocolo/obra/{id}/enviar` {version, para,
>   mensaje}. `GET /protocolo/obra/{id}/vigente` (la lista plana de criterios acordados) queda lista para la fila
>   8.5. Front: `features/obras_registro/` protocolos.js (la pestaña), protocolo.js (un protocolo y el modo
>   reunión), envio.js (PDF y Enviar), plantilla.js (la base), figura.js (la figura). Tests: test_protocolo.py y
>   test_protocolo.js.
> - Pendiente: lectura desde ArmaScanner (8.5), acceso del cliente. Las figuras propuestas para Muros quedan
>   reemplazadas por los casos mínimos (9-dic, §5.3); las de trabas y soportes van en la base v2 (mig 194) y se dibujan
>   fila por fila; el PDF lleva los dibujos (9-dic, bloque B del Detalle de armadura, §5.3).

### 5.1 Propósito

Un solo lugar por obra donde trabajan el área de cubicación, la obra y, después, el cliente:
qué se programa, con qué criterios se cubica, qué planos se trabajaron y cuál es su última
versión, qué pedidos salieron y cómo se recibió el fierro en terreno.

La caluga **Programación** (28-sep) sigue siendo la vista del área (todas las obras, por
semana). La pestaña Programa de esta caluga muestra los mismos datos (`tareas_programacion`)
filtrados por la obra: no hay dos programas.

### 5.2 Qué es una obra

- La obra **viene de aSa Studio**: se adopta desde el espejo `asa_obras` y queda en
  `proyectos` con su `asa_job_id` ([integracion_asa.md](integracion_asa.md) §4.1). En ArmaHub
  no se crean ni administran clientes.
- Ficha: nombre, cliente y constructora (de aSa), usuarios asignados con su rol en la obra
  (`proyecto_usuarios`: admin · usc · cubicador · externo · cliente), estado.
- Acceso: cada usuario ve sólo las obras asignadas (admin y admin_calidad, todas). El
  ownership se valida en backend.

### 5.3 Pestañas

Estructura de pantalla según DESIGN_RULES: encabezado de la obra (nombre, cliente, estado) →
pestañas con indicador verde → filtros → contenido. Tarjetas blancas sobre fondo gris, tablas
compactas.

| Pestaña | Contenido | Interno | Cliente |
|---------|-----------|---------|---------|
| Estado de obra (antes Resumen; hecho 7-dic con KPIs, 4 tarjetas y el edificio, ver arriba) | Ficha; KPIs en grupo de 4: kg pedidos, planos trabajados / vigentes, ciclos cubicados / programados, reclamos abiertos; últimos movimientos | Ve | Ve (sin reclamos) |
| Programa | Ciclos y sectores con fecha de despacho y estado (disponible · programada · cubicada). El pedido enviado desde ArmaScanner marca cubicado solo | USC edita | Ve fechas |
| Protocolos (pestaña de la caluga, 7-dic; antes Protocolo en la ventana de la obra) | La lista de las obras con protocolo y «Agregar protocolo»; cada protocolo en formato Cursos (índice y una sección a la vez, «Datos de la obra» primero, como formulario compacto en dos columnas desde el 8-dic; croquis y figuras); la base editable de la empresa («Protocolo de cubicación (base)»); versiones y estados (borrador · revisado con el cliente · cerrado) — hecho 3-dic, rehecho 7-dic; modo reunión, PDF y correo con registro de envíos — hechos 7-dic (programa §8.11); Detalle de armadura, criterios obligatorios, trabas y soportes dibujados y PDF con láminas — 9-dic (abajo, programa 8.6) | Edita cualquier interno | Sólo lectura, aprueba (después) |
| Planos | Los planos terminados de la obra (autor, versión, barras, kg), «Ver plano» (PDF en modal), reemplazos, «Enviar pedido» (§5.4) | Ve; trabaja en ArmaScanner | Vista previa (después) |
| Pedidos | Cargas de despiece de la obra (`imports`) con su origen (ArmaScanner, A Detailer, manual), plano, ciclo, kg | Ve | No |
| Terreno | Protocolo de entrega de enfierradura por elemento y ciclo: lista de chequeo, fotos, observaciones y aprobación. Pensada para pasar a la App Terreno (F13) | Ve | Revisa y aprueba |

**Detalle de armadura (9-dic, programa 8.6).** Componente común `static/js/shared/detalle_armadura.js` (global
`DetalleArmadura`, estilos `.dar-*` en `detalle_armadura.css`), reutilizable como `edificio_obra.js`; su primer uso es
el protocolo. [Usuario 9-dic: reemplazar los croquis «Tipo 1-4» de Muros por casos dibujados donde se elige la figura
de cada barra; una lámina de MV muestra junta cómo remata arriba y cómo nace abajo, sin separarla en casos.]
- **El dibujo**: el hormigón por piezas (rectángulos en cm, gris con su contorno; cortes de la ventana en
  segmentado) y cada barra ajustada al hormigón por el motor del Modelador (`ModeladorReglas.expandirComponente`:
  la figura, su caja, su cara y hacia dónde remata), con su color y su número. El lado que corre a lo largo del
  hormigón es el más largo del dibujo de la figura en el catálogo (`lado_dominante`; en la 105B es C, y B y D cruzan
  el muro); con un empate decide el motor, que supone B. Lámina: el detalle armado a la
  izquierda y las barras aparte a la derecha, con el render de ArmaHub (`_bmFiguraSvg`; el lado largo sólo con su
  letra y acortado, los demás con su medida: «C 15»). Una barra que se sale del hormigón dice «No calza»; un código
  que el motor no sabe dibujar, «Sin dibujo». Sin respuesta, sólo el hormigón.
- **La elección**: un botón por solución sugerida («2 × 104B») y «Especial»: la figura de cada barra, con buscador
  entre las figuras que el motor dibuja. La respuesta guarda la figura de cada barra (`{modo: 'sugerido', sugerido,
  figuras}` o `{modo: 'especial', figuras}`) para auditar después contra lo cubicado; el servidor copia las figuras
  del sugerido desde la base y rechaza un código que no esté en el catálogo.
- **Obligatorios**: cualquier criterio de la base puede marcarse «Obligatorio» (etiqueta azul). Mientras falte uno,
  «Marcar revisado» y «Cerrar protocolo» quedan apagados junto a «Faltan n obligatorios» (y el servidor responde
  409); el índice y el título de la sección dicen cuántos faltan.
- **Los 6 casos mínimos de Muros**, en este orden: Figuras para MH · MH – Cruce en L · MH – Cruce en T · Figuras para
  MV · MV con cambio de espesor (excéntrico) · (concéntrico). Siempre obligatorios; no se quitan de la base, ni su
  sección. Datos en `armahub/data/protocolo_detalles.json`, reglas en `protocolo_detalle.py`. Cada caso guarda como
  «Referencias (Excel)» los croquis de las opciones que reemplaza. Soluciones sugeridas (por confirmar): MH 104B o
  105B; L y T 102A o 104B; MV 102A o 104B; cambio de espesor 104B o 102A abajo y 101A arriba. Los ángulos α y β
  siguen como criterios aparte y no cambian el dibujo.
- **En la base**: el caso se edita como cualquier criterio: dibujo de vista previa con sus soluciones, «Copiar forma
  de» (otro caso), nombre de cada barra, soluciones sugeridas (texto y figura por barra; agregar y quitar) y
  referencias. «Obligatorio» se prende en cualquier criterio; en un caso mínimo queda fijo («Caso mínimo»).
- **Base v2 (mig 194)**: crea un borrador v2 desde la v1 vigente, con Muros = los 6 casos seguidos de α y β, las dos
  fechas de entrega de ciclos como Fecha y las figuras de Losas (trabas 103B, soportes 105A; por confirmar). No hace
  nada si ya hay un borrador o si la vigente no es la del Excel. La publica un administrador. Los protocolos con la
  v1 se siguen abriendo igual; una instalación nueva carga la v1 y recibe la v2 por la migración.
- **Casos MV**: quedan como están; una sola lámina muestra el remate de arriba y el nacimiento de abajo (usuario
  9-dic: no separarlos en casos ni sobrediseñar; se afinan con el uso).
- **Trabas y soportes dibujados (mig 195)**: en una tabla con figura, cada columna que mide un lado de la figura lo
  dice (`lados`; traba 103B: b → B; soporte 105A: a → A y E, b → B y D, c → C). La tabla suma la columna «Figura»:
  cada fila se dibuja con el render de ArmaHub y sus medidas (`DetalleArmadura.figuraFila`: el lado medido con su
  medida, «C 25»; el que no se mide, sólo con su letra y en la proporción del dibujo del catálogo) y se redibuja al
  escribir. α y β quedan como dato de la fila. En la base, el campo «Lados» de cada columna aparece cuando la tabla
  tiene figura. La mig 195 pone los lados en la base v2 de la mig 194 (también si ya se publicó: es dato de dibujo,
  no cambia criterios ni respuestas) y sube su revisión; si las columnas no están donde las dejó la 194, no hace nada.
- **PDF con láminas**: el PDF lleva los mismos dibujos de la pantalla, vectoriales (nunca PNG). «PDF» y «Enviar»
  mandan los SVG de la versión guardada (`POST /protocolo/obra/{id}/pdf` {version, laminas}; `enviar` suma
  `laminas`; envio.js los arma con `DetalleArmadura.paraPdf` y `filasParaPdf`). El servidor no tiene el motor:
  `protocolo_laminas.py` revisa que correspondan al criterio y a su respuesta guardada (detalle: el armado y una por
  barra; tabla: una por fila), que sean SVG puro (sólo etiquetas de dibujo, sin enlaces, con tope de tamaño; si no,
  400) y los adapta a fpdf2 (sin flechas; griegas escritas, «alfa»). En la hoja: el armado a la izquierda y las barras
  en dos columnas a la derecha, con su número y color; las filas de una tabla, en tira bajo la tabla.
  `GET …/pdf` sigue igual, sin dibujos.
- **El recorte de la ventana va en la geometría** (hormigón, contorno y barras cortados al borde de la ventana; sin
  `clipPath`, que fpdf2 no aplica a grupos): pantalla y PDF dibujan lo mismo.
- Tests: test_detalle_armadura.js (el motor real con los 6 casos, filas dibujadas, recorte) y test_protocolo.py
  (migs 194 y 195, láminas aceptadas y rechazadas, PDF con dibujos) / test_protocolo.js.
- Por confirmar: las soluciones sugeridas de cada caso, la traba 103B y el soporte 105A con sus lados.

**Validación (19-nov).** Por ahora valida el cubicador: presenta el protocolo en la reunión
de obra, lo deja validado (nombre, fecha, versión en la auditoría) y envía el informe PDF por
correo. Con el dominio de ArmaHub pagado (correo propio), el cliente valida desde un enlace
en el correo o con su usuario; no hace falta un servicio de firma electrónica. En Terreno se
puede agregar la firma dibujada en el celular. Un cambio de criterio después de aprobado
abre una versión nueva que se vuelve a aprobar.

### 5.4 Planos en ArmaHub (control de los planos trabajados con ArmaScanner)

> **Dónde está hoy (4-dic):** el panel de la obra es «Mis obras» de la caluga **ArmaScanner** (`tabs/armascanner.html`).
> La caluga Obras es otra cosa (el estado global de la obra y su protocolo; ver arriba). Lo que sigue es el modelo vigente; el anterior (19–21 nov:
> tomar, soltar, guardados intermedios y consulta cada minuto, ArmaScanner ≤ 2026-11-22.1) quedó
> reemplazado y su detalle está en el programa §8.13 (filas 6.4 y 6.11–6.14).

**Planos sin bloqueo (22-nov, mig 174).** [Usuario 21-nov: «no necesitamos tener un control tan estricto ya
que se rigidiza mucho la plataforma»; 22-nov: el plano nace y se trabaja en el computador, nunca se toma
desde la página.]
- **La obra primero en ArmaHub (23-nov, mig 177).** Se agrega en Mis obras («Agregar obra», de la lista de
  aSa Studio; cualquier cubicador) y recién ahí ArmaScanner la muestra. El administrador la «Limpia» (sus
  planos, archivos y barras en despieces) o la «Elimina» (además sale de la lista), escribiendo la palabra;
  es todo o nada (una transacción; R2 se borra después). «Terminar» sólo sube a una obra de Mis obras: nunca
  la agrega ni vuelve a meter una eliminada (si no está, 409 «agrégala ahí»).
- **Nadie toma un plano.** Abrirlo o tenerlo en ArmaScanner no pide conexión, no bloquea a nadie y no sube
  nada. La carga automática de antecedentes (etapa «cargado») está en pausa: vuelve cuando se defina la
  aprobación del cliente.
- **Terminar** (en la ventana del plano, encendido con todas las barras decididas y ninguna observada): genera
  el PDF del plano con el plano abierto (A0, fondo blanco, calculista en gris, barras y ciclos en color,
  texto buscable; en el equipo nunca se abre), sube el paquete y el PDF (`POST /armascanner/planos/terminar`)
  y la copia del equipo pasa a la papelera de la obra (30 días).
- **Una sola entrega por plano** (`planos_obra_entregas`). Si otro cubicador ya subió el plano, ArmaHub
  responde «ocupado» y no guarda nada; se pide el reemplazo (`planos_obra_reemplazos`), el autor lo acepta o
  lo rechaza al abrir ArmaScanner (o un administrador responde por él en la web) y, aceptado, «Terminar» sube
  la versión nueva. Mientras haya un reemplazo aceptado, el pedido de despiece no sale. Avisos en la campana
  («Reemplazo de plano»). Al abrir un plano que terminó otro, ArmaScanner avisa antes.
- **Enviar pedido** (lista de planos de ArmaScanner o ventana de la obra en Mis obras): las barras de la
  entrega entran a ArmaHub como la carga del plano (reemplazan las del mismo plano). Aparte de Terminar. El
  pedido queda anotado sólo si el plano no cambió mientras se importaba (si cambió, 409: hay que reenviarlo).

**Qué se guarda.** Sólo los planos terminados con ArmaScanner (respuesta 19). Los originales del calculista
no se suben; la gestión documental completa llega cuando entre el cliente.

**Vista previa sin CAD.** Convertir DWG en el servidor exige un servicio pagado (Autodesk APS u ODA; §0.6
del programa). ArmaScanner ya tiene GStarCAD abierto: al terminar imprime el plano a PDF y lo sube con el
DWG. ArmaHub lo muestra en un modal con el visor del navegador (zoom, búsqueda de texto): es la foto del
plano al terminarlo, con las barras y ciclos dibujados; no es el DWG navegable por capas.

**Almacenamiento.** Un bucket, carpetas por obra (programa §0.3). Cada subida va a una clave única (uuid) y
el archivo anterior se borra sólo después de que la base confirmó (dos subidas cruzadas no pueden borrar el
archivo del que ganó). Se baja con un enlace firmado de vida corta.

**Datos.** `planos_obra` (mig 169): obra, plano (nombre en ArmaScanner), número, título, revisión, elemento
(ELEV · LCIELO · VCIELO · FUND), etapa (cargado · en_revision · terminado · en_trabajo, ésta sólo para lo
guardado a medias antes del 22-nov), archivo, PDF, resumen (barras, aprobadas, kg, m², por piso).
`planos_obra_entregas` y `planos_obra_reemplazos` (mig 174; la entrega con su etapa y sus grupos, mig 183),
`armascanner_obras` (mig 177), `planos_obra_grupos` (mig 183). Las columnas `tomado_por` / `tomado_el`
quedaron sin uso.

**Desarrollo (23-nov, mig 178).** Un plano que el lector no reconoce lo manda el cubicador con «Enviar a
desarrollo» (DWG + lo que ve cada lector); el administrador lo ve en la pestaña Desarrollo, un caso por
plano de cada obra (obra + plano: dos obras con un «E-01» son dos casos), sólo para mirar: los estados los cambia el agente al resolver la lectura. Los reportes de errores van
en Uso.

**Pedido por ciclo (25-nov, mig 183).** Lo que manda es lo que va a aSa Studio, y aSa se sube por ciclo
completo. ArmaScanner (2026-11-25.3 en adelante) sube la versión actual del plano SIN terminarla («Subir a
ArmaHub», `POST /armascanner/planos/avance`): queda como la entrega del plano en etapa `en_revision`, sin
PDF, con el estado de cada ciclo (`grupos`: barras, kg, completo, huella de sus filas del CSV). Mismas reglas
que terminar (una entrega por plano; la de otro, sólo con su reemplazo aceptado). En Mis obras › Planos el
plano dice «En revisión (vN)» y cada ciclo su estado: En revisión · Completo · Enviado vN · Cambios sin
enviar. Un ciclo completo se pide solo («Enviar C1»): sólo sus barras pasan a los despieces y reemplazan las
de ese ciclo del plano (se importan y después se quita lo de ese ciclo que no vino: nunca se borra antes de
que lo nuevo esté adentro; lo ingresado a mano no se toca). Lo enviado queda en `planos_obra_grupos`, con su
historial: versión, huella, barras, kg, quién y cuándo, y las filas enviadas. Si una versión posterior trae
el ciclo completo con otra huella, son cambios después del pedido: «Reenviar C1» muestra antes qué cambió
barra por barra (nuevas, corregidas con su campo, eliminadas) y reenvía el ciclo entero. El pedido del plano
entero queda para los planos terminados, y deja enviado cada ciclo que trae. «Grupo» es genérico: el ciclo
en losas; en elevaciones será el eje. ArmaScanner anteriores (sin el estado de los ciclos) siguen como antes.
[Usuario 25-nov: «podemos permitir subir barras validadas siempre y cuando todas las asignadas a ese ciclo
estén ok»; «lo importante es que haya trazabilidad y si se edita algo subido, se pueda manejar bien en los
flujos posteriores»]

### 5.5 Permisos

| Acción | Quién |
|--------|-------|
| Ver la obra | Todos los usuarios internos (3-dic: Mis obras ya no pide licencia para leer); el cliente, todavía no |
| Cargar y terminar planos | Con licencia de ArmaScanner, en todas las obras (usuario 20-nov: «pensaba que todos los usuarios tengan acceso a todo»). Nadie toma un plano (22-nov) |
| Responder un pedido de reemplazo | El autor de la entrega; en su lugar, un administrador (web) |
| Editar el programa | USC de la obra, admin |
| Editar el protocolo | Cualquier usuario interno (3-dic; no hay rol «cubicador» de oficio). La base («Protocolo de cubicación (base)», antes plantilla), sólo admin y admin_calidad |
| Aprobar protocolo y entregas | Cliente de la obra |

Antes del primer cliente real: mini-revisión de seguridad (programa 7.12).

### 5.6 Orden de construcción

Ver programa §8.13. El pedido desde ArmaScanner (D1) va primero; el panel se arma sobre los
datos que ya existen y crece por pestaña.

---

## 6. CALUGA: PROGRAMA DE OBRA

> Absorbida por §5: es la pestaña Programa del panel de la obra (19-nov). La vista del área
> por semana sigue en la caluga Programación.

### 6.1 Programación › aSa Data › Ítems (10-dic, publicada)

Cuántos ítems cubica cada cubicador. Pedido del usuario: «un gráfico con la cantidad de items
producidos y ojalá algunos KPIs asociados (como peso promedio por item)… separar esos números por
obra y por segmento».

**El dato.** `asa_pedidos.items` (migración 198) = `getOrderSummary.TotalItems` sumado por código
de control (el grano de aSa es CC × diámetro × producto). Lo traen la carga anual y el incremental
(`asa_sync.SUMAS_PEDIDOS`). Historia rellenada el 10-dic con la carga anual de 2022 a 2026; 2021 no
tiene ítems (no se recargó).

**Pantalla** (`items.js`, endpoint `GET /programacion/asa/items`, lógica en `asa_items.py`):
- Filtros propios: año, tipo (Cubicación · Digitación · Todos; por defecto **Cubicación**), copias
  (Contar · No contar; por defecto **Contar**) y cubicadores como botones con su color. Obra y segmento son
  los del tab. En esta subpestaña se esconden la fila de período, la de «Detallado por» y el tipo
  del tab, porque los reemplazan los propios.
- KPIs: ítems del año · ítems por cubicador al mes · ítems por cubicador por día hábil · kg por
  ítem · % de los ítems en copias.
- Gráfico de ítems por mes: barras apiladas por cubicador, total del mes bajo el eje, año anterior
  como línea de referencia (mismos cubicadores).
- Tablas: Por cubicador (ítems, meses, ítems/mes, ítems/día, kg/ítem, % copias), Por segmento
  (ítems, CC, t, kg/ítem, participación) y Por obra (segmento, ítems, CC, t, kg/ítem, cubicador
  principal = el de más ítems en la obra; con buscador).
- Estados: vacío («Sin ítems para AAAA», con los CC del año sin dato) y error.

**Cambio 10-dic (usuario).** Los pisos repetidos —códigos DISTINTOS con el mismo contenido, p. ej.
SPKD «LC P9 C2» y SPKW «LC P10 C2», 150 ítems y 3.111 kg cada uno— son pedidos reales que se fabrican
y despachan: «entonces cuentan como items. Cuéntalos». Se quitó el selector Copias, el KPI «En copias»
y la columna Copias; quedan 4 KPIs (Ítems, Ítems/cubicador/mes, Ítems/cubicador/día, PPI). El gráfico
es una serie verde (total del mes, sin nombres) con el check «Por cubicador» para apilarlo; la línea
gris es el año anterior y su leyenda lo dice. El endpoint conserva `copias=no` sin uso en pantalla.

**Reglas.**
- Exclusiones de siempre: `PATRON_OBRAS_FUERA` y `asa_obras.excluida`.
- Cubicadores (cambio 10-dic, usuario: «me gusta que tengas los botones de los cubicadores y no como
  filtros… si no selecciono nada debería aparecerme toda la data»): botones con el trato de los otros
  sub-tabs (clic = sólo ése; clic sobre el único marcado = vuelven todos; Ctrl+clic suma o quita). Sin
  ninguno marcado entra toda la data, externos incluidos; al cambiar de año se sueltan. La marca de
  vigente (`_cubicadores`, al cierre del año mirado) sigue calculándose pero ya no preselecciona.
- Copia = CC cuya combinación (obra, ítems, kg redondeado a 0,1) ya apareció en un CC anterior
  (orden: fecha de pedido, código). Ventana SQL sobre toda la historia, no sólo el año filtrado.
  «No contar» resta ítems, CC y kg de las copias; el % de copias se mide igual en los dos modos.
- Ritmos: sobre los meses en que cada cubicador cubicó; día hábil = lunes a viernes, sin feriados;
  el mes en curso cuenta por los días hábiles que lleva.

**Control (10-dic, 2023-2025, internos, Cubicación).** Contra las cifras calculadas aparte por el
usuario: Venegas 6.320 ítems/mes (control 6.325) y 82,0 kg/ítem; Mendoza 6.139 y 95,0; Rodríguez
5.651 y 78,0; Ramírez 2.452 (may-dic 2025). Sin copias: 5.014 / 5.365 / 4.538 (control 5.032 / 5.367 /
4.538). Totales del año con los vigentes por defecto: 175.686 (2023), 242.527 (2024), 253.337 (2025);
con todos los internos 2025 da 255.996 (control 256.176): la diferencia son los internos chicos
(<1% del año) que no vienen marcados.

---

## 7. ADMINISTRACIÓN (botón del banner, ya no es caluga)

> Parcialmente implementada — completar en F10.

**Botón del banner (10-dic).** [Usuario: «esta caluga debería salir. Debería ser un botón arriba en el banner que solo
yo veo».] Administración salió del Hub: es el botón «⚙ Administración» del header (al lado de «Mi clave»), visible
sólo para el rol `admin` (`auth.js`), y abre el mismo módulo de siempre. En `registry.js` el módulo queda con
`allowedRoles: ['admin']` y `enHub: false` (el Hub se salta los módulos con `enHub: false`). `admin_calidad` dejó de
entrar (antes veía la caluga); los endpoints de `admin.py` no cambiaron de permiso.

### 7.1 Propósito

Panel de administración del sistema: usuarios, roles, entidades, configuración de notificaciones.

### 7.2 Secciones

| Sección | Estado |
|---------|--------|
| Gestión de usuarios (crear, editar, activar/desactivar) | ✅ implementado |
| Gestión de constructoras | ➡️ movida a caluga **Clientes** (5L.11) |
| Gestión de calculistas | ➡️ movida a caluga **Clientes** → sub-tab Calculistas (5L.11.15) |
| Gestión de notificaciones (config por rol/evento) | ✅ implementado |
| Gestión de permisos por obra (proyecto_usuarios) | ✅ implementado |

### 7.3 Pendientes F10

> Detallar durante la fase correspondiente.

### 7.4 Mailing (10-dic)

[Usuario 10-dic: «meter mailing y sacarlo de calidad… sub tabs… diferenciar a qué corresponde cada correo, o a qué
área… funciones mínimas para administrar y visualizar los correos que ya están automatizados».] Pestaña «Mailing» de
Administración (`tabs/adm_mailing.html`, `features/admin/mailing.js`), sólo admin. Subpestañas:

- **Automáticos** (la primera): todos los correos que manda la plataforma, con área, pestaña que lo origina, disparo,
  destinatarios (fijos o «según el caso»), estado (Activo / Apagado los que tienen interruptor; Siempre; Sin disparo),
  último envío, cuántos y cuántos con error. KPIs: Correos · Con plantilla · Envíos · Con error. Filtro por área.
  Acciones: «Editar plantilla», «Enviar prueba» (sólo a quien la pide) y «Activar»/«Apagar» (sólo con interruptor,
  con confirmación). Los de cuerpo fijo en código dicen «Cuerpo fijo en código».
- **Una por área con plantillas** (hoy Calidad y Auditorías): la lista de plantillas (Editar, Enviar prueba,
  Eliminar) y el editor (clave, nombre, asunto, destinatarios y «Envío automático activo» en las automáticas, cuerpo
  HTML, variables de esa plantilla, Enviar prueba). «Nueva plantilla» la crea en esa área.
- **Historial**: los últimos envíos de todas las bitácoras (fecha, correo, referencia, destinatarios, asunto,
  estado), con buscador y filtro Todos / Con error / Pruebas.

**El catálogo va en código** (`armahub/mailing.py`, `CORREOS`): un correo existe porque una línea de código lo manda,
y su área, pestaña, disparo y destinatarios describen esa línea; en la base se desfasarían sin aviso.
`tests/test_mailing.py` cuenta cada `send_email` del repositorio y exige su fila: un correo nuevo se agrega ahí en el
mismo commit. Lo editable sigue en la base: texto, destinatarios fijos y `activo` de `correo_templates`, y su `area`
(mig 197; para plantillas creadas a mano, que ningún envío usa).

| Correo | Área | Pestaña | Disparo | Plantilla |
|---|---|---|---|---|
| Informe de reclamo cerrado | Calidad | Calidad › Cierre Reclamos | A mano, con el PDF | `informe_validado` |
| Aviso de reclamo de cliente / interno | Calidad | Calidad › Reclamos | Sin disparo (el envío existe, nadie lo llama) | `aviso_reclamo_externo` / `_interno` |
| CC confirmados modificados | Auditorías | Calidad › Auditorías › CC Confirmados Modificados | Diario 06:00 si hubo cambios (interruptor); copia al cubicador a cargo | `cc_modificados_diario` |
| Auditoría asignada | Auditorías | Calidad › Auditorías | Al crear una auditoría | código |
| Auditoría cerrada · resultado | Auditorías | Calidad › Auditorías | Al cerrar una auditoría | código |
| Protocolo de cubicación (PDF) | Obras | Obras › Protocolos | A mano | código |
| Correo de prueba | Plataforma | Administración › Mailing | A mano | código |

**Bitácoras** (el historial las une sin copiar): `reclamo_envios`, `protocolo_envios`, `correo_envios_auto` (diario de
CC y, desde el 10-dic, los de auditorías, que antes no quedaban en ningún lado; mig 197 le suma `asunto`) y
`audit_log` (pruebas). Rutas (`admin.py`): `GET /admin/mailing`, `PUT /admin/mailing/{clave}/activo`,
`GET /admin/mailing/historial`, y las de plantillas de siempre (`/admin/correo-templates…`, que siguen abiertas a
`admin_calidad` porque el envío del informe lee la plantilla).

**Calidad sin Mailing.** La pestaña «Mailing» de Calidad pasó a llamarse «Cierre Reclamos» y quedó sólo con el envío
del informe PDF de los reclamos cerrados (trabajo operativo de Calidad). Sus subpestañas «Plantillas de correo» y
«Envío automático» (un aviso vacío) se mudaron a Mailing; el id interno sigue siendo `rec_settings`.

---

## 8. CALUGA: CRM

> Caluga futura — pendiente (F11 del programa).

### 8.1 Propósito (borrador)

Gestión de relación con clientes: contactos, seguimientos, oportunidades.

> Discovery pendiente.

---

## 9. SERVICIOS TRANSVERSALES

### 9.1 Sistema de migraciones

- **Dos fuentes, un solo registro** (`schema_migrations`, por número de versión):
  - **Legacy (1–81):** array `MIGRATIONS` en `armahub/db.py`. No se tocan.
  - **Nuevas (82+):** archivos `.sql` en `armahub/migrations/` (una por archivo, estilo
    Tekplan). Ver `armahub/migrations/README.md`.
- **Formato de archivo:** `NNN_descripcion.sql`. El prefijo `NNN` es la versión. La primera
  línea `-- descripción` se guarda como descripción. Varias sentencias separadas por `;`
  (el cargador respeta los bloques `DO $$ ... $$`).
- El cargador (`_run_migrations` en `db.py`) une legacy + archivos, ordena por versión y
  aplica solo las que no están en `schema_migrations`. Idempotente por diseño.
- Numeración correlativa y única. Nunca modificar/borrar una migración ya aplicada; para
  corregir, crear una nueva.
- Toda modificación de esquema entra como migración versionada.

### 9.2 Notificaciones en app

- Tabla `notificaciones` con `tipo_evento` y `reclamo_id`.
- Configuración por rol y evento en `notificacion_config`.
- Eventos: `reclamo_creado · reclamo_asignado · analisis_completado · validacion_realizada · reclamo_cerrado · reclamo_reabierto · cambio_estado`.

### 9.3 Audit log

- Tabla `audit_log`: toda acción crítica queda registrada con usuario, acción, entidad y fecha.

### 9.4 Email (Resend)

- Helper: `armahub/mailer.py`.
- Un único helper compartido. Ningún módulo duplica lógica de envío.
- Health check incluido en `/health`.

### 9.5 Storage (Cloudflare R2)

- Helper: `armahub/storage.py`.
- Sin URLs públicas permanentes.
- Presigned URLs generadas en backend con validación JWT previa.
- Health check incluido en `/health`.

---

## 10. DECISIONES DE DISEÑO GLOBALES

| Decisión | Detalle |
|----------|---------|
| Un solo backend FastAPI | Sin microservicios. Módulos separados por archivo `.py`. |
| Un solo helper de correo | `mailer.py` — no duplicar. |
| Un solo helper de storage | `storage.py` — no duplicar. |
| Sin BYTEA | Todo archivo en R2 desde migración 54. |
| Permisos en backend | Ownership validado en FastAPI, no solo en frontend. |
| Cache condicional por rol | Cache activo para admin/admin_calidad/cubicador. Deshabilitado para usc/externo. |
| Diseño caluga por caluga | El diseño visual y funcional se define caluga por caluga. Armonización global post-F9. |
| No hay estado `validado` | Eliminado migración 47 — flujo termina en `cerrado`. |
| No hay estado `accion_correctiva` | Eliminado migración 46. |
| Roles globales vs por obra | Rol global determina capacidades del usuario. Rol por obra (proyecto_usuarios) determina scope dentro de una obra. |

---

## Programa Maestro 2026-H2

El orden de ejecución vigente (saneamiento + expansión) está en **`docs/programa_maestro.md`**:
fases M0-M7 (M0 seguridad, M1 higiene, M2 autorización multi-obra, M3 deuda selectiva, M4 pre-armado,
M5 epic app clientes, M6 CRM, M7 templates 3D) + transversales C (Ley 21.719) e I (infraestructura).
Ordena — no reemplaza — el roadmap de features de `programa-versiones/programa_v1.00.md`.

El **Modelador 3D de elementos** (expande M7) tiene su diseño en **`docs/programa_modelador_3d.md`**:
generador paramétrico (templates viga/muro/columna) que crea barras y las carga al despiece; guarda
la RECETA (parámetros), no el resultado (barras derivadas); reusa el render de la maqueta M7.0.
**MVP F0+F1 IMPLEMENTADO** (guion en `docs/programa_modelador_3d_TAREAS.md`): motor genérico
client-side (`static/js/features/modelador/`: motor_geom/figura_puntos/reglas/generar/semilla_viga) +
3D Template modo AJUSTAR (`panel_3d.js` + modal `tabs/modelador3d_modal.html`, botón "🧱 3D Template" en
el Fabricator). Backend: router `modelador.py` (templates + elementos_template) + `lotes.py::agregar_barras`
acepta `origen='template'`/`template_instancia_id` (migración 104). Las barras se insertan por el endpoint
EXISTENTE `POST /lotes/{id}/barras`. FUNCIONAL: viga-semilla (cabezales 103A/103B, estribo 104D por zonas,
traba 101A) → ajustar → cargar al despiece. STUB (2ª entrega): grid/perimeter/points (muro/columna),
Colocador. PENDIENTE de confirmar con el usuario: redondeo exacto de ADetailer (hoy `round(L/@)`,
centralizado en `reglas.js::redondeoCantidadZona`).

---

## 11. MODELADOR 3D — REGLAS DEL MOTOR QUE NO SE PUEDEN PERDER

Esta sección existe porque son reglas que **una figura nueva tiene que heredar sola**. Si alguien
pregunta en el futuro «¿por qué esta figura se comporta así?» o «¿puedo cambiar X?», la respuesta
y las opciones están acá.

### 11.1 La tipología NO decide nada del motor

La lógica de inserción y de colocación es **una sola para todas las barras**. La tipología aporta
únicamente la **pose de partida** (la dirección en que corre la barra: es lo único que distingue MH
de MV). No aporta posición, no aporta descuentos, no aporta excepciones.

**No puede haber ramas por tipología ni por rol.** `rolDeComponente` / `_rolDe` parecen
discriminantes legítimos —se derivan, no dicen «tipología» por ninguna parte— pero **llevan la
tipología adentro**: ramificar por rol es ramificar por tipología con otro nombre.

Criterio para saber si una condición es legítima: **¿la condición es un HECHO o una ETIQUETA?**
`¿la cadena cierra sobre sí misma?` es un hecho que la figura contesta sola → vale.
`¿es un estribo?` es una etiqueta → no vale.

Discriminantes topológicos disponibles: `familiaDeDibujo(fig, null)`, `esCadenaDeSeccion(fig)`,
`paresEspejoFigura(fig)`, `figuraCerrada(fig)`, `extremosQueCierran(fig, dims)`.

### 11.2 Autoajuste de capas anidadas (check «Ajustar capas anidadas»)

**La regla (decidida con el usuario, 25-ago-2026):**

> Un extremo del cuerpo **CIERRA** cuando de él sale un lado **PERPENDICULAR** que va hacia el
> núcleo. El descuento de la capa *k* es `(k − 1) × diámetro × (nº de extremos que cierran)`, y el
> **retiro sale por la punta que cierra** — el extremo libre no se mueve.

Vive en `figura_puntos.extremosQueCierran` (el predicado) y `figura_puntos.anidarFigura` (lo
aplica). Lo consumen `reglas.distribuidorLayered` y `reglas.distribuidorArreglo`.

Consecuencias que hay que respetar:

- **No hay tabla por figura.** Todo sale de `tramosDeFigura` leído en el marco del trazador. Una
  figura nueva trae su respuesta en su propia geometría el día que se dibuja o se siembra.
- **El redondeo va DESPUÉS del descuento y hacia abajo.** 588,8 no es medida de taller; sobrar
  hormigón es un dato, faltar es una barra que no entra.
- **El sesgo lo aplica el trazo, no la pose.** La dirección se lee de la propia polilínea que se
  está dibujando. Razonar por `cara`/`lado`/`rumbo` es donde se cometen los errores de signo.
- **Es OPT-IN en figuras abiertas** (`cfg.anidar === true`) y viene puesto en las cerradas
  (`anidar !== false`). El usuario elige cuándo aplicarlo.
- **El despiece separa las capas solas**: `_claveBarra` incluye todas las dims, así que dos capas
  con cuerpos distintos son ítems distintos. No hay que separar por número de capa.

**POR QUÉ «PERPENDICULAR» Y NO «cualquier vecino» — y cuál es la opción abierta.**

Sale de una regla anterior del mismo usuario: *«al ajustar capas anidadas no debe considerar el
Sep, debe ajustar SOLO la medida de B»*. Si el descuento no puede depender del gap, sólo un vecino
perpendicular lo produce: baja recto, así que a cualquier profundidad sigue en la misma coordenada
longitudinal y el retiro es exactamente φ. Un vecino **diagonal**, a profundidad *gap*, está en
`u ∓ gap·cot(θ)`: su retiro **sí depende del Sep**.

Por eso hoy una pata diagonal **no se descuenta y se AVISA** (`reglas._avisoDiagonalAnidado`).
Son 38 figuras (103B, 103E, 103F, 103H, 103J, 103L con los dos extremos diagonales; el resto con
uno).

> **Esto es lo importante para el futuro: esa frontera existe por una RESTRICCIÓN, no porque la
> geometría no sepa contestar.** El número de la diagonal es derivable — sólo que lleva el Sep
> adentro. Las opciones son dos:
>
> 1. **Como está hoy** — regla general + frontera declarada. El usuario ve el aviso y ajusta esa
>    medida a mano si quiere.
> 2. **Levantar la restricción del Sep sólo para este cálculo** — el descuento de la diagonal se
>    deriva de θ y del gap, la regla cubre las 63 figuras y la frontera desaparece. Cuesta una
>    excepción menos y una dependencia más.
>
> No hay una tercera que no sea inventar un número.

**Contornos cerrados**: quedan fuera de este movimiento. Su capa no se traslada, se **insetá** —
cada lado se retira por su propia normal, o sea cierra por sus dos extremos. Es la misma frase
leída sobre otro movimiento, no un caso especial: la condición es «¿la cadena cierra?», que es un
hecho geométrico.

**Deuda anotada**: si la figura no tiene geometría en el catálogo, el predicado cae a un criterio
viejo (contar posiciones en la lista de dims), que es exactamente la regla equivocada que esto
reemplazó. En la app el catálogo siempre carga, así que no se ejecuta. Lo correcto es que una
figura desconocida reciba el mismo trato que la diagonal: **no se descuenta y se dice por qué.**

### 11.3 El Δ por lado y su flecha

El Δ de un lado se suma al largo de corte y a los kilos. La **flecha** dice por dónde crece o se
acorta, con **tres estados en toda figura**: `fin` (→) · `ini` (←) · `centro` (↔, mitad por cada
borde). El largo de corte es el mismo en los tres; lo único que cambia es dónde queda la barra.
El default es `centro` en un marco cerrado (crece centrado por naturaleza) y `fin` en una cadena
abierta.

**La flecha sólo manda en el lado que CORRE.** `reglas._deltaDelDominante` sesga un solo lado: el
longitudinal. En una pata el Δ alarga, pero la flecha no mueve nada — una pata tiene un extremo
soldado a la esquina del cuerpo y el otro libre, así que no hay elección. Por eso se muestra
apagada con el motivo.

**Dos ampliaciones legítimas, no hechas:**

1. En una figura de 5+ lados, los lados **interiores** también tienen los dos extremos amarrados y
   ahí la flecha sí tendría sentido. Hoy el motor sólo sesga el lado longitudinal.
2. El **tirador** escribe `extremo` al arrastrar un borde, así que pisa un `centro` puesto a mano.
   Lo correcto sería que arrastrando en modo centrado la barra crezca a los dos lados a la vez
   (el borde arrastrado sigue al mouse igual y el opuesto se abre lo mismo).

### 11.4 El gancho de 135° es el codo de la esquina más 45° — UNA geometría para todo dibujante

Regla que se perdió dos veces (10-ago se resolvió en el Modelador; 9-nov se reescribió mal en
Auditorías). Fijada 2026-11-10. Vale para TODO dibujo de barra con gancho sísmico: Modelador,
reconstrucción desde aSa, ejemplos de reglas, lo que venga.

**La construcción.** El lado del cuerpo que remata en gancho se mide hasta su **esquina**, vértice
a vértice como los demás lados. El recto termina **R** antes de la esquina (R = radio del EJE del
codo: mandril/2 + φ/2 con datos de aSa; 2φ + φ/2 de norma en el Modelador). El arco de radio R
arranca ahí con su centro a R del lado y a R de la medida: **envuelve la esquina** —toca la línea de
la medida, por eso la envolvente es el marco exacto— y sigue 45° más. La pata (H3, 10φ) sale
**tangente**, entera, y pasa 0,41·R por DENTRO del vértice, nunca por el vértice. En un estribo los
dos ganchos **comparten ese centro**: la esquina es una esquina redonda igual a las otras tres y las
dos patas salen **paralelas, separadas 2R**, apuntando al núcleo. En una figura abierta (traba T12,
104E) es la misma construcción en cada punta; sólo que no hay otra pata con quien compartir el centro.

**Lo que NO es** (las dos formas en que se escribió mal):
- Sumar el arco **después** del lado entero: el gancho queda corrido hacia afuera y la pata cruza el
  marco (envolvente 475 × 375 donde aSa declara 450 × 350).
- Un **empalme de CAD** con la pata pasando por el vértice: el recto termina a t = R·tan(67,5°) =
  2,4R de la esquina, la esquina queda vacía, las dos curvas quedan desfasadas y las dos patas caen
  sobre la misma línea. La envolvente sale exacta igual: **medir sólo el marco no detecta esto**.

**Dónde vive.** `figura_puntos.js::_estriboPerimetral` (Modelador; centro común `O`) y
`figura_asa.py::_trazar` (reconstrucción desde aSa para Auditorías; `figura_de_lados` la reusa para
los ejemplos del menú de reglas). aSa NO marca los ganchos de 103B/103C/104B/105B/105C/106A (los
manda `STD`): un lado terminal de hasta 15φ que dobla más de 90° es gancho
(`figura_asa.es_gancho_sin_marcar`, la misma regla que usa la revisión de barras). El dibujante `disenador.js::svgDesdePuntos` sólo traza lo que le
dan: la geometría del gancho **no se escribe una tercera vez**; un dibujante nuevo reusa uno de esos
dos.

**Qué lo congela.** `tests/test_figura_asa.py` caso 7b (T1 real: tangencia a R de la esquina, centros
coincidentes, patas paralelas a 2R y a 45°, nada fuera del marco en x ni en y) y
`tests/test_figura_puntos.js` (Modelador: codos de 135° con centro común, cresta en el borde, patas
paralelas).

## 12. ASISTENTE IA DE ENFIERRADO — chat en el modelador (DISEÑO CERRADO 2026-08-30, 2ª ronda auditada)

### 12.1 Propósito

Copiloto conversacional dentro del modelador: el cubicador le pega **recortes de plano** (imagen
sacada del CAD) y/o le describe el muro con texto, el asistente conversa corto y va armando/
modificando la **receta** del muro, lista para que el motor genere las barras. Sirve tanto para
**crear templates desde cero** (esa es parte de la gracia) como para ajustar uno existente.
Partimos con **MUROS**; después se extrapola a los otros elementos.

**Es ayuda productiva, NO automatización.** El humano siempre valida en el 3D antes de aceptar.

### 12.2 Principios firmes

1. **El modelo NUNCA genera geometría.** Solo llena/modifica los parámetros de la receta
   (`{tipo, geometria, componentes[]}` — mismo shape que el TE produce a mano, schema 2 de dims).
   El motor de reglas existente hace todo lo demás. Cero ramas nuevas en el motor.
2. **Puede partir de un template existente O del muro en blanco** (defaults del TE). No exige
   biblioteca poblada.
3. **Entrada acotada a UN muro/eje** — pero pueden ser varios recortes del mismo muro en distintos
   rangos de pisos (p.ej. 4-7 y 8-12): el asistente entiende la película completa del eje.
   La lámina completa con muchos muros queda fuera.
4. **Nada silencioso.** Cada campo con su **origen**: `leído del recorte` · `config` ·
   `asumido (dicho al usuario)` · `no encontrado`. Lo crítico se pregunta; jamás inventa un
   diámetro o espaciamiento. El origen vive en el estado del chat (no se guarda en la receta).
5. **El resultado entra como elemento en edición, SIN guardar** — guardar template o cargar al
   despiece son las acciones manuales de siempre.
6. **Si el usuario edita en el 3D y sigue conversando, el asistente recibe la receta ACTUAL del
   editor en cada turno** — nunca pisa lo editado con una copia vieja.

### 12.3 UI (cerrada 30-ago 2ª ronda)

- **UN solo botón IA** en el modal del Template Editor. Como el "Enfierrador" es el MISMO modal en
  modo obra (desde 25-ago), el botón sirve en ambos contextos sin doble integración.
- El chat **NO es un modal sobre el modal**: reemplaza/ocupa el panel de controles (o panel
  lateral), de modo que el 3D queda SIEMPRE visible mientras se conversa — "vamos a ver lo que
  dibujó" sin cerrar nada. Minimizable.
- **Persistencia temporal de sesión**: la conversación vive mientras el modal esté abierto
  (minimizar/restaurar no la pierde). Cerrar el modal o recargar la página la pierde (F1).
  Muro nuevo = chat nuevo. No se persiste en BD (decisión 2ª ronda: "hacer el muro, cargar y
  cerrar").
- Muestra un **formulario tipo** con los campos de la receta (los del controlador de componentes)
  llenándose en vivo — pinta desde `ST.receta` viva, no desde una copia. Edición inline: NO v1.

### 12.4 Arquitectura (correcciones de auditoría incorporadas)

- **Backend**: endpoint nuevo (p.ej. `POST /api/v1/asistente/chat`) → **API de Anthropic** (visión
  + tool use, JSON-schema de la receta como salida forzada). API key en env; el navegador NUNCA
  habla directo con Anthropic. Agregar `anthropic` a requirements.txt.
- El cliente manda el historial completo en cada POST (estado en JS); sin tabla de conversaciones
  en F1.
- **La salida del modelo pasa por `_validar_receta` antes de cargarse al editor**; si no valida, se
  reintenta automático con el error como feedback; si vuelve a fallar, se muestra al usuario.
- **Unidades fijadas en el prompt**: dims en cm, φ en mm, sep en cm — igual que todo el modelador.
- **Contexto**: la config del modelador es **GLOBAL** (decisión 17-ago), no por obra — el asistente
  lee esa config global + `obra_config` cuando hay obra activa. (§12 v1 decía "de la obra activa":
  corregido.) Protocolo de cubicación se conecta a futuro.
- **Tope de gasto**: cuenta API del usuario, US$5 inicial. Crédito agotado → mensaje claro al
  usuario: «Asistente sin crédito, avisa al administrador». Contador simple de llamadas por
  usuario/día como freno de loops.
- **Modelo**: **Sonnet**; Opus solo si la lectura se queda corta.
- **Historial**: solo sesión del modal (ver §12.3).
- **Sin fine-tuning**: calidad por contexto (ver §12.8).

### 12.5 Permisos

**Los mismos que hoy gestionan templates** (`_puede_gestionar_templates`: admin/admin_calidad/
miembro ∪ editores de catálogo ∪ área cubicaciones). Quien ve el TE, ve el botón.

### 12.6 Decisiones cerradas por el usuario (30-ago, dos rondas)

1. Un botón IA en el modal del TE (sirve en catálogo y modo obra); chat en panel con el 3D siempre
   visible; minimizable con persistencia de sesión.
2. Siempre 1 muro; varios recortes por rangos de pisos del mismo eje.
3. Recortes se guardan (R2). En modo obra: asociados a la obra. En catálogo: **genéricos, sin
   obra** — son herramientas de trabajo del template.
4. Campos = los del controlador de componentes; formulario visible llenándose.
5. Contexto = config global del modelador + obra_config; protocolo de cubicación a futuro.
6. Conversación corta; parte de template existente O en blanco (sirve para crear templates).
7. Resultado en edición, sin guardar. Historial no persiste en BD.
8. Permisos = los mismos del TE actual.
9. API propia del usuario, tope inicial US$5; sin crédito → aviso claro.
10. OK enviar recortes a la API (límite real: contrato con cada cliente; sin mecanismo por obra,
    deuda anotada).
11. Historial por sesión de modal; muro nuevo = chat nuevo.
12. Sonnet primero.
13. Salida del modelo validada con `_validar_receta` + reintento; unidades cm/mm en prompt; origen
    por campo en el estado del chat.

14. **Respuesta del chat: en bloque (opción A, cerrada 30-ago)** — icono de cargando ~5-15 s y la
    respuesta llega completa. Streaming (texto de a poco) = mejora futura, migrable sin botar nada.

**No quedan preguntas abiertas de F1.**

### 12.7 Fases

- **F1 — texto → receta** (sin imagen): botón, chat en panel, esquema, formulario, validación,
  origen por campo, carga como elemento en edición. Deja toda la cañería lista.
  - **Etapa 1 (maqueta visual, HECHA 30-ago)**: botón 🤖 IA en el titlebar del TE, panel de chat
    que reemplaza a #te_side (3D visible), minimizable, formulario demo con chips de origen,
    conversación de ejemplo. Archivos: `template_editor_modal.html` (markup+CSS scopeado),
    `modelador/asistente.js` (nuevo), `bootstrap.js` (carga). SIN lógica: la respuesta es fija.
  - **Etapa 2 (conectar, HECHA 30-ago tras OK visual)**: `armahub/asistente.py` (nuevo router
    `POST /asistente/chat`): API Anthropic con tool use estricto `proponer_muro` — el modelo llena
    una FICHA simple (geometría, mallas, trabas, origenes) y el backend construye la receta
    determinísticamente (`_construir_receta_muro`, patrón del test canónico de muro); valida con
    `_validar_receta` + 1 reintento; tope 200 llamadas/usuario/día; errores en castellano (sin
    crédito → 402 «avisa al administrador»). Conocimiento en `armahub/data/conocimiento_asistente.md`
    (§12.8, por elemento). Front: `asistente.js` conectado (Pensando…, formulario real por origen,
    «Cargar como borrador» vía `templateEditorAbrir`), export nuevo `templateEditorEstado()` y
    muro-nuevo=chat-nuevo (envoltorio sobre `templateEditorAbrir`). Tests reales:
    `tests/test_asistente_backend.py` (16 checks del constructor/mensajes/cableado).
    **Prerrequisito para que responda: variable `ANTHROPIC_API_KEY` en Render.**
- **F2 — + recortes de imagen**. Rangos de pisos RESUELTO (2ª ronda): la salida es **UNA receta**;
  al instanciar en modo obra el asistente **presugiere los pisos donde detecta repetición** y el
  usuario inserta con el botón usual (la selección de pisos ya existe en el flujo de instanciar).
  Variantes distintas por rango = pasadas sucesivas del chat. Pendiente F2: formato/tope de MB y
  máximo de imágenes por conversación; tabla que asocie recorte↔obra/template.
- **F1.2 — traductor ficha→receta REAL (HECHA 31-ago, tras primera prueba del usuario)**: la
  primera versión armaba las mallas con un patrón simplificado (MA/arreglo + trabas rectas) y el
  muro salía mal (sin jerarquías, trabas sin gancho, sin bordes). Se reescribió
  `_construir_receta_muro` con el patrón EXACTO del editor (mapa de agente 31-ago): MV/MH modo
  lineal, UNA cortina por componente (lado ±1), traba TC **figura 103B** pose {sup,1,z} jerarquía 2
  en arreglo x×y (rango2, margen de gancho abajo), y **confinamiento de borde EN LA FICHA**:
  cabezales CB (cara extremo, layered n×m por punta) + estribo EC acotado (dims.B fija
  extremo 'centro' + pos_hint.x — única combinación que el motor respeta, medida). Verificado con
  el MOTOR REAL vía Node: `tests/test_asistente_receta_motor.js` (cortinas opuestas dentro del
  recub, traba cruza espesor, CB en ambos testeros, EC en la punta, nada fuera del hormigón);
  encadenado desde `tests/test_asistente_backend.py`. UX: auto-carga de la receta al editor,
  contador de segundos, cierre cuando la respuesta viene sin texto, esfuerzo medio.
- **F1.3 — figura/jerarquía en la ficha + instalación en vivo (HECHA 31-ago)**: el usuario pidió
  «malla horizontal 104B, jerarquía 1» y el asistente contestó que eso no era suyo y lo mandó a
  reportar un bug inexistente — era un hueco de la ficha, no del modelo. Ahora `figura` y
  `jerarquia` son campos OPCIONALES por elemento (null = default de la plataforma) y los parciales
  y ángulos salen del **catálogo real** (`cargar_figuras`), no de una tabla escrita a mano: una
  figura de 2, 3 o 4 lados escribe las dims que le corresponden. Además la receta se **instala en
  vivo**: entra el hormigón y las barras se colocan de a una por
  `templateEditorAgregarComponente` (la misma puerta del clic manual), con el chat mostrando
  «colocando 3 de 9». El botón del panel pasó a ser «Cargar la propuesta completa».
  Corregido también el filtro del documento de conocimiento: comparaba el título entero, así que
  una sección con paréntesis («## FIGURAS (códigos…)») nunca llegaba al prompt **en silencio**.
- **F1.4 — el catálogo de figuras va COMPLETO y desde la BD (31-ago)**: el asistente rechazó la
  figura 104B diciendo que no existía («las familias 104 son 104A y 104D») porque solo tenía la
  lista resumida que yo había escrito a mano en el documento de conocimiento, y una lista parcial
  dentro de un prompt no se lee como parcial. Ahora `_catalogo_de_figuras(cur)` lee
  `figuras_catalogo` (1 consulta) y le inyecta la lista completa como `codigo:lados:angulos`,
  declarada como única autoridad; el documento de conocimiento dejó de enumerar códigos y solo
  explica cómo leerlos. Nada que sincronizar a mano: el catálogo es dato.
- **F1.5 — EMPALME en la ficha + mapa de controles (31-ago)**: el usuario pidió «empalme 60» y el
  asistente no tenía dónde ponerlo. El traslapo es el **Δ por lado** del editor
  (`dims[L].delta` + `extremo`, template_editor.js:8722): se suma al largo de corte y la barra
  SOBRESALE del hormigón por esa punta (correcto — amarra con el piso de arriba; el test de motor
  lo tomaba como error y se corrigió para sumar el Δ declarado). Campo `empalme` (cm) en mallas y
  cabezales; se escribe en el lado que corre (A en barra recta, B en figura de 3-4 tramos).
  **Controles que el asistente TODAVÍA no alcanza** (inventario del panel, agente 31-ago), por
  orden de importancia: `rango.tramos[]` (reparto multi-@: @10 en zona confinada, @20 al centro),
  `distribucion.anidar`, `c.lado_dominante`, `c.orient.spin` (dirección de patas), `rango.n`
  (dictar por cantidad en vez de por rango), `c.color`, `c._oculto`. Inertes en toda la
  plataforma (no son huecos del asistente): `prioridad`, `depende_de`, `comp_id`.
- **F1.6 — la ficha alcanza los controles que faltaban (31-ago)**: el usuario pidió «cabezales
  102A con pata de 25, empalme 6φ, 2 capas cada 15» y salió una barra deforme («peineta»).
  MEDIDO con el motor: con la pata en AUTO, la pose del cabezal (cara `extremo`) la resuelve
  **contra el largo del muro** — A = 508 cm en un muro de 514, la barra que el editor marca como
  «fierro fuera del hormigón». Correcciones: (a) el lado que CORRE es **B** cuando la figura lo
  tiene (antes el empalme caía en A, la pata, y la barra se iba 266 cm afuera); (b) el cabezal
  escribe sus **patas FIJAS** — lo pedido, o el gancho normativo si no se dijo — porque auto ahí no
  sirve (en trabas y estribos sí, medido, y se deja); (c) campos nuevos en la ficha: `pata`,
  `sep_capas` (separación entre capas del cabezal), `tramos` (reparto multi-@: «@10 los primeros
  80, @20 el resto»), `anidar`, `lado_dominante` y `giro_patas`. El traslapo de la casa se corrigió
  a **60·φ** (no 40) en el conocimiento y en el prompt. Suite: 39 checks + motor real.
- **F1.7 — color por barra (31-ago)**: campo `color` en la ficha, por nombre en castellano o hex.
  El DEFAULT ya era correcto y no se toca: sin `c.color` el editor pinta con el color de la
  TIPOLOGÍA (`_colorComp` → COL2D, template_editor.js:3543) — MH azul, MV verde, TR/TC morado,
  EC naranjo, CB azul —, así que el constructor no lo escribe salvo que el usuario pida otro.
  Un color que no se entiende NO se inventa: se deja el de la tipología.
  **Verificación de la «peineta»** (duda razonable del usuario: ¿el motor cambió la figura?): NO.
  Medida la morfología de la 102A del cabezal en los tres casos — siempre **2 tramos con quiebre de
  90°, ejes X e Y**. Lo único que cambiaba era el largo de la pata: 507 cm en auto contra 24 con la
  pata fija. El motor fue consistente; el dato de entrada era absurdo.
- **F1.8 — no inventar armaduras (31-ago)**: el usuario pidió SOLO cabezales y el asistente creó
  además un estribo de confinamiento φ8@10 — 32 marcos apilados que en el 3D se ven como una
  «espina de pescado». No fue alucinación del modelo: **mi prompt le decía que asumiera el
  estribo**. Ahora la regla es la contraria y explícita: cada armadura de la ficha es una barra que
  se fabrica, lo que no se pidió va en null, y el estribo se PREGUNTA. Además el prompt separa
  `bordes.barras` (CABEZALES, por capas) de `bordes.estribo` (marco con @) — un pedido de
  cabezales nunca se escribe en el estribo. Y el formulario abre con una línea de **inventario**
  («2 mallas verticales + 2 horizontales + 1 traba + 2 cabezales») para que lo que sobra se vea
  antes de instalarse.
- **F1.9 — el estribo de la casa es la 106A + verificación del render (31-ago)**: el usuario
  preguntó si la barra que veía era una renderización defectuosa. **NO se pudo corroborar, y la
  evidencia apunta a lo contrario**: `motor_geom.partesDeBarra` dibuja la polilínea LITERAL — un
  cilindro por tramo y un toro por doblez, sin cerrar ni suavizar —, así que lo que se ve en
  pantalla ES la lista de puntos. Medido además que el estribo que genera el asistente sale
  CERRADO (6 tramos, puntas a 4 cm = el traslape del gancho). Corrección del usuario incorporada:
  el estribo de confinamiento por defecto pasa de 104D a **106A** (verificado contra el motor:
  6 lados, cierra, ganchos de 45°, tramos [8.6, 37.2, 15.2, 39.2, 13.2, 8.6] con B fija en 40).
- **F1.10 — un solo camino de construcción + el error se dice (31-ago)**: el usuario señaló el
  defecto de raíz — «si usara las reglas del motor como las usa el usuario, no debería poder
  ocurrir eso». Es correcto: el asistente armaba la receta en Python, un camino PARALELO al del
  editor, y un camino paralelo puede producir estados que el editor nunca produciría (distribución
  a medias, pose sin espejar, dims que no cubren los parciales de la figura) — justo los que salen
  deformes. Ahora `templateEditorAgregarComponente` NO empuja el componente crudo: lo pasa por los
  MISMOS mutadores del clic manual (`_setPose` → `_dimsDefault` por parcial real de la figura →
  `_setModoComp`), y el ancla la estampa `_regenerar` vía `reanclarReceta` como en cualquier otra
  mutación. Además el error de la API dejó de esconderse detrás de «tuvo un problema, intenta de
  nuevo» (mandaba a reintentar algo que no iba a funcionar): ahora se muestra el motivo técnico.
  Y el test valida el schema de la herramienta en todos sus niveles (strict exige
  additionalProperties:false y toda property en required).
- **F1.11 — el tope de uniones de la API (31-ago)**: al mostrar el motivo técnico (F1.10) apareció
  la causa real de que el asistente dejara de responder: `400 invalid_request_error — Schemas
  contains too many parameters with union types (33). Limit: 16`. Cada campo opcional que se fue
  agregando usaba `anyOf [null, X]`, y sumaron 33. Ahora los ESCALARES opcionales no son anulables:
  usan valor vacío — `""` en textos, `0` en números (ningún φ, @ ni largo real vale 0) y `-1` donde
  el 0 es legítimo (giro de patas, anidar). `tramos` pasó a lista vacía. Quedan 3 uniones, solo los
  objetos que pueden no existir (trabas, bordes, estribo). El test cuenta las uniones y falla si se
  pasa de 16 — este error no se puede repetir en silencio.
- **F1.12 — fuera `strict` (31-ago)**: resuelto el tope de uniones apareció el siguiente:
  `400 — The compiled grammar is too large`. Con `strict: true` la API compila una gramática con el
  schema y esta ficha la hizo reventar. Se quitó `strict`: el schema se sigue mandando entero y el
  modelo lo respeta, pero deja de ser garantía dura — así que la ficha que llega ahora se
  **normaliza** (`_normalizar_ficha`): tipos coercionados (un «20» de texto vale 20), opcionales
  ausentes con su vacío, recubrimiento al default si no vino. Los datos CRÍTICOS que falten
  (dimensiones, mallas) no se inventan: cortan la receta y el asistente contesta preguntando.
- **F1.13 — pedidos PARCIALES (31-ago, del chat real copiado por el usuario)**: pidió «SOLO
  CABEZALES» y el asistente insistió en preguntarle las mallas, el estribo y el «largo confinado»
  hasta agotar la conversación sin dibujar una barra. No era torpeza del modelo: **la ficha exigía
  el muro completo** — mallas obligatorias y `bordes.largo` requerido. Ahora las mallas son
  opcionales (`diam: 0` = «no lleva»), el largo del estribo solo importa si hay estribo, y basta
  UNA armadura para construir; solo las dimensiones del muro son imprescindibles. El prompt lo dice
  explícito: preguntar por armaduras que el usuario no mencionó es lo mismo que agregarlas.
  Verificado con el pedido literal: salen 2 cabezales φ18 102A con pata 25 y empalme, nada más, y
  el motor los valida. Se agregó también el botón **⧉ Copiar chat** (el hilo completo + la ficha)
  para diagnosticar estos casos con el texto real y no con capturas.
- **F1.14 — el resumen sale de la ficha normalizada + reintentos (31-ago)**: la pantalla mostraba
  «2 mallas verticales + 2 horizontales» y, tres líneas abajo, «Malla vertical: φ0 @ 0» — dos
  lecturas del mismo dato porque el resumen se pintaba desde la ficha CRUDA y el constructor desde
  la normalizada. Ahora se normaliza UNA vez en el endpoint y esa ficha manda para construir,
  resumir e inventariar. Además `max_retries` pasó de 1 a 3: un `500 api_error` de la API (que es
  pasajero) llegaba a la pantalla del usuario como si fuera culpa suya; ahora se reintenta con
  espera creciente y, si igual falla, el mensaje dice que es pasajero y que reenvíe.
- **F1.15 — los errores se explican solos (31-ago)**: pedido del usuario para no tener que traer el
  texto técnico cada vez. `_explicacion_api` traduce cada error conocido a una línea que dice QUÉ
  pasó, DE QUIÉN es y QUÉ hacer: campos opcionales de más y gramática grande → «problema del
  programa, no de lo que pediste»; 5xx → «pasajero, reenvía»; 429/529 → «espera unos segundos»;
  sin crédito o clave inválida → «avísale al administrador»; conversación muy larga → «cierra el
  chat y ábrelo de nuevo, el muro no se pierde». El detalle técnico queda detrás, para quien lo
  necesite. Cubre también timeout y fallo de red.
- **F1.16 — operar_barras: el asistente OPERA el editor (31-ago, giro de producto)**: el usuario
  fijó el principio — es un asistente, debe acceder a los controles y modificarlos según se le
  pida; el conocimiento es un lujo posterior. Segunda herramienta `operar_barras` con acciones
  agregar / editar / quitar sobre barras puntuales, referidas por el **inventario numerado** que
  ahora viaja en el prompt en vez del JSON crudo («la barra 3»). El constructor se descompuso en
  **fábricas por armadura** (`_fabricar`) que usan tanto la ficha (muro de cero) como los cambios
  (operar) — una sola fábrica, sin divergencia. `_editar_comp` escribe lo MISMO que escribiría el
  panel (dims/distribución/orient). Medidas anti-topes: schema plano con centinelas (0 uniones en
  operar_barras; test cuenta las de ambas herramientas), sin strict. Política nueva de conversación
  (pedido del usuario): **PROPONE, NO INTERROGUES** — solo las dimensiones del hormigón se
  preguntan; todo lo demás de las armaduras pedidas se asume con lo típico (malla φ8@20, traba φ8
  40×40, estribo φ8@10), se marca 'asumido' y se ofrece corregir al final. Índice inválido avisa
  sin reventar; validación + reintento cubren ambas herramientas (tool_result para todos los
  tool_use del turno). Suite 89 checks + motor real sobre receta operada.
- **F1.17 — compuerta anti-borrado, espejo y memoria (31-ago, del segundo chat copiado)**: tres
  fallas vistas en uso real. (a) Para «agrega una malla vertical» el modelo llamó `proponer_muro`
  y la auto-carga PISÓ cabezales y mallas ya armados → **compuerta dura en el backend**: con barras
  en el editor, `proponer_muro` sin `rehacer=1` se rechaza con tool_result y el modelo se corrige a
  `operar_barras`; `rehacer=1` solo si el usuario pidió rehacer expresamente. (b) La «mala memoria»
  era consecuencia: al pisar la receta, el inventario (su única memoria) quedó vacío → ahora cada
  respuesta con receta anexa «Quedó en el editor: 1. MV… 2. CB…», así el historial lleva el estado
  turno a turno, y el prompt fija el listado como la memoria real. (c) «Rótala en torno a Z»
  terminó girando las patas → campo `espejo` en operar_barras + regla en el conocimiento
  (espejo ≠ giro_patas). **Regla de la casa incorporada a la fábrica** (captura del usuario): en
  doble malla con ganchos, la cortina opuesta nace en ESPEJO — los ganchos se cruzan en el testero;
  la plataforma lo hace sola, sin depender del modelo. Y la jerarquía dictada SIEMPRE se escribe y
  se repite en la respuesta. Suite 88 checks + motor sobre cortinas espejadas.
- **F1.18 — CAPA DE REGLAS DE ARMADO: inteligencia con override (31-ago)**: respuesta a la pregunta
  del usuario sobre cómo dar «inteligencia» sin perder el control. Son relaciones ENTRE armaduras
  que ninguna ficha puede expresar aislada, y viven en `_aplicar_reglas`, que corre al final de las
  DOS puertas (construir y operar). **Contrato de cada regla: mira la receta entera y solo toca lo
  que el usuario no fijó**; cada una lleva escrita su condición de abstención y avisa lo que hizo,
  para que el usuario pueda mandar lo contrario. Las tres primeras, todas reportadas en uso real:
  (1) **jerarquías** — MV contra la cara (1), MH encima (2), traba sobre ambas (3); se abstiene si
  la jerarquía vino dictada (marcador `_jer_dictada` puesto desde la ficha: sin él no se podía
  distinguir «pidió jer.1» de «nadie dijo nada y el default es 1»); (2) **la MV esquiva los
  cabezales** — el abanico se recorta la profundidad del paquete + una separación por cada punta,
  para no repetir malla sobre el borde ya armado; (3) **las trabas caen en los cruces** — su grilla
  se lleva al múltiplo de las separaciones de MV y MH y arranca donde arrancan las mallas; si el
  número dado ya cuadra, no se toca. Además, **gate**: una armadura ENTERA cuyo origen el modelo
  declara `asumido` NO se crea (aparecieron trabas que nadie pidió) — asumir valores sí, inventar
  barras no. Suite 98 checks + motor.
- **F1.19 — traba de muro ≠ traba de confinamiento, y paleta del muro (31-ago)**: el generador
  creaba la traba de la malla corriente como **TC** (confinamiento) cuando es **TR** (traba de
  muro) — son barras distintas, con separación distinta y color distinto. Corregido en la fábrica
  (`trabas` → TR; `trabas_confinamiento` → TC, agregable por `operar_barras`), en la regla de los
  cruces (solo la TR se alinea con la trama; la TC sigue la separación apretada del estribo) y en
  el conocimiento. **Paleta de MURO** (pedida por el usuario, en `COL2D`): MV verde · MH azul ·
  **TR fucsia** `#d81b60` · **EC/TC ámbar** `#f9a825`/`#ffb300` · **CB rojo** `#c62828`. Antes CB
  compartía el azul de MH y TR el morado de TC, así que un muro completo se veía «todo azul» salvo
  la MV. Suite 100 checks + motor.
- **F1.20 — lo que pedía el prompt del usuario y no existía (31-ago)**: revisando su prompt de
  prueba aparecieron tres huecos y se cerraron. (a) **`jerarquia` del CABEZAL** no estaba en la
  ficha (solo mallas y trabas la tenían), así que «CB=2» era inaplicable. (b) **`holgura`**: campo
  nuevo en las mallas — «el primer vertical a 10 cm del cabezal»; la regla del borde lo usa cuando
  viene dictado y cae a una separación de malla cuando no. (c) Dos reglas nuevas para la traba de
  muro, dictadas por el usuario: vive **solo entre los cabezales** (el borde tiene su propio
  confinamiento) y su cuerpo lleva **+2 cm de sobrelargo** para enganchar las dos cortinas
  (Δ centrado, crece por las dos puntas). Además la traba **deriva su jerarquía por sobre las
  mallas aunque el usuario dicte las de las cortinas** — antes la regla se abstenía entera y la
  traba quedaba por debajo, sin amarrar. Test de punta a punta con el prompt literal. Suite 108.
- **F1.21 — la ficha dejó de exigirlo todo (31-ago)**: el asistente respondió «me falta algo para
  armarlo» a un prompt que traía TODO. Medido: el schema exigía **74 campos obligatorios por
  llamada** — herencia de `strict`, que sí los pedía. Sin strict eso es pura verborrea: obliga al
  modelo a escribir 950 caracteres de ficha cada vez y multiplica las chances de que la respuesta
  se corte a la mitad y llegue un `tool_use` incompleto (que es exactamente lo que produce ese
  mensaje). Ahora `required` declara solo lo imprescindible — **20 campos**, ficha de 473
  caracteres — y lo que no viene lo pone `_normalizar_ficha`. Además: `max_tokens` 2048 → 8000, se
  avisa si la respuesta se cortó por largo, y **el rechazo dice QUÉ faltó** («me falta alto y
  espesor del muro») en vez de un genérico. Suite 111.
- **F1.22 — el campo de escritura crece con el texto (31-ago)**: editar un pedido largo dentro de
  dos líneas era incómodo. El textarea ahora se ajusta a su contenido (`_autoAltoInput`, enganchado
  a `input` para que también crezca al PEGAR), con tope de 260 px y scroll después; vuelve a una
  línea al enviarse y se puede estirar a mano.
- **PENDIENTE / RUMBO (usuario 31-ago)**: «el modelo necesita demasiada precisión; esto lo usarán
  usuarios no tan precisos en el lenguaje, por eso la necesidad de tener reglas predefinidas». La
  capa de reglas (F1.18) es el vehículo: cada práctica de la casa que hoy hay que dictar debe pasar
  a ser un default con override. Candidatos inmediatos, salidos de los ensayos: figura por
  tipología (MH 104B, MV 101A, traba 103B), empalme 60φ por defecto en MV y cabezales, holgura al
  cabezal, jerarquías MH/MV según proyecto, y sinónimos de lenguaje suelto («fierro», «cuantía»,
  «arranques», «el de arriba») mapeados a los campos.
- **F3 — extrapolar** a viga/columna. **F4 (futuro)** — pisos inferiores irregulares, protocolo
  de cubicación como contexto, carga escalonada de barras (animación al recibir la receta).

### 12.8 Base de conocimiento del asistente (plan por capas, sin fine-tuning)

Para que entienda mejor las prácticas típicas, en este orden de esfuerzo/valor:

1. **Documento de conocimiento curado** (glosario chileno φ/@/malla/traba, prácticas típicas,
   convenciones de planos de las oficinas con que se trabaja) que se inyecta al prompt. Editable
   como data, no como código. Es la capa v1.
2. **Ejemplos resueltos** (few-shot): pares descripción/recorte → receta correcta, elegidos a mano.
   2-4 ejemplos buenos mueven más la aguja que cualquier otra cosa.
3. **La propia biblioteca de templates** como referencia: al conversar, se le pasan los templates
   de muro existentes (nombres + recetas resumidas) para que proponga "parecido al Muro X".
4. (Futuro, solo si el volumen lo pide) búsqueda de templates similares antes de llamar al modelo.

El documento de conocimiento (capa 1) se organiza **catalogado por tipo de elemento** (muro, viga,
columna, losa...) desde el día uno, para que al extrapolar a otros elementos solo se agregue la
sección nueva sin tocar lo demás.

#### 12.8.1 Ganchos: DESARROLLO vs EXTENSIÓN RECTA (no son lo mismo)

Fuente recurrente de confusión, aclarada por el usuario más de una vez. En un gancho
sísmico de 135° conviven **dos medidas distintas y las dos son correctas**:

| | Qué mide | Valor |
|---|---|---|
| **Desarrollo del gancho** — NCh 211 tabla 7, col. **H** | El **lado completo** de la figura (lados A y C de una traba 103B). Es el número que se le escribe al lado. | φ8 → **10,8 cm** · φ10 → 12,1 · φ12 → 13,5 · φ16 → 17,7 · φ18 → 19,9 · φ22 → 24,4 · φ25 → 27,7. Aproximación **10·φ** si el φ no está tabulado. |
| **Extensión recta tras el doblez** — col. **K** | Sólo el **tramo recto que queda después de la curva**, sin la curva. | **6·φ, mínimo 7,5 cm** |

Que un φ8 tenga «11 cm» y a la vez «6·φ mín 7,5» **no es una contradicción**: son dos
cotas de partes distintas de la misma pieza. El código usa la columna H
(`_gancho_sismico`, `armahub/asistente.py`) porque lo que se escribe en la receta es
el lado de la figura. Sobre ambas manda **la medida que dé el plano**.

Para el gancho **normal de 90°** (pata de arranque en fundación, cabezal 102B) la
referencia es otra: **extensión recta de 12·φ** después del doblez (ACI 318 / NCh 430).
No confundir con la longitud de anclaje/traslapo, que es del orden de 40·φ y es una
medida de otra naturaleza.

### 12.9 Idea futura anotada (NO comprometida): muros irregulares por composición de cajas

Visión del usuario (30-ago): elementos de hormigón no-caja se armarían **componiendo varias
cajas**, reutilizando todo el motor actual. Insight clave: *da lo mismo en qué caja esté la barra
mientras sus dimensiones se configuren bien* — una barra podría nacer en una caja, cruzar otras y
morir en una distinta, tomando el **recubrimiento de la caja donde muere**. El contorno libre
(polígono extruido) queda descartado como camino: obligaría a rehacer colocador/caras/
recubrimientos. No abordar hasta que se decida explícitamente.

---

## 13. CALUGA: ARMASCANNER — DISEÑO 19-nov (2ª vuelta)

Visible para quien tiene licencia y para el administrador. Pantalla limpia (skill
`armacero-ui`): KPIs, tablas, poco texto. Primera pantalla con el Sistema de Diseño
(`.arm-ds`, `static/css/armacero-theme.css`): `templates/tabs/armascanner.html` +
`static/js/features/armascanner/index.js`; rutas en `armascanner.py`. La maqueta se borró.

| Pestaña | Contenido | Quién |
|---------|-----------|-------|
| Mis obras | Todas las obras, para todos los usuarios con licencia (usuario 20-nov). Filtro buscable de obra; elemento con botones en orden constructivo (FUND, ELEV, VCIELO, LCIELO), cada uno con cuántas cargas tiene. Una línea por **carga de cada elemento constructivo** (lógica de despieces, no se rompe): obra, plano, elemento, piso, ciclo, ítems, kg, estado (aprobadas / con duda), subido por, fecha | Con licencia |
| Planos | Repositorio de planos por obra: sin obra elegida, una tarjeta por obra; elegida, sus planos en tarjetas, en **Terminados**, **En trabajo (anterior al cambio)**, **Cargados** y **Reemplazados**, con filtro de elemento, «Buscar plano» y el detalle al pasar el mouse. KPI «Reemplazos pedidos». Tarjeta del terminado: quién y cuándo, avance, kg, pedido y **«Ver plano»** (el PDF en un visor dentro de la página, `visor.js`). Con un reemplazo pedido: «Reemplazo pedido por X» y, para el administrador o el autor, «Aceptar reemplazo» / «Rechazar». Sin «Liberar» ni «En edición» (22-nov) | Con licencia |
| Instalar | Botón «Descargar», versión vigente, mis equipos (2) | Con licencia |
| Licencias | Buscar un usuario existente y agregarlo; vencimiento; equipos con «Liberar»; quitar | Administrador |
| Uso | KPIs de uso | Administrador |
| Versiones | Versión publicada, obligatoria, retirar | Administrador |

- La columna «ArmaScanner» de Gestión de usuarios **se quita**: las licencias se administran
  aquí.
- Licencia por usuario, 2 equipos, 3 días sin conexión (pasado el plazo valida sola con
  internet; la clave se pide sólo si caducó la ficha de 30 días o se liberó el equipo).
- Instalación sin permisos de administrador: se publica un **ZIP** (pestaña Versiones) con la
  aplicación en su carpeta (desde la 2026-11-20.11, como A Detailer: `ArmaScanner.exe` es el Python
  oficial firmado y cada módulo va compilado a `.pyd`; el ejecutable de Nuitka sin firma lo bloqueaba el
  antivirus); se descomprime y al abrir `ArmaScanner.exe` se
  instala sola en `%LOCALAPPDATA%\Programs\ArmaScanner` (accesos en menú Inicio y escritorio,
  entrada en Aplicaciones con «Desinstalar»). Las obras del instalado: la carpeta de obras
  fija en `%LOCALAPPDATA%\ArmaScanner` (fuera de OneDrive; las de antes se trasladan solas al
  abrir, 20-nov). No se usa un instalador de un solo `.exe`: el antivirus de la
  empresa (Trend Micro) lo borró al crearlo (19-nov). Sin firma de código, Windows puede
  avisar la primera vez («Más información» → «Ejecutar de todas formas»).
- «Actualizar a …» (ventana de planos de ArmaScanner, instalado): baja el ZIP vigente, el
  nuevo espera que se cierre el viejo, se instala encima y se vuelve a abrir. La copia
  instalada exige licencia siempre (`licencia.exigida`).

### 13.1 Subir plano (el pedido llega a ArmaHub)
- La obra se elige en ArmaScanner con filtro de texto sobre las obras de ArmaHub.
- **Subir el plano** = guardar su versión en ArmaHub (§5.4) + cargar sus barras como la carga
  de ese plano en su elemento constructivo. Volver a subir el mismo plano reemplaza sólo las
  barras de ese plano; nunca toca las de otro plano ni las de A Detailer o manuales.
- Sube todas las barras con su estado (aprobada · con duda · sin revisar). ArmaHub **bloquea
  la exportación** de una carga mientras tenga barras sin aprobar o con duda, y lo dice.
- Sube sus planos cualquier usuario interno con licencia (la misma regla que importar en el
  portal; trabajo colaborativo). Un plano tomado por otro no se puede subir encima, ni una
  copia de una versión vieja (§5.4, hecho 20-nov).
- En ArmaScanner, «Planos en ArmaHub»: los planos en línea de todas las obras con quién tiene
  tomado cada uno; «Tomar» y «Soltar» (§5.4).
- Publicar una versión: pestaña Versiones o, desde el equipo de desarrollo,
  `ArmaScanner/empaquetar/publicar.py` (correo y clave del administrador; la clave no se guarda).

## 13A. AUDITORÍAS DE CUBICACIÓN — SE VALIDA CONTRA aSa (regla, 30-nov)

**Regla.** Una auditoría de cubicación SIEMPRE valida contra la fuente oficial, aSa: la obra
es el job de aSa y el alcance son sus códigos de control. Usuario, 30-nov: «ahí queda lo que
se fabricará»; auditar la cubicación de ArmaHub no se usa.

- Crear con cualquier origen que no sea `asa` responde **410** (`POST /auditorias`). No hay
  sorteo sobre las barras de ArmaHub ni vista previa (`/auditorias/muestra` se quitó el
  30-nov), y el formulario no manda alcance por sector, piso o ciclo.
- Las auditorías viejas con origen `armahub` se siguen leyendo tal cual (detalle, alcance,
  cobertura): la regla es para crear, no borra historia.
- Antecedente: el 15-oct se sacó la opción de ArmaHub de la pantalla («debe ser siempre aSa,
  eliminemos la opción de ArmaHub para evitar enredos»); el 30-nov se borró el camino que
  quedaba en el servidor.

## 14. AUDITORÍAS › CC CONFIRMADOS MODIFICADOS (24-nov)

**Para qué.** La planta confirma un código de control (CC) con sus kilos y lo agenda. Si
después alguien lo edita en aSa, los kilos agendados dejan de calzar con el pedido. La
subpestaña «CC Confirmados Modificados» (última de la fila de Auditorías) lista esos códigos,
Open y Processed, para atajarlos antes del despacho.

**Cuándo se revisa.** En cada turno del reloj de aSa (06, 11, 14 y 20 h, `ASA_SYNC_HORAS`),
después de sincronizar. Administración puede correrla a mano con «Revisar ahora».

**La regla.** Un CC entra si está Confirmed en la programación de planta y su última
modificación (`LastModifiedTime`, getOrderSummary) es más de 5 minutos posterior a la
confirmación (`SchedLastModified`, getScheduling). La confirmación misma deja su hora en el
pedido (medido 24-nov: ±1 minuto; los cambios reales, a más de 10), por eso la tolerancia.
Si hay foto, sólo entra cuando cambian barras o kilos: un re-guardado sin cambios (una fecha,
un comentario) no.

**Lo que aSa no entrega y cómo se suple.**
- *Quién editó:* no está en la API (ni pedido, ni programación, ni barras). La columna es
  «Cubicador a cargo» (`DetailPerson`), que es quien normalmente edita.
- *Kilos confirmados y barras de antes:* aSa no los guarda (la programación muestra los
  kilos de hoy) y al guardar un CC re-fecha TODAS sus barras. ArmaHub saca su propia foto
  (barras y kilos) al ver el CC confirmado y sin cambios, y compara contra ella. Un CC que se
  confirmó y se editó entre dos turnos sale igual, sin kilos al confirmar ni detalle de barras.
- *Costo en aSa:* 2 consultas agregadas por turno, 1 por foto (tope 100 por turno, primero
  los Open y lo más reciente) y 1 por CC modificado (tope 60). Lo que no alcanza, al turno
  siguiente.

**Pantalla.** Indicadores: Por resolver · Diferencia de kilos (con cuántos no tienen kilos al
confirmar) · Resueltos. Filtros: búsqueda (obra, código, descripción, cubicador), período
(Hoy · 7 días · 30 días · Todo), estado (Por resolver · Resueltos · Todos) y cubicador. Tabla:
Modificado · CC · Obra · Descripción · Cubicador a cargo · Confirmado · Kg al confirmar · Kg hoy ·
Diferencia · Barras · Estado · Resuelto. «Barras» abre la hoja de barras estándar
(hoja_barras.js) con cada barra Agregada, Cambiada (y lo que tenía antes) o Quitada, sin
dibujo: la foto no guarda la geometría. «Estado» es el de hoy en aSa, con «Reprogramado» si la
planta volvió a programar el código después del cambio.

**Resuelto.** Un clic de quien puede auditar; queda quién y cuándo (también en audit_log). Si
el CC se vuelve a editar después de la misma confirmación, se reabre.

**Permisos.** Ver y resolver: los mismos de Auditorías (administración y área Cubicaciones).
«Revisar ahora»: administración.

**Datos y código.** Migración 180: `cc_confirmados` (la foto de cada CC confirmado) y
`cc_modificados` (un registro por confirmación modificada). Lógica en `cc_confirmados.py`
(sin rutas), rutas `/cc-confirmados` en `chequeos_api.py`, turno en `asa_scheduler.py`,
pantalla en `static/js/features/auditorias/confirmados.js`.

**Correo diario (10-dic, mig 196).** [Usuario: «cuando se realicen modificaciones, le llegue un correo a José
Acacio, Constanza Retamal y por ahora a mí… si el jueves hubo cambios, el viernes en la mañana enviar un correo; si
no los hay, no se envían».] En el primer turno del reloj del día (06:00) sale un correo con lo modificado en aSa
antes de hoy que todavía no se avisó (`cc_modificados.avisado_el`); uno por día como máximo (`correo_envios_auto`),
nada si no hubo cambios. Un cambio nuevo sobre un código ya avisado lo reabre y vuelve a avisarse.
- Tabla: Código · Obra (y descripción) · Cubicador a cargo (con su nombre) · Estado (Processed en rojo,
  «Reprogramado») · Modificado · Kg al confirmar · Kg hoy · Diferencia (con los φ que se movieron) · Barras. Primero
  los Processed. Enlace «Ver en ArmaHub» a esta subpestaña (`#…&sub=confirmados`).
- El formato se edita en Administración › Mailing › Auditorías (`cc_modificados_diario`; hasta el 10-dic estuvo en
  Calidad › Configuración): asunto, cuerpo
  (variables `{{fecha}}`, `{{cantidad}}`, `{{tabla}}`, `{{enlace}}`), destinatarios fijos y «Envío automático
  activo» (nace apagado). «Enviar prueba» arma la plantilla guardada con datos reales y la manda sólo a quien la pide.
- En copia (10-dic): el cubicador a cargo de cada código del correo, si su login de aSa calza con un usuario activo
  (`correo_de_login`); sin repetir a quien ya es destinatario. La bitácora anota la copia. Pendiente: el USC de la
  obra, cuando esté asignado en la plataforma.
- Código: `correo_cc_modificados.py` (sin rutas), turno en `asa_scheduler.py`, prueba en
  `POST /admin/correo-templates/{id}/prueba` (`admin.py`). Los nombres de cubicador viven en `nombres_cubicadores.py`.

## 15. CALUGA: MATERIAL DISPONIBLE (validada 24-nov; fases 1 a 3 hechas 25-nov)

**Para qué.** Reciclar barras que se fabricaron mal, que sobraron o que volvieron de obra y que
todavía sirven. Quedan como material disponible; ArmaHub busca solo qué ítems por fabricar
se pueden hacer con ellas, para que producción no los vuelva a procesar, y el cubicador las
puede consultar al cubicar.

**Quién entra.** Caluga propia en el hub. Ingresan, ven y asignan: Cubicaciones, Calidad,
Logística, USC C&D y Producción C&D (área que hoy no tiene usuarios; cuando entren, asignan
ellos directamente), más administración. El control va en el servidor, por área, como
Auditorías con Cubicaciones.

### 15.1 Menú (subpestañas, como Auditorías)

Disponible · Resumen. Las coincidencias y lo asignado se ven en la ventana de cada barra
(usuario, 25-nov: una lista general de coincidencias no decía para qué barra eran).

### 15.2 Disponible — ingresar y listar

**Arriba, la tarjeta «Ingresar ítem»** (usuario 25-nov: los campos de arriba tienen que servir
para agregar; los filtros van dentro de la lista, o se confunden): Obra (campo desplegable) ·
o · Código de control [Ir] · o · [Crear ítem]. La obra abre sus CC, el código abre sus ítems y
«Crear ítem» la barra medida a mano; todo sigue en una ventana con dos caminos, en botones:
«Desde aSa» y «Crear ítem».

- **Desde aSa, por pasos** (25-nov, «convertir esto en una verdadera herramienta»), con una
  línea de avance arriba (Obra › CC › Ítems › Datos) que deja volver a cualquier paso:
  1. *Obra:* campo desplegable con búsqueda (el estándar, combobox.js) con las obras de aSa.
     Atajo «Tengo el CC» para escribir el código directo (desde una tarjeta).
  2. *CC:* los códigos de esa obra, del espejo de aSa (al instante): código, descripción,
     estado, kg, fecha y cubicador, con filtro de texto y por estado. Están todos menos los
     anulados, también los despachados: de ahí vienen las devoluciones.
  3. *Ítems:* las barras del CC en la hoja estándar, con un check y la cantidad en cada fila:
     se eligen VARIOS a la vez (una devolución suele traer varios ítems del mismo CC) y cada
     uno queda con su cantidad, sin pasar la del ítem.
  4. *Datos comunes:* motivo (Mal fabricada · Error de cubicación · Sobrante) y nota →
     «Dejar disponibles (n)». Se guardan juntos o ninguno (una sola consulta a aSa: el CC), y
     se buscan sus coincidencias en una sola pasada. Al terminar: «Ingresar otro del mismo
     CC» o «Cerrar».
  ArmaHub guarda cada ítem por su clave única (`OrderItemKey`: los números de línea y de
  secuencia se repiten dentro de un CC).
  **La ubicación no se escribe: es la de la tarjeta** (usuario, 25-nov): la descripción del CC
  y la del elemento, juntas (`OrderDescr - ElementID`: «LC S1 C4 Basilica - ref shaft»). Un
  «ref shaft» sirve a varias losas: solo no dice dónde va. Se ve al lado de cada ítem al elegirlo y en el resumen. «Devolución» no es un
  motivo: lo guardado antes con él se sigue mostrando con su nombre.
- **Crear ítem** (antes «A mano»; inventario). Para una barra suelta sin referencia: se elige la figura en tarjetas
  con su dibujo, con filtro por cantidad de lados (Recta · 2 · 3 · 4 · 5 · 6 · 7+) y búsqueda
  por código; se escriben los lados (cm), φ, cantidad y grado; el dibujo se ve mientras se
  escribe. Las figuras son las que de verdad se usan en aSa, con la recta primero.
  **Una barra a mano es la barra de ejemplo de aSa con los largos del usuario** (25-nov): se
  dibuja con el mismo trazador que las barras reales, también las que aSa dobla en dos planos
  (los soportes 26 y 305A, los más reciclados) y los arcos (se pide su radio). Los ganchos los
  decide la misma regla que la revisión de barras.
  «Guardar y crear otro» deja la figura, el φ, el grado y la ubicación, y limpia los lados: en un
  inventario se ingresan muchas barras seguidas.
- **El grado** se guarda con el código de aSa tal cual (A630-420H; A630-420HS es el soldable;
  hay algo de A440-280H), porque es lo que se va a comparar. A mano se elige A630 o Soldable.
- Nota opcional en los dos; la ubicación se escribe sólo en «Crear ítem» (desde aSa viene de
  la tarjeta) y se corrige con Ajustar. Desde la fase 2, al guardar se
  busca de inmediato qué ítems calzan con esa barra.

**Lista.** Una fila por barra con saldo, o sin saldo mientras falte que producción confirme lo
asignado. Destacado: dibujo · φ · medidas · cantidad disponible · kg. Secundario, más chico:
marca y Notes · CC e ítem de origen · obra · cliente · descripción del CC · elemento · motivo ·
ubicación · asignación («2 por confirmar» en ámbar) · quién y cuándo la ingresó. Una sola
acción por fila: **Asignar**, que abre la ventana de la barra (§15.4); un clic en cualquier
parte de la fila también la abre. Un solo filtro, el φ
(usuario, 25-nov: la lista ya muestra obra y marca, y los «Todas/Todos» confundían).
Indicadores: barras disponibles (piezas), kilos disponibles y asignaciones por confirmar. Los
ángulos no van en columnas: el dibujo ya dice la forma.

### 15.3 La búsqueda

**Dónde busca.** Ítems de CC en Open y Processed (Processed también: muchas veces sólo tiene
tarjeta, y si llega tarde, se intentó).

**Condiciones para que calce.**
- Mismo φ y mismo grado (A630 o soldable). Sin revestimientos; una sola planta.
- La figura se compara por sus lados, no por su código: misma secuencia de tipos de lado
  (recto, gancho de 90°, gancho de 135°, curvo) y mismos ángulos, leída de un extremo o del
  otro.
- **Igual:** todos los lados iguales (±5 mm).
- **Con corte:** los lados del medio iguales y los extremos iguales o más largos; se corta lo
  que sobra. Sólo se cortan extremos rectos: un extremo que termina en gancho no se corta, y
  una figura cerrada (estribo) tampoco.
- **Rectas:** de una barra larga pueden salir varias cortas (de 12 m, dos de 5,8 m).
- **Con doblez:** sólo con el botón «Buscar con doblez», en la ventana de la barra, para cuando
  el tonelaje lo justifica: hasta 2 dobleces más sobre una barra igual o con corte.
- **Cantidades parciales:** una barra disponible puede cubrir parte de un ítem, o repartirse
  entre varios ítems; el saldo sigue disponible.

**Cuándo corre.** En el momento, desde la ventana de una barra («Buscar coincidencias»), y sólo
para esa barra. Ya no hay pasada de las 06:00 ni lista general. **La última búsqueda de cada
barra queda guardada** (usuario, 26-nov: «no me lo dejó guardado; tengo que volver a buscar»):
al abrir la barra se ve con su hora («Buscado 26-11 09:05 · 40 ítems») y «Buscar de nuevo» la
reemplaza; lo que le falta a cada ítem y el tope se rehacen con el saldo de hoy. Como puede
haber cambiado algo en aSa desde esa hora (25-nov: dos ítems se borraron de su CC después de
la búsqueda), antes de guardar una asignación se vuelve a mirar cada ítem en aSa.

**Cuánto tarda (medido 25-nov).** Una consulta sumada a aSa por barra (su φ, grado y forma):
940 rectas φ8 de hasta 2 m en 10-15 s; una vez, con aSa lento, 62 s. La pantalla avisa que
puede tardar hasta un minuto.

**Lo que se ajustó al construirla (25-nov, con datos reales).**
- *Obra activa:* sólo ítems de códigos con movimiento en los últimos 3 meses y de obras no
  excluidas, el mismo criterio de la revisión de barras. Sin esto aparecían códigos de 2021
  que siguen «Open» en aSa.
- *Gancho es el que aSa declara* (H3, H9…). La revisión de barras llama gancho también a un
  extremo corto que dobla 90°; para reciclar no: la pata de un soporte 26 se corta como
  cualquier lado recto (con la otra regla, un 26 con una pata 5 cm más larga no calzaba).
- *Plana o en dos planos cuenta:* el soporte 26 y la S4 tienen los mismos giros; el 26 se
  dobla en dos planos y no puede traer ítems S4.
- Se muestran las 40 coincidencias que más ahorran.

### 15.4 La ventana de la barra (Asignar)

Arriba la barra (la misma fila de la lista) y su saldo: «139 de 154 disponibles · 1 por
confirmar». Después:
- **Asignadas:** cada ítem al que va, con sus barras y piezas, dónde va (descripción del CC -
  elemento) y para qué CC y obra. El check **Producido** lo marca producción cuando lo produjo o
  consumió: queda quién y cuándo; se puede desmarcar. «Quitar» sólo mientras no esté producido
  (las barras vuelven al saldo).
- **Coincidencias:** «Buscar coincidencias» (§15.3). Por ítem: check, calce (Igual · Con corte,
  y qué se hace: «Tal cual», «Cortar B 5 cm», «2 por barra · sobran 40 cm»), cuántas barras
  (al marcar se propone lo que le falta al ítem, sin pasar el saldo que queda; se puede cambiar),
  y si ya tiene algo asignado desde cualquier barra, cuánto le falta. El dibujo es el de la
  barra disponible; las medidas, las del ítem.
- **Pie, siempre a la vista:** Editar (saldo, ubicación, nota) · Dar de baja (con el porqué; no
  con asignaciones sin confirmar) · «Quedan N» · **Asignar N barras**.

Ejemplo del usuario: 600 disponibles y cuatro ítems de distintas obras que suman 500 → se
asignan, quedan 100 para asignar después.

### 15.5 El cierre

Al asignar, el saldo baja; al quitar, vuelve. Nunca más de lo que le falta al ítem ni del
saldo; un ítem que se borró de aSa, se despachó o ya no calza se rechaza con su nombre. Las
cantidades se rebajan sólo en ArmaHub: en aSa lo maneja producción (usuario, 25-nov). Sin saldo
y con todo lo asignado confirmado, la barra queda **consumida** y pasa al Resumen. Sin saldo y
sin asignaciones (corregida a 0), queda agotada.

Reservar para una cubicación nueva (el CC todavía no existe) queda fuera por ahora (usuario,
25-nov: no sabe si tiene sentido). Lo que sí tiene sentido: que lo disponible se vea con
facilidad, para que el cubicador, al cubicar, adapte algo y use lo que ya existe. Por diseñar.

### 15.6 Resumen

Lo que producción confirmó, lo más reciente arriba: la barra de la que salió, barras usadas,
kilos, motivo, para qué CC e ítem, dónde va y quién confirmó. Indicadores: kilos reutilizados ·
barras usadas · ítems cubiertos. Pendiente: gráfico de kilos reutilizados por mes y motivo.

### 15.7 Datos y código

Tablas: `material_barras` (origen, motivo, figura con sus lados, φ, grado, cantidades,
ubicación, estado: disponible · agotada · consumida · descartada, quién/cuándo) y
`material_asignaciones` (184: ítem de destino con lo que muestra la pantalla, barras, piezas,
kilos, quién asignó y quién confirmó producción). `material_coincidencias` (182, con ubicación y
kilos del ítem desde la 185) guarda la última búsqueda de cada barra, y
`material_barras.coin_buscado_el` su hora (sin hora = nunca se buscó). Lógica de la búsqueda en un módulo propio sin rutas,
funciones puras probadas con barras reales; rutas en un módulo de rutas propio; dibujo con la
regla de ArmaHub (figura_asa); tablas de barras con la hoja estándar (hoja_barras.js).

### 15.8 Fases (cada una publicada y probada antes de la siguiente)

1. ☑ Caluga, permisos y Disponible (ingresar desde aSa y a mano, lista). Hecha 25-nov:
   migración 181 (`material_barras`); `material.py` (lógica), `material_api.py` (rutas
   `/material/…`), `asa_barras.py` (la barra de aSa armada en un solo lugar, también para
   Auditorías); la caluga se abre por rol de administración o por área (registry.js,
   `areas`, la misma lista que `material.AREAS`).
2. ☑ Búsqueda Igual y Corte, Coincidencias, corrida de las 06:00 y botón. Hecha 25-nov:
   migración 182 (`material_coincidencias`, se reemplaza en cada búsqueda); lógica en
   `material_busqueda.py`; rutas `/material/coincidencias` y `/material/buscar`; al ingresar
   una barra se busca ella sola. Probada contra aSa real: 3.981 ítems vivos, 82 coincidencias
   para tres barras de prueba; un soporte 26 calza igual con ítems de CRCC Kimal y, con una
   pata 5 cm más larga, con corte.
3. ☑ La ventana de la barra, asignaciones, check de producción y Resumen. Hecha 25-nov:
   migración 184 (`material_asignaciones`); lógica en `material_asignar.py`; rutas
   `/material/barras/{id}` (detalle), `…/coincidencias` (búsqueda en el momento), `…/asignar`,
   `/material/asignaciones/{id}/quitar` y `…/producida`, `/material/resumen`; pantalla en
   `features/material/asignar.js`. Se fueron la subpestaña Coincidencias, la corrida de las
   06:00, el botón «Buscar ahora» y los filtros de obra, texto, estado y motivo. Probada contra
   la base real en una transacción deshecha. Quedan pendientes ver lo disponible para el
   cubicador (§15.5) y el gráfico por mes.
4. Buscar con doblez.

---

## 16. AUDITORÍAS › DEEP AUDIT (validado 26-nov; fases 1 y 2 hechas, fase 3 en curso)

**Para qué.** Una foto de la obra que de un golpe de vista diga cómo va, y una auditoría a fondo
para detener errores. Cada corrida queda guardada: con el tiempo cuenta la historia de la obra y
se puede estudiar (usuario, 26-nov). Primera obra: PL - EDIFICIO OPERA (Plaenge).

**Dónde.** Subpestaña «Deep Audit», al final de la fila de Auditorías.

### 16.1 La pantalla
- **Al entrar, lo que ya existe** (usuario, 26-nov: «te faltó lo básico»), como Auditorías:
  indicadores (auditorías · obras auditadas · hallazgos · por revisar) y la tabla de auditorías
  (DA-n · obra · fecha · quién · CC · kg · hallazgos · revisados · estado: Por revisar, En
  revisión, Revisada · barrita de gravedad). Una fila abre su corrida; «← Todas las
  auditorías» vuelve.
- Arriba: obra (campo desplegable) · «Auditar» · corridas anteriores (fecha · quién · hallazgos)
  · «Descargar Excel» (el libro de la fase 1, con la validación de cada hallazgo) · «Informe PDF»
  (el informe de cierre, §16.4). Indicadores (4): kilos de la obra por estado · CC con hallazgos · reprocesos
  (REP + ADICIONAL, % de los kilos) · reclamos abiertos.
- Centro: **el edificio en corte.** Los pisos apilados como la obra: fundación abajo, los
  subterráneos bajo la línea de terreno, la torre arriba; los ciclos en columnas. Cada CC es una
  ficha (código · descripción · kg) con su estado en color y, si tiene hallazgos, una marca
  con la cantidad. Lo que no tiene piso ni ciclo va abajo en lista, por tipo (usuario, 26-nov):
  Reposiciones · Adicionales · Barra en punta (stock) · Sin piso o ciclo en el nombre, cada
  grupo con su cantidad y sus kilos.
- «Color por» (botones): **Estado** (Open gris · En producción [Processed] ámbar · Despachado
  [Shipped] verde claro · Despachado en las últimas 3 semanas verde intenso) · **Cubicador** (un color por persona,
  por kilos en la obra, con la ficha teñida y el nombre de ArmaHub: quién cubicó qué; la paleta, abajo) ·
  **Hallazgos** (por gravedad).
- Derecha: **los hallazgos por familia** (Nombres · Marcas · Duplicados · Estancados · Cambios
  tras confirmar · Figuras · Peso · Reprocesos · Reclamos · Cubicación), con su cantidad. Un
  clic en una familia ilumina en el edificio los CC afectados y apaga los demás: del concepto al
  lugar. Encima, si la obra tiene una corrida anterior: «Desde DA-n · fecha» con **Nuevos** y
  **Resueltos** (§16.3), dos filtros más que iluminan igual; Resueltos lista lo que ya no está.
- Clic en un CC → **ventana del CC**: cabecera (CC, descripción, estado, cubicador, kg, fechas)
  y tres pestañas: Barras (la hoja estándar, con las filas observadas marcadas) · Hallazgos
  (cada uno se confirma o se descarta, con quién y cuándo; los nuevos llevan la etiqueta «nuevo»
  y debajo va lo resuelto de ese CC) · Historia (cambios tras confirmar, reclamos, material
  disponible).
- **El edificio es el Edificio de obra (componente común)** (7-dic) [usuario: «renombra el componente, ya que no es
  exclusivo de deep audit (o no lo será)»]. Nació en Deep Audit y hoy lo usan Deep Audit y Obras › Estado de obra (§5),
  esta sin hallazgos ni «Reubicar» y armado en vivo. Un cambio en el edificio se ve en todas las pantallas que lo usan.
  Dónde vive:
  - Pantalla: `static/js/shared/edificio_obra.js` (global `EdificioObra`); estilos `.edo-*` en
    `static/css/edificio_obra.css`, cargada en app.html. Lo propio de cada pantalla queda en su pestaña: en Deep Audit,
    «Color por», la marca de hallazgos, «Reubicar» y la ventana del CC (`.dpa-*`).
  - Servidor: `armahub/edificio_obra.py`: la lectura de aSa (`leer_ccs`: las consultas a la vez y la planta por
    páginas de 500, el tope de aSa; si una obra pasa de 5.000 filas de planta queda en el log; `leer_edificio` lo
    guarda 5 minutos), el lugar de cada CC (`leer_nombre`, `ubicar`, `en_su_lugar`), la foto (`foto_de`,
    `CAMPOS_FOTO`, `edificio_vivo`) y qué cubicó cada uno (`por_cubicador`, `cubicadores_obra`). deep_audit.py lo
    importa, sin copias; las reglas y las corridas siguen en deep_audit.py.
  - También es común el color por cubicador. **La paleta** (7-dic, cuarta tanda): la de series del Design System
    (DESIGN_RULES, «Gráficos»), sin su gris, en este orden: azul #104F9E · morado #8344AD · turquesa #278E86 · rojo
    #DB3B3B · naranjo #FF8A00 · verde #7EBA27. Del más lejano a los colores de estado al más cercano (7-dic, quinta
    tanda): partía por el verde, el mismo de «Despachado», y en HOSPITAL ILLAPEL (J Rodriguez, 87 %) el modo
    Cubicador se veía igual que el modo Estado; el naranjo, cerca del de «En producción», también va al final.
    Seis tonos sin dos parecidos: el par más cercano (azul y morado) queda a ΔE 15,7
    (OKLab, visión normal; el piso es 15). Se asignan por kilos en la obra, el que más cubicó primero (el orden de la
    tabla «Por cubicador»): el color no se repite. Si hay más de seis cubicadores, el resto va junto en **Otros**
    (#687582, «Otros · n» en la leyenda); un CC sin DetailPerson va en «—» (#C3C8D0). Antes eran siete colores en orden
    alfabético, repetidos desde el octavo: en HOSPITAL ILLAPEL dos personas quedaban con el mismo azul y otras dos
    con el mismo verde.
  - La ficha por cubicador va teñida al 25 % (la opción `fuerte`); por estado, al 13 %, como antes. Más del 25 % no:
    el texto chico deja de leerse (medido en Edge sin ventana: 4,8:1 el peor). El nombre de cada uno, el de toda
    ArmaHub (`nomCub`), en la leyenda, la tabla y el detalle.
  - **Para usarlo en una pantalla nueva:** cargar el script en app.html (antes del de la pantalla); el servidor arma
    la foto con `edificio_obra.edificio_vivo` en una ruta propia, con el permiso de esa pantalla; la pantalla pinta
    `EdificioObra.mapa(EdificioObra.armar(foto), opciones)`, `listaFuera`, `leyenda` y, si quiere el detalle al
    pasar el mouse, `detalleAlPasar`. Las opciones, todas optativas (detalle en la cabecera de edificio_obra.js):
    `abre` (la ficha es un botón), `mover` (las fichas se arrastran a otro piso o ciclo), `color` (por cubicador u
    otro), `fuerte` (el fondo teñido al 25 %, por cubicador), `apagada` (apagar las que no van), `marca` (lo que va junto al código, como los hallazgos) y `detalle`
    (filas más en el detalle al pasar el mouse). Sin opciones, sólo el estado (así lo usa el Estado de obra).

### 16.2 Las reglas (código · qué mira)
- **N1 Nombre fuera de norma.** El estándar es el que exporta ArmaHub: «SECTOR PISO CICLO» en
  mayúsculas («ELEV P1 C1», «LCIELO P5 C1»). Alerta: minúsculas, sector abreviado («LC», «VC»),
  orden invertido, agregados, sin piso o sin ciclo. La letra del ciclo la puede definir el
  cliente (OPERA usa Z, de zona): se reporta usar dos letras en la misma obra (usuario, 26-nov:
  «partió el ciclo 1 como C1 en vez de Z1»), con la recomendación de mantener una sola hasta
  arriba. Por cubicador: % de sus CC fuera de norma (qué tan prolijo es). Las reposiciones,
  que no tienen estándar, se listan para proponer uno.
- **N2 Marca fuera del modelo.** La marca (Notes) contra la lista de A Detailer de su elemento
  (tipologia.lsp: muro MH, MV, TR, EC, TC, CB; losa Fi, Fs, F'i, F's, F, F', SP, Rp, TRL; viga
  CBS, CBSn, CBI, CBIn, LT, ES, TRV; columna CB, CBn, TRC, ESC; fundación Fi, Fs, F'i, F's,
  SPF, TRF). Alerta: mayúsculas o minúsculas cambiadas, marcas que no existen y **el orden**:
  dentro de cada elemento las marcas van en el orden del modelo (en muros MH, MV, TR, EC, TC y
  CB al final; usuario, 26-nov), leído por las líneas del CC.
- **D1 CC duplicado.** Mismo contenido barra a barra (marca, φ, figura, lados, cantidad).
- **D2 Doble pedido.** La misma marca del mismo elemento en dos CC del mismo piso y ciclo.
- **E1 Open estancado.** Más de 30 días sin procesarse.
- **E2 Cambios tras confirmar.** Lo que detecta CC Confirmados Modificados (§14).
- **E3 Borrado de aSa.** CC que el espejo de ArmaHub todavía muestra y aSa ya no tiene (26-nov:
  cinco CC Open de OPERA se borraron ese día y seguían en el espejo como Open).
- **O1 Despacho fuera de secuencia.** Un piso alto despachado antes que el de abajo del mismo
  sector y ciclo: o se adelantó, o el nombre no dice el piso. En OPERA, «ELEV Z1 P2», «P3» y
  «S1 P4» salieron entre el 20 y el 27-oct con «ELEVACIONES PISO 1 Z1» todavía Open: esa P era
  la parte del subterráneo (sus elementos son de nivel 0 y -1).
- **El estado y el despacho salen de aSa en vivo** (usuario, 26-nov: «corroborar con lo que está
  en aSa y no usar una foto de ArmaHub»): getOrderSummary para el estado y los kilos,
  getScheduling para la fecha de despacho, los remitos y lo programado.
- **F1 Figuras.** Las señales de la Revisión de barras de los CC de la obra.
- **K1 Peso fuera de rango.** Un ciclo muy distinto de los otros ciclos del mismo piso y
  sector. Se calibra con la obra: no compara subterráneos con torre, y tolera que la torre se
  achique en altura.
- **R1 Reprocesos.** REP y ADICIONAL: kilos, % de la obra y a qué sector apuntan.
- **Q1 Reclamos.** Los reclamos de la obra, con su CC y su causa.
- **C1 Reglas de cubicador** (fase 3). Salen de estudiar los 654 reclamos registrados (causa,
  descripción, cubicador). Hecha (30-nov): **muro con mallas (MH, MV) y sin cabezal (CB, EC,
  TC) en el mismo elemento**, mirando el elemento en todos los CC de su piso y ciclo («parte 2»)
  y leyendo la marca sin agregados («CB INF» es CB). Respaldo: 26 reclamos que hablan de
  cabezales faltantes. En OPERA marca 5 de 152 muros con mallas, todos en SVIP.
  Candidatas (conteo por texto de los 654; ninguna hecha): trabas faltantes (23: muro o
  fundación con mallas y sin TR/TRF) · estribos faltantes (31: viga con CBS/CBI y sin ES,
  columna con CB y sin ESC) · mallas faltantes (26: muro con cabezal y sin MH o sin MV) ·
  diámetro distinto (43: la misma marca del mismo elemento con otro φ en otro piso o ciclo) ·
  elemento faltante (165: un elemento que está en el piso de arriba y en el de abajo del mismo
  sector y ciclo, y no en este) · suples de losa (15: losa con Fi/Fs y sin SP) · estribos de
  medidas distintas en un mismo elemento (11).

Cada hallazgo: código de la regla, gravedad (alta · media · aviso), CC, detalle y kilos.

### 16.3 Lo que se guarda (la historia)
- `deep_audit`: cada corrida (obra, quién, cuándo, versión de las reglas, indicadores y la
  foto de los CC: estado, kg, piso, ciclo, sector, cubicador, fechas).
- `deep_audit_hallazgo`: cada hallazgo de la corrida, con su validación (pendiente ·
  confirmado · descartado, quién, cuándo, nota).
- Una corrida nueva no borra las anteriores; la pantalla dice qué cambió desde la última
  (hallazgos nuevos, resueltos). **La llave de un hallazgo** entre corridas (30-nov): regla + CC;
  en D2 además el otro CC, en E2 la fecha del cambio, en K1 (sin CC) sector, piso y ciclo, y un
  reclamo (Q1) es su número. El resto del título no cuenta («Open hace 31 días» → «32» es el
  mismo). Lo de una regla que la corrida anterior todavía no tenía (C1 desde la versión 3) no
  es «nuevo». La anterior es la última corrida de la misma obra (su primer job).
- Desde la migración 188 la corrida guarda también sus barras (`items`), para que su Excel salga
  igual desde la pantalla; las corridas de antes sacan la hoja Barras vacía.

### 16.4 Fases
1. ☑ **Motor y primera corrida** (26-nov). `deep_audit.py` (las reglas, sin rutas; lee aSa
   antes de abrir la base), `deep_audit_excel.py` (el Excel de una corrida), migración 186
   (`deep_audit`, `deep_audit_hallazgo`), `scripts/deep_audit_correr.py <job…>` (corre y deja
   el Excel en entrada/deep_audit/; `--probar` no guarda). Excel: Mapa (un CC por celda, color
   por estado, ⚠ con enlace a sus hallazgos, totales por piso) · Hallazgos (filtros y columna
   de validación) · CC · Barras (una fila por barra, con su marca contra el modelo) ·
   Cubicadores (prolijidad). OPERA: 39 CC, 75 hallazgos en la primera prueba.
2. ☑ **La subpestaña** (26-nov), sobre el mismo motor y las mismas tablas: `auditorias/deep_audit.js`
   y las rutas `/deep-audit/…` en chequeos_api.py (obras · corridas de una obra · una corrida ·
   auditar en segundo plano, con la pantalla preguntando hasta que aparece · validar un
   hallazgo · barras de un CC). La ventana del CC tiene dos pestañas, Hallazgos y Barras; la
   historia (fechas) va en su cabecera. ☑ (30-nov) «Qué cambió desde la corrida anterior»
   (Nuevos y Resueltos, §16.3) y «Descargar Excel» (`/deep-audit/corridas/{id}/excel`, el mismo
   `deep_audit_excel.libro` del script, con la validación y la nota de cada hallazgo).
3. **Reglas desde los reclamos (C1)** e **informe de cierre** (PDF) con los hallazgos
   validados. ☑ (30-nov) Informe de cierre: «Informe PDF» (`/deep-audit/corridas/{id}/pdf`,
   `deep_audit_pdf.py`): ficha de la corrida, los hallazgos confirmados por familia (CC ·
   descripción · hallazgo y nota · kg · quién validó) y el resumen por regla. Misma hoja que el
   informe de auditoría (`hoja_pdf.HojaPDF`, que ahora comparten). ☑ C1 muro con mallas y sin
   cabezal (`regla_c1`, versión de reglas 3). Pendiente: las demás C1 candidatas (§16.2).

### 16.5 El estado con palabra, el detalle y reubicar a mano (7-dic)
Usuario, 7-dic, sobre OPERA: un cubicador nuevo nombró «ELEV Z2 P2» cinco CC del subterráneo 1 (la P
era una partición, no un piso) y quedaron en los pisos 1 a 4. «Una opción que yo pudiera marcar con
confirmación y que me dejara arrastrar la teja para reacomodarla… no podemos estar haciendo reglas
para cada caso». Y: «una marca clara que indique cuándo está en producción y cuándo despachada… si
marco encima, un detalle más completo: fecha de despacho, subestados».
- **Estado con palabra en cada ficha**, además del color: Open · En producción · Despachado dd-mm.
  Se ve con cualquier «Color por». La leyenda y los indicadores usan las mismas palabras.
- **Detalle al pasar el mouse** (ficha o fila de la lista de abajo): estado, planta (el subestado de
  aSa, `SchedStatusDescr`), cubicador, kilos, creado, fabricación, despacho (fecha y remitos, o lo
  programado), hallazgos y por revisar, y si está reubicado. Sólo informa: no esconde controles.
- **«Reubicar»** (botón junto a «Color por»): encendido, las fichas se arrastran a la celda de su
  piso y ciclo; también las de «Sin piso o ciclo en el nombre» (no las reposiciones ni el stock).
  Al soltar pide confirmación («¿Mover SU6F…? De P2 · Z2 a S1 · Z2»). La ficha queda con la marca
  «Reubicado»; su ventana dice dónde está, qué dice el nombre, quién la movió y cuándo, con
  «Volver a su lugar». Soltarla donde dice su nombre también la devuelve.
- **Qué se guarda:** `deep_audit_ubicacion` (migración 192): una fila por CC (obra, piso, ciclo,
  quién, cuándo). Es de la obra, no de una corrida: vale para las corridas guardadas (la pantalla,
  el Excel y el informe ubican cada CC por su nombre y lo puesto a mano, `deep_audit.ubicar`) y para
  las siguientes (las reglas O1, K1, D2 y C1 usan el lugar puesto a mano). El nombre en aSa no
  cambia: N1 lo sigue reportando. Los hallazgos de una corrida ya guardada no se recalculan: se
  actualizan con la próxima auditoría. Ruta: `POST /deep-audit/cc/{cc}/ubicacion` (sin piso ni
  ciclo = volver al nombre); sólo quien puede auditar.
- **Un CC borrado en aSa** sale del edificio con la siguiente auditoría (la corrida es la foto de
  ese día; caso SU3T de OPERA). Si el espejo de ArmaHub lo sigue teniendo, lo reporta E3.
- **Un ciclo o un piso que todavía no está** (usuario, 7-dic: «debiera poder soltarlo en cualquier
  parte»): con «Reubicar» aparecen la columna «+ Ciclo» y la fila «+ Piso»; al soltar ahí pregunta
  cuál (P5, S2 · Z6, C2) y la grilla abre esa fila o columna.
- **Las auditorías anteriores** (usuario, 7-dic: «quedarían sin efectos»): si hay CC reubicados
  después de una corrida, la pantalla lo dice («N CC reubicado(s) después de esta auditoría ·
  «Auditar» actualiza los hallazgos»). La corrida vieja no se recalcula ni se borra.

---

## 17. CALUGA: CURSOS (28-nov, hecha)

**Para qué.** Capacitación técnica interna: muchos cursos («toneladas de cursos e información
técnica», usuario 28-nov), cada uno acotado a un objetivo, ordenado en unidades y láminas para
estudiar, con evaluaciones de práctica que se pueden rendir las veces que se quiera (para
estudiar, no para poner nota).

**Quién entra.** Todo el personal interno (cualquier rol menos cliente). Cada uno ve su avance.

### 17.1 Estándar de los cursos (usuario 28-nov; referencia: el curso de BIM)
Todo curso nuevo cumple este estándar. Lo que se puede medir lo exige `tests/test_cursos.py`.

**17.1.1 Principios**
- **Una lista de términos no es un curso.** El documento que deja el usuario (entrada/Cursos) es una
  *estructura*: se completa, se ordena y se explica.
- **Un curso, un objetivo, un público.** Lo que no sirve a ese objetivo va a otro curso (ej.:
  recubrimiento y cubicación van en un curso de cálculo, no en uno de BIM). Si no cabe en ~25
  láminas, son dos cursos.
- **Registro académico.** Impersonal y preciso; sin coloquialismos («nuestra pega», «sonar
  experto»). Los términos de obra se citan como términos, no como tono.
- **Se citan todas las fuentes** (usuario: «no podemos robar conocimiento»). Ver 17.1.5.
- **Lo que no tiene respaldo no se afirma.** Si una afirmación no tiene fuente, se quita o se
  suaviza.
- **Honestidad de producto:** un curso sobre una herramienta propia marca cada función como
  «hoy», «en desarrollo» o «planificado».

**17.1.2 Estructura**
- **Programa:** objetivo (una frase), dirigido a, extensión, unidades con su resumen y 2 o 3
  objetivos con verbo observable (definir, distinguir, explicar, aplicar), bibliografía y autoría.
- **5 a 8 unidades, de 2 a 5 láminas cada una; 20 a 25 láminas; una hora.**
- **Progresión:** fundamentos → conceptos y documentos → herramientas → aplicación → caso.
- **Lámina = una idea**, en este orden fijo: explicación (1 a 3 párrafos) → esquema (si ayuda) →
  términos, tabla o puntos → ejemplo → clave (una frase) → fuentes (las pone la pantalla).

**17.1.3 Redacción**
- Párrafos de hasta 450 caracteres. A lo más 8 términos por lámina, cada definición en una
  línea. Tablas de hasta 12 filas.
- Cada sigla se desarrolla la primera vez; el nombre en inglés va entre paréntesis.
- El ejemplo aplica la idea a una obra o a Armacero; la clave es lo único que hay que recordar.
- No se nombra a clientes ni personas. Los datos internos (reclamos, kilos, obras) solo en
  cursos internos.

**17.1.4 Evaluaciones**
- Una por unidad (5 a 7 preguntas), un **caso aplicado** con su situación (5 a 8) y el **repaso**
  de 15 al azar.
- Mezcla: reconocer (~30 %), comprender (~40 %) y aplicar a una situación (~30 %).
- Cuatro alternativas creíbles y del mismo tema, de largo parejo. Nada de «todas / ninguna de las
  anteriores» ni alternativas absurdas.
- La correcta repartida entre las posiciones (ninguna con más de un tercio) y no la más larga en
  más de un tercio de las preguntas.
- Cada pregunta con su explicación (por qué) y la lámina que conviene repasar.

**17.1.5 Fuentes y licencias**
- Cada lámina lleva sus `fuentes` (ids de la `bibliografia`); la pantalla las muestra al pie. El
  programa trae la bibliografía completa y la autoría («Elaboración: Armacero, a partir de las
  fuentes citadas. Esquemas: elaboración propia.»). El documento base del usuario también se cita.
- Cita: *Autor u organismo. Título. Lugar o editorial, año.* La URL, solo si se verificó. No se
  inventan datos de una cita (año, versión, URL): si no se verifican, se omiten.
- **Se puede:** explicar con palabras propias; citar fragmentos breves con fuente, título y autor
  (Ley 17.336, art. 71 B); dibujar esquemas propios; nombrar marcas para describir un producto.
- **No se puede:** copiar texto, tablas o figuras de normas (ISO, NCh: son pagadas); adaptar
  material con licencia no comercial (Planbim, CC BY-NC) en un curso que se venda; adaptar
  material CC BY-SA (guía de Penn State) sin compartir el resultado con la misma licencia; usar
  logos o capturas de software de terceros; nombrar clientes.

**17.1.6 Ilustraciones (guía)**
- **Cuándo:** cuando la idea es una relación que el texto explica mal: un flujo, una jerarquía,
  una comparación, una progresión, las partes de algo o un ciclo. Nunca para decorar. Del orden de
  un esquema cada dos o tres láminas.
- **Qué forma según la idea:**

  | Idea | Forma | Ejemplo del curso de BIM |
  |---|---|---|
  | Proceso o flujo | Cajas en fila con flechas | Del modelo a la planta |
  | Comparación | Dos paneles con un divisor | CAD frente a BIM; interferencia dura y blanda |
  | Progresión o escala | El mismo objeto repetido, cada vez más completo | Escala LOD |
  | Jerarquía | Árbol | Estructura de un IFC |
  | Ciclo | Nodos numerados en anillo | Gestión de incidencias |
  | Estados | Cajas con lo que permite pasar entre ellas | Estados del CDE |
  | Codificación | Segmentos con su significado | Nomenclatura de archivos |
  | Partes de algo | Dibujo esquemático rotulado | (puentes: estribo, cepa) |

- **Formato:** SVG escrito a mano (vectorial, liviano, versionable), en
  `static/images/cursos/<curso>/<nombre>.svg`, nombre corto en minúsculas. `viewBox` de 760 de
  ancho y 200 a 350 de alto; fondo blanco con un `rect`; `role="img"` y `aria-label`.
- **Texto:** Arial. Títulos de 15 o 16 px en negrita; rótulos de 13 o 14 px; notas de 11,5 a 12 px
  en gris #667085 (nunca menos de 11,5). Rótulos cortos: la explicación va en el texto y en el pie.
  Ningún texto sale de su recuadro.
- **Color con significado, igual en todo el curso:** verde #7EBA27 (lo nuestro, lo aprobado, la
  armadura); azul #104F9E / #1769C2 (el cliente, la información); ámbar #D97706 (advertencia, en
  curso); rojo #DC2626 (error, choque); grises #98A2B3, #D9DDE3, #F3F4F6 (hormigón, lo neutro);
  texto #292D32.
- **Flechas:** un `<path>` por flecha, con su marcador (en un trazo con varias flechas solo la
  última muestra la punta).
- **Cada figura con su pie**, que dice qué muestra en una frase.
- **Formas de barras:** con el render de ArmaHub (`figura_puntos.js`), nunca a ojo cuando la forma
  importa.
- **Esquema basado en otro:** se redibuja con estilo propio y se cita «adaptado de …». No se
  reproducen figuras de normas.
- **Fotos:** propias y con permiso (sin personas reconocibles sin su consentimiento, sin logos de
  clientes) o con una licencia que permita el uso, citada.
- **Capturas de pantalla de ArmaHub** (10-dic, curso 5): WebP (o PNG), a lo más 300 KB, en la misma
  carpeta. Se toman con datos de ejemplo escritos en la pantalla sin guardarlos y con nombres de
  personas, clientes y obras tapados con recuadros grises (el pie lo dice). Ocupan el ancho de la lámina,
  se abren en tamaño completo con un clic y se acreditan «Imagen: captura de pantalla de ArmaHub».
  El test sólo aplica las reglas de SVG a los `.svg`.
- **Imágenes generadas con IA** (ChatGPT u otras): solo para ambientar (portada, contexto). Nunca
  para esquemas con rótulos ni piezas técnicas, porque deforman el texto e inventan piezas. Se
  declaran («Imagen generada con IA»). Sin marcas, logos ni el estilo reconocible de un autor.
  Pedido base: «Ilustración [estilo], [escena], paleta verde #7EBA27 y grises, sin texto, sin
  logos, formato 16:9».
- **Antes de publicar:** hoja con todos los esquemas abierta en Edge sin ventana, revisando
  cortes, superposiciones y flechas.

**17.1.7 Lista antes de publicar un curso**
1. `python tests/test_cursos.py` y `node tests/test_cursos.js` sin fallas.
2. Hoja de esquemas revisada (17.1.6) y capturas de Programa, una lámina, Glosario y el caso
   corregido.
3. Una lectura completa buscando tono coloquial y afirmaciones sin fuente.
4. Si el curso se va a vender: revisar las licencias de cada fuente (17.1.5) y la revisión legal.

### 17.2 Cómo se organiza el contenido
- **Curso**: `objetivo`, `dirigido`, `bibliografia`, `minutos` → **unidades** (`materias`, con
  `resumen` y `objetivos`) → **láminas** (`texto`, `figura` {archivo, pie}, `items`, `tabla`,
  `puntos`, `ejemplo`, `clave`, `ejercicio`, `fuentes`). La `bibliografia` es una lista de {id, corta, cita, url}.
- **Ejercicio de redacción** (opcional, 02-dic): `ejercicio` {consigna, situacion?, modelo, criterios[]}. La
  lámina muestra la consigna, un campo para escribir y «Ver respuesta modelo», que despliega el modelo y los
  criterios para autoevaluarse. Es práctica: lo escrito no se guarda ni se corrige.
  Más las **evaluaciones**.
- **Evaluación por unidad** (5 a 7 preguntas), un **caso aplicado** (con `intro`: la situación) y
  un **repaso** que sortea 15 preguntas de todo el curso cada vez. Pregunta de 4 alternativas, una
  correcta, con `explicacion` y `lamina` (la que conviene repasar).
- **El contenido vive en archivos** (`armahub/contenido_cursos/*.json`, uno por curso), versionados
  en el repo: un curso nuevo es un archivo nuevo, sin migración. El servidor los lee al arrancar y
  los valida (ids únicos, respuesta dentro de las alternativas, láminas citadas que existen,
  esquemas que existen); un curso mal armado no se muestra. Lo del usuario (láminas vistas e
  intentos) va en la base.

### 17.3 La pantalla
- **Catálogo** (al entrar): indicadores (cursos · láminas vistas · evaluaciones rendidas · mejor
  promedio), buscador y la **lista de cursos en su orden**: n.° · curso y resumen · unidades ·
  láminas · minutos · avance (barra) · mejor resultado · «Entrar». La fila entera abre el curso.
- **Curso**: «← Todos los cursos», título, avance y cuatro pestañas. Abre en Programa la primera
  vez y en Contenido (donde se quedó) las siguientes.
  - **Programa**: objetivo, a quién va dirigido, extensión, las unidades con su resumen, sus
    objetivos y su avance (cada una lleva a su primera lámina), la bibliografía y «Comenzar».
  - **Contenido**: a la izquierda el índice (unidades con sus láminas, ✓ las vistas, la actual
    marcada, «3/9» por unidad); a la derecha la lámina, con «Unidad · lámina n de N» y
    «Anterior» / «Siguiente» (también con las flechas del teclado). Una lámina abierta queda vista.
  - **Evaluaciones**: una fila por evaluación (preguntas · intentos · último · mejor · «Practicar»).
    Al practicar: todas las preguntas en una página, en orden al azar (el caso aplicado muestra
    antes su situación); «Revisar» con todas respondidas; el resultado marca cada pregunta (✓ / ✗,
    la correcta, la explicación y «Repasar: Unidad n · lámina») y ofrece «Repetir».
  - **Glosario**: todos los términos del curso en orden alfabético, con buscador; cada uno lleva a
    la lámina donde se explica.

### 17.4 Datos y código
- Contenido: `armahub/contenido_cursos/<curso>.json`; esquemas: `armahub/static/images/cursos/<curso>/`.
  Lógica: `armahub/cursos.py` (carga, validación, quitar respuestas, corregir, avance). Rutas:
  `armahub/cursos_api.py` (`/cursos`, `/cursos/{id}`, `/cursos/{id}/vistas`, `/cursos/{id}/evaluaciones/{ev}`).
- Base (migración 187): `curso_vista` (quién, curso, lámina, cuándo) y `curso_intento` (quién,
  curso, evaluación, versión del curso, correctas, total, respuestas, cuándo).
- Las respuestas correctas nunca viajan a la pantalla antes de rendir: el servidor corrige y
  devuelve el detalle con las explicaciones y la lámina que conviene repasar.
- Pantalla: `templates/tabs/cursos.html` y `static/js/features/cursos/index.js`, con el sistema de
  diseño (`.arm-ds`); caluga en el hub (registry.js).

- **Seguimiento (sólo admin, 30-nov):** bajo la lista de cursos, una tarjeta con una fila por persona y curso
  empezado: láminas vistas de las del curso, evaluaciones rendidas, promedio de mejores y última actividad.
  Ruta `GET /cursos-seguimiento` (`require_admin`); lógica `cursos.seguimiento`. Cualquier usuario interno
  puede hacer los cursos; el avance de los demás sólo lo ve el admin.

### 17.5 Los cursos
- **1. Fundamentos de BIM para hormigón armado** (28-nov). Objetivo: emplear con precisión la
  terminología de un proyecto BIM en que se modelan el hormigón y las armaduras para fabricar
  desde el modelo (motivo: reunión con un cliente de dos puentes, sin requisitos BIM). 9 unidades: Qué es BIM · Requisitos y plan de ejecución · Nivel de desarrollo · El entorno
  común de datos (con las plataformas de uso frecuente y cómo se informa el avance) ·
  IFC y formatos de intercambio · Fabricación digital · El proceso de gestión de la información (ISO 19650-2:
  actividades, roles, designación y movilización, verificación con IDS; reemplazó a «La reunión de inicio») ·
  La revisión del modelo en el CDE (ciclo de versiones y observaciones, comparación, BCF, revisión formal,
  quién aloja el CDE y licencias/BYOS) · Revisión por etapas (paquetes y liberaciones, qué se revisa en cada
  etapa, alternativas sin CDE comercial, acuerdos del flujo). Las unidades 8 y 9 se agregaron el 30-nov.
  35 láminas, 12 esquemas, 69 preguntas (9 evaluaciones por unidad y un caso aplicado) y el repaso de 15. La lámina «Fabricación
  digital» abre la unidad 6: es una línea estratégica para Armacero (programa_maestro §E).
  Reemplaza al primer intento («Puentes y BIM», glosario de 52 láminas, en el historial de git).
  **Hecho (encargo del usuario 30-nov):** unidades 8 y 9 sobre el flujo de revisión en el CDE, con
  alternativas para cuando no se cuenta con Autodesk Docs.
- **2. Análisis de causa raíz de reclamos** (02-dic, curso interno). Objetivo: redactar el análisis de
  un reclamo en ArmaHub (descripción, causa, explicación y acciones) de forma verificable y coherente con
  la matriz Ishikawa del área. 6 unidades: Fundamentos (síntoma/causa directa/raíz; tipos de acción de
  ArmaHub frente a ISO 9000/9001; correctiva o preventiva se decide por el origen, no por el alcance) · Describir el hecho y decidir si aplica · Ishikawa con la matriz del
  área · 5 Por Qué, el método de respaldo · Redactar la explicación y las acciones · La pantalla del reclamo
  y su recorrido. 19 láminas, 6 esquemas, 5 ejercicios de redacción, 41 preguntas + caso aplicado (7) +
  repaso. 03-dic, desde el QUA-013 de Gerdau (2000): tres preguntas sobre el estándar (3.4), verificar la
  eficacia (5.4), falla crónica frente a nueva (3.2) y nota de vocabulario «prevención» = correctiva (1.4). Errores típicos tomados de reclamos reales de 2026, sin datos de la obra. Sin Pareto (los años
  anteriores no están validados).
- **3. Cubicación de enfierradura** (03-dic, interno). Curso de cubicar, desde
  `entrada/Cursos/20240812 - Capacitación Cubicaciones.pptx` (y el programa de talleres) más lo que la
  presentación no traía. 7 unidades: Hormigón armado y acero de refuerzo · Normas y set de planos · Lectura
  de planos (planta de cielo, elevación, corte, cotas y niveles, etiqueta) · Especificaciones técnicas
  (recubrimientos, ganchos H/K/D, empalmes y largo comercial de 12 m) · Organizar la cubicación (sección,
  ciclos, elementos, usos) · Cantidad, largo y kilos (n = ⌈L/s⌉ + 1; 0,00617·Ø²) · Del plano al sistema
  (catálogo, marcaje por ciclo, autocontrol). 20 láminas, 8 esquemas, 6 ejercicios, 41 preguntas + caso
  (zapata aislada, 7) + repaso. Usos de barras: los del procedimiento, no los de la presentación.
  **Por confirmar con el área:** redondeo de L/s hacia arriba (M.H.A. y D.M. confirmados 03-dic); la tabla de
  empalmes y los recubrimientos son de un proyecto de ejemplo (así se dice en el curso).
  **Errores de la presentación 2024 (no pasaron al curso; corregir si se vuelve a usar):** cuantía definida
  al revés (es As/Ac) y «cuantía baja» con la falla mal descrita; descripción de NCh 1156 copiada de NCh 353
  y año 2018 (la parte 1 hallada es de 1999); NCh 430 citada «Of2007» (es 2008); NCh 353 citada como
  «Cubicación… 2018» (hallada «Medición en obras de edificación», Of2000; no se usó); «consecuencias penales»
  y «fraguado dos horas» sin fuente (omitidos); «baja resistencia a la compresión por esbeltez» del acero (es
  pandeo); «nervios longitudinales y estrías» (barras con resaltes); erratas «hornamentales», «formativos».
  Talleres: la lámina 3 nombra personas (no se usó).
- **4. Procedimiento de cubicaciones (PR-CUB4-01)** (03-dic, interno). Enseña PR-CUB4-01 Rev. 1.1 (2025)
  **tal como está**; fuente: `entrada/Cursos/PR-CUB4-01 - Procedimiento de Cubicaciones - 2025.docx`.
  6 unidades: El procedimiento y su recorrido · Antes de cubicar (requisitos, antecedentes, protocolo,
  check list y reunión de inicio) · Ordenar la obra (sección constructiva, nombre del CC, ciclos y su
  cambio, usos de barras) · Ingresar la cubicación (aSa, RDI en BShark, marcaje, revisión de lo ingresado) ·
  Programa, plazos y entregas · Sistema de gestión. 21 láminas, 5 esquemas, 2 ejercicios, 42 preguntas +
  caso aplicado (6) + repaso. Única corrección ya aplicada: Cubicad → A Detailer (dicho por el usuario).
  **Pendiente: barrer estas observaciones** (revisión entregada al usuario el 03-dic; corregir primero el
  procedimiento —Rev. 1.2— y después el curso):
  1. No hay verificación antes de liberar (autocontrol con lista o revisión por otra persona): la cubicación
     «termina» al subir el CC. Es la causa raíz más repetida en reclamos 2026. ISO 9001 §8.6.
  2. Responsabilidad = «el departamento»: faltan roles (cubicador, Jefe de Servicio, USC, revisor). ISO 9001 §5.3.
  3. Sección RCA desactualizada: pide inmediatas, correctivas **y** preventivas siempre (en un reclamo casi
     siempre es correctiva); 6M genéricas en vez de la matriz del área; formato Excel (Anexo 5) en vez de
     ArmaHub; plazo de 24 h que no se cumple en la práctica; el ejemplo del Anexo 5 trae el nombre de una
     persona y se contradice («NO APLICA» y la acción «se informa a USC que el reclamo aplica»).
  4. No menciona ArmaHub, ArmaScanner ni el revisor de elementos; Cubicad ya no se usa (A Detailer).
  5. Control de versiones de planos débil: no exige registrar con qué revisión se cubicó cada CC.
  6. Sin indicadores (cumplimiento del programa, reclamos por tonelada, kilos con error). ISO 9001 §9.1.
  7. Barras especiales: «gestionar la creación» sin decir quién ni cómo.
  8. Competencias: «básico/avanzado» sin inducción ni habilitación del cubicador nuevo.
  9. Forma: definición de viga «perpendicular al plano horizontal» (es al revés); estribo y estribo de
     confinamiento con el mismo texto; gancho sísmico cortado; el protocolo se cita como «Anexo N°2» (es el 3);
     recuadro de remate superior titulado «Encuentro en T – Tipo 4»; normas sin título ni año ni para qué;
     erratas («BShar», «TRBAJO», «LOSASLOSAS», «plano de plante»); los usos de barras del procedimiento
     (PI/PS, Mi/Ms) no coinciden con los de la presentación de capacitación (Fi/Fs/F'i/F's).
  10. Equipamiento y mobiliario no es parte del proceso: anexo o fuera.
  11. Check list ítem 15 (empalme con cambio de diámetro = el del menor): revisar contra ACI 318, que para
      traslapos en tracción de distinto diámetro toma el mayor entre el desarrollo de la barra mayor y el
      traslapo de la menor; confirmar con Ingeniería antes de enseñarlo.
- **5. Reclamos en ArmaHub: cómo registrarlos** (10-dic, interno; para incorporar a la USC). Objetivo:
  registrar un reclamo completo y bien clasificado. 5 unidades: La pantalla (dónde está; ¿cliente o
  interno?) · Registrar un reclamo de cliente (formulario, datos mínimos qué/dónde/
  cuándo/cuánto, mal y bien registrado con ejercicio, categoría y «Detectado por», errores frecuentes de
  2026) · Registrar un reclamo interno (formulario, casos dudosos) · La ficha (antecedentes; análisis, que
  hace el responsable y remite al curso 2) · Del registro al cierre (estados, revisión, validación, lista).
  15 láminas, 8 capturas de pantalla y 2 esquemas, 1 ejercicio, 28 preguntas + caso «un correo del
  cliente» (5) + repaso de 12. Las preguntas apuntan a reclamos mal ingresados y a cliente/interno.
  Sin Presentaciones (son de los cubicadores) ni Seguimiento de acciones. Sólo se definen Error, Faltante
  y Atraso; las otras cinco categorías «se consultan a Calidad».
  **Regla cliente/interno (usuario 10-dic):** es reclamo de cliente si le generamos un problema a la obra
  (la obra lo detectó, o hubo que gestionar algo de urgencia por él). Lo que detectamos nosotros y
  corregimos sin afectar a la obra es interno, aunque ya esté despachado (p. ej., el cubicador halla un
  error en un CC despachado): es lo que se busca fomentar. No se enseña como «sólo si el cliente lo
  reclama». Un error detenido que atrasa el despacho y la obra reclama el atraso = interno + de cliente.
- No hay más cursos definidos: los que se agreguen los pide el usuario.

### 17.6 Cómo se agrega un curso
1. Leer §17.1. Un archivo `armahub/contenido_cursos/<id>.json` con el formato de §17.2 (copiar el
   de bim_hormigon_armado.json) y sus esquemas en `armahub/static/images/cursos/<id>/`.
2. `python tests/test_cursos.py`: si el curso está mal armado o no cumple el estándar (sin
   objetivo, láminas sin explicación, correcta adivinable…), lo dice.
3. Publicar. Sin migración.

---

## 18. CALUGA: PROGRAMA C&D (2-dic, versión 1 publicada)

**Para qué.** Reemplazar la planilla «Pedidos programados ASA Studio» de Planificación (key user:
José Acacio). Hoy pega el reporte de aSa, copia los kilos a la hoja de capacidad y la rehace entera
cada vez que alguien cambia un pedido ya programado. ArmaHub ya tiene esos datos: `asa_pedidos`
(fecha de fabricación de getScheduling, estado «Confirmed») × `asa_consumo` (kilos de C&D por
diámetro), refrescados por el reloj en cada turno (06/11/14/20). **Medido 2-dic: los kilos del 14,
15 y 16-dic calzan al kilo con la planilla.** Principio: el trabajo manual se va, el control no:
nada cambia en el programa sin que Planificación lo vea en la bandeja de Cambios.

**Quién entra.** admin, admin_calidad y el área **Planificación** (registry.js `areas` +
`programa_cyd.AREAS`; el servidor niega con 403). Revisión general de accesos: §8.14 fila L.

**Grupos.** En el programa, 8, 10, 12 y 16 mm por separado (fino) y el grueso (18 mm y más) en
uno, como la planilla. La capacidad de la planta llega en 7 grupos (§18.5) y su grueso se suma. Programado = «Confirmed»; «Scheduled» se muestra aparte
como sin confirmar; anulados fuera.

### 18.1 Menú
Programa · Cambios · Pedidos · Capacidad · Reportes (subpestañas, como Material disponible).

### 18.2 Programa (el tablero, rehecho 3-dic con el formato de Planificación)
Igual que la hoja «Programado» de la planilla de José, con el grueso abierto. Un día por fila
(columna del día fija al desplazar) y tres bloques en kg:
1. **Capacidad producción C&D**: 8 · 10 · 12 · 16 · 18 · 22-25 · 28-32 (de la pestaña Capacidad).
   Día vacío o incompleto = «Sin capacidad».
2. **Programado en aSa**: los mismos 7 grupos, de los CC `Confirmed` con esa fecha de fabricación.
3. **Resumen por fino y grueso**: programado · capacidad restante (verde si sobra, rojo si falta)
   · % programado (verde, ámbar desde la alerta, rojo sobre 100 %).
Más la columna de cambios por revisar del día. Indicadores arriba (ocupación de los próximos 10
días hábiles, días sobre capacidad, primer día con espacio, cambios por revisar); «↻ Traer de aSa».

**Periodo y orden (usuario, 3-dic; igual en Capacidad):** lo más nuevo arriba. Al entrar, «Hoy» =
6 semanas completas de lunes a domingo (2 atrás, la en curso y 3 adelante: no se corta a fin de mes,
cuando más se programa hacia adelante), con la fila de hoy marcada y centrada. Los días futuros vacíos
del final no se muestran. Cada semana abre con su fila («Semana 49 · 30-nov al 06-dic», línea gruesa
arriba) con capacidad y programado en t y el resumen por fino y grueso; fondo alterno entre semanas. «‹ mes ›» muestra meses enteros (desde
«Hoy», ‹ abre el mes en curso y › el siguiente). Clic en el día → los CC que lo llenan por los 7 grupos
y los sin confirmar; «← Todo el programa» vuelve. El Excel sale con las mismas columnas.

**Siguiente (por construir):** programar desde aquí con un panel lateral de CC por programar
(`Scheduled` con fecha de despacho): elegir un CC, asignarlo a un día, ver cómo queda la
capacidad y pasar lo que no cabe al día siguiente por fino y grueso (o proponer el primer día
donde cabe entero); José replica el programa en aSa y ArmaHub reconoce los CC al leerlos
`Confirmed`.

### 18.3 Cambios (el control)
En cada carga (reloj o botón) se toma una FOTO de los CC confirmados desde ayer (fecha y kg por
grupo, `cyd_foto`) y se compara con la anterior (`programa_cyd_cambios.comparar`): **Nuevo**,
**Fecha**, **Kilos** (tolerancia 1 kg), **Fecha y kilos**, **Fuera del programa** (se desprogramó
o se anuló). La primera corrida sólo toma la foto. Cada cambio queda «Por revisar» hasta que
Planificación lo **Acepta** (uno o varios) o lo marca **Revisar** con nota obligatoria. Muestra
antes/después, el cubicador (aSa no informa quién editó, §14) y «Día sobre capacidad» si el día
afectado quedó sobre el 100 %. Filtros: estado y tipo.

### 18.4 Pedidos
«Buscar fecha»: cliente u obra, fecha del correo, fecha solicitada, kg por grupo → los 5 primeros
días (desde la solicitada o mañana, hasta dos meses) donde el pedido cabe entero, con los días
hábiles desde el correo; «Registrar» lo guarda (`cyd_pedidos`). El registro reemplaza la hoja
«+ 10 días»: los días hábiles (correo → programada, sin feriados) se calculan solos y los de más de
10 quedan marcados; filtro «Más de 10 días hábiles». El historial de la planilla se trae con
`scripts/importar_planilla_programa_cyd.py --aplicar` (origen 'excel', no se puede quitar).

### 18.5 Capacidad (rehecha 2-dic tras la reunión con Planificación)
**La capacidad es un dato de la planta, día por día.** La planta manda, para cada día, las
toneladas por diámetro en 7 grupos: 8, 10, 12, 16, 18, 22-25 y 28-32 (el 32 y el 36 van en 28-32
por ahora; puede que después se abran). Planificación las escribe o las pega y **valida cada
día**. Sin plantilla de día hábil/sábado/reducido; el margen de seguridad vendrá después, en
toneladas (usuario: «es medio al ojo»). Tabla `cyd_capacidad` (mig 190, kg; la pantalla en t).

- **Días hacia abajo** (escala sin fin, los 7 diámetros fijos en pantalla), con una línea por
  semana con sus totales. Columnas: día · 8 · 10 · 12 · 16 · 18 · 22-25 · 28-32 · fino · grueso ·
  total · validada. Indicadores: validada hasta (racha desde hoy) · días sin validar · capacidad
  del periodo.
- **Celdas:** toneladas con un decimal, como la planta; se guarda al salir de la celda; Enter baja
  al día siguiente. Un día nuevo aparece vacío.
- **Pegar desde Excel** (`pegar.js`, prueba `tests/test_programa_cyd_pegar.js`): se copia del Excel
  de la planta el bloque de días con los días a lo ancho (fila de fechas «01-dic», total, fino,
  4 finos, grueso, 3 gruesos) y ArmaHub lo da vuelta. También acepta sólo las 7 filas de
  diámetros y el bloque con los días hacia abajo. El año de «01-dic» es el más cercano a hoy.
  **Cada columna va al día de su fecha** y antes de grabar se ve una vista previa día por día:
  Nuevo · Reemplaza · Sin cambios · Validado: no se toca.
- **Validar = un ticket que cierra el día** (usuario 2-dic): botón «Validar» (queda quién y
  cuándo) y «Validar todo» (los días completos que se ven). Sólo se valida un día con los 7
  grupos escritos (0 cuenta, vacío no). Un día validado queda de sólo lectura y el pegado no lo
  pisa. **Futuro:** «Reabrir» lo abre a propósito (audit_log). **Hoy y anterior:** es historia
  del programa; sólo administración lo reabre (bloqueo duro). Filtro «Sólo sin validar»;
  periodo y orden como en el Programa (§18.2): «Hoy» o «‹ mes ›», lo más nuevo arriba.
- **Domingos y feriados en rojo** (feriado con etiqueta), editables: se trabaja muchas veces de
  corrido con varios turnos.
- **«? Cómo se llena»**: la explicación para el usuario, plegada.
- **En el Programa:** se compara con lo programado sumando el grueso. Un día vacío o incompleto
  = «Sin capacidad» (no recibe pedidos); uno completo sin validar = «Sin validar».

### 18.6 Reportes
Periodo: próximas 4 semanas, últimas 4, últimos 3 meses. Ocupación por semana (barras apiladas
fino verde / grueso azul contra la capacidad en línea gris) · cambios por obra y por cubicador
(ranking) · pedidos registrados por mes y los de más de 10 días · resumen semanal ·
«Descargar Excel» con el programa día a día (como la hoja «Programado»).

### 18.7 Fuera de esta versión
- **Fabricado real (hoja «ASA fabricado»).** Verificado 2-dic: con la llave de ArmaHub, aSa no
  entrega fabricación diaria (los nombres de servicio desconocidos responden 401, igual que los que
  no tenemos permitidos). Sólo hay despachos (`getShippingTickets`, kg por guía) y el estado
  Processed del CC sin fecha. Para «programado vs fabricado» hay que pedir a aSa el servicio de
  producción (o seguir pegando ese reporte).
- **Aviso por correo al cubicador** cuando un cambio se marca «Revisar»: **propuesto**, no
  construido; espera que los correos de armahub.cl pasen el filtro (§8.14 D).
- **Cerrar semana** (congelar el programa y medir los cambios contra esa foto): propuesto.

### 18.8 Abierto con Planificación
Reunión hecha el 2-dic: capacidad diaria de la planta con validación (§18.5); grueso de la
capacidad en 18 / 22-25 / 28-32; margen después, en toneladas. Siguiente: la pestaña de trabajo
(capacidad contra lo programado y elegir el CC a programar), por diseñar con el usuario. Quedan:
1. Cambios de fecha y CC nuevos: si los hace él mismo al programar en aSa, ¿los quiere en la
   bandeja o sólo los de kilos y los que salen del programa?
2. «+ 10 días»: ¿se cuenta del correo a la fecha programada, o de la solicitada a la programada?
3. ¿Un pedido puede repartirse en varios días al buscar fecha, o siempre entero?
4. ¿Programado vs fabricado le sirve? (los datos de fabricación se verifican con el catálogo de
   endpoints de aSa que tiene el usuario).
5. ¿Quién más debe ver la caluga (Producción, Logística, USC)?
6. **La fecha de despacho de aSa (`ProjShipDate`) ¿es la fecha que pidió el cliente?** aSa trae
   además `RequestedDate` (solicitada) y `PromisedDeliveryDate` (comprometida). La fecha de
   fabricación debe quedar como máximo 2 días antes del despacho para cumplir la entrega.

**Reglas de datos confirmadas por Planificación (3-dic):**
- **Por programar** = CC en estado `Scheduled` con fecha de despacho asignada.
- **Programado** (ocupa capacidad) = CC en estado `Confirmed` con fecha de fabricación; esa fecha
  la pone José al programar.
- **Exceso:** cuando un CC no cabe, lo que sobra pasa al día siguiente **por fino y por grueso**
  (no diámetro a diámetro); si la diferencia es mucha, José lo programa entero en otro día con
  espacio. Se sigue su lógica; el detalle por diámetro se mantiene a la vista.
- Medido 3-dic: `Scheduled`+`Open` con despacho = 88 CC, algunos desde 2021 (hay que acotar a
  los vigentes); `Scheduled`+`Processed` = 331 (según el usuario, los que se van fabricando: la
  fecha real de producción no es exacta, a veces adelantan o atrasan ítems). En los `Confirmed` del último mes,
  fabricación → despacho: 2 días en 253 CC, 3-6 días en 273, 1 día en 26.
- Contexto a futuro (usuario, 3-dic; «tercera o cuarta derivada», no ahora): capacidad real por
  máquina y ayuda para distribuir los ítems entre máquinas.

**Código.** `programa_cyd.py` (programa y día), `programa_cyd_capacidad.py` (la tabla de la planta),
`programa_cyd_cambios.py` (foto y
bandeja; el reloj llama `revisar_en_reloj`), `programa_cyd_pedidos.py`, `programa_cyd_reportes.py`
(gráficos y Excel), `programa_cyd_api.py` (rutas `/programa-cyd/*`), mig 189 y 190 (`cyd_*`),
`features/programa_cyd/*.js`, `tabs/programa_cyd.html`. Pruebas: `python tests/test_programa_cyd.py`
y `node tests/test_programa_cyd_pegar.js`.

## 19. CALUGA: PROYECTOS (diseño 3-dic, por construir después de Obras)

> [Usuario 3-dic: «Proyecto es para el servicio de detallamiento, BIM o donde creamos planos por los que
> cobramos»; «quiero que vea todo esto en mi plataforma, ya que no todos los involucrados tienen las
> licencias requeridas»; «vamos con la VÍA del IFC e integración con Revit». Primer caso: Belfi, puentes
> Palena y Rosselot.] Distinta de Obras (§5): una obra es suministro; un proyecto puede apuntar a una.

**Qué es.** Un CDE simplificado (ISO 19650): el modelo de hormigón y fierros que hace Armacero, sus
versiones, sus documentos y un punchlist de incidencias que el cliente y el equipo ven en el navegador,
sin licencias de Autodesk.

**Por qué IFC y no APS (Autodesk Platform Services).** APS abre el RVT directo pero es de pago para uso
comercial (cada conversión consume Flex tokens) y ata el producto a Autodesk. IFC (ISO 16739) conserva la
geometría y los parámetros de cada barra (diámetro, largo, calidad, forma, marca, partición, código de
figura, si la exportación los incluye); lo único que se pierde es la edición paramétrica, que el visor no
necesita.

**Piezas.**
- **Complemento de Revit** (parte de ArmaScanner para Revit: misma sesión y licencia): «Publicar en
  ArmaHub» exporta a IFC con una configuración fija (IFC4, parámetros de armadura y propios) y sube una
  versión nueva al proyecto con su código de revisión; panel «Incidencias»: la lista del proyecto y, con
  un clic, la barra en el modelo (por el IfcGUID que el IFC conserva).
- **Visor** That Open Engine (MIT) dentro de ArmaHub; el IFC se convierte una vez a un formato liviano
  para cargar rápido. Archivos en R2.
- **Incidencias en BCF** (buildingSMART): vista (cámara y elementos), captura, responsable, estado,
  comentarios. Se exportan a .bcf para cualquier programa.

**Pantallas (propuesta).**
1. *Proyectos* — KPIs (activos, incidencias abiertas, versiones del mes) · filtro de texto · tabla
   (proyecto, cliente, servicio, última versión, incidencias abiertas, «Abrir») · «Nuevo proyecto».
2. *Ficha* — encabezado (nombre, cliente, servicio, obra vinculada) → pestañas Modelo · Incidencias ·
   Documentos · Equipo.
   - Modelo: visor en la tarjeta, versión en botones (P01, P02…), propiedades del elemento elegido al
     costado, «Nueva incidencia» (toma la vista y lo seleccionado).
   - Incidencias: tabla (n°, título, estado en etiqueta, responsable, fecha, versión), filtro por estado
     con botones, abrir = volver a su vista en el modelo, comentarios, «Exportar BCF».
   - Documentos: versiones del modelo y planos con estado ISO 19650 (en trabajo · compartido · publicado
     · archivado).
   - Equipo: quién entra al proyecto (internos y, después, externos).

**Decisiones (usuario 3-dic).** Revit 2027 (el modelador se pasa a esa versión). Fase 1 sólo usuarios internos; externos con el acceso por proyecto. El complemento vive en ArmaScanner para Revit; ese código lo hizo otra persona: el usuario lo trae después y se ajusta a esta pieza. Estados de una incidencia: Abierta → En curso → Resuelta (la marca el modelador) → Cerrada (la cierra quien la levantó; con el cliente, el cierre es su validación). Modelo de prueba: un puente, en `entrada/proyectos/` (no se publica).

**Riesgos a medir con el primer modelo:** tiempo de exportación IFC de un puente completo y fluidez del
visor con toda la enfierradura. **Seguridad:** externos sólo cuando exista el acceso por proyecto
(hoy brecha, `docs/seguridad/arquitectura.md`).

---

*Fin del documento. Actualizar al cerrar cada caluga o al cambiar flujos, permisos o decisiones de diseño.*
