# Instalación y puesta en marcha

## Requisitos

- Python 3.11 o superior.
- `pip`.
- Git (opcional, para clonar el repositorio).

Las dependencias de Python están fijadas en `requirements.txt` (Django, `python-chess`,
`requests`, `python-dotenv`, etc.).

## 1. Entorno virtual

El proyecto usa un entorno virtual local. En este repositorio suele vivir en la
carpeta `.env/`.

```bash
python3 -m venv .env
source .env/bin/activate
pip install -r requirements.txt
```

En Windows el `activate` es `.env\Scripts\activate`.

## 2. Variables de entorno (`.secret`)

`core/settings.py` carga las variables desde el archivo `.secret` mediante
`load_dotenv(dotenv_path=".secret")`. Crea ese archivo en la raíz del proyecto:

```dotenv
DJANGO_SECRET_KEY=una-clave-secreta-larga-y-aleatoria
DJANGO_DEBUG=True
```

- `DJANGO_SECRET_KEY`: clave de Django. Si no se define, se usa una clave
  insegura de desarrollo.
- `DJANGO_DEBUG`: `True` activa el modo debug; en cualquier otro valor queda
  desactivado.

`.secret` está en `.gitignore`, no debe subirse al repositorio.

## 3. Base de datos de la aplicación

Aplica las migraciones y crea un superusuario:

```bash
python manage.py migrate
python manage.py createsuperuser
```

Esto genera `db.sqlite3`, que también está ignorado por Git.

## 4. Base de datos de puzzles

La app lee los puzzles desde `lichess_puzzles.sqlite3`, un archivo SQLite
generado a partir del CSV original de Lichess (`lichess_db_puzzle.csv`).

Ambos archivos están en `.gitignore` (`*.csv` y `*.sqlite3`), así que hay que
conseguirlos o regenerarlos localmente:

1. Descargar el CSV público de puzzles de Lichess como `lichess_db_puzzle.csv`
   en la raíz del proyecto.
2. Generar la base reducida:

```bash
python import_lichess_puzzles.py
```

El script filtra por estabilidad (`RatingDeviation`), recorta el rango de
rating, limita puzzles por tema, comprime FEN y jugadas con `zlib`, crea índices
y compacta con `VACUUM`. Ver [comandos.md](./comandos.md) para el detalle.

## 5. Sincronizar temas y Elos

Una vez importada la base de puzzles, hay que alinear los modelos de Django con
los temas de Lichess:

```bash
python manage.py sync_themes
python manage.py ensure_theme_elos
```

- `sync_themes` crea/actualiza los `Theme` y sus `ThemeCategory` a partir de la
  tabla `themes` de `lichess_puzzles.sqlite3`.
- `ensure_theme_elos` garantiza que cada usuario tenga un `ThemeElo` por cada
  tema.

## 6. Ejecutar el servidor

La forma más cómoda es el script `run.sh` de la raíz, que activa el entorno
virtual (`.env/`), comprueba que Django está instalado y arranca el servidor:

```bash
./run.sh
```

Abre `http://127.0.0.1:8000/`, inicia sesión y comienza a entrenar. El panel de
administración está en `/admin/`.

El script acepta host/puerto y argumentos extra para `runserver`:

```bash
./run.sh 0.0.0.0:8080    # accesible desde la red local
./run.sh --noreload      # sin recarga automática
PORT=8001 ./run.sh       # puerto por variable de entorno
```

También se puede arrancar a mano:

```bash
python manage.py runserver
```

## Notas de entorno

- `LANGUAGE_CODE = 'es-ni'` y `TIME_ZONE = 'America/Managua'`.
- `ALLOWED_HOSTS = ['*']`, pensado para desarrollo.
- Los archivos estáticos se sirven desde `static/` en desarrollo.
- Los archivos subidos (documentos PDF) se guardan en `media/`.
- Las vistas de entrenamiento requieren sesión iniciada (`@login_required`).
