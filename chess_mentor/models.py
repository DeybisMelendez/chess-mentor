import math
import os

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class TrainingPlanConfig(models.Model):
    """
    Configuración personalizada del plan de entrenamiento semanal.
    Se crea bajo demanda; si no existe, se usan los defaults de la plataforma.
    """
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="training_plan_config"
    )
    is_active = models.BooleanField(
        default=False,
        help_text="Activar para usar configuración personalizada en lugar de los defaults"
    )

    puzzles_per_cycle = models.PositiveIntegerField(default=100)
    themes_per_cycle = models.PositiveIntegerField(default=10)

    theme_selection_mode = models.CharField(
        max_length=20,
        choices=[
            ("weakest", "Más débiles"),
            ("custom", "Personalizado"),
        ],
        default="weakest",
        help_text="Modo de selección de temas para el ciclo"
    )
    selected_themes = models.ManyToManyField(
        "Theme",
        blank=True,
        help_text="Temas seleccionados (solo usado en modo Personalizado)"
    )

    blitz_puzzles = models.PositiveIntegerField(
        default=30,
        help_text="Cantidad de puzzles por sesión de Blitz Tactics"
    )
    vision_exercises = models.PositiveIntegerField(
        default=15,
        help_text="Cantidad de ejercicios por sesión de Vision Rush"
    )
    blitz_sessions_per_cycle = models.PositiveIntegerField(
        default=5,
        help_text="Sesiones esperadas de Blitz Tactics por ciclo"
    )
    vision_sessions_per_cycle = models.PositiveIntegerField(
        default=5,
        help_text="Sesiones esperadas de Vision Rush por ciclo"
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        status = "Activo" if self.is_active else "Inactivo"
        return f"Plan - {self.user} ({status})"


class ThemeCategory(models.Model):
    name = models.CharField(max_length=100, unique=True)
    lichess_name = models.CharField(
        max_length=100,
        unique=True,
        null=True,
        blank=True,
        help_text="Nombre de la categoría en Lichess (opening/middlegame/endgame/mate)"
    )
    description = models.TextField(
        blank=True,
        help_text="Descripción de la categoría"
    )

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "Theme categories"

    def __str__(self):
        return self.name


class Theme(models.Model):
    name = models.CharField(max_length=100, unique=True)
    lichess_name = models.CharField(
        max_length=100,
        unique=True,
        help_text="Nombre del tema en Lichess"
    )

    category = models.ForeignKey(
        ThemeCategory,
        on_delete=models.CASCADE,
        related_name="themes",
        help_text="Categoría a la que pertenece el tema"
    )

    description = models.TextField(
        blank=True,
        help_text="Descripción del tema"
    )

    class Meta:
        ordering = ["name"]

    def __str__(self):
        if self.category:
            return f"{self.category.name} → {self.name}"
        return self.name


class TrainingCycle(models.Model):
    """
    Ciclo de entrenamiento semanal estilo Botvinnik
    """
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="training_cycles"
    )
    start_date = models.DateField(default=timezone.now)
    end_date = models.DateField()

    total_puzzles = models.PositiveIntegerField(default=100)
    completed_puzzles = models.PositiveIntegerField(default=0)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'start_date'],
                name='unique_user_weekly_cycle'
            )
        ]

    def __str__(self):
        return f"Cycle {self.start_date} - {self.user}"


class TrainingCycleTheme(models.Model):
    cycle = models.ForeignKey(
        TrainingCycle,
        on_delete=models.CASCADE,
        related_name="themes"
    )
    theme = models.ForeignKey(Theme, on_delete=models.CASCADE)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["cycle", "theme"],
                name="unique_cycle_theme"
            )
        ]

    def __str__(self):
        return f"{self.cycle} - {self.theme}"


class BaseElo(models.Model):
    elo = models.IntegerField(default=1500)
    puzzles_played = models.PositiveIntegerField(default=0)
    last_updated = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True

    def expected_score(self, opponent_elo: int) -> float:
        return 1 / (1 + math.pow(10, (opponent_elo - self.elo) / 400))

    def k_factor(self) -> int:
        if self.puzzles_played < 30:
            return 40
        if self.elo < 2000:
            return 20
        return 10

    def update_elo(self, opponent_elo: int, score: float):
        expected = self.expected_score(opponent_elo)
        k = self.k_factor()

        self.elo = round(self.elo + k * (score - expected))
        self.puzzles_played += 1
        self.save(update_fields=["elo", "puzzles_played", "last_updated"])


