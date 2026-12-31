# How Cepuk works

Cepuk is one FastAPI server with an SQLite file for each project and a language model that runs on the
same computer. This page follows a message from the browser to the answer and then names the parts
around it. A reference like `family_runtime.py:members` points at a function, class or constant you can search for; every such name is
checked by a test. What each module is for stands in [CODE_MAP.md](CODE_MAP.md).

One idea explains most of the code: **the model understands, the program carries out.** The model
decides what a person means and what should happen. The program does it, checks it, asks before anything
that could destroy something, and is the only one who may say “done”.

## Start

- `main.py` is the entry point, `main_impl.py:app` the application. Its background workers write summaries
  and facts, watch for updates and look after the memory.
- `browser_guard_runtime.py:BrowserGuard` refuses requests a foreign web page sends through the browser of
  somebody in the home. A home that is opened under a name of its own writes that name into
  `http.names`.
- The addresses are registered by `main_route_registration_runtime.py:register_main_routes`, the pages live
  in `routes/`.
- Settings have one reader, `cepuk_settings_runtime.py:get`. All of them are explained in
  `config/cepuk.example.yaml`.
- `model_profile_runtime.py:active_profile` says which model answers; the installer has chosen it for the
  graphics card it found.

## The way of a message

The chat page posts to `/v1/chat_jobs` (`chat_jobs_runtime.py:start_job`), so that it can show what Cepuk is
doing. The work is the same as for a direct `POST /v1/chat_auto`, `routes/chat_routes.py:register_chat_routes`:

1. During game mode nothing may ask the model, and the answer says so (`game_mode_runtime.py:is_on`).
2. A long letter, plain conversation and questions about the past go to the model at once
   (`chat_conversation_router_runtime.py:route_message`).
3. A card of experience that waits for a yes gets its answer (`mesh_chat_runtime.py:pending_card_answer`).
4. **Understanding.** `skills_registry_runtime.py:understand` shows the model the skills of this home and asks
   which one is meant, with which details and how sure it is. When it is unsure it asks one question
   back. `routes/chat_routes.py:understanding_answer` then lets the skill do its work: notes, shopping list,
   weather, clothing, time, memory, updates and whatever the plugins add. When only a part of the message is
   for a skill (“put tea on the list and tell me a joke”), the skill does its part first and the model answers
   the rest; the person gets both in one answer.
5. When understanding found nothing, or the model could not answer in time, a few careful rules get
   their turn: notes, several requests in one message (`chat_multi_request_runtime.py:execute_multi_request`),
   time, weather and the gates of the plugins.
6. `chat_phase_runtime.py:run_chat_phase_chain` first settles an open question (“Shall I clear the list?”,
   “Shall I forget this?”), then commands and an agreed plan. Everything else is a talk with the
   model.

Voice takes the same way: `routes/upload_routes.py:upload_file` stores the clip and `stt_runtime.py:transcribe` turns
it into words; `tts_runtime.py:synthesize` speaks the answer. Both only talk to speech servers named in the
settings.

## The talk with the model

`context_runtime.py:build_context` collects what matters for this message and
`context_runtime.py:format_messages_for_llm` turns it into the prompt: rules, the person, facts, notes, earlier
talks, attachments, lessons, the time. Each part is limited in length and an empty part is left out.

`llm_runtime.py:llm_auto` asks the model for one of three things:

- **a reply**, which passes the honesty guards below;
- **a plan**, a list of actions from `foundation_runtime.py:ALLOWED_TOOLS`. Actions that only look at something are
  carried out immediately and their result goes back to the model, up to `llm_runtime.py:MAX_LOOKS` times, so it
  can look first and act then;
- **a hand-over**, when the message belongs to a skill after all.

A plan with a mistake in it is not repaired by guessing. The model hears what is wrong and writes it
again; a cut-off action is never run.

A task without a ready skill can go through a longer loop of plan, tool, look and correction:
`thinking_loop_runtime.py:run_thinking_loop`.
It writes nothing itself: `thinking_loop_runtime.py:propose_change` only notes what should be written, and the
result becomes a plan that waits for a yes like any other. `thinking_loop_runtime.py:propose_trash` does the same for
one file of the computer itself: `trash_runtime.py:tool_trash_file` moves it to the trash of the system, only for the
owner, only the very file the question was about, and never deletes anything.

## Doing something

1. `tool_validation_runtime.py:validate_action` checks the shape of every action.
2. `sandbox_policy_runtime.py:action_denied` is the floor no mode and no yes can open. Paths are kept inside the
   allowed folders by `infra/tool_runtime.py:safe_join`, and Cepuk's own records cannot be touched as files
   (`infra/tool_runtime.py:own_name`). Private notes, the memory, keys and settings are not read out to anybody:
   `infra/tool_runtime.py:kept_from_people`.
