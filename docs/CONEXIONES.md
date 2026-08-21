# Conexiones necesarias para el pipeline de Jazmin Bautista

Comparte este archivo al abrir un chat nuevo de Cowork (en cualquier cuenta) para que Claude sepa exactamente qué conexiones pedir/verificar antes de trabajar en el pipeline de COMMAND_CENTER. Ninguna de estas conexiones viaja sola entre cuentas de Cowork — hay que rehacerlas cada vez que se usa una cuenta nueva.

## 1. Carpeta conectada (archivos locales)

- **Qué**: la carpeta `~/Downloads` (o donde Alejandra prefiera) conectada a Cowork, para que Claude pueda leer/escribir archivos directamente.
- **Cómo se pide**: Claude usa `mcp__cowork__request_cowork_directory` si no la tiene ya.

## 2. Conector de Google Drive

- **Para qué**: revisar las 2 carpetas raíz de contenido (Instagram/TikTok y YouTube) — Paso 1 de la skill `inversiones-pipeline-post`.
- **Cuenta a usar**: la cuenta de Google con acceso a esas carpetas de Drive (confirma con Alejandra cuál es — normalmente `alejandraarango@finanzasparamislatinos.com` o `info@finanzasparamislatinos.com`).
- **Cómo se pide**: si no está conectado, buscar el conector en el registro de MCP (`mcp__mcp-registry__search_mcp_registry` con ["google drive"]) y sugerirlo.

## 3. Conector de Gmail

- **Para qué**: revisar notificaciones de fallas de cron (Render manda alertas de "Cron job failure" por correo), y otras comunicaciones del pipeline.
- **Cuenta a usar**: `alejandraarango@finanzasparamislatinos.com`. Ojo: las alertas de Render de `jazmin-youtube-cron` han llegado también a la bandeja de `info@finanzasparamislatinos.com` — si el conector de Gmail está en la cuenta equivocada, puede que no aparezcan; pídele a Alejandra que las reenvíe o revise la otra bandeja directamente si una búsqueda no encuentra nada.

## 4. Extensión de Claude en Chrome ("Claude in Chrome")

- **Para qué**: Facebook (Paso 2.5), YouTube Community (Paso 2.6), YouTube Studio (revisar/editar videos), y Google Cloud Console (rotar credenciales OAuth si hace falta).
- **Requisito**: la extensión debe estar instalada y conectada en el navegador Chrome real de Alejandra (no un perfil nuevo vacío) — Claude opera en un grupo de pestañas aislado dentro de ese mismo navegador, pero necesita que las sesiones ya estén iniciadas ahí.
- **Cuentas que deben estar logueadas en ese Chrome, según la tarea**:
  - **jazfireflyy830@gmail.com** — única cuenta con acceso al canal de YouTube de Jazmin (Studio, videos, etc.).
  - La cuenta de Facebook de Jazmin (perfil `jazmin.bautista.12382`) — para Content Library.
  - La cuenta de Google con acceso al proyecto `jazmin-command-center` en Google Cloud Console (la que administra las credenciales OAuth) — confirma cuál es con Alejandra.
- **Cómo se verifica**: `mcp__claude-in-chrome__list_connected_browsers` — si devuelve `[]`, la extensión no está conectada y Alejandra debe reconectarla desde el ícono de la extensión en Chrome.

## 5. GitHub

- **Repo**: `github.com/alejandraarango-ctrl/COMMAND_CENTER` (público — cualquier sesión de Claude puede leerlo sin login).
- **Para editar/subir cambios**: se necesita sesión iniciada en github.com con la cuenta `alejandraarango-ctrl` (o la que tenga permiso de escritura). `git push` desde terminal está roto en la Mac de Alejandra (falta un Personal Access Token) — el atajo documentado es subir archivos por la interfaz web de GitHub (ver `docs/RUNBOOK.md`, sección 6.1, dentro del propio repo).

## 6. Render

- **Qué**: dashboard en `dashboard.render.com`, proyecto "Inversiones para L...", servicios `jazmin-instagram-cron`, `jazmin-tiktok-cron`, `jazmin-youtube-cron`, `jazmin-facebook-cron`.
- **Acceso**: sesión iniciada en Render con la cuenta correspondiente — pídele a Alejandra que confirme cuál usa.
- **Importante**: las Environment Variables de cada servicio en Render son independientes del `.env` local en la Mac — si se rota una credencial, hay que actualizarla en ambos lugares (ver `docs/RUNBOOK.md`, sección 6).

## 7. Supabase

- **Proyecto**: `bnisfnwrpsjtgoatcpoe`, en `supabase.com/dashboard`.
- **Para qué**: revisar/crear tablas (por ejemplo `youtube_local_transcripts`), correr SQL directo si hace falta.
- **Acceso**: sesión iniciada en Supabase con la cuenta correspondiente.

## 8. Buffer

- **Para qué**: aprobar/programar los borradores de Instagram y TikTok que genera el pipeline.
- **Acceso**: sesión iniciada en `buffer.com` con la cuenta de Jazmin/Alejandra.

## 9. Terminal / acceso local a la Mac de Alejandra

- El código vive en `~/COMMAND_CENTER` en la Mac de Alejandra. Claude no tiene acceso directo a esa terminal — todos los comandos se los das a Alejandra para que los corra ella y te pegue el resultado.
- Antes de correr cualquier `python3 -m scripts...` o `python3 -m cron...`, confirmar que el prompt dice `deals@Ale COMMAND_CENTER %` (si dice `deals@Ale ~ %`, hace falta `cd ~/COMMAND_CENTER` primero).

## 10. Skill del pipeline

- La skill `inversiones-pipeline-post` debe estar instalada en la cuenta de Cowork que se esté usando (se instala una sola vez con el archivo `.skill` compartido, o ya persiste si es la misma cuenta que la creó). Sin ella, Claude no tiene el contexto operativo del pipeline y hay que remitirlo a `docs/RUNBOOK.md` en el repo.

---

**Orden recomendado al abrir una cuenta/chat nuevo:**
1. Confirmar que la skill `inversiones-pipeline-post` está instalada (o instalarla con el `.skill`).
2. Conectar carpeta local + Google Drive + Gmail.
3. Confirmar que la extensión de Claude en Chrome está conectada y las cuentas correctas están logueadas ahí.
4. Recién ahí, empezar a trabajar en el pipeline — la skill guía el resto paso a paso.