class Elo(BaseElo):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="elo"
    )

    def __str__(self):
        return f"{self.user} - Elo {self.elo}"


class ThemeElo(BaseElo):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="theme_elos"
    )
    theme = models.ForeignKey(Theme, on_delete=models.CASCADE)
    last_trained = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Última vez que este tema fue entrenado por el usuario",
        auto_now=True
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "theme"],
                name="unique_user_theme_elo"
            )
        ]

    def __str__(self):
        return f"{self.user} - {self.theme}: {self.elo}"


class PuzzleAttempt(models.Model):
    """
    Historial de puzzles realizados
    """
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="puzzle_attempts"
    )
    puzzle_id = models.CharField(max_length=100)
    solved = models.BooleanField()
    created_at = models.DateTimeField(auto_now_add=True)

    theme = models.ForeignKey(
        Theme,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        help_text="Tema del puzzle"
    )
    puzzle_rating = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Rating Lichess del puzzle"
    )
    elo_change = models.IntegerField(
        null=True,
        blank=True,
        help_text="Cambio de Elo general tras este intento"
    )
    mode = models.CharField(
        max_length=10,
        choices=[
            ("cycle", "Ciclo"),
            ("blitz", "Blitz"),
        ],
        default="cycle",
        help_text="Modo de entrenamiento en que se realizó"
    )
    is_retry = models.BooleanField(
        default=False,
        help_text="Si fue un puzzle reintentado"
    )
    time_taken = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Tiempo empleado en resolver el puzzle (segundos)"
    )

    class Meta:
        indexes = [
            models.Index(fields=["user", "created_at"]),
            models.Index(fields=["puzzle_id"]),
            models.Index(fields=["user", "mode", "created_at"]),
            models.Index(fields=["user", "theme", "created_at"]),
        ]


class ActiveExercise(models.Model):
    """
    Puzzle activo (solo uno por usuario)
    """
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="active_exercise"
    )
    puzzle_id = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)


class FreePuzzleAttempt(models.Model):
    """
    Historial de puzzles realizados en el modo de entrenamiento libre.
    """
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="free_puzzle_attempts"
    )
    puzzle_id = models.CharField(max_length=100)
    solved = models.BooleanField()
    theme_lichess_name = models.CharField(
        max_length=100,
        blank=True,
        default="",
        help_text="Tema seleccionado al momento del intento"
    )
    rating_min = models.PositiveIntegerField(
        help_text="Rating mínimo del rango de dificultad"
    )
    rating_max = models.PositiveIntegerField(
        help_text="Rating máximo del rango de dificultad"
    )
    time_taken = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Tiempo empleado en resolver el puzzle (segundos)"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["user", "created_at"]),
            models.Index(fields=["puzzle_id"]),
        ]
        ordering = ["-created_at"]

    def __str__(self):
        return f"Free - {self.user} - {self.puzzle_id} - {'OK' if self.solved else 'FAIL'}"


class FreeActiveExercise(models.Model):
    """
    Puzzle activo del modo de entrenamiento libre (no afecta el Elo).

    Se diferencia de ``ActiveExercise`` para no interferir con el ciclo
    semanal. Solo puede existir uno por usuario.
    """
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="free_active_exercise"
    )
    puzzle_id = models.CharField(max_length=100)
    theme_lichess_name = models.CharField(
        max_length=100,
        help_text="Tema elegido (lichess_name) para obtener nuevos puzzles"
    )
    rating_min = models.PositiveIntegerField()
    rating_max = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Free - {self.user} - {self.puzzle_id}"


class RetryPuzzle(models.Model):
    """
    Puzzles fallados que deben repetirse
    """
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="retry_puzzles"
    )
    puzzle_id = models.CharField(max_length=100)
    theme = models.ForeignKey(
        Theme, on_delete=models.SET_NULL, null=True
    )
    fail_count = models.PositiveIntegerField(default=0)
    last_attempt_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "puzzle_id"],
                name="unique_retry_puzzle"
            )
        ]