3. `trust_policy_runtime.py:plan_needs_card` decides from the *class* of the action, never from words, whether to
   ask. The owner chooses how much happens without a question (`trust_mode_runtime.py:trust_mode`); deleting,
   putting a file into the trash, changing the system and sending something out are always asked about.
4. `plan_answer_runtime.py:answer_plan` shows the card or runs the plan. `action_execution_runtime.py:run_action_set` runs
   it step by step, `tool_dispatch_runtime.py:execute_action` calls the tool and writes the journal
   (`execution_observability_runtime.py:emit_execution_event`).
5. `action_format_runtime.py:format_human_exec_reply` tells what really happened, from the results.

Foreign code runs only through `trust_policy_runtime.py:run_risk_work`: a throwaway folder that sees
nothing of the home, and an honest failure where the operating system offers no protection.

Phones and tablets come in by a door of their own, `phone_access_runtime.py:Door`: a second listener at the address of the
computer in the home network, open only after a yes. A device needs a key, which it gets once for the code on the screen of
the computer (`/phone`); of the key only a fingerprint is kept. The door on the computer itself is the same as ever.

A program the model writes itself is made in the workshop, `workshop_tool_runtime.py:tool_workshop`: after one yes
`workshop_runtime.py:work` writes, runs, reads the errors and corrects in rounds. The program runs in
`closed_python_runtime.py:run`, a Python built for WebAssembly that sees one folder with copies of the files, has no
network and no other programs, and is stopped at a limit of time, memory and disk. Only checked results are handed to
the person. Long work can be stopped by the person: `progress_runtime.py:stoppable`. A finished program is started by
a button under the answer and runs in the same closed Python, `program_run_runtime.py:run`: nobody needs Python for it.
A page from the workshop keeps what is written into it on this computer, not in the browser of one phone, and it can start
the program that lies beside it, for a real Excel file for example: `made_pages_runtime.py:shown` gives it the bridge
(`web/page_bridge.js`) with a secret of its own, `made_pages_runtime.py:run` starts the program. A changed page stays in its
place, the earlier version goes into a folder beside it. `made_formulas_runtime.py:faults` tells the model which formulas of
a table Excel would refuse, `:hidden` which values lie under a chart, and `:total_off` a sum
that was written over the last row. What is still wrong with a file is told again until a run makes it without that. A small model takes a page with a file in steps of its
own: `workshop_runtime.py:_before_the_page` holds the page back until the program beside it has made a real file from an example.
`workshop_runtime.py:_as_sent` tries that program once more with the example in the forms a browser really sends (a date field
sends 2026-08-03 in every language). A finished page is used before the person gets it: `page_trial_runtime.py:tried` opens it in a
stand-in for a browser (`web/page_trial.js`, inside a small JavaScript engine that is loaded once and runs in the same kind of closed
room), fills in its fields, presses its buttons and opens it again. `page_trial_runtime.py:wrong_in` tells the model which line broke
off or which button does nothing, `workshop_runtime.py:_with_real` runs the program with what the page really sent. Without the engine,
or where a page uses what the stand-in does not know, nothing is said. `made_pages_runtime.py:run` calls a table without a single entry a failure.

## Honesty

- `chat_honesty_runtime.py:sanitize_unexecuted_claim` stops the model from claiming work nobody did.
- `answer_provenance_runtime.py:apply_provenance_check` looks at every date, number and place an answer states about a
  member of the family. What was not in the prompt is marked as an assumption.
- `self_check_runtime.py:run_checks` compares every night what Cepuk is meant to do with what the data shows,
  kept promises included (`self_check_runtime.py:find_promises`).

## Memory

Everything lies in `projects/<project>/memory.sqlite` (`core_context.py:project_db_path`) and never leaves the
computer.

- **Writing.** `memory_runtime.py:add_episode` keeps each turn. After the answer, in the background,
  `semantic_writeback_runtime.py:defer_semantic_writeback` lets the model take out what is worth keeping, and
  `owner_facts_update_runtime.py:update_owner_facts` replaces facts that a new statement has made untrue.
  `memory_secrets_runtime.py:redact_secrets` hides passwords and keys first.
- **Reading.** `foundation_runtime.py:semantic_retrieve` searches by words, `memory_embed_runtime.py:semantic_search` by
  meaning, and `memory_retrieval_policy_runtime.py:collect_typed_memory_packet` brings facts, wishes and goals. For a
  question about the past `memory_recall_runtime.py:recall_deep` goes through old talks as well.
