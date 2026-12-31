#!/usr/bin/env python3
"""Connects every route module and the plugins to the application."""

from __future__ import annotations

from typing import Any, Callable

import plugin_runtime


def register_main_routes(
    app: Any,
    *,
    stats_fn: Callable[..., Any],
    semantic_writeback_fn: Callable[..., Any],
) -> Any:
    from routes.basic_routes import register_basic_routes
    from routes.status_json_routes import register_status_json_routes
    from routes.status_page_routes import register_status_page_routes
    from routes.memory_routes import register_memory_routes
    from routes.working_routes import register_working_routes
    from routes.upload_routes import register_upload_routes
    from routes.files_routes import register_files_routes
    from routes.tts_routes import register_tts_routes
    from routes.voice_filler_routes import register_voice_filler_routes
    from routes.chat_routes import register_chat_routes
    from routes.chat_jobs_routes import register_chat_jobs_routes
    from routes.chat_messages_routes import register_chat_messages_routes
    from routes.notes_routes import register_notes_routes
    from routes.mind_routes import register_mind_routes
    from routes.speed_routes import register_speed_routes
    from routes.home_routes import register_home_routes
    from routes.brand_routes import register_brand_routes
    from routes.panel_routes import register_panel_routes
    from routes.update_routes import register_update_routes
    from routes.floating_icon_routes import register_floating_icon_routes
    from routes.phone_routes import register_phone_routes
    from routes.phone_help_routes import register_phone_help_routes
    from routes.computer_routes import register_computer_routes

    register_basic_routes(app)
    register_status_json_routes(app)
    register_status_page_routes(app)
    register_memory_routes(app)
    register_working_routes(app)
    register_upload_routes(app)
    register_files_routes(app)
    register_tts_routes(app)
    register_voice_filler_routes(app)
    register_chat_jobs_routes(app)
    register_chat_messages_routes(app)
    register_notes_routes(app)
    register_mind_routes(app)
    register_speed_routes(app)
    register_home_routes(app)
    register_brand_routes(app)
    register_update_routes(app)
    register_floating_icon_routes(app)
    register_phone_routes(app)
    register_phone_help_routes(app)
    register_computer_routes(app)
    # The plugins add the routes of what they brought (the /places page, the sell pages);
    # a plugin that is not attached simply adds nothing.
    plugin_runtime.register_routes(app)

    # The wall panel stands next to the plugins: the page and its cards are the core's own.
    register_panel_routes(app)

    return register_chat_routes(app, stats_fn, semantic_writeback_fn)
