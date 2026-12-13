#!/usr/bin/env bash
#
# Arranca el servidor de desarrollo de Chess Mentor.
#
# Uso:
#   ./run.sh                 # http://127.0.0.1:8000/
#   ./run.sh 0.0.0.0:8080    # host y puerto personalizados
#   ./run.sh --noreload      # argumentos extra para runserver
#   PORT=8001 ./run.sh       # puerto por variable de entorno
#
set -euo pipefail

# Trabajar siempre desde la raíz del proyecto.
cd "$(dirname "$0")"

VENV_DIR=".env"
HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8000}"

# 1. Activar el entorno virtual si existe.
if [ -d "$VENV_DIR" ]; then
    # shellcheck disable=SC1091
    source "$VENV_DIR/bin/activate"
fi

# 2. Comprobar que Django está disponible.
if ! python -c "import django" >/dev/null 2>&1; then
    echo "Error: Django no está instalado en el entorno virtual." >&2
    echo "Activa el entorno e instala las dependencias:" >&2
    echo "  pip install -r requirements.txt" >&2
    exit 1
fi

# 3. Avisar si falta el archivo de variables de entorno.
if [ ! -f ".secret" ]; then
    echo "Aviso: no existe el archivo .secret (ver docs/instalacion.md)." >&2
fi

# 4. Arrancar el servidor. Un primer argumento tipo host:puerto lo reemplaza.
ADDRESS="$HOST:$PORT"
if [[ "${1:-}" == *:* ]]; then
    ADDRESS="$1"
    shift
fi

echo "Chess Mentor en http://$ADDRESS/"
exec python manage.py runserver "$ADDRESS" "$@"
