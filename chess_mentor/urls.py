from django.urls import path
from django.views.generic import RedirectView

from . import games_views, group_views, solitaire_views, views

urlpatterns = [
    # Home / Dashboard
    path("", views.home, name="home"),

    # Obtener y mostrar el puzzle actual (GET)
    path("puzzle/", views.get_puzzle, name="get_puzzle"),

    # Enviar resultado del puzzle (POST)
    path("puzzle/submit/", views.submit_puzzle, name="submit_puzzle"),
    # History and progress
    path("history/", views.puzzle_history, name="puzzle_history"),
    path("history/<int:cycle_id>/", views.puzzle_history,
         name="puzzle_history_cycle"),
    path("themes/", views.theme_overview, name="theme_overview"),
    path("progress/", views.elo_progress, name="elo_progress"),

    # Training plan config
    path("configurar-plan/", views.training_plan_config,
         name="training_plan_config"),

    # Blitz Tactics
    path("blitz-tactics/", views.blitz_tactics_start, name="blitz_tactics_start"),
    path("blitz-tactics/new/", views.blitz_tactics_new, name="blitz_tactics_new"),
    path("blitz-tactics/puzzle/", views.blitz_tactics_puzzle,
         name="blitz_tactics_puzzle"),
    path("blitz-tactics/submit/", views.blitz_tactics_submit,
         name="blitz_tactics_submit"),
    path("blitz-tactics/results/<int:session_id>/",
         views.blitz_tactics_results, name="blitz_tactics_results"),
    path("blitz-tactics/history/",
         RedirectView.as_view(pattern_name="puzzle_history", permanent=True),
         name="blitz_tactics_history"),

    # Vision Rush
    path("vision-rush/", views.vision_rush_start, name="vision_rush_start"),
    path("vision-rush/new/", views.vision_rush_new, name="vision_rush_new"),
    path("vision-rush/puzzle/", views.vision_rush_puzzle,
         name="vision_rush_puzzle"),
    path("vision-rush/submit/", views.vision_rush_submit,
         name="vision_rush_submit"),
    path("vision-rush/results/<int:session_id>/",
         views.vision_rush_results, name="vision_rush_results"),
    path("vision-rush/history/",
         RedirectView.as_view(pattern_name="puzzle_history", permanent=True),
         name="vision_rush_history"),

    # Entrenamiento libre (no afecta Elo)
    path("free/", views.free_training_start, name="free_training_start"),
    path("free/new/", views.free_training_new, name="free_training_new"),
    path("free/puzzle/<str:puzzle_id>/", views.free_training_puzzle_detail,
         name="free_training_puzzle_detail"),
    path("free/puzzle/", views.free_training_puzzle,
         name="free_training_puzzle"),
    path("free/submit/", views.free_training_submit,
         name="free_training_submit"),
    path("free/skip/", views.free_training_skip, name="free_training_skip"),
    path("free/history/",
         RedirectView.as_view(pattern_name="puzzle_history", permanent=True),
         name="free_training_history"),
    path("free/retry/<str:puzzle_id>/", views.free_training_retry,
         name="free_training_retry"),

    # Documents
    path("documents/", views.documents_list, name="documents"),
    path("documents/upload/", views.document_upload, name="document_upload"),
    path("documents/<int:document_id>/edit/", views.document_edit, name="document_edit"),
    path("documents/<int:document_id>/delete/",
         views.document_delete, name="document_delete"),
    path("documents/categories/", views.categories_list, name="categories"),
    path("documents/tags/", views.tags_list, name="tags"),

    # Chess Solitaire
    path("solitaire/", solitaire_views.solitaire_start,
         name="solitaire_start"),
    path("solitaire/games/", solitaire_views.solitaire_games,
         name="solitaire_games"),
    path("solitaire/new/", solitaire_views.solitaire_new,
         name="solitaire_new"),
    path("solitaire/puzzle/", solitaire_views.solitaire_puzzle,
         name="solitaire_puzzle"),
    path("solitaire/submit/", solitaire_views.solitaire_submit,
         name="solitaire_submit"),
    path("solitaire/abandon/", solitaire_views.solitaire_abandon,
         name="solitaire_abandon"),
    path("solitaire/delete/", solitaire_views.solitaire_delete,
         name="solitaire_delete"),
    path("solitaire/results/<int:session_id>/",
         solitaire_views.solitaire_results, name="solitaire_results"),

    # Salas de entrenamiento en vivo (multijugador)
    path("salas/", group_views.group_session_start,
         name="group_session_start"),
    path("salas/crear/", group_views.group_session_create,
         name="group_session_create"),
    path("salas/unirse/", group_views.group_session_join,
         name="group_session_join"),
    path("salas/elegir-partida/", group_views.group_session_games,
         name="group_session_games"),
    path("salas/<str:code>/retirar/<int:participant_id>/",
         group_views.group_session_remove, name="group_session_remove"),
    path("salas/<str:code>/cerrar/",
         group_views.group_session_close, name="group_session_close"),
    path("salas/visor/<str:token>/", group_views.group_session_viewer,
         name="group_session_viewer"),
    path("salas/visor/<str:token>/estado/",
         group_views.group_session_viewer_state,
         name="group_session_viewer_state"),

    # Analysis
    path("analysis/", views.analysis, name="analysis"),

    # Aperturas y cuentas externas de partidas
    path("aperturas/", games_views.opening_dashboard,
         name="opening_dashboard"),
    path("aperturas/explorador/", games_views.opening_explorer,
         name="opening_explorer"),
    path("aperturas/explorador/nodo/", games_views.opening_explorer_node,
         name="opening_explorer_node"),
    path("aperturas/cuentas/", games_views.accounts_list,
         name="accounts_list"),
    path("aperturas/cuentas/agregar/", games_views.account_add,
         name="account_add"),
    path("aperturas/cuentas/<int:account_id>/toggle/",
         games_views.account_toggle, name="account_toggle"),
    path("aperturas/cuentas/<int:account_id>/eliminar/",
         games_views.account_delete, name="account_delete"),
    path("aperturas/sincronizar/", games_views.sync_now,
         name="sync_now"),
    path("aperturas/apertura/<str:eco>/", games_views.opening_report,
         name="opening_report"),
]