class BlitzTacticsSession(models.Model):
    """
    Sesión diaria del modo Blitz Tactics (Puzzle Rush / Puzzle Storm).
    """
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="blitz_sessions"
    )
    date = models.DateField(default=timezone.now)
    puzzles = models.JSONField(
        help_text="Lista de IDs de puzzles seleccionados (30 puzzles)"
    )
    current_puzzle_index = models.PositiveIntegerField(default=0)
    time_remaining = models.PositiveIntegerField(
        default=180,
        help_text="Tiempo restante en segundos"
    )
    failures = models.PositiveIntegerField(
        default=0,
        help_text="Número de fallos acumulados (máximo 3)"
    )
    completed = models.BooleanField(default=False)
    score = models.PositiveIntegerField(
        default=0,
        help_text="Cantidad de puzzles resueltos"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["user", "date"]),
        ]

    def __str__(self):
        return f"Blitz Tactics - {self.user} - {self.date}"

    @property
    def total_puzzles(self):
        return len(self.puzzles)

    @property
    def is_active(self):
        return not self.completed and self.failures < 3 and self.time_remaining > 0

    def add_time(self, seconds):
        self.time_remaining += seconds
        self.save(update_fields=["time_remaining", "updated_at"])

    def record_success(self):
        self.score += 1
        self.current_puzzle_index += 1
        self.add_time(2)
        if self.current_puzzle_index >= self.total_puzzles:
            self.completed = True
        self.save(update_fields=["score", "current_puzzle_index", "completed", "updated_at"])

    def record_failure(self):
        self.failures += 1
        self.current_puzzle_index += 1
        if self.failures >= 3:
            self.completed = True
        if self.current_puzzle_index >= self.total_puzzles:
            self.completed = True
        self.save(update_fields=["failures", "current_puzzle_index", "completed", "updated_at"])


class BlitzTacticsAttempt(models.Model):
    """
    Intento individual dentro de una sesión de Blitz Tactics.
    """
    session = models.ForeignKey(
        BlitzTacticsSession,
        on_delete=models.CASCADE,
        related_name="attempts"
    )
    puzzle_id = models.CharField(max_length=100)
    solved = models.BooleanField()
    time_taken = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Tiempo empleado en segundos"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["session", "created_at"]),
        ]

    def __str__(self):
        return f"Attempt {self.puzzle_id} - {'Solved' if self.solved else 'Failed'}"


class VisionRushSession(models.Model):
    """
    Sesión diaria del modo Vision Rush.
    """
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="vision_rush_sessions"
    )
    date = models.DateField(default=timezone.now)
    exercises = models.JSONField(
        help_text="Lista de ejercicios seleccionados (15 ejercicios)"
    )
    current_exercise_index = models.PositiveIntegerField(default=0)
    failures = models.PositiveIntegerField(
        default=0,
        help_text="Número de fallos acumulados"
    )
    completed = models.BooleanField(default=False)
    score = models.PositiveIntegerField(
        default=0,
        help_text="Cantidad de ejercicios resueltos"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["user", "date"]),
        ]

    def __str__(self):
        return f"Vision Rush - {self.user} - {self.date}"

    @property
    def total_exercises(self):
        return len(self.exercises)

    @property
    def is_active(self):
        return not self.completed and self.failures < 3

    def record_success(self):
        self.score += 1
        self.current_exercise_index += 1
        if self.current_exercise_index >= self.total_exercises:
            self.completed = True
        self.save(update_fields=["score", "current_exercise_index", "completed", "updated_at"])

    def record_failure(self):
        self.failures += 1
        self.current_exercise_index += 1
        if self.failures >= 3:
            self.completed = True
        if self.current_exercise_index >= self.total_exercises:
            self.completed = True
        self.save(update_fields=["failures", "current_exercise_index", "completed", "updated_at"])


class VisionRushAttempt(models.Model):
    """
    Intento individual dentro de una sesión de Vision Rush.
    """
    session = models.ForeignKey(
        VisionRushSession,
        on_delete=models.CASCADE,
        related_name="attempts"
    )
    exercise_data = models.JSONField(
        help_text="Datos del ejercicio (fen, pregunta, respuesta correcta)"
    )
    user_answer = models.CharField(
        max_length=100,
        help_text="Respuesta proporcionada por el usuario"
    )
    solved = models.BooleanField()
    memorization_time = models.FloatField(
        null=True,
        blank=True,
        help_text="Tiempo de memorización en segundos"
    )
    response_time = models.FloatField(
        null=True,
        blank=True,
        help_text="Tiempo de respuesta en segundos"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["session", "created_at"]),
        ]

    def __str__(self):
        return f"Vision Rush Attempt - {'Solved' if self.solved else 'Failed'}"