- **Care.** `memory_maintenance_trigger_runtime.py:maintenance_tick` runs once a minute and does its work only while
  nobody talks: it sums up old talks (`memory_digest_runtime.py:build_digests`), sorts them into topics
  (`memory_topics_runtime.py:rebuild_topics`) and reviews the day (`nightly_review_runtime.py:run_review`).
- **Learning.** When a person corrects Cepuk, `correction_lesson_runtime.py:observe_owner_turn` writes a lesson that
  returns in a similar situation.
- **Thinking between talks.** `reflection_runtime.py:think_between_talks` goes over what was said, a few times a day
  at most. It can be switched off.
- **Forgetting.** `memory_request_runtime.py:handle_memory_request` names what would be forgotten and waits for a yes.

## The family

`family_runtime.py:members` reads who lives here from `family.json`; without that file there is one person, the
owner. Every memory carries the id of the person it came from.

**Know this limit:** the device says who is speaking, and the server believes it. There is no login.
Cepuk is made for a home network, so do not open its port to the internet.

## Pages and the wall panel

`home_page_runtime.py:render_home_page` and the cards of `home_cards_runtime.py:cards` make up `/home`,
`panel_runtime.py:render_panel_page` the quiet page for a tablet on the wall. Every page speaks Russian, German and
English. Names, icons and the film come from `brand_identity_runtime.py:head` and
`routes/brand_routes.py:register_brand_routes`. How long answers take is measured by `speed_journal_runtime.py:record_chat_answer`
and shown on `/speed`.

## Plugins

`plugin_runtime.py:load_plugins` loads what stands under `plugins.enabled` in the settings. A plugin gets a
`plugin_runtime.py:Api` and may add skills, cards, pages, steps in the background, blocks for the prompt and tools
for the thinking loop. One that fails is left out and the rest keeps working.
[PLUGINS.md](PLUGINS.md) shows how to write one. Devices need none: `home_assistant_runtime.py:tool_home_action`
switches what Home Assistant knows, after a question. The computer Cepuk runs on needs none either:
`computer_control_runtime.py:validate_computer_action` lets only a fixed list of things through, never a command line,
and `computer_system_runtime.py:power` and its neighbours know the commands of Windows, macOS and Linux.

## Mesh

Homes can share experience, not data and not commands. Mesh has no default: until somebody has
chosen, it stays silent (`mesh_policy_runtime.py:mesh_choice`).

1. `mesh_card_runtime.py:propose_card` shows the whole card to the owner. Only after a yes does it lie ready.
2. `mesh_exchange_runtime.py:run_mesh_exchange` sends and fetches at most once an hour: over the public board
   (`mesh_board_runtime.py:exchange`), or, for friends who have one, over a private git repository. The home only
   calls out; it never accepts a connection. The board stores and checks signatures; it decides nothing for a home.
   A yes given to friends is no yes to the board: `mesh_choice` asks anew.
3. `mesh_transport_runtime.py:injection_findings` puts cards with smuggled commands into quarantine.
4. `mesh_proof_runtime.py:run_card_check` asks the model of this home the question of the card, together with
   its experience, and signs the result. The model may refuse what is false or dangerous. A card is never a program: one that carries code is refused.
5. `mesh_utility_runtime.py:experience_hint` gives a proven card to the model as a hint. The
   model is asked only about the few cards that are near the message (`mesh_utility_runtime.py:_fitting`).

`mesh_policy_runtime.py:verify_build` compares the files with the signed list of the release. A changed core
keeps working at home but takes no part in Mesh.

## Installing, updating, removing

- `install_script_runtime.py:Installer` is the one installer for Linux, macOS and Windows. It looks at the computer
  first (`install_requirements_runtime.py:problems`) and writes down everything it changes
  (`install_ledger_runtime.py:record`).
- `cepuk_service_runtime.py:main` starts, stops and keeps Cepuk running.
- `update_runtime.py:check` reads a signed list of versions, `update_runtime.py:install` prepares the new one, and
  `update_install_runtime.py:run_job` swaps the files from outside. When the new version does not answer, the old
  one returns.
- `uninstall_runtime.py:uninstall` removes what the ledger names, keeps foreign files and offers a copy of the
  memory.

## The lab

An owner can connect a second computer on which Cepuk works on longer tasks. The connection is a
single command, `mission_runtime.py:mission_command_path`; without it everything about the lab stays silent.
`cepuk_watch_runtime.py:watch_once` watches the tasks, `lab_question_runtime.py:deliver_notifications` brings their questions
into the chat, and `/mind` shows what was decided and why (`cepuk_mentor_runtime.py:mind_page`).
