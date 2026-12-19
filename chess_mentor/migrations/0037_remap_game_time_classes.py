from django.db import migrations


def remap_time_classes(apps, schema_editor):
    """
    Recalcula ``time_class`` de las partidas cronometradas existentes según
    los nuevos límites (rapid < 60 min, classical >= 60 min), usando el tiempo
    inicial guardado en ``time_control``.

    Solo se remapean ``bullet``/``blitz``/``rapid``/``classical``;
    ``correspondence`` y ``other`` se dejan intactos.
    """
    ChessGame = apps.get_model("chess", "ChessGame")
    standard = {"bullet", "blitz", "rapid", "classical"}
    to_update = []

    for game in ChessGame.objects.filter(time_class__in=standard).iterator():
        raw = (game.time_control or "").strip()
        if not raw or "/" in raw:
            continue
        initial_part = raw.split("+")[0]
        try:
            initial = int(float(initial_part))
        except (TypeError, ValueError):
            continue

        if initial < 180:
            new_class = "bullet"
        elif initial < 480:
            new_class = "blitz"
        elif initial < 3600:
            new_class = "rapid"
        else:
            new_class = "classical"

        if new_class != game.time_class:
            game.time_class = new_class
            to_update.append(game)
        if len(to_update) >= 500:
            ChessGame.objects.bulk_update(to_update, ["time_class"])
            to_update = []

    if to_update:
        ChessGame.objects.bulk_update(to_update, ["time_class"])


def noop(apps, schema_editor):
    """El remapeo no es reversible: no se conserva el valor anterior."""
    pass


class Migration(migrations.Migration):

    dependencies = [
        (
            "chess",
            "0036_remove_monthlyopeningstat_unique_user_period_eco_color"
            "_and_more",
        ),
    ]

    operations = [
        migrations.RunPython(remap_time_classes, noop),
    ]