class EloSnapshot(models.Model):
    """
    Snapshot diario del Elo global y por tema del usuario.
    """
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="elo_snapshots"
    )
    date = models.DateField()
    global_elo = models.IntegerField()
    theme_elos = models.JSONField(
        help_text="Diccionario {theme_name: elo_value} con el Elo de cada tema"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "date"],
                name="unique_user_date_snapshot"
            )
        ]
        ordering = ["-date"]

    def __str__(self):
        return f"{self.user} - {self.date} - Elo {self.global_elo}"


def validate_pdf_extension(value):
    ext = os.path.splitext(value.name)[1].lower()
    if ext != '.pdf':
        raise ValidationError('Solo se permiten archivos PDF.')


class DocumentCategory(models.Model):
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'categoría de documento'
        verbose_name_plural = 'categorías de documentos'
        ordering = ('name',)

    def __str__(self):
        return self.name


class DocumentTag(models.Model):
    name = models.CharField(max_length=100, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'etiqueta de documento'
        verbose_name_plural = 'etiquetas de documentos'
        ordering = ('name',)

    def __str__(self):
        return self.name


class Document(models.Model):
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    category = models.ForeignKey(
        DocumentCategory,
        on_delete=models.PROTECT,
        related_name='documents'
    )
    tags = models.ManyToManyField(
        DocumentTag,
        related_name='documents',
        blank=True
    )
    file = models.FileField(
        upload_to='documents/%Y/%m/',
        validators=[validate_pdf_extension]
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='uploaded_documents'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        verbose_name = 'documento'
        verbose_name_plural = 'documentos'
        ordering = ('-created_at',)

    def __str__(self):
        return self.title

    def delete(self, using=None, keep_parents=False):
        if self.file:
            self.file.delete()
        super().delete(using, keep_parents)


class SolitaireSession(models.Model):
    """
    Sesión de entrenamiento de Chess Solitaire.

    La partida y sus análisis viven en ``solitaire_games.sqlite3``. Aquí solo
    se guarda la referencia estable (``game_id``) y el estado de la sesión,
    junto con los intentos del usuario.
    """
    STATUS_ACTIVE = "active"
    STATUS_COMPLETED = "completed"
    STATUS_ABANDONED = "abandoned"
    STATUS_CHOICES = [
        (STATUS_ACTIVE, "Activa"),
        (STATUS_COMPLETED, "Completada"),
        (STATUS_ABANDONED, "Abandonada"),
    ]
    COLOR_CHOICES = [
        ("w", "Blancas"),
        ("b", "Negras"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="solitaire_sessions"
    )
    game_id = models.PositiveIntegerField(
        help_text="ID de la partida en solitaire_games.sqlite3"
    )
    game_fingerprint = models.CharField(
        max_length=40,
        blank=True,
        default="",
        db_index=True,
        help_text=(
            "Fingerprint estable de la partida (games.fingerprint). Permite "
            "encontrarla aunque cambien los id al actualizar la base."
        ),
    )
    user_color = models.CharField(
        max_length=1,
        choices=COLOR_CHOICES,
        help_text="Color que controla el usuario (elegido del ganador)"
    )
    status = models.CharField(
        max_length=12,
        choices=STATUS_CHOICES,
        default=STATUS_ACTIVE
    )
    current_ply = models.PositiveIntegerField(
        default=16,
        help_text="Ply de la posición que toca jugar al usuario"
    )
    moves_made = models.PositiveIntegerField(
        default=0,
        help_text="Cantidad de jugadas enviadas por el usuario"
    )
    total_plies = models.PositiveIntegerField(
        default=0,
        help_text="Total de plies de la partida (caché de la base externa)"
    )
    result = models.CharField(
        max_length=20,
        blank=True,
        default="",
        help_text="Resultado resumido al finalizar la sesión"
    )
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["user", "status"]),
            models.Index(fields=["user", "started_at"]),
        ]
        ordering = ["-started_at"]

    def __str__(self):
        return f"Solitaire - {self.user} - partida {self.game_id}"

    @property
    def is_active(self):
        return self.status == self.STATUS_ACTIVE


class SolitaireAttempt(models.Model):
    """
    Intento (jugada) dentro de una sesión de Chess Solitaire.

    Solo se persiste la jugada del usuario. La clasificación, el CPL y las
    comparaciones con el GM/motor se recalculan al ver la sesión contra el
    análisis vigente de ``solitaire_games.sqlite3``. Así, un re-análisis
    actualiza automáticamente los reportes de las sesiones antiguas.
    """
    session = models.ForeignKey(
        SolitaireSession,
        on_delete=models.CASCADE,
        related_name="attempts"
    )
    ply = models.PositiveIntegerField(
        default=16,
        help_text="Ply de la posición en la que se jugó"
    )
    move_uci = models.CharField(max_length=10)
    time_taken = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Tiempo empleado en elegir la jugada (segundos)"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["session", "created_at"]),
            models.Index(fields=["session", "ply"]),
        ]
        ordering = ["created_at"]

    def __str__(self):
        return f"Solitaire attempt - {self.move_uci} (ply {self.ply})"


