"""The application itself: the FastAPI app, its routes and its background workers."""

import logging

from fastapi import FastAPI

import core_context
import foundation_runtime
import memory_maintenance_trigger_runtime
from browser_guard_runtime import BrowserGuard
from cepuk_watch_runtime import start_lab_watch
from computer_control_runtime import start_power_watch
from floating_icon_runtime import start_floating_icon
from infra.project_layout import ensure_project_layout
from main_route_registration_runtime import register_main_routes
from main_time_runtime import start_session_summary_worker
from phone_access_runtime import start_phone_door
from program_book_chat_runtime import start_reading
from semantic_writeback_runtime import semantic_writeback, start_semantic_writeback_worker
from speed_journal_runtime import start_speed_journal_worker
from stats_runtime import _stats_for
from update_runtime import start_update_watch

app = FastAPI(title="Cepuk", version="1.0")
app.add_middleware(BrowserGuard)


def prepare_home() -> None:
    """A new home gets its memory before the first page asks for it, not with the first message."""
    ensure_project_layout(core_context.project_dir(foundation_runtime.DEFAULT_PROJECT), brief={})


app.add_event_handler("startup", prepare_home)
for _start_worker in (start_session_summary_worker, start_speed_journal_worker,
                      start_semantic_writeback_worker, start_lab_watch,
                      start_update_watch, start_power_watch, start_floating_icon,
                      start_reading, start_phone_door):
    app.add_event_handler("startup", _start_worker)

chat_auto = register_main_routes(
    app,
    stats_fn=_stats_for,
    semantic_writeback_fn=semantic_writeback,
)

# The nightly care of the memory runs by itself, unless the project turns it off in working.yaml.
# A failure here must not keep the household from talking to Cepuk.
try:
    memory_maintenance_trigger_runtime.start_maintenance_scheduler(
        enabled=memory_maintenance_trigger_runtime.memory_auto_enabled(
            foundation_runtime._p(None)))
except Exception:  # noqa: BLE001
    logging.getLogger(__name__).exception("the memory maintenance scheduler did not start")
