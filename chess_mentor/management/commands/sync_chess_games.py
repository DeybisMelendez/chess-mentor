from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from chess_mentor.games.service import sync_all_users, sync_user


class Command(BaseCommand):
    help = (
        "Sincroniza las partidas de Lichess/Chess.com de las cuentas activas. "
        "Es idempotente y se puede ejecutar por usuario o para todos."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--user",
            help="Sincroniza solo este usuario (username).",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Ignora el intervalo de sincronización y fuerza la descarga.",
        )

    def handle(self, *args, **options):
        username = options.get("user")
        force = options.get("force", False)
        User = get_user_model()

        if username:
            try:
                user = User.objects.get(username=username)
            except User.DoesNotExist:
                raise CommandError(f"El usuario '{username}' no existe.")

            summary = sync_user(user, force=force)
            self.stdout.write(self.style.SUCCESS(
                f"Usuario {username}: cuentas {summary['accounts_processed']} | "
                f"importadas {summary['games_imported']} | "
                f"duplicadas {summary['games_duplicated']} | "
                f"eliminadas {summary['games_deleted']} | "
                f"errores {len(summary['errors'])}"
            ))
            for error in summary["errors"]:
                self.stderr.write(f"  - {error}")
            return

        totals = sync_all_users(force=force)
        self.stdout.write(self.style.SUCCESS(
            f"Usuarios: {totals['users']} | "
            f"Cuentas: {totals['accounts_processed']} | "
            f"Importadas: {totals['games_imported']} | "
            f"Duplicadas: {totals['games_duplicated']} | "
            f"Eliminadas: {totals['games_deleted']} | "
            f"Errores: {len(totals['errors'])}"
        ))
        for error in totals["errors"]:
            self.stderr.write(f"  - {error}")