class GroupSession(models.Model):
    """
    Sala de entrenamiento en vivo (multijugador) sobre Chess Solitaire.

    Agrupa a varios jugadores que entrenan la **misma** partida y el mismo
    color, cada uno a su ritmo. El visor (URL pública con ``viewer_token``)
    muestra la posición del jugador más atrasado para no revelar jugadas
    futuras a nadie.
    """
    STATUS_WAITING = "waiting"
    STATUS_LIVE = "live"
    STATUS_FINISHED = "finished"
    STATUS_CHOICES = [
        (STATUS_WAITING, "Esperando"),
        (STATUS_LIVE, "En vivo"),
        (STATUS_FINISHED, "Terminada"),
    ]
    COLOR_CHOICES = [
        ("w", "Blancas"),
        ("b", "Negras"),
    ]

    host = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="hosted_group_sessions",
        help_text="Usuario que creó la sala",
    )
    code = models.CharField(
        max_length=12,
        unique=True,
        db_index=True,
        help_text="Código corto para que los jugadores se unan",
    )
    viewer_token = models.CharField(
        max_length=64,
        unique=True,
        db_index=True,
        help_text="Token largo aleatorio del visor público (no adivinable)",
    )
    game_id = models.PositiveIntegerField(
        help_text="ID de la partida en solitaire_games.sqlite3"
    )
    game_fingerprint = models.CharField(
        max_length=40,
        blank=True,
        default="",
        db_index=True,
        help_text="Fingerprint estable de la partida compartida",
    )
    user_color = models.CharField(
        max_length=1,
        choices=COLOR_CHOICES,
        help_text="Color que juegan todos los participantes",
    )
    status = models.CharField(
        max_length=12,
        choices=STATUS_CHOICES,
        default=STATUS_WAITING,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["host", "created_at"]),
        ]

    def __str__(self):
        return f"Sala {self.code} - {self.host}"


class GroupParticipant(models.Model):
    """
    Jugador unido a una sala; referencia su sesión individual de Solitaire.

    La sesión se crea al unirse, con la partida y el color fijados por la
    sala. Único por ``(group_session, user)``: un usuario no puede unirse dos
    veces a la misma sala.
    """
    group_session = models.ForeignKey(
        GroupSession,
        on_delete=models.CASCADE,
        related_name="participants",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="group_participations",
    )
    solitaire_session = models.OneToOneField(
        SolitaireSession,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="group_participation",
        help_text="Sesión individual del jugador dentro de la sala",
    )
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["group_session", "user"],
                name="unique_group_participant",
            )
        ]
        indexes = [
            models.Index(fields=["group_session"]),
        ]

    def __str__(self):
        return f"{self.user} en sala {self.group_session.code}"


