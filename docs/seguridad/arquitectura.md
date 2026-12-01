# ArmaHub — Arquitectura y flujo de datos (carpeta de seguridad)

*Preparado para revisión con Informática. Actualizado: 2026-12-01 (versión anterior: 2026-08-06).*

## Diagrama (texto)

```
Usuario (navegador, HTTPS/TLS 1.2+)          ArmaScanner (escritorio, HTTPS)
   │  www.armahub.cl (DNS en Cloudflare)          │  licencia por usuario emitida por ArmaHub
   ▼                                              ▼
Render.com (servicio web, EE.UU.)
   FastAPI (Python) — armahub.main:app
   │  ├── Autenticación: correo + contraseña → sesión JWT (HS256, 8 h, renovación silenciosa)
   │  ├── Autorización por rol (admin / admin_calidad / jefe_servicio / miembro / cliente / …)
   │  └── Bitácora de auditoría (tabla audit_log: quién, qué, cuándo)
   │
   ├──► Supabase (PostgreSQL gestionado) — datos de negocio y usuarios
   │       cifrado en reposo (AES-256) y en tránsito (TLS); RLS activo en todas las tablas
   ├──► Cloudflare R2 — imágenes y archivos adjuntos (cifrado en reposo, credenciales S3)
   ├──► Resend — correo transaccional desde notificaciones@armahub.cl (SPF, DKIM, DMARC)
   ├──► aSa (sistema de producción de Armacero) — lectura programada por API REST
   └──► Anthropic — asistente de IA (consultas del usuario; la credencial vive sólo en el servidor)
```

No hay otros flujos de salida. No se usan trackers ni analítica de terceros.

## Integraciones

| Sistema | Tipo | Sentido | Cómo |
|---|---|---|---|
| A Detailer (complemento propio para GStarCAD) | archivo | entrada | CSV del despiece de armaduras que ArmaHub importa y valida |
| aSa (sistema de producción de Armacero) | API REST + archivo | bidireccional | lectura programada por API, dentro del límite de consultas del proveedor; escritura vía planillas Excel en el formato de importación de aSa |
| ArmaScanner (aplicación de escritorio propia sobre GStarCAD) | API REST | bidireccional | lee planos de losas (origen SCAD y Revit); licencia por usuario con vencimiento emitida por ArmaHub; sincroniza obras |
| ArmaScanner para Revit (en desarrollo) | API REST | entrada | lee las armaduras del modelo Revit y las carga en ArmaHub sin pasar por planos |
| Anthropic | API REST | salida | asistente de IA de ArmaHub y de ArmaScanner; las consultas no se usan para entrenar modelos (términos comerciales) |
| Cloudflare R2 / Resend | API REST | salida | archivos y correo; credenciales sólo en el servidor |

## Autenticación y acceso
- Login con correo y contraseña. Hash de contraseñas: PBKDF2-SHA256 (passlib).
- Las contraseñas viajan siempre en el cuerpo de la petición, nunca en la URL (1-dic-2026).
- Contraseña mínima de 8 caracteres en altas, cambios y reseteos (NIST 800-63B).
- Sesión JWT HS256 firmada con secreto de entorno (la app NO arranca sin él), expiración 8 horas.
- El rol se lee de la base, no del token: un cambio de rol vale al instante, y un usuario
  desactivado o eliminado pierde la sesión en el acto (1-dic-2026).
- Registro público DESHABILITADO: las cuentas las crea únicamente un administrador.
- Límite de intentos de login: 5 por IP por minuto.
- Rol cliente: lista cerrada de rutas permitidas; cualquier otra responde 403.

## Protecciones aplicadas
- Cabeceras de seguridad: X-Content-Type-Options, X-Frame-Options DENY, Referrer-Policy, HSTS.
- /health sin detalles internos; errores 500 con mensaje genérico (detalle sólo en registros).
- SQL 100 % parametrizado (psycopg); campos dinámicos validados contra listas cerradas.
- Supabase: Row-Level Security activo en las 76 tablas, sin políticas para los roles públicos de
  la API REST de Supabase; cada arranque vuelve a cerrar cualquier tabla nueva.
- Secretos sólo en variables de entorno de Render (nada en el repositorio ni en el navegador).
- Calidad de código: pruebas automáticas y medidor de complejidad que bloquea la publicación si
  el código empeora (hoy 0 funciones sobre el límite).

## Datos personales tratados
Ver `datos_personales.md`. Resumen: nombre, apellido, correo y rol de usuarios internos; datos
de contacto de constructoras y calculistas; bitácora de acciones; avance y notas de cursos.
No se tratan datos sensibles ni de menores. Los datos de obras (nombre de obra, empresa,
barras y datos de planos) son información comercial de empresas, no datos personales.

## Subprocesadores
| Servicio | Rol | Ubicación | Certificaciones publicadas |
|---|---|---|---|
| Render.com | hosting de la aplicación | EE.UU. | SOC 2 Type II |
| Supabase | base de datos PostgreSQL | EE.UU. | SOC 2 Type II, DPA disponible |
| Cloudflare (R2 y DNS) | archivos y dominio | red global | ISO 27001, SOC 2, DPA disponible |
| Resend | correo | EE.UU. | DPA disponible |
| Anthropic | asistente de IA | EE.UU. | SOC 2 Type II, DPA incluido en términos comerciales |
| GitHub | repositorio de código (privado) | EE.UU. | SOC 2, ISO 27001 |

## Respaldo y continuidad
- Código fuente en GitHub (repositorio privado) con historial completo.
- Migraciones de base de datos idempotentes y versionadas: el esquema se reconstruye desde cero.
- Respaldos de base de datos: según el plan de Supabase (confirmar plan y retención; ver I.2).

## Brechas conocidas y plan
| Brecha | Plan |
|---|---|
| Doble factor (MFA) en cuentas de proveedores y de administración | activar MFA en GitHub, Render, Supabase, Cloudflare y NIC; MFA en ArmaHub para administradores |
| Respaldos con restauración probada | confirmar plan con respaldos diarios y probar una restauración |
| Monitoreo y procedimiento ante incidentes | alerta de caída y de errores (UptimeRobot, Sentry) y procedimiento de una página |
| Versiones de librerías fijadas y revisión de vulnerabilidades | fijar versiones y revisarlas con pip-audit |
| Política de contenido (CSP) | definir y aplicar tras probar todas las pantallas |
| Acceso por obra para usuarios externos | completar antes de abrir el portal a clientes |
| Ley 21.719 | registro en `docs/compliance/ley21719.md` (tarea C.5) |
