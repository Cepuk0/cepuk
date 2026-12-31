# Writing a plugin for the core

The core (chat, memory, voice, the gates, the lab, `/home`) starts and works with **no
plugins at all**. Anything built for one household — the cleaning robot, the sale
preparation, and so on — is a plugin that hands the core a few things at start-up. The
core only knows that plugins exist; it does not know what they can do. When a plugin's
directory is absent, the core simply runs without it: no card, no route, and a message
about that tool goes to the model as an ordinary conversation instead of an error.

## Where a plugin lives

A plugin is a directory `plugins/<name>/` carrying a single registration file
`plugins/<name>/plugin.py` (and an empty `plugins/<name>/__init__.py`). The core lists
every directory that holds a `plugin.py`; that list *is* the switch. Removing the
directory disables the plugin — there is no flag to flip. A plugin that fails to import
is reported and skipped; the core carries on with the others.

## What a plugin says: `register(api)`

The core imports `plugins/<name>/plugin.py` and calls `register(api)`. The `api` object
offers exactly these methods — nothing else of the core is public:

- `api.add_chat_gate(name, gate, slot)` — a chat gate `(name, gate)` placed at a `slot`
  in the gate order (for example `after_weather`, `after_notes`). The gate is asked on the
  way to the model.
- `api.add_followup(fn)` — `fn(text, project) -> str`; a follow-up line appended after an
  answer, empty for none.
- `api.add_command_recognizer(fn)` — `fn(text, language) -> bool`; claims a message as the
  plugin's own command so understanding treats it as known.
- `api.add_understanding_hint(fn)` — `fn(text) -> bool`; the message may be about the plugin, in
  words its examples do not have (another language): the model gets to read it. It decides nothing.
- `api.add_skill(name, entry)` — adds an entry to the skill registry (the same registry
  the mission skills use; a plugin does not start a second one).
- `api.add_home_card(key, handler, link="", labels=None, seconds=None, silent=None)` — a
  `/home` card. `handler(project, language) -> block`, `link` the page it opens, `labels`
  its name per language, `seconds` the read cap, `silent` the phrase of a timeout.
- `api.add_routes(fn)` — `fn(app)`; the plugin adds its own HTTP routes to the app, only
  while it is attached.
- `api.add_watch_step(name, fn)` — `fn(project, now)`; a background step the watch calls once
  per look. The watch keeps running when a step raises.
- `api.add_context_block(key, header, fn)` — `fn(project) -> str`; what the model should know
  about the plugin's own state. It is read for every message and shown to the model under
  `header`; an empty answer shows nothing, and a block that raises is logged and skipped.
- `api.add_loop_tool(spec, run, private=False)` — a tool the model may choose while it works a
  task out step by step. `spec` is what the model reads (`name`, `description`, `args`),
  `run(project, user_id, args) -> dict` does it; what a `private` tool returned never goes into
  an experience card.

A skeleton on the robot example (this is shape, not the real robot code):

```python
# plugins/robot/plugin.py
def _routes(app):
    from . import routes_places
    routes_places.register_places_routes(app)   # the /places page and its JSON

def register(api):
    api.add_chat_gate("robot", handle_robot_question, "after_weather")
    api.add_followup(saved_places_followup)
    api.add_command_recognizer(recognizes_robot_words)
    api.add_skill("robot", {"description": "...", "executor": "..."})
    api.add_home_card("robot", robot_card, link="/places",
                      labels={"ru": "Robot", "en": "Robot"}, seconds=8.0)
    api.add_routes(_routes)
```

When the directory is gone, none of this happens: there is no `robot` key in `/home/api`,
no `robot` chip on the page, `/places` answers 404, and a sentence about the vacuum
cleaner reaches the model.

## The one rule: never gate ahead of the model

A plugin must not add a new keyword gate that answers **before the model**. A message the
plugin has not learned belongs to ordinary understanding: the model answers it, or asks
the person to say it differently in human words — never "command unknown" and never a
"robot not connected"-style phrase for a tool that is simply not installed. Gates go to a
`slot` and only for messages the plugin's own recognizers claim.

## How to check a plugin

- `pytest` — the plugin's own tests plus the core's; a plugin's tests import the plugin
  package, the core never does.
- `GET /home` and its card API — the card shows up only while the plugin is attached; with
  the directory removed the card is gone and the page still answers 200.
- `POST /v1/chat_auto` — with the plugin off, its sentences reach the model instead of a
  gate; with the plugin on, the gate answers as before.
- To exercise the no-plugin state in a test: `plugin_runtime.reset(plugins_dir="<empty
  dir>")`, then `plugin_runtime.reset()` (no argument) to bring the project's own plugins
  back, so the test does not leak into other files.

A plugin keeps its secrets (tokens, device ids, room names of one household) outside the
repository — in the running service's own private settings — and never hard-codes them in
`plugin.py` or in this document.
