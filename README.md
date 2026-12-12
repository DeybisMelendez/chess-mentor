# Chess Mentor

Plataforma personal de entrenamiento de ajedrez construida con Django. Asigna
un **Elo por tema** (táctica, mates, finales, aperturas…) para identificar los
puntos fuertes y débiles de cada jugador, y organiza el entrenamiento semanal
alrededor de esos temas usando puzzles de Lichess.

## Modos de entrenamiento

- **Ciclo semanal**: puzzles de los temas más débiles, con Elo global y por tema.
- **Chess Solitaire**: reproduce partidas históricas y compara tus jugadas con
  el gran maestro y con Stockfish.
- **Blitz Tactics**: contrarreloj con 3 fallos como límite.
- **Vision Rush**: ejercicios de percepción del tablero generados al vuelo.
- **Entrenamiento libre**: puzzles por tema y dificultad, sin afectar el Elo.
- **Biblioteca de documentos**: PDFs con categorías y etiquetas.

## Inicio rápido

```bash
python3 -m venv .env
source .env/bin/activate
pip install -r requirements.txt

# Crea .secret con DJANGO_SECRET_KEY y DJANGO_DEBUG
python manage.py migrate
python manage.py createsuperuser

# Genera la base de puzzles y sincroniza temas
python import_lichess_puzzles.py
python manage.py sync_themes
python manage.py ensure_theme_elos

python manage.py runserver
```

## Documentación

La documentación ampliada está en [`docs/`](./docs/README.md):

- [Instalación](./docs/instalacion.md)
- [Arquitectura](./docs/arquitectura.md)
- [Modelo de datos y sistema Elo](./docs/modelo-de-datos.md)
- [Modos de entrenamiento](./docs/modos-de-entrenamiento.md)
- [Chess Solitaire](./docs/solitaire.md)
- [Frontend y design system](./docs/frontend.md)
- [Rutas y endpoints](./docs/endpoints.md)
- [Comandos y scripts](./docs/comandos.md)
