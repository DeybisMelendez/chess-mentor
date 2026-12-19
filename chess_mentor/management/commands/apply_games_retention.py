from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from chess_mentor.games.service import apply_retention
from chess_mentor.models import ChessGame


class Command(BaseCommand):
    help = (
        "Aplica la política de retención de partidas: máximo 500 recientes "
        "por usuario (límite conjunto) y antigüedad máxima de 12 meses. "
        "Las estadísticas históricas mensuales y los IDs importados se "
        "conservan."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--user",
            help="Aplica la retención solo a este usuario (username).",
        )

    def handle(self, *args, **options):
        username = options.get("user")
        User = get_user_model()

        if username:
            try:
                user = User.objects.get(username=username)
            except User.DoesNotExist:
                raise CommandError(f"El usuario '{username}' no existe.")
            deleted = apply_retention(user)
            self.stdout.write(self.style.SUCCESS(
                f"Usuario {username}: {deleted} partida(s) eliminada(s)."
            ))
            return

        user_ids = (
            ChessGame.objects.values_list("user_id", flat=True).distinct()
        )
        total = 0
        for user in User.objects.filter(id__in=user_ids):
            deleted = apply_retention(user)
            total += deleted
            self.stdout.write(
                f"{user.username}: {deleted} partida(s) eliminada(s)."
            )
        self.stdout.write(self.style.SUCCESS(
            f"Total: {total} partida(s) eliminada(s)."
        ))
