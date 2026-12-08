# Usar el pipeline de contenido desde tu propia computadora

Guia para una persona del equipo que va a subir contenido de Jazmin (Finanzas Para Mis Latinos)
con el artefacto **CONTENT PIPELINE** y su propia terminal.

El artefacto te dice QUE subir y arma los comandos. Los comandos corren en TU computadora,
con TU copia de este repo y TU archivo `.env`.

## Lo que necesitas antes de empezar

| Que | Quien te lo da |
| --- | --- |
| Acceso al repo en GitHub (`alejandraarango-ctrl/COMMAND_CENTER`) | Alejandra te invita como colaborador |
| Acceso de **Editor** al artefacto CONTENT PIPELINE | Alejandra, desde el menu Compartir del artefacto |
| Las 3 carpetas de Drive compartidas con tu cuenta de Google (Instagram + TikTok, YouTube, Frases del Dia) | Alejandra |
| El conector de Google Drive activo en tu claude.ai (Configuracion -> Conectores) | Tu |
| Las claves del `.env` | Alejandra, por el **gestor de contrasenas** compartido |

**Las claves nunca se mandan por chat, correo, WhatsApp ni Slack.** Si alguna se expone por
accidente, avisa a Alejandra para rotarla.

## Instalacion (una sola vez)

```bash
git clone https://github.com/alejandraarango-ctrl/COMMAND_CENTER.git ~/COMMAND_CENTER
cd ~/COMMAND_CENTER
./setup
```

`./setup` crea el entorno virtual, instala las librerias, crea el `.env` y revisa que este todo.
Abre el `.env` (por ejemplo `open -e .env`), reemplaza cada valor `your-...` por la clave real del
gestor de contrasenas y guarda. Despues:

```bash
./cc doctor
```

Si dice **"todo listo para subir contenido"**, ya puedes trabajar. Si algo dice `FALTA`, esa linea
dice que hacer. `./cc doctor --online` ademas prueba la conexion con la base de datos.

## Dia a dia

1. Abre el artefacto, elige lo que vas a subir y sigue los pasos en orden.
2. Descarga los archivos a `~/Downloads/` **sin cambiarles el nombre** (el script los busca por el nombre exacto).
3. En el artefacto, escribe en "Tu configuracion" la carpeta del repo y la de descargas si las tuyas son distintas de las de Alejandra.
4. Pega el script en la terminal. Siempre empieza con `cd` a la carpeta del repo y usa `./cc`.
5. Programa en Buffer (paso del artefacto) y, al final, **marca como subido**. Esto es lo que evita que tu companera repita el mismo video.

## Reglas para no pisarse

- **Marca siempre como subido al terminar.** El artefacto no puede saber que se publico; solo sabe lo que se marca.
- **Antes de subir algo, mira si ya esta marcado** ("marcado por ...", en Ya procesados). Subir el mismo archivo dos veces publica el video duplicado.
- No publiques en Facebook, YouTube Community ni programes nada sin la confirmacion de Alejandra.
- Nunca subas el `.env` ni copias del `.env` (`.env.save`, `.env.bak`) a GitHub. El `.gitignore` ya los bloquea; no lo cambies.
- Cambios de codigo: en una rama y con pull request, no directo a `main`.

## Si algo falla

| Mensaje | Que significa | Que hacer |
| --- | --- | --- |
| `No se pudo importar 'supabase'` | Corriste con el Python del sistema | Usa `./cc <modulo>` en vez de `python3 -m` |
| `ModuleNotFoundError: No module named 'scripts'` | Estas parada fuera del repo | `cd ~/COMMAND_CENTER` |
| `404 ... model ... was retired` | Un script apunta a un modelo de Claude retirado | Avisa a Alejandra; hay que cambiar el nombre del modelo en el codigo |
| `FALTA` en `./cc doctor` | Entorno incompleto | Sigue la instruccion de esa linea |
| El artefacto dice "Solo en este navegador" | No tienes acceso de Editor | Pide a Alejandra acceso de Editor al artefacto |