class ExternalAccount(models.Model):
    """
    Cuenta externa de partidas vinculada por un usuario (Lichess o Chess.com).

    Guarda el cursor de sincronización propio de cada cuenta para evitar
    volver a descargar partidas ya importadas.
    """
    PLATFORM_LICHESS = "lichess"
    PLATFORM_CHESSCOM = "chesscom"
    PLATFORM_CHOICES = [
        (PLATFORM_LICHESS, "Lichess"),
        (PLATFORM_CHESSCOM, "Chess.com"),
    ]

    STATUS_IDLE = "idle"
    STATUS_SYNCING = "syncing"
    STATUS_ERROR = "error"
    STATUS_CHOICES = [
        (STATUS_IDLE, "Inactiva"),
        (STATUS_SYNCING, "Sincronizando"),
        (STATUS_ERROR, "Error"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="external_accounts",
    )
    platform = models.CharField(max_length=20, choices=PLATFORM_CHOICES)
    username = models.CharField(
        max_length=100,
        help_text="Nombre de usuario normalizado a minúsculas",
    )
    is_active = models.BooleanField(
        default=True,
        help_text="Si la sincronización automática está activada para esta cuenta",
    )
    status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES,
        default=STATUS_IDLE,
    )
    last_synced_at = models.DateTimeField(null=True, blank=True)
    last_attempt_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Último intento de sincronización (éxito o error)",
    )
    last_error = models.TextField(blank=True, default="")
    cursor = models.JSONField(
        default=dict,
        blank=True,
        help_text="Cursor de sincronización de la cuenta (since / last_month)",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "platform", "username"],
                name="unique_user_platform_username",
            )
        ]
        indexes = [
            models.Index(fields=["user", "platform"]),
            models.Index(fields=["is_active"]),
        ]
        ordering = ["platform", "username"]

    def save(self, *args, **kwargs):
        self.username = (self.username or "").strip().lower()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.get_platform_display()}: {self.username} ({self.user})"


class ChessGame(models.Model):
    """
    Partida de ajedrez importada (repositorio central).

    Es independiente de cualquier análisis: los datos derivados de aperturas
    u otros módulos viven en otros modelos/servicios y consultan estas
    partidas. ``result`` está normalizado desde la perspectiva del usuario.
    """
    SOURCE_LICHESS = "lichess"
    SOURCE_CHESSCOM = "chesscom"
    SOURCE_PGN = "pgn"
    SOURCE_CHOICES = [
        (SOURCE_LICHESS, "Lichess"),
        (SOURCE_CHESSCOM, "Chess.com"),
        (SOURCE_PGN, "PGN"),
    ]

    RESULT_WIN = "win"
    RESULT_DRAW = "draw"
    RESULT_LOSS = "loss"
    RESULT_UNKNOWN = "unknown"
    RESULT_CHOICES = [
        (RESULT_WIN, "Victoria"),
        (RESULT_DRAW, "Tablas"),
        (RESULT_LOSS, "Derrota"),
        (RESULT_UNKNOWN, "Desconocido"),
    ]
    COLOR_CHOICES = [
        ("w", "Blancas"),
        ("b", "Negras"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="chess_games",
    )
    account = models.ForeignKey(
        ExternalAccount,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="games",
    )
    source_platform = models.CharField(max_length=20, choices=SOURCE_CHOICES)
    external_game_id = models.CharField(
        max_length=100,
        null=True,
        blank=True,
    )
    played_at = models.DateTimeField()
    white_player = models.CharField(max_length=150, blank=True, default="")
    black_player = models.CharField(max_length=150, blank=True, default="")
    white_rating = models.IntegerField(null=True, blank=True)
    black_rating = models.IntegerField(null=True, blank=True)
    user_color = models.CharField(max_length=1, choices=COLOR_CHOICES)
    result = models.CharField(
        max_length=10,
        choices=RESULT_CHOICES,
        default=RESULT_UNKNOWN,
    )
    result_raw = models.CharField(
        max_length=10,
        blank=True,
        default="",
        help_text="Resultado original: 1-0, 0-1, 1/2-1/2 o *",
    )
    time_control = models.CharField(max_length=50, blank=True, default="")
    time_class = models.CharField(
        max_length=20,
        blank=True,
        default="",
        help_text="bullet, blitz, rapid, classical, correspondence u other",
    )
    eco = models.CharField(max_length=10, blank=True, default="", db_index=True)
    opening_name = models.CharField(max_length=255, blank=True, default="")
    moves = models.JSONField(
        default=list,
        blank=True,
        help_text="Jugadas en UCI (lista) para construir el árbol de aperturas",
    )
    plies = models.PositiveIntegerField(default=0)
    pgn = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["account", "external_game_id"],
                condition=models.Q(
                    account__isnull=False,
                    external_game_id__isnull=False,
                ),
                name="unique_account_external_game",
            )
        ]
        indexes = [
            models.Index(fields=["user", "played_at"]),
            models.Index(fields=["user", "result"]),
            models.Index(fields=["user", "time_class"]),
            models.Index(fields=["user", "eco"]),
            models.Index(fields=["user", "user_color"]),
        ]
        ordering = ["-played_at"]

    def __str__(self):
        return (
            f"{self.white_player} vs {self.black_player} "
            f"({self.played_at:%Y-%m-%d})"
        )


