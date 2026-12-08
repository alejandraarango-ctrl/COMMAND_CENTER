# COMMAND_CENTER — Runbook maestro del pipeline de Jazmin Bautista

_Última actualización: 20 de agosto de 2026. Este documento es el respaldo completo de cómo funciona el pipeline y de la sesión de trabajo del 19-20 de agosto de 2026 (troubleshooting de OAuth de YouTube). No contiene ningún secreto real (API keys, client secrets, refresh tokens) — solo ubicaciones de dónde viven._

---

## 1. Qué es COMMAND_CENTER

Sistema que toma videos/imágenes que Jazmin sube a Google Drive y los publica automáticamente (o semi-automáticamente) en Instagram, TikTok, Facebook y YouTube, generando captions/títulos en español con Claude. Vive como un repo de código (Python) desplegado en Render (crons programados) + una base de datos en Supabase + integración con Buffer (para IG/TikTok) + Google Drive y YouTube APIs.

**Para el paso a paso operativo día a día (qué correr, en qué orden, cómo diagnosticar fallas comunes), la fuente de verdad es la skill `inversiones-pipeline-post`** — se actualizó hoy mismo con todo lo de esta sesión. Este documento es el complemento: arquitectura, dónde vive cada pieza, y el historial de la saga de OAuth de YouTube para que nadie tenga que repetir la investigación.

---

## 2. Mapa de dónde vive todo

| Pieza | Dónde vive | Notas |
|---|---|---|
| Código del pipeline | GitHub: `github.com/alejandraarango-ctrl/COMMAND_CENTER` (rama `main`) | Copia local en `~/COMMAND_CENTER` en la Mac de Alejandra |
| Ejecución programada (crons) | Render, proyecto "Inversiones para L..." | Servicios: `jazmin-instagram-cron`, `jazmin-tiktok-cron`, `jazmin-youtube-cron`, `jazmin-facebook-cron` (este último solo reconcilia estado, no publica) |
| Base de datos | Supabase, proyecto `bnisfnwrpsjtgoatcpoe` | Tablas clave: `posts`, `schedules`, `cron_runs`, `youtube_title_fallback_tracker`, `youtube_local_transcripts` (nueva, ver sección 5), `video_batch_jobs` |
| Programación de IG/TikTok | Buffer (buffer.com) | Los posts quedan como **Drafts** — Alejandra los aprueba/programa a mano ahí |
| Credenciales de Google (OAuth) | Google Cloud Console, proyecto **jazmin-command-center** | `console.cloud.google.com/auth/clients?project=jazmin-command-center` |
| Variables de entorno (local) | `~/COMMAND_CENTER/.env` en la Mac de Alejandra | Usado por los `scripts/*.py` que ella corre a mano |
| Variables de entorno (producción) | Cada servicio de Render → pestaña **Environment** | **Independientes del `.env` local** — ver gotcha crítico en sección 6 |
| Contenido fuente | Google Drive, 2 carpetas raíz (ver skill para los links) | Una para Instagram+TikTok, otra para contenido propio de YouTube (Clip/Long) |
| Facebook / YouTube Community | Manual vía Chrome (sin API pública) | Ver Paso 2.5 y 2.6 de la skill |

---

## 3. Convenciones de nombres de archivo (críticas — determinan el routing automático)

- `DD-MM-AAAA_Reel_Título` → reel de Instagram/TikTok, cruza automático a YouTube como Short público programado.
- `DD-MM-AAAA_Clip_Título` (o `..._Clip#01`, `..._Clip 1`) → contenido propio de YouTube, corto. Se titula automático y se agrega a la playlist "Fragmentos de Oro Molido". Queda **Private** para publicación manual.
- `DD-MM-AAAA_Long_Título` → contenido propio de YouTube, largo. Se titula automático. Queda **Private**.
- El scheduler detecta "Clip"/"Long" con una regex que busca la palabra completa (no como substring de otra palabra) en el **título actual en YouTube** en el momento en que el cron corre — que al subir es el nombre del archivo. Por eso es importante no cambiarle el título manualmente antes de que corra el cron por primera vez, o el routing Clip/Long vs Reel se puede confundir.
- Thumbnails: van en la misma carpeta local que el video, nombrados de forma que incluyan el mismo número de clip (`Clip1`, `Clip#01`, `Clip 1`, etc.) — se aplican solos al subir (Paso 4 de la skill).

---

## 4. Flujo de publicación — resumen (detalle completo en la skill)

1. **Revisar Drive** (las 2 carpetas raíz, mes actual → día más reciente) y confirmar con Alejandra qué es nuevo antes de subir nada.
2. **Instagram + TikTok**: `python3 -m scripts.queue_jazmin_post <archivo>` → Claude genera caption → sube a Supabase Storage → cola → cron de Render → Buffer (Draft) → Alejandra aprueba en Buffer.
3. **Facebook**: manual vía Chrome, Content Library de Meta (Modo Profesional), siempre después de encolar IG/TikTok. Nunca se publica sin confirmación explícita de Alejandra.
4. **YouTube Community** (solo frases/imágenes tipo meme): manual vía Chrome, Studio → Community → Create post → Schedule.
5. **YouTube (Clip/Long)**: `python3 -m scripts.queue_youtube_video <archivo>` → sube como Private → (nuevo, ver sección 5) transcribe localmente con Whisper y guarda en Supabase → cron de YouTube lo titula y lo deja en Private para publicación manual.
6. **YouTube (Reel cruzado desde IG/TikTok)**: automático dentro del paso 2, se programa solo como público.

---

## 5. La saga de OAuth de YouTube (19-20 de agosto 2026) — qué pasó y dónde quedó

### El problema original
El cron de YouTube necesita generar títulos en español a partir de la **transcripción real** del video (no solo el nombre del archivo). Para leer la transcripción vía la API de YouTube (`captions.list`), Google exige el scope `youtube.force-ssl` (los scopes `youtube` y `youtube.readonly` juntos **no** son suficientes — confirmado empíricamente).

### Intento 1: flujo OAuth estándar de navegador
Bloqueado por un bug persistente de Google: la pantalla de consentimiento redirige a `accounts.google.com/signin/oauth/delegation?authuser=X&part=...` y da **"400. The server cannot process the request because it is malformed."**

Se probó y descartó, uno por uno, como causa de este bug:
- Múltiples cuentas de Google abiertas a la vez (se probó con una sola cuenta, mismo error).
- Cookies viejas (se limpiaron por completo, mismo error).
- El tipo de cliente OAuth ("Web application" vs "Desktop app" — se creó un cliente nuevo tipo Desktop, mismo error).
- Perfil de Chrome nuevo y limpio, con `authuser=0` (una sola cuenta) — mismo error.
- Configuración de "Audience" del proyecto (Internal vs External) — está en **External**, correcto, no es la causa.

**Conclusión: es un bug real del lado de Google en ese flujo específico, no algo de nuestra configuración.** No se encontró la causa raíz. Si en el futuro se quiere retomar esta vía, el siguiente paso no probado sería contactar soporte de Google Cloud directamente.

### Intento 2 (el que funcionó, con una limitación conocida): OAuth Device Authorization Grant
Flujo manual (`/device/code` + `/token`), no depende de navegador ni de localhost — evita el bug de delegation por completo. **Pero Google no permite el scope `youtube.force-ssl` en este flujo** (`400 invalid_scope`), así que el token que se obtiene por aquí nunca va a poder leer captions vía API, sin importar qué se intente.

- Cliente usado: **"YouTube device flow"** (tipo "TV and Limited Input"), en Google Cloud Console.
- Scopes usados: `youtube` + `youtube.readonly` (suficientes para subir/programar/editar videos, **no** para `captions.list`).
- Script: `~/COMMAND_CENTER/scripts/generate_youtube_refresh_token_device.py`.

### La solución real: transcripción local con Whisper (implementada hoy)
En vez de seguir peleando con el scope de Google, se generó la transcripción **localmente** en la Mac de Alejandra (donde el archivo de video sí está disponible) usando **Whisper** (`openai-whisper`, corre offline, sin necesidad de ningún permiso de Google), y se guarda en una tabla nueva de Supabase para que el cron (que corre en Render, sin acceso al archivo local) la use en vez de pedirle a YouTube `captions.list`.

**Cambios de código aplicados (commit en GitHub, ya desplegado en Render):**
- `core/database.py`: nuevas funciones `store_local_transcript(video_id, text)` y `get_local_transcript(video_id)`.
- `core/youtube_transcript.py`: `fetch_transcript()` ahora revisa primero Supabase (transcripción local); si no hay nada ahí, cae al flujo viejo de `captions.list` (que seguirá fallando por el scope, como respaldo silencioso — no rompe nada).
- `scripts/queue_youtube_video.py`: después de subir el video, transcribe el archivo local con Whisper (modelo `small`, español) y lo guarda en Supabase. Si Whisper falla o no está instalado, no bloquea la subida — solo avisa.
- Tabla nueva en Supabase: `youtube_local_transcripts` (`video_id` PK, `transcript`, `track_kind`, `created_at`), con RLS activado (el pipeline usa la service key, que ignora RLS).

**Requisito en la Mac de Alejandra:** `openai-whisper` y `ffmpeg` instalados (`pip3 install openai-whisper` + `brew install ffmpeg` — ya hecho).

**Pendiente de verificar:** este flujo nuevo aún no se probó de punta a punta con un video subido después del cambio (el primer video de prueba, "Sesiones 1-1", se subió y tituló *antes* del patch, a mano). El próximo Clip/Long que se suba con `queue_youtube_video.py` debería, si todo funciona, generar su título real sin pasar por `captions.list` en absoluto.

---

## 6. Gotcha crítico: Render tiene sus propias variables de entorno

**El `.env` local en la Mac de Alejandra y las variables de entorno de cada servicio en Render son dos cosas completamente separadas.** Actualizar una no actualiza la otra. Esto causó que el cron de YouTube en Render siguiera fallando con `invalid_grant` / credenciales viejas durante horas después de haber arreglado todo localmente.

**Cada vez que se rota `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET` o `YOUTUBE_REFRESH_TOKEN`** (o cualquier otra credencial que usen los crons), hay que actualizarla en **ambos** lugares:
1. `~/COMMAND_CENTER/.env` (para los scripts que Alejandra corre a mano).
2. Render → el/los servicio(s) que la usan → **Settings → Environment** → editar y guardar. Esto normalmente redespliega solo, pero conviene confirmar en **Builds** que corrió un build reciente, y si no, darle **Manual Build**.

## 6.1 Gotcha: `git push` no funciona en la Mac de Alejandra

Git no tiene autenticación configurada (`Invalid username or token. Password authentication is not supported for Git operations.`). Mientras no se configure un Personal Access Token de GitHub, el respaldo es subir los archivos modificados directo por la web:

1. `open -e ~/COMMAND_CENTER/core/archivo.py` → Cmd+A, Cmd+C.
2. Ir a `https://github.com/alejandraarango-ctrl/COMMAND_CENTER/edit/main/core/archivo.py`.
3. Cmd+A dentro del editor de GitHub, pegar, **Commit changes**.

Esto aplica a cualquier archivo en `core/*.py`, `platforms/*.py` o `cron/*.py` (lo que corre en Render). Los `scripts/*.py` no hace falta subirlos a GitHub — solo corren localmente.

**Nota para más adelante:** vale la pena configurar un Personal Access Token de GitHub una sola vez para que `git push` funcione normal y no depender de este atajo cada vez.

## 6.2 Estado de credenciales de YouTube al cierre de esta sesión

Dos clientes OAuth existen en Google Cloud Console (proyecto `jazmin-command-center`):

| Cliente | Tipo | Client ID | En uso |
|---|---|---|---|
| YouTube device flow | TV and Limited Input | `832920334293-4fl734j8pbu1166513gib4ov57au1u84.apps.googleusercontent.com` | **Sí — este es el activo** |
| YouTube cron | Web application | `832920334293-gpoq...` (viejo) | No, en desuso (bug de delegation sin resolver) |
| YouTube desktop | Desktop app | `832920334293-s55gfa2uf8pj9o4n019ql2tgbcpbr314.apps.googleusercontent.com` | No, se creó para probar la hipótesis del tipo de cliente — descartada, sin refresh token válido |

El secret y el refresh token actuales viven en `~/COMMAND_CENTER/.env` y en las Environment Variables del servicio `jazmin-youtube-cron` en Render — no se documentan aquí por seguridad. Si hay que rotarlos de nuevo, seguir el mismo proceso: Google Cloud Console → Clients → "YouTube device flow" → Add secret → copiar de inmediato → actualizar `.env` Y Render.

---

## 7. Otros gotchas descubiertos hoy

- Cuando se pega una secret/token directo en el chat por accidente, tratarla como comprometida — lo más seguro es rotarla salvo que se decida explícitamente seguir usándola por conveniencia.
- `read -s -p "PROMPT" VAR` no funciona en zsh (default en macOS) — `-p` en zsh significa "leer de un coprocess", no "mostrar un prompt". Usar `open -e archivo` y pegar directo en un editor en su lugar.
- Los secrets de un cliente OAuth en Google Cloud Console solo se pueden copiar en el momento exacto en que se crean — cualquier otra interacción en la página (scroll, otro click) los enmascara para siempre y hay que generar uno nuevo.
- Máximo 2 secrets activos por cliente OAuth — hay que borrar uno viejo antes de poder crear un tercero.
- `pip3` en la Mac de Alejandra es una versión vieja (21.2.4) que no soporta `--break-system-packages` — instalar paquetes sin esa bandera.

---

## 8. Backlog de contenido pendiente (al cierre de esta sesión)

Quedó sin terminar de reconciliar el backlog completo de Drive (varios reels de Instagram/TikTok y varios Clips/Longs de YouTube sin confirmar si ya se subieron o no). La próxima vez que se invoque la skill del pipeline, el primer paso (Paso 1) es justamente volver a revisar ambas carpetas de Drive y confirmar con Alejandra qué falta.

También pendiente: publicar en Facebook el reel `21-08-2026_Reel_Microsoft_#01.mp4` (ya encolado en Instagram/TikTok, con registro de seguimiento en Supabase, pero sin publicar de verdad en Facebook — eso siempre es manual, Paso 2.5).

---

## 9. Cómo migrar/continuar esto en una nueva sesión de Claude o proyecto de Cowork

Ver explicación completa en el chat, pero en resumen — lo que hace que nada se pierda:

1. **La skill `inversiones-pipeline-post`** (se actualizó hoy con todo lo de esta sección) — Claude la lee automáticamente en cualquier sesión futura, no hay que volver a explicar el pipeline desde cero.
2. **El código en GitHub** (`alejandraarango-ctrl/COMMAND_CENTER`) — es la fuente de verdad real de cómo funciona todo; cualquier sesión de Claude puede leerlo si se le pide.
3. **Este documento** (`COMMAND_CENTER_RUNBOOK.md`) — guárdalo en Drive o en el propio repo (`docs/RUNBOOK.md`) para tener el historial y los gotchas a la mano.
4. El historial de chat de esta sesión específica **no** se traspasa automáticamente a una sesión nueva — por eso este documento y la skill existen, para que la información sí sobreviva sin depender de la conversación.