class ImportedGameId(models.Model):
    """
    Registro compacto de IDs externos ya procesados.

    Sobrevive a la retención de partidas para no volver a importar partidas
    que fueron eliminadas por la política de antigüedad/límite.
    """
    account = models.ForeignKey(
        ExternalAccount,
        on_delete=models.CASCADE,
        related_name="imported_ids",
    )
    external_game_id = models.CharField(max_length=100)
    imported_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["account", "external_game_id"],
                name="unique_account_external_id",
            )
        ]
        indexes = [
            models.Index(fields=["account"]),
        ]

    def __str__(self):
        return f"{self.account} - {self.external_game_id}"


class SyncRun(models.Model):
    """
    Registro de ejecución de una sincronización (por usuario o masiva).
    """
    STATUS_RUNNING = "running"
    STATUS_SUCCESS = "success"
    STATUS_PARTIAL = "partial"
    STATUS_FAILED = "failed"
    STATUS_CHOICES = [
        (STATUS_RUNNING, "En curso"),
        (STATUS_SUCCESS, "Completada"),
        (STATUS_PARTIAL, "Parcial"),
        (STATUS_FAILED, "Fallida"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sync_runs",
    )
    status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES,
        default=STATUS_RUNNING,
    )
    started_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True, blank=True)
    accounts_processed = models.PositiveIntegerField(default=0)
    games_imported = models.PositiveIntegerField(default=0)
    games_duplicated = models.PositiveIntegerField(default=0)
    games_deleted = models.PositiveIntegerField(default=0)
    summary = models.JSONField(default=dict, blank=True)
    error = models.TextField(blank=True, default="")

    class Meta:
        indexes = [
            models.Index(fields=["user", "started_at"]),
        ]
        ordering = ["-started_at"]

    def __str__(self):
        return f"Sync {self.started_at:%Y-%m-%d %H:%M} - {self.get_status_display()}"


class MonthlyOpeningStat(models.Model):
    """
    Agregado histórico mensual permanente por apertura, color y ritmo.

    Se actualiza de forma incremental al importar partidas y sobrevive a la
    retención de los PGN originales. Permite comparar periodos aunque las
    partidas hayan sido eliminadas.

    ``time_class`` vacío (``""``) representa el agregado de todos los ritmos.
    """
    COLOR_CHOICES = [
        ("w", "Blancas"),
        ("b", "Negras"),
        ("all", "Todas"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="monthly_opening_stats",
    )
    period = models.DateField(help_text="Primer día del mes")
    eco = models.CharField(max_length=10, blank=True, default="")
    opening_name = models.CharField(max_length=255, blank=True, default="")
    user_color = models.CharField(
        max_length=3,
        choices=COLOR_CHOICES,
        default="all",
    )
    time_class = models.CharField(
        max_length=20,
        blank=True,
        default="",
        help_text="Vacío = agregado de todos los ritmos; si no, blitz/rapid/...",
    )
    games = models.PositiveIntegerField(default=0)
    wins = models.PositiveIntegerField(default=0)
    draws = models.PositiveIntegerField(default=0)
    losses = models.PositiveIntegerField(default=0)
    user_rating_sum = models.IntegerField(default=0)
    opponent_rating_sum = models.IntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "user",
                    "period",
                    "eco",
                    "user_color",
                    "time_class",
                ],
                name="unique_user_period_eco_color_tc",
            )
        ]
        indexes = [
            models.Index(fields=["user", "period"]),
        ]
        ordering = ["-period"]

    def __str__(self):
        return (
            f"{self.user} - {self.period:%Y-%m} - {self.eco or '?'} "
            f"({self.user_color}{'/' + self.time_class if self.time_class else ''})"
        )