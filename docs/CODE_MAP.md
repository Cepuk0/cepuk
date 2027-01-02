# Code map of Cepuk

Written by a program from the sources; do not edit it by hand.
Fingerprint of the sources: ed4bb95f5eed

## action_execution_runtime (99 lines)
Runs a stored action set: checks that it may run, then does its actions one by one.

Used by: chat_exec_runtime, plan_answer_runtime

- Run the actions in order and stop at the first failure. `run_action_set(project, action_set_id)` — action_execution_runtime.py:64

## action_format_runtime (461 lines)
Tells a person in plain words what a plan will do and what came out of it.

Used by: action_execution_runtime, action_status_runtime, chat_exec_runtime, chat_phase_runtime, context_runtime, llm_runtime, made_files_runtime, made_pages_runtime, plan_answer_runtime

- Whether these words end with the question that only the program asks, below a plan. `asks_for_a_yes(text)` — action_format_runtime.py:110
- What the model said itself and the plan below it, which the program wrote. No plan: all of it is its own. `own_words_and_plan(text)` — action_format_runtime.py:115
- Plain human words for a pending confirmation: what will be done + yes/no in the user's language. `format_human_reply(action_set_id, base, actions, context_path, language, replaced, left)` — action_format_runtime.py:148
- A refusal of the tools in the words of the person, or nothing when it is not a known one. `refusal(said, language)` — action_format_runtime.py:368
- The answer to a plan that ran at once: what was read is shown, the rest is told in words. `format_shown_reply(tool_calls, language)` — action_format_runtime.py:403
- Human words for the result of executed actions: 'Готово: файл notes.txt записан'. `format_human_exec_reply(tool_calls, language)` — action_format_runtime.py:417

## action_runtime (89 lines)
Stores a plan of actions and moves it from status to status.

Used by: action_execution_runtime, action_status_runtime, chat_phase_runtime, memory_request_runtime, notes_runtime, plan_answer_runtime, routes.chat_routes, routes.status_json_routes, shopping_list_runtime

- `save_action_set(project, session_id, user_id, context_path, user_message, reply, needs_approval, actions, status, meta)` — action_runtime.py:22
- `load_action_set(project, action_set_id)` — action_runtime.py:65
- `update_action_set_status(project, action_set_id, status)` — action_runtime.py:76

## action_status_runtime (190 lines)
Finds the plan that waits for an answer, says what it is about, and closes plans nobody answered.

Used by: chat_deterministic_runtime, chat_exec_runtime, chat_llm_runtime, chat_phase_runtime, floating_icon_runtime, plan_answer_runtime, routes.status_json_routes, routes.upload_routes, self_check_runtime

- From when on a question, and a plan that is the last word, can be answered. The first is the `since(now)` — action_status_runtime.py:30
- The freshest open plan the owner may still confirm; None when nothing `get_last_executable_action_set_id(project, session_id, user_id, context_path)` — action_status_runtime.py:39
- Whether a plan that was carried out deleted or moved a file of this name; "": any file at all. `file_was_changed(project, name)` — action_status_runtime.py:57
- Whether a plan of this talk was never answered, however long ago it was offered. `has_open_action_set(project, session_id, user_id, context_path)` — action_status_runtime.py:70
- Every 'pending'/'planned' action_set older than the answer window is `close_stale_action_sets(project)` — action_status_runtime.py:83
- What waits for the person's word, in their language; nothing waiting is said plainly. `describe_pending(project, session_id, user_id, context_path, language)` — action_status_runtime.py:118
- The person asked something about the plan: the time for a yes begins anew with the answer. `wait_on(project, session_id, user_id, context_path)` — action_status_runtime.py:130
- A yes means the plan that was shown last: those before it wait no longer. `close_earlier_plans(project, session_id, user_id, context_path, newest)` — action_status_runtime.py:137
- Cancel all pending action sets in the current project/session/user/context. `cancel_all_pending_action_sets(project, session_id, user_id, context_path)` — action_status_runtime.py:156

## answer_provenance_runtime (358 lines)
Marks what Cepuk only assumes about a person of the family, so that it never sounds like a fact.

Used by: cepuk_mentor_runtime, chat_llm_runtime

- The short mark appended to an unsourced sentence, in that language. `annotation_phrase(language)` — answer_provenance_runtime.py:84
- Names and nicknames of the family people (family.json) plus the owner's name. `family_person_names(project)` — answer_provenance_runtime.py:94
- Concretions that stand in the same sentence as a family person's name. `person_concretions(reply, names)` — answer_provenance_runtime.py:183
- True when the prompt the model really got contains this concrete. `is_sourced(concrete, prompt_text)` — answer_provenance_runtime.py:202
- True when the sentence itself marks its content as an assumption. `has_assumption_marker(sentence)` — answer_provenance_runtime.py:210
- Mark every unsourced, unmarked person concretion; return (text, cases). `annotate_concretions(reply, prompt_text, names, language)` — answer_provenance_runtime.py:224
- files/mind/provenance.jsonl — next to the other mind journals. `provenance_journal_path(project)` — answer_provenance_runtime.py:249
- Append one JSON line per case: ts, mode, name, concrete, sourced, annotated `log_cases(project, cases, mode)` — answer_provenance_runtime.py:254
- The self-confidence metric of the last 24h the owner reads on /mind: over `day_metrics(project, now)` — answer_provenance_runtime.py:294
- The whole-answer mark of reflect mode: the reply starts with the banner `with_reflect_banner(reply, language)` — answer_provenance_runtime.py:337
- The after-answer guard of the chat path; reflect mode leaves the reply alone. `apply_provenance_check(reply, prompt_text, project, user_id, language, mode)` — answer_provenance_runtime.py:347

## api_models (67 lines)
The shapes of the requests and answers of the chat, memory and notes API.

Used by: chat_jobs_runtime, chat_response_runtime, plan_answer_runtime, routes.chat_jobs_routes, routes.chat_routes, routes.memory_routes, routes.notes_routes, routes.working_routes

## attachments_runtime (370 lines)
Read attachments the owner sends in chat (files mount: inbox/<date>/<name>): text, pdf, docx, xlsx, images via the vision model, audio via the STT server.

Used by: chat_deterministic_runtime, context_runtime, infra.tool_runtime, routes.upload_routes, skills_registry_runtime, workshop_runtime

- Real binary-ness from the bytes: a zero byte in the head is binary; text is not. `is_probably_binary(head)` — attachments_runtime.py:54
- A known binary extension or a magic signature is binary even without zero `looks_binary(path, head)` — attachments_runtime.py:78
- What was read from this picture since the program started, "" when it was not looked at. `picture_seen(project, path)` — attachments_runtime.py:292
- A document of any place as text; None for what holds none, such as a picture. `text_of(full)` — attachments_runtime.py:300
- `read_attachment(project, path, max_chars, language, duration, expecting_answer)` — attachments_runtime.py:313

## audio_normalize_runtime (103 lines)
Quiet audio normalization: ffmpeg (loudnorm) when a ffmpeg binary is available, otherwise the original file.

Used by: stt_runtime

- Level of the recorded input: the RMS of its int16 samples, 0.0 silence to 1.0 full scale. `input_level(path)` — audio_normalize_runtime.py:22
- The ffmpeg binary to use: AGENT_CORE_FFMPEG (default "ffmpeg"), None when it is not available. `ffmpeg_binary()` — audio_normalize_runtime.py:57
- Normalize quiet audio with the loudnorm filter; never fail — always returns a usable path. `normalize(path)` — audio_normalize_runtime.py:71

## brand_identity_runtime (191 lines)
Cepuk page identity: the brand word, the title of every page, and the head links.

Used by: home_page_runtime, routes.basic_routes, status_page_runtime

- The tab title of a page: brand word alone for the chat, `Cepuk · <page>` otherwise. `brand_title(page)` — brand_identity_runtime.py:84
- The three links every served page must carry: the favicon, the manifest, apple-touch-icon. `head_links()` — brand_identity_runtime.py:90
- A short mark of what the brand scripts and the film contain: it changes only with them. `scripts_version()` — brand_identity_runtime.py:106
- The page with that mark in the address of every brand script it loads. `with_current_scripts(page)` — brand_identity_runtime.py:115
- The meta a page carries so its client script knows which build it was served with. `version_meta()` — brand_identity_runtime.py:124
- The banner script as one text, read from `web/brand/update.js` and remembered per path. `update_js_text()` — brand_identity_runtime.py:138
- The update banner, inline in the page, with the name of the file it comes from. `update_script()` — brand_identity_runtime.py:148
- The head block a page renders: title, brand links, and the update-banner meta + script. `head(page)` — brand_identity_runtime.py:156
- The install document: app id and scope, name, three-purpose icons, dark colors, start page. `manifest()` — brand_identity_runtime.py:166
- The manifest as it is written in `web/manifest.webmanifest`. `manifest_text()` — brand_identity_runtime.py:184
- The manifest file as the browser reads it; the file is the answer, not this module. `read_manifest()` — brand_identity_runtime.py:189

## browser_guard_runtime (102 lines)
Keeps foreign web pages away from the Cepuk of this home.

Used by: main_impl, phone_access_runtime

- `is_home_name(name)` — browser_guard_runtime.py:61
- The browser itself says where a request comes from. An older one, or a page without https, `from_foreign_page(headers)` — browser_guard_runtime.py:71

## build_version_runtime (213 lines)
The build label the server advertises: WHEN the last deploy happened, not when we booted.

Used by: brand_identity_runtime, install_script_runtime, mesh_chat_runtime, mesh_proof_runtime, routes.basic_routes

- Deploys of `repo` (the app checkout by default), newest first, at most `limit`. `deploy_commits(repo, limit)` — build_version_runtime.py:134
- What a person reads as the version: "04.12 22:11 · <short hash>" of the last deploy. `version_line(repo)` — build_version_runtime.py:148
- What came with every version, newest first, as the releases tell it: `version`, `date` and `whats_new(repo)` — build_version_runtime.py:160
- The version of a released build; "" in a checkout of the source code. `released_version(repo)` — build_version_runtime.py:170
- The build label for the whole system: the released version, the last deploy, else honest `build_version()` — build_version_runtime.py:178
- The HTML of the version line and "What's new" for the bottom of the settings gear. `settings_version_block(repo, language)` — build_version_runtime.py:188

## by_heart_runtime (71 lines)
Dates that a made program takes as given, though nobody named them.

Used by: workshop_tool_runtime

- The dates in the programs that stand neither in the words of the person nor in the text of the files. `dates(programs, said, files, today)` — by_heart_runtime.py:59
- `written(one, language)` — by_heart_runtime.py:70

## cepuk_mentor_runtime (684 lines)
The channel with the mentor and the page of thinking.

Used by: answer_provenance_runtime, cepuk_watch_runtime, chat_llm_runtime, lab_question_runtime, memory_maintenance_trigger_runtime, nightly_review_runtime, routes.mind_routes, self_check_runtime

- `mind_dir(project)` — cepuk_mentor_runtime.py:131
- `to_mentor_path(project)` — cepuk_mentor_runtime.py:138
- `from_mentor_path(project)` — cepuk_mentor_runtime.py:142
- `decisions_path(project)` — cepuk_mentor_runtime.py:146
- The mentor's secret: the only thing a local answer write must match in X-Mentor-Key. `mentor_key_path(project)` — cepuk_mentor_runtime.py:150
- Append one event as one JSON line: ts, what, knows, tried, ask. `write_to_mentor(project, entry)` — cepuk_mentor_runtime.py:179
- The mentor's answers, in the order the mentor wrote them. `read_from_mentor(project)` — cepuk_mentor_runtime.py:193
- The questions Cepuk wrote to the mentor, in the order they were written. `read_to_mentor(project)` — cepuk_mentor_runtime.py:198
- Append the mentor's answer as one JSON line: the body fields stored as-is plus ts. `write_from_mentor(project, body)` — cepuk_mentor_runtime.py:203
- The thinking journal: every decision that was made, in the order it was written. `read_decisions(project)` — cepuk_mentor_runtime.py:262
- The right to disagree: one «I disagree» line into the thinking journal. `log_disagreement(project, entry)` — cepuk_mentor_runtime.py:267
- The counters the owner measures: voiced disagreements and the mentor's answers. `disagreement_counts(project)` — cepuk_mentor_runtime.py:293
- The one writer of the thinking journal: exactly one line {ts, what, why, leans_on}. `log_decision(project, what, why, leans_on)` — cepuk_mentor_runtime.py:306
- Whether this home has the memory exam: it is the owner's own tool and is not shipped. `night_exam_here()` — cepuk_mentor_runtime.py:339
- The last night memory exam result, as ops.memory_exam wrote it, or None. `exam_result(project)` — cepuk_mentor_runtime.py:344
- The exam score the owner can believe: the score, and — when the run really `format_exam_score(result, lang)` — cepuk_mentor_runtime.py:365
- The understanding exam file, as ops/understanding_exam.py wrote it, or None. `understanding_exam_result(project)` — cepuk_mentor_runtime.py:391
- `mind_api(project, now)` — cepuk_mentor_runtime.py:486
- `mind_page(project, language, now)` — cepuk_mentor_runtime.py:533

## cepuk_report_runtime (697 lines)
What the Cepuk tells the owner: one line for each thing that happened in the lab.

Used by: cepuk_watch_runtime, correction_lesson_runtime, home_cards_runtime, lab_question_runtime, mission_runtime, nightly_review_runtime, routes.basic_routes, routes.chat_messages_routes, self_check_runtime, update_runtime

- The report table, created by its owner with the same write retry as the other project tables. `ensure_cepuk_events_schema(project)` — cepuk_report_runtime.py:124
- The key of the event: kind plus what it happened to. Repeating the event repeats the key. `event_key(event)` — cepuk_report_runtime.py:172
- The words the model gives for a kind of happened thing: asked once per project and language, `model_words(event, language, project)` — cepuk_report_runtime.py:295
- The line the frame alone gives, without the model: the words the event recorded. `template_line(event, language)` — cepuk_report_runtime.py:320
- One short human line for this event, in the language the owner decided. `human_words(event, language, project)` — cepuk_report_runtime.py:341
- Store one happened thing once with its human line; an alert does not stack. `record_event(project, event, now)` — cepuk_report_runtime.py:374
- Close the open alerts this mission caused, once; the keys closed are the answer. `resolve_alerts(project, mission_id, resolved_by, now)` — cepuk_report_runtime.py:434
- One row of the lab status becomes one event, once. A row that has not happened is skipped. `record_happened(project, mission_row, deploy_blocked)` — cepuk_report_runtime.py:477
- Every key this project has stored, in the order it happened. `stored_keys(project)` — cepuk_report_runtime.py:563
- Mark exactly these events as read by the owner; a key of another project is not touched. `mark_read(project, keys, now)` — cepuk_report_runtime.py:578
- What the owner has to read: the stored line of each event, in the language the owner decided. `incoming_messages(project, language)` — cepuk_report_runtime.py:606
- The last unread lines as the chat reads them, without marking anything read. `show_messages(project, language, limit)` — cepuk_report_runtime.py:616
- The newest unread lines, oldest first, and these same lines are marked read by this show. `unread_messages(project, language, limit)` — cepuk_report_runtime.py:627
- One block per message for the chat page, the text escaped as HTML. `chat_messages_block(project, language)` — cepuk_report_runtime.py:637
- The last happened thing as one line of the lab card: its time and what happened. `card_line(project, language)` — cepuk_report_runtime.py:646
- The language of a message: what the chat chose for the owner, never the browser header. `message_language(project)` — cepuk_report_runtime.py:661
- Wait for this module's own still-running background threads; safe when there are none. `join_background_threads(timeout)` — cepuk_report_runtime.py:676

## cepuk_service_runtime (601 lines)
How Cepuk is started, stopped and kept running on Linux, macOS and Windows.

Used by: computer_control_runtime, computer_screen_runtime, computer_system_runtime, floating_icon_runtime, install_script_runtime, phone_access_runtime, phone_app_runtime, uninstall_runtime, update_install_runtime, update_runtime

- The language this computer speaks with its person: "ru", "de" or "en". `system_language()` — cepuk_service_runtime.py:91
- The language chosen in the settings of this folder, else the one of the computer. `person_language()` — cepuk_service_runtime.py:110
- `text(key, language)` — cepuk_service_runtime.py:121
- `run_dir()` — cepuk_service_runtime.py:128
- `log_file()` — cepuk_service_runtime.py:132
- The host and port of the settings of this folder. `bind_address()` — cepuk_service_runtime.py:136
- `url()` — cepuk_service_runtime.py:148
- What the server of the settings answers at ``path``; {} when it does not answer. `fetch_json(path, timeout)` — cepuk_service_runtime.py:154
- The one way the server is started: the folder's own interpreter, this file, ``run``. `server_argv()` — cepuk_service_runtime.py:168
- For the PowerShell that every Windows has. A window of the newer PowerShell 7 hands on its `powershell_environment()` — cepuk_service_runtime.py:177
- The command line of a live process; "" when there is none. `command_line(pid)` — cepuk_service_runtime.py:183
- The pid of this folder's live server, 0 when it does not run. A number left over in the `running_pid()` — cepuk_service_runtime.py:236
- Whether the server that wrote the pid file is the one answering on the port. `answers()` — cepuk_service_runtime.py:243
- Serve until told to stop. `run(log)` — cepuk_service_runtime.py:299
- The keeper file already set up for this folder, or None. `keeper_file(keeper)` — cepuk_service_runtime.py:371
- Make Cepuk start by itself when the person logs in. Returns {"ok", "file"}: the file is `enable()` — cepuk_service_runtime.py:454
- Take the automatic start away; a server that runs now goes down with it. `disable()` — cepuk_service_runtime.py:479
- Start the server and wait until it really answers. ``reason`` is "", "already", `start(wait)` — cepuk_service_runtime.py:496
- Stop this folder's server, politely first. ``reason`` "not_running" is fine too. `stop(wait)` — cepuk_service_runtime.py:538
- `main(argv)` — cepuk_service_runtime.py:566

## cepuk_settings_runtime (253 lines)
The settings of the home, read in one place.

Used by: browser_guard_runtime, cepuk_report_runtime, cepuk_service_runtime, chat_honesty_runtime, computer_control_runtime, context_runtime, family_runtime, foundation_runtime, home_assistant_runtime, home_page_runtime, infra.tool_runtime, made_files_runtime, mesh_board_runtime, mesh_card_runtime, mesh_policy_runtime, mesh_transport_runtime, mission_runtime, model_profile_runtime, phone_access_runtime, program_book_chat_runtime, reflection_runtime, routes.basic_routes, update_runtime, voice_retention_runtime, weather_runtime

- The YAML path, resolved at call time. `config_path()` — cepuk_settings_runtime.py:68
- One setting: env > config/cepuk.yaml > neutral default > `default`. `get(key, default)` — cepuk_settings_runtime.py:116
- The effective settings as one dict (merged env + YAML + defaults). `settings()` — cepuk_settings_runtime.py:135
- The owner's place: {name, lat, lon}; empty name and None coords when unset. `home_place()` — cepuk_settings_runtime.py:150
- `timezone_name()` — cepuk_settings_runtime.py:159
- The zone of this computer by its full name («Europe/Moscow»). `system_timezone()` — cepuk_settings_runtime.py:182
- `agent_name()` — cepuk_settings_runtime.py:201
- `language()` — cepuk_settings_runtime.py:205
- The language somebody really set in the file; "" when the default speaks. `chosen_language()` — cepuk_settings_runtime.py:209
- `model_url(name)` — cepuk_settings_runtime.py:215
- `http_host()` — cepuk_settings_runtime.py:219
- Where this program really listens: a home may start it with --host of its own, whatever the settings say. `listens_at()` — cepuk_settings_runtime.py:223
- The names, besides the usual ones of a home network, under which people open Cepuk. `http_names()` — cepuk_settings_runtime.py:229
- `http_port()` — cepuk_settings_runtime.py:237
- The address of this computer in the home network, or "" when it is in none. Nothing is sent for it. `home_address()` — cepuk_settings_runtime.py:245

## cepuk_watch_runtime (568 lines)
Watches the missions of a connected lab in the background and brings their questions to the chat.

Used by: main_impl

- The watch state file, owned by this runtime. `state_path(project)` — cepuk_watch_runtime.py:149
- The last seen mission-status snapshot, as id -> status. `last_status_path(project)` — cepuk_watch_runtime.py:157
- The pause flag inside a mind dir: `watch.pause`. `watch_pause_path(mind)` — cepuk_watch_runtime.py:184
- Pause the watch for at most WATCH_PAUSE_MAX_SECONDS: a forgotten pause self-expires. `set_watch_pause(mind, seconds, now)` — cepuk_watch_runtime.py:189
- True only while the pause flag exists, parses as an object with a numeric until > now. `watch_paused(mind, now)` — cepuk_watch_runtime.py:201
- Remove the pause flag; an absent flag is not an error. `clear_watch_pause(mind)` — cepuk_watch_runtime.py:219
- Ask the model to choose a stored owner fact or admit that no stored fact answers it. `decide_from_memory(question, facts, model)` — cepuk_watch_runtime.py:231
- The one watch lock for this project; a second copy of the watch gets None. `acquire_watch_lock(project)` — cepuk_watch_runtime.py:251
- The step flag inside a mind dir: `watch.step.lock`, held only while one watch step runs. `watch_step_lock_path(mind)` — cepuk_watch_runtime.py:342
- One observer step: `mind/watch.step.lock` is held for its duration only — busy inside, `watch_once(project, lock)` — cepuk_watch_runtime.py:363
- The guarded watch cycle: at most one real look per watch interval. `run_cycle(project, lock)` — cepuk_watch_runtime.py:504
- Start the single watch worker for this project, if this process can own it. `start_lab_watch(project)` — cepuk_watch_runtime.py:533
- Silence and wait for every watch worker, then empty the registry. `stop_lab_watch()` — cepuk_watch_runtime.py:556

## chat_conversation_router_runtime (259 lines)
Decides whether a message is a short request, a question about the past or a long letter.

Used by: chat_multi_request_runtime, memory_recall_runtime, routes.chat_routes

- The router's remembered decision for this message, or None when unknown. `cached_route(message)` — chat_conversation_router_runtime.py:50
- True when the message is a question about the past. `past_from_cache(message)` — chat_conversation_router_runtime.py:87
- True for a short run of commands the fast gates answer word by word. `short_commands_fast(message, language)` — chat_conversation_router_runtime.py:98
- A long message that is neither a command run nor a question about the past. `is_long_letter(message, language)` — chat_conversation_router_runtime.py:120
- The route of one message: 'command', 'past' or 'conversation'. `route_message(message, language, allow_model)` — chat_conversation_router_runtime.py:149
- The file path a meta-question names, or ''. `meta_file_path(text)` — chat_conversation_router_runtime.py:214
- True for a question that names a file path and asks where to fix it / what you would do. `is_meta_question(text)` — chat_conversation_router_runtime.py:220
- Reason about the file the owner named: one short model answer that names the file and the `meta_reasoning(text, language)` — chat_conversation_router_runtime.py:230

## chat_deterministic_runtime (202 lines)
Answers the slash commands that need neither the model nor a tool.

Used by: chat_phase_runtime

- Return ChatAutoResponse when a deterministic command was handled, else None. `handle_deterministic_chat_command()` — chat_deterministic_runtime.py:55

## chat_exec_runtime (120 lines)
Runs the plan that waits after the person has agreed to it.

Used by: chat_phase_runtime

- Return ChatAutoResponse when /exec was handled, else None. `handle_chat_exec_command()` — chat_exec_runtime.py:38

## chat_honesty_runtime (513 lines)
Keeps answers honest: Cepuk claims nothing it has not done and shows no internals.

Used by: action_format_runtime, cepuk_mentor_runtime, cepuk_report_runtime, chat_llm_runtime, chat_multi_request_runtime, clothing_runtime, computer_page_runtime, home_cards_runtime, home_page_runtime, llm_runtime, made_files_runtime, mesh_chat_runtime, mission_runtime, panel_runtime, phone_app_runtime, phone_help_runtime, phone_page_runtime, plan_answer_runtime, reflection_runtime, routes.notes_routes, speed_summary_runtime, thinking_loop_runtime

- The language of the message (or of the reply), as the chat path decides it. `language_of(text)` — chat_honesty_runtime.py:162
- The language the templates answer in; an unknown language falls back to English. `template_language(language)` — chat_honesty_runtime.py:168
- True when the text is the machine's own words: error message, class or library name, `is_service_text(text)` — chat_honesty_runtime.py:174
- What failed, as the plain sentence names it: weather, shopping, time, or general. `source_of(text, language)` — chat_honesty_runtime.py:183
- One short sentence in that language: what failed now + what the person can do. `public_failure_phrase(language, source)` — chat_honesty_runtime.py:192
- The same reply without the machine's words: the human part stays, the service part is `strip_service_text(text, language)` — chat_honesty_runtime.py:199
- The model's reply with only the machine's leaked fragments cut out: a traceback, a `strip_model_text(text, language, said)` — chat_honesty_runtime.py:282
- Internal names present in a text: slash commands and tool names. `service_command_names(text)` — chat_honesty_runtime.py:302
- The same sentence without internal names: plain human words, in the language of the message. `strip_service_command_names(text, language)` — chat_honesty_runtime.py:328
- The rules that must be inside the first system turn, in the language of the message. `model_rules(language)` — chat_honesty_runtime.py:346
- True when an answer tells that a file was deleted or moved. `claims_a_deed(text)` — chat_honesty_runtime.py:428
- The answer without the sentences that tell of a deed nobody did, and the truth instead. `without_claimed_deed(text, language)` — chat_honesty_runtime.py:433
- The words of the talk without «I have put a.zip into the trash» when the program did no such thing. `without_invented_file_deed(text, language, really_done)` — chat_honesty_runtime.py:444
- True when an answer of the model tells of a change in the lists or notes as done. `claims_a_kept_change(text)` — chat_honesty_runtime.py:462
- The answer without the sentences that tell of a change nobody made, and the truth instead. `without_claimed_change(text, language, told_already)` — chat_honesty_runtime.py:467
- True when the words promise that the system is running the plan now — `claims_execution_done(text)` — chat_honesty_runtime.py:491
- Make a reply about a not-yet-approved plan honest. `sanitize_unexecuted_claim(text, language)` — chat_honesty_runtime.py:500

## chat_jobs_runtime (133 lines)
Background chat jobs: POST starts one, the page polls it for steps and the reply.

Used by: routes.chat_jobs_routes

- Same as POST /v1/chat_auto with this body. `run_chat(payload)` — chat_jobs_runtime.py:27
- `start_job(payload)` — chat_jobs_runtime.py:80
- `get_job(job_id, after)` — chat_jobs_runtime.py:92
- The person pressed stop. False when there is nothing to stop any more. `stop_job(job_id)` — chat_jobs_runtime.py:103
- Wait for this module's own still-running background threads; safe when there are none. `join_background_threads(timeout)` — chat_jobs_runtime.py:112

## chat_llm_runtime (223 lines)
The turn of the model: asks it, lets it look things up, and hands its answer or its plan on.

Used by: chat_phase_runtime, routes.chat_routes

- Final chat fallback. `handle_llm_chat_phase()` — chat_llm_runtime.py:34

## chat_multi_request_runtime (334 lines)
Splits a message that carries several requests and answers each of them.

Used by: routes.chat_routes

- Is one part of the message a bare question about the clock or the date. `asks_the_time(message, language)` — chat_multi_request_runtime.py:63
- The requests of one message, in the order they appear. `split_requests(message, language)` — chat_multi_request_runtime.py:68
- One chat response joining the request parts in the order of the requests. `execute_multi_request(message, project, user_id, session_id, cpath)` — chat_multi_request_runtime.py:275

## chat_phase_runtime (252 lines)
The steps a message goes through once it is stored: commands, the answer to a waiting plan, then the model.

Used by: llm_runtime, routes.chat_routes

- `only_greets(message)` — chat_phase_runtime.py:41
- `run_chat_phase_chain()` — chat_phase_runtime.py:100

## chat_plan_runtime (38 lines)
The /plan command: a request that is turned into actions, not into a talk.

Used by: chat_phase_runtime

- The answer to /plan, or None when the message is not this command. `handle_explicit_chat_plan_command()` — chat_plan_runtime.py:13

## chat_response_runtime (33 lines)
Builds the answer object of the chat, the same way everywhere.

Used by: chat_deterministic_runtime, chat_exec_runtime, chat_llm_runtime, chat_multi_request_runtime, chat_phase_runtime, chat_plan_runtime, notes_runtime, plan_answer_runtime, routes.chat_routes, shopping_list_runtime

- `chat_response()` — chat_response_runtime.py:9

## chat_route_runtime (52 lines)
Prepares a chat request: who asks, in which conversation, and whether it starts with a slash command.

Used by: routes.chat_routes

- `prepare_chat_request_context(req, app_obj)` — chat_route_runtime.py:15
- `parse_chat_command_context(raw_msg, command_runtime_module)` — chat_route_runtime.py:44

## closed_python_child_runtime (137 lines)
The process in which the closed Python runs, and the pages that are tried: see closed_python_runtime, which starts it.

Used by: —

## closed_python_runtime (190 lines)
A closed Python: runs a program that the model wrote where it can do no harm.

Used by: closed_python_child_runtime, page_trial_runtime, program_run_runtime, table_tool_runtime, trust_policy_runtime, workshop_runtime, workshop_tool_runtime

- Whether this computer can have one: the library that carries it is not made for every processor. `possible()` — closed_python_runtime.py:81
- `ready()` — closed_python_runtime.py:90
- Get the closed Python, once. NoRoom when that is impossible here or now. `make_ready(load)` — closed_python_runtime.py:111
- Run `program` in `folder`, the only place it can write to. `typed` is what its input() gets, line by line. `run(folder, program, seconds, memory, typed)` — closed_python_runtime.py:153

## clothing_runtime (844 lines)
What to put on and what to take along, from the forecast of the hours that were asked about.

Used by: home_cards_runtime, weather_runtime

- `words(language)` — clothing_runtime.py:268
- `season_of(dt)` — clothing_runtime.py:272
- General advice for the season, used when the forecast itself is not available. `season_advice(dt, language)` — clothing_runtime.py:277
- What the person is shown when the forecast is not available. `failure_answer(error, dt, language, source)` — clothing_runtime.py:300
- `band(feels_like)` — clothing_runtime.py:315
- `to_dt(value, tz)` — clothing_runtime.py:330
- The asked time window: the asked day, a named part of it, a clock time, else the next 3 hours. `parse_window(message, now, tz)` — clothing_runtime.py:345
- Whether the message says when: a day, a part of one, a clock time or this moment. `names_a_time(message, now, tz)` — clothing_runtime.py:378
- The day the person asked about, as the start of that day, or None. `asked_day(message, now, tz)` — clothing_runtime.py:485
- The weekend days still ahead of the base, as start-of-day datetimes, in order. `weekend_days(text, base, tz)` — clothing_runtime.py:492
- Deterministic advice for the asked window: summary, per_person, take_along. `advise(forecast, start, end, people, language, timezone, day)` — clothing_runtime.py:727
- Short human answer: the weather now, one bullet per person, then what to take along. `format_answer(advice, language)` — clothing_runtime.py:828

## command_runtime (45 lines)
Reads slash commands and short words of consent such as «да», "ja" or "ok".

Used by: routes.chat_routes, shopping_list_runtime

- `parse_command(message)` — command_runtime.py:16
- `map_natural_command(cmd, message)` — command_runtime.py:33

## computer_control_runtime (363 lines)
The computer Cepuk runs on: programs, sound, screen, switching off, now or at a given time.

Used by: action_format_runtime, llm_runtime, main_impl, routes.chat_routes, small_model_runtime, tool_validation_runtime

- Has this home allowed Cepuk to control the computer? Without a word about it: no. `allowed()` — computer_control_runtime.py:95
- What the model is told about these tools. `model_rule()` — computer_control_runtime.py:100
- The arguments of a computer tool in their one form, or ValueError said to the model. `validate_computer_action(name, args)` — computer_control_runtime.py:190
- {"action", "at"} of the switch-off that waits for its time; {} when there is none. `planned()` — computer_control_runtime.py:234
- `tool_computer_state(project, about)` — computer_control_runtime.py:241
- `tool_computer_action(project, action, program, url, folder, percent, minutes, at)` — computer_control_runtime.py:261
- Switch off when it is time. The note goes first: after the start nothing is left to repeat. `do_what_is_due()` — computer_control_runtime.py:289
- `start_power_watch()` — computer_control_runtime.py:310
- `stop_power_watch()` — computer_control_runtime.py:319
- What is about to happen: «switch the computer off today at 23:00». `will_do(args, language)` — computer_control_runtime.py:353
- What has happened, and for a planned switch-off how to take it back. `was_done(args, language)` — computer_control_runtime.py:358

## computer_page_runtime (287 lines)
The page «Computers»: the other computers of the home as a phone sees them, each with its live screen (computer_screen_runtime.py).

Used by: routes.computer_routes

- `page(language, on_windows)` — computer_page_runtime.py:266

## computer_screen_runtime (603 lines)
The screens of the other computers of the home, for the phone.

Used by: routes.computer_routes

- `is_key(key)` — computer_screen_runtime.py:78
- The program is there. It hears whether somebody looks, and the code while nobody may yet or when it asks for one. `hello(key, name, new_code, state, address, kind, safe)` — computer_screen_runtime.py:92
- So the program on the computer sees that this home has a newer one. `program_mark()` — computer_screen_runtime.py:124
- The person at the computer has answered. The answer counts only for the question that stood there. `grant(key, asked, yes)` — computer_screen_runtime.py:146
- Said at the computer: everybody may look on, nobody may press any more. `hold_all(key)` — computer_screen_runtime.py:165
- For a program inside this Cepuk: whether to look after its screen now. `is_looked_at(key)` — computer_screen_runtime.py:180
- Whether some device may look at this screen, or has been given a code for it. `is_known(key)` — computer_screen_runtime.py:186
- What the device that looks has pressed since the last question. Waits for it, so that a press arrives at once. `deeds(key, wait)` — computer_screen_runtime.py:193
- Whether to go on, and who controls or asks to. None: nobody knows this computer, or this is no picture. `take_picture(key, picture)` — computer_screen_runtime.py:216
- Said at the computer itself: nobody may look any more. `forget_viewers(key)` — computer_screen_runtime.py:233
- The device that knows the code of a computer may look at it from now on. Gives back its key, "" when the code is wrong. `pair(said, viewer, about)` — computer_screen_runtime.py:244
- A device that stands on the map before anybody may look at it. ``ask`` is what it wants to hear the first time: a `offer(name, key, shown, kind, ask, prove, here, kept, safe)` — computer_screen_runtime.py:274
- `withdraw(name)` — computer_screen_runtime.py:282
- Those this device has no right to yet. `offers(viewer)` — computer_screen_runtime.py:287
- (the key of the viewer, "") or ("", why not). Who can say what the device asks for is let in and may press there too. `prove(name, said, viewer, about)` — computer_screen_runtime.py:296
- What the phone has to sign. ``first``: it has just proved itself and may leave its public key. `challenge(viewer)` — computer_screen_runtime.py:346
- "" when the session is open. "prove": the key of the phone is another one now, the devices have to be asked again. `unlock(viewer, signature, public)` — computer_screen_runtime.py:358
- For a program inside this Cepuk: the key of the phone that is looking right now. In the memory only. `viewer_key(key)` — computer_screen_runtime.py:395
- A person wants the sleeping device to open its eyes; only one that may press there can say so. `wake(viewer, computer)` — computer_screen_runtime.py:402
- For a program inside this Cepuk; asked once, answered once. `wants_waking(key)` — computer_screen_runtime.py:413
- Those this device may look at. `computers(viewer)` — computer_screen_runtime.py:429
- Says that this device looks, and gives the last picture. None: it may not. `look(viewer, computer)` — computer_screen_runtime.py:441
- The device wants to press as well: the question comes up on the screen of the computer. `ask_control(viewer, computer)` — computer_screen_runtime.py:465
- Only a device that may control and is looking right now: nobody presses on a screen without seeing it. `act(viewer, computer, said)` — computer_screen_runtime.py:497
- One step of Cepuk itself on the computer, for the device that controls it, and what the program there says to it. `work(viewer, computer, said, wait)` — computer_screen_runtime.py:516
- What the program on the computer answers to the step; kept until it is fetched and never written to the disk. `take_told(key, said)` — computer_screen_runtime.py:551
- `stop(viewer, computer)` — computer_screen_runtime.py:564
- This device gives its right back. A computer nobody may look at is forgotten; its program shows a code again. `leave(viewer, computer)` — computer_screen_runtime.py:576
- A file for a double click: it fetches the program from this home and starts it. ``home`` has been checked by the caller. `starter(home)` — computer_screen_runtime.py:595

## computer_system_runtime (326 lines)
The commands of Windows, macOS and Linux behind computer_control_runtime.

Used by: action_format_runtime, computer_control_runtime, trash_runtime

- What is installed, as {"name", "target", "also": other names}; read anew every few minutes. `programs()` — computer_system_runtime.py:123
- `open_program(target)` — computer_system_runtime.py:141
- `open_website(address)` — computer_system_runtime.py:167
- `open_folder(folder)` — computer_system_runtime.py:171
- (volume in percent, muted?), after setting what is given. `sound(percent, mute)` — computer_system_runtime.py:269
- `lock_screen()` — computer_system_runtime.py:274
- Asks the system now whether it will obey later: at night nobody is there to say yes. `may_power(what)` — computer_system_runtime.py:293
- Switches off, restarts or sends to sleep, right now. Programs with unsaved work may still `power(what)` — computer_system_runtime.py:309

## consent_runtime (66 lines)
Decides whether a short reply means yes, no, or neither.

Used by: chat_exec_runtime, chat_phase_runtime, command_runtime, memory_request_runtime, mesh_chat_runtime, notes_runtime, phone_help_runtime, phone_page_runtime, phone_places_runtime, routes.chat_routes, shopping_list_runtime, stt_runtime

- 'yes' | 'no' | 'other' for a whole short reply. `classify_consent(text, language)` — consent_runtime.py:46

## context_runtime (1138 lines)
Collects what the model gets to see for one message: who is talking, in which language, the talk so far, and what is remembered.

Used by: chat_deterministic_runtime, chat_exec_runtime, chat_jobs_runtime, chat_phase_runtime, chat_route_runtime, llm_runtime, made_files_runtime, plan_answer_runtime, program_book_chat_runtime, reflection_runtime, routes.chat_routes, routes.upload_routes, skills_registry_runtime, thinking_loop_runtime, weather_runtime, workshop_runtime, workshop_tool_runtime

- Return 'ru' if Cyrillic present, 'de' if German hints, else 'en'. `detect_lang_hint(text)` — context_runtime.py:70
- True if the message is basically just a language preference request. `is_language_only(message)` — context_runtime.py:86
- User turn for a voice message: the words the person spoke, as the user's own message. `voice_user_turn(user_message, attachments)` — context_runtime.py:117
- The language of this conversation: the words the person wrote or spoke, else the language of the recent `conversation_language(project, user_message, user_id, session_id, cpath, recent_episodes, ui_language)` — context_runtime.py:140
- The language of this turn: the STT language of a spoken message, else the language of `answer_language(user_message, attachments, ui_language)` — context_runtime.py:194
- The language the user actually used: STT language for a voice message, else the language `answer_language_rule_line(user_message, attachments, ui_language)` — context_runtime.py:213
- The files the person shared lately, beside the message: the person asks about «what I sent you», in any words, and no name. `sent_from_the_phone(project, user_id, message)` — context_runtime.py:291
- Transcript of a voice attachment, taken from the upload episode when the page already sent it. `voice_transcript_for_attachment(project, path, user_id)` — context_runtime.py:444
- The words the chat must decide on for this message. `words_for_decisions(project, raw_msg, user_id, attachments)` — context_runtime.py:467
- The user message as it must be stored: for a voice message it carries the words the person spoke. `stored_user_message(project, raw_msg, user_id)` — context_runtime.py:505
- `format_messages_for_llm(ctx, user_message)` — context_runtime.py:613
- The conversation before this message as real turns, so that «and now funnier» is heard as going on `talk_so_far(episodes, user_message)` — context_runtime.py:829
- Whether the last thing the person read was a plan and the question about it. `a_plan_waits(talk_so_far)` — context_runtime.py:846
- `build_context(project, user_id, message, session_id, context_path, app_obj, ui_language)` — context_runtime.py:882
- Wait for this module's own still-running background threads; safe when there are none. `join_background_threads(timeout)` — context_runtime.py:1114

## core_context (34 lines)
Where the data of a project lives on this computer.

Used by: brand_identity_runtime, build_version_runtime, cepuk_report_runtime, cepuk_settings_runtime, chat_route_runtime, context_runtime, family_runtime, foundation_runtime, game_mode_runtime, home_cards_runtime, infra.db, infra.tool_runtime, lab_status_runtime, main_impl, memory_maintenance_trigger_runtime, mesh_card_runtime, mesh_policy_runtime, notes_runtime, phone_help_runtime, phone_places_runtime, plan_answer_runtime, planner_action_normalization_runtime, plugin_runtime, program_book_runtime, research_fetch_runtime, routes.brand_routes, self_check_runtime, shopping_list_runtime, table_tool_runtime, thinking_loop_runtime, this_computer_runtime, tools.privacy_scan, trash_runtime, trust_mode_runtime, voice_fillers_runtime, voice_retention_runtime

- `project_dir(project)` — core_context.py:15
- A path said in full, as a model reads it in an answer, the way it is called inside the `files` of its project; any `within_files(path)` — core_context.py:21
- `project_db_path(project)` — core_context.py:32

## correction_lesson_runtime (333 lines)
Learns from corrections: what was wrong and how to act instead.

Used by: context_runtime, nightly_review_runtime, routes.chat_routes, semantic_writeback_runtime, thinking_loop_runtime

- Whether the message corrects the assistant, decided by the model. `detect_correction(message)` — correction_lesson_runtime.py:114
- `record_lesson(project, user_id, detection)` — correction_lesson_runtime.py:149
- `get_lesson(project, lesson_id)` — correction_lesson_runtime.py:215
- The lessons the next answer is formed with; the model itself applies the fitting ones. `lessons_for_situation(project, user_id, message)` — correction_lesson_runtime.py:266
- `lesson_context_block(lessons, lang)` — correction_lesson_runtime.py:294
- The owner had to say it again: the lesson counts one more violation. `note_lesson_repeated(project, lesson_id)` — correction_lesson_runtime.py:308
- Learn from one message of the owner: the id of the lesson it touched, 0 when none. `observe_owner_turn(project, user_id, message, session_id, previous_answer, ask)` — correction_lesson_runtime.py:320

## data_oddities_runtime (225 lines)
Looks over the rows of a table for what spoils a count: doubled rows, empty cells, one thing written in several ways.

Used by: workshop_runtime

- What is odd in rows whose first full one holds the names of the columns. `of_rows(rows)` — data_oddities_runtime.py:99
- How a table that is plain text has to be read, for the program that will read it; "" for other files. `form_of(path)` — data_oddities_runtime.py:124
- What is wrong with a made table whose numbers are only words, so that nobody can count with them. `numbers_as_text(path)` — data_oddities_runtime.py:140
- What is wrong with the order of the months in a made table. A program that sorts their names puts April before March. `months_astray(path, entered)` — data_oddities_runtime.py:188
- A program has only the English names of the months at hand, whatever language the person speaks. `months_in_english(path, language)` — data_oddities_runtime.py:203
- What is odd in a table, in words for the model; "" for other files and where nothing can be said. `of_file(path)` — data_oddities_runtime.py:217

## engine_memory_runtime (82 lines)
Keeps the program of the model (Ollama) from filling the memory of a small computer.

Used by: cepuk_service_runtime, install_script_runtime, uninstall_runtime

- How much may be kept; 0 leaves it to Ollama. A computer sold with 16 GB reports a little less. `limit_mb(ram_gb)` — engine_memory_runtime.py:19
- For an Ollama that Cepuk starts himself. `environment()` — engine_memory_runtime.py:30
- On Windows Ollama starts with the computer, not through Cepuk: so the limit is left in the `keep(root)` — engine_memory_runtime.py:38
- Take the limit away again, if Cepuk wrote it. `forget(root)` — engine_memory_runtime.py:60

## execution_observability_runtime (73 lines)
The journal of tool calls: what ran, how long it took, how it ended.

Used by: mission_runtime, tool_dispatch_runtime, weather_runtime

- `emit_execution_event()` — execution_observability_runtime.py:37

## family_runtime (119 lines)
Who lives in this home, and who said what.

Used by: answer_provenance_runtime, context_runtime, home_cards_runtime, mission_runtime, notes_runtime, reflection_runtime, shopping_list_runtime, speed_journal_runtime, voice_retention_runtime, weather_runtime

- `family_path(project)` — family_runtime.py:37
- `members(project)` — family_runtime.py:41
- The name for people to read; without a language it is the one of the home. `display_name(project, user_id, language)` — family_runtime.py:60
- The name written in family.json, "" when nobody wrote one: an id or "owner" is not a name. `known_name(project, user_id)` — family_runtime.py:70
- "baby", "child" or "adult": by the birthday, and by the role when none is written. `person_kind(entry, today)` — family_runtime.py:77
- Who lives in this home, each kind once; the person who asks is always there. `home_kinds(project, today)` — family_runtime.py:89
- Active profile facts of the OTHER family members, as '<display name>: <text>'. `family_facts(project, for_user_id, limit)` — family_runtime.py:95

## floating_icon_runtime (162 lines)
Whether the small icon of Cepuk stands on top of the screen, and the program that shows it.

Used by: main_impl, routes.chat_jobs_routes, routes.floating_icon_routes

- `possible()` — floating_icon_runtime.py:41
- `wanted()` — floating_icon_runtime.py:45
- With the server: the icon comes back if it was there. `start_floating_icon()` — floating_icon_runtime.py:60
- `stop_floating_icon()` — floating_icon_runtime.py:78
- `switch(on)` — floating_icon_runtime.py:94
- The icon belongs to the screen of this computer; a phone in the house has no say in it. `at_this_computer(address)` — floating_icon_runtime.py:100
- Only the person at this screen opens the eye, in the bubble of the icon; a request alone does not. `may_look(address)` — floating_icon_runtime.py:108
- `page_state(address)` — floating_icon_runtime.py:114
- Whether a plan still waits for a yes or no and the person has not talked on since. `question_waits(user)` — floating_icon_runtime.py:120
- What keeps Cepuk from working, "" when nothing does, and whether he can mend it himself. `trouble()` — floating_icon_runtime.py:147
- The program of the model is started again, if that is what is missing. `mend()` — floating_icon_runtime.py:158

## floating_icon_talk_runtime (656 lines)
The speech bubble of the small icon: one line to write to Cepuk, his answer, and his voice.

Used by: floating_icon_window_runtime

- An answer without the marks a chat page would turn into bold letters and links. `plain(said)` — floating_icon_talk_runtime.py:75
- Windows counts in halves of 32 bits, Tk in letters; they differ after an emoji. `letters_until(text, position)` — floating_icon_talk_runtime.py:83
- `width_for(text)` — floating_icon_talk_runtime.py:88
- `short(title)` — floating_icon_talk_runtime.py:93
- How long an answer stays when nobody touches it. `reading_time(text)` — floating_icon_talk_runtime.py:97
- The voice for this text: Cyrillic is Russian here, else whose small words are more. `language_of(text, usual)` — floating_icon_talk_runtime.py:106
- A rounded box whose tail points to the icon, drawn four times as large, so that its edge is `bubble_picture(width, height, tail_at, tail_right, tail, curve, words)` — floating_icon_talk_runtime.py:118
- Beside the icon and never beyond the edge of the screen; also whether it is left of the icon. `bubble_place(icon, width, height, area, left)` — floating_icon_talk_runtime.py:145

## floating_icon_window_runtime (714 lines)
The small icon of Cepuk on top of the screen: a program of its own, started by the server.

Used by: —

- The nearest place where the whole icon can be seen. `inside(x, y, size, area)` — floating_icon_window_runtime.py:62
- Where a window next to the icon goes: on the side with more room, never off the screen. `beside(icon, wanted, area)` — floating_icon_window_runtime.py:68
- One dot of the drop in another mood: its shadows and its shine stay. What is dark is the `drop_colour(usual, mood, much)` — floating_icon_window_runtime.py:82
- The sign as a circle whose edge fades into whatever lies behind it. `round_sign(size)` — floating_icon_window_runtime.py:91
- `with_drop(sign, mood, much)` — floating_icon_window_runtime.py:101
- The program in a command line of the registry, quoted or not. `program_of(command)` — floating_icon_window_runtime.py:112
- The browser counts in its own units, the screen in dots. `chat_command(browser, url, place, scale)` — floating_icon_window_runtime.py:118
- `write_json(path, data)` — floating_icon_window_runtime.py:126
- `read_json(path)` — floating_icon_window_runtime.py:132
- The server holds the other end; it closes even when the server is ended by force. `end_with(stream, quiet)` — floating_icon_window_runtime.py:691
- `main()` — floating_icon_window_runtime.py:705

## foundation_runtime (400 lines)
The shared base of the chat: normalised ids, the working notes of a project, the local time, the recent talk and the search in the notes.

Used by: action_runtime, action_status_runtime, answer_provenance_runtime, api_models, cepuk_mentor_runtime, cepuk_report_runtime, cepuk_watch_runtime, chat_deterministic_runtime, chat_honesty_runtime, chat_jobs_runtime, chat_multi_request_runtime, chat_route_runtime, closed_python_runtime, context_runtime, correction_lesson_runtime, family_runtime, floating_icon_runtime, game_mode_runtime, lab_question_runtime, llm_runtime, main_impl, memory.commands, memory_digest_runtime, memory_maintenance_trigger_runtime, memory_recall_runtime, memory_request_runtime, memory_runtime, memory_topics_runtime, memory_typed_runtime, mission_runtime, nightly_review_runtime, notes_runtime, phone_files_runtime, phone_help_runtime, phone_places_runtime, program_book_chat_runtime, program_book_runtime, reflection_runtime, research_fetch_runtime, routes.basic_routes, routes.chat_jobs_routes, routes.chat_messages_routes, routes.chat_routes, routes.computer_routes, routes.files_routes, routes.home_routes, routes.memory_routes, routes.mind_routes, routes.notes_routes, routes.panel_routes, routes.phone_routes, routes.speed_routes, routes.status_json_routes, routes.status_page_routes, routes.update_routes, routes.upload_routes, routes.working_routes, self_check_runtime, semantic_writeback_runtime, shopping_list_runtime, small_model_runtime, speed_summary_runtime, stats_runtime, thinking_loop_runtime, tool_dispatch_runtime, tool_validation_runtime, update_runtime, voice_retention_runtime

- The single rule for the identity of a person: one lower-case form, outer spaces `normalize_user_id(value)` — foundation_runtime.py:98
- `project_path(project)` — foundation_runtime.py:129
- `working_path(project)` — foundation_runtime.py:132
- `load_yaml(path)` — foundation_runtime.py:135
- `save_working(project, data)` — foundation_runtime.py:140
- `now_time_context()` — foundation_runtime.py:154
- Owner's own place and clock (the server tz name like CET says nothing about `owner_local_time(ts)` — foundation_runtime.py:177
- `get_session_summary(project, session_id, user_id, context_path)` — foundation_runtime.py:225
- The newest of these messages (oldest first, as given) that fit their share of the model's window. `newest_that_fit(rows, share)` — foundation_runtime.py:248
- `get_last_episodes(project, session_id, user_id, context_path)` — foundation_runtime.py:269
- `semantic_retrieve(project, user_id, context_path, query, k, scope)` — foundation_runtime.py:287

## game_mode_runtime (145 lines)
Game mode: somebody wants to play, and the graphics card belongs to the game, not to Cepuk.

Used by: attachments_runtime, infra.tool_runtime, memory_embed_runtime, program_book_chat_runtime, prompt_start_runtime, reflection_runtime, routes.basic_routes, routes.chat_routes

- Can anything be freed from here: only an Ollama of this home, never another model server. `available()` — game_mode_runtime.py:49
- Is the mode on. A broken or empty file means nobody is playing. `is_on()` — game_mode_runtime.py:60
- Stands before every call of the model: during a game it is not loaded. `refuse_while_playing()` — game_mode_runtime.py:71
- Ask for every model to be unloaded and wait until it is; True only when that was seen. `free_memory(wait_seconds)` — game_mode_runtime.py:104
- Somebody goes to play. First the ban, then the unloading, or the model would be back at once. `enter(wait_seconds)` — game_mode_runtime.py:128
- The person is back: the first question loads the model again. `leave()` — game_mode_runtime.py:136
- `paused_reply(language)` — game_mode_runtime.py:143

## home_assistant_runtime (204 lines)
Home Assistant: read what the devices of the home say and switch them over its REST API.

Used by: action_format_runtime, llm_runtime, tool_validation_runtime, trust_policy_runtime

- Has this home given the address of its Home Assistant and a token? `connected()` — home_assistant_runtime.py:70
- What the model is told about these tools; "" in a home without Home Assistant. `model_rule()` — home_assistant_runtime.py:75
- The devices of the home, one per line: a single one, those of one kind, or all. `tool_home_state(project, domain, entity_id)` — home_assistant_runtime.py:128
- Switch one device. Home Assistant says yes even to a device it does not know or cannot `tool_home_action(project, service, entity_id, data)` — home_assistant_runtime.py:143
- The arguments of a home tool in their one form, or ValueError said to the model. `validate_home_action(name, args)` — home_assistant_runtime.py:155
- The name the home gave the device; its entity_id or kind as long as no name was read. `device_name(args)` — home_assistant_runtime.py:179
- What a switch is about to do: «включу Kitchen». `will_do(args, language)` — home_assistant_runtime.py:195
- What a switch has done: «Kitchen: включено». `was_done(args, language)` — home_assistant_runtime.py:201

## home_cards_runtime (687 lines)
The cards of the home page: weather, shopping, notes, the talk and the devices.

Used by: cepuk_mentor_runtime, cepuk_report_runtime, home_page_runtime, panel_runtime, plugin_runtime, routes.home_routes, routes.panel_routes

- The cards this home has: without a lab there is no lab card, not a card with an error. `visible_card_keys()` — home_cards_runtime.py:42
- Attach the home cards the plugins contributed: their keys join the card list, their `sync_plugin_cards(cards)` — home_cards_runtime.py:84
- The language the person decided for this project: the active preference first, the header `preferred_language(project, accept_language)` — home_cards_runtime.py:231
- Language of the page: the active preference first, then the header of this visit, then English. `language_for(project, accept_language)` — home_cards_runtime.py:246
- Every block plus the time they were read at. Every source is read in a thread of its own `cards(project, language, accept_language, now)` — home_cards_runtime.py:251
- The block of one card, with the time it was read at; None when no such card is named. `card(key, project, language, now, timeout)` — home_cards_runtime.py:270
- The moment the page asks for the cards: the time a card says it was read at, in Berlin. `now()` — home_cards_runtime.py:288
- The part every card carries: its accent, the page it opens, its name in the page language. `card_frame(key, language)` — home_cards_runtime.py:349
- Now, today, tomorrow and what each person of the family should wear. `weather_card(project, language, dt)` — home_cards_runtime.py:355
- The list as the shopping owner keeps it: at most `PREVIEW_LINES` of it, and the real count. `shopping_card(project, language)` — home_cards_runtime.py:401
- Forget the robot reads kept: used when the program behind a project changes. `robot_cache_clear()` — home_cards_runtime.py:431
- The robot block kept for this project and language, while it is fresh; None when `robot_cache_get(name, lang)` — home_cards_runtime.py:436
- Keep a successful read of the robot program. `read_at` is the moment the read was `robot_cache_put(name, lang, block, read_at)` — home_cards_runtime.py:446
- What the robot plugin reports about the robot as it stands. `robot_card(project, language)` — home_cards_runtime.py:454
- The lab as the lab owners group it: human titles, the time in Berlin, at most `PREVIEW_LINES` lines. `lab_card(project, language, dt)` — home_cards_runtime.py:470
- The notes as the notes owner keeps them, newest first, at most `NOTES_LINES` of them. `notes_card(project, language)` — home_cards_runtime.py:531
- The lines the chat has for this project, as its owner reads them. Reading the card marks `chat_card(project, language)` — home_cards_runtime.py:565
- Wait for this module's own still-running background threads; safe when there are none. `join_background_threads(timeout)` — home_cards_runtime.py:661

## home_page_runtime (998 lines)
The /home card grid page (the home center v1 for the tablet in the hall and the phone).

Used by: cepuk_mentor_runtime, computer_page_runtime, routes.basic_routes, routes.computer_routes, routes.files_routes, routes.home_routes, routes.mind_routes, routes.notes_routes, routes.panel_routes, routes.phone_routes, routes.speed_routes, routes.status_page_routes, routes.update_routes, speed_summary_runtime

- Let the shared splash module into a page another module built: the same tag the home `with_splash(html)` — home_page_runtime.py:158
- One whole page of that dress: the way back or the section it is, its name and its blocks. `document_page(title, body, lang, script, here)` — home_page_runtime.py:191
- HTML-escape what a source reports, so the page shows the words as they are. `esc(value)` — home_page_runtime.py:527
- The language the page answers in: what the person picked on the switch of this visit, else `page_language(project, accept_language, requested, cookie)` — home_page_runtime.py:534
- The JS that keeps a language choice on the device for a year, on every page of the site. `language_cookie_js(value_js)` — home_page_runtime.py:555
- The switch of the language of this page: the option the page answers in is the marked one, `language_switch_html(lang)` — home_page_runtime.py:569
- The bar of the sections with ``here`` as the present one. `nav_html(lang, here)` — home_page_runtime.py:583
- The way back from the page of one card to the overview. `home_link_html(lang)` — home_page_runtime.py:593
- The way to the map of the devices (computer_page_runtime.py). `devices_link_html(lang)` — home_page_runtime.py:603
- The top of a page that is not the home page itself: the house link of its own language, the `page_header_html(lang)` — home_page_runtime.py:609
- Put the bar of the sections and, on the page of one card, the way back to the overview into a page `insert_page_header(html, lang, here)` — home_page_runtime.py:615
- The strip of cards above the chat: one chip per card with `data-strip` in one compact row, `card_strip_html(lang)` — home_page_runtime.py:644
- The script of the strip: the words of the block are the wordbook of this module, the names of `card_strip_script(lang)` — home_page_runtime.py:724
- The whole page: one card per block, each card carrying only its own block. `render_home_page(payload)` — home_page_runtime.py:739
- The page as it answers at once: the frame and one empty card per block. No source is read `render_home_skeleton(payload)` — home_page_runtime.py:772
- The simple weather page: the now the source reports, the hours of today, tomorrow, and the `render_weather_page(payload)` — home_page_runtime.py:932

## infra.db (432 lines)
The SQLite database of a project: its tables, their upgrades, and connections that wait instead of failing when the file is busy.

Used by: action_runtime, action_status_runtime, cepuk_report_runtime, closed_python_runtime, context_runtime, correction_lesson_runtime, family_runtime, floating_icon_runtime, foundation_runtime, infra.project_layout, made_files_runtime, memory.commands, memory_digest_runtime, memory_embed_runtime, memory_maintenance_trigger_runtime, memory_recall_runtime, memory_request_runtime, memory_runtime, memory_schema_runtime, memory_topics_runtime, memory_typed_runtime, nightly_review_runtime, notes_runtime, owner_facts_update_runtime, reflection_runtime, routes.basic_routes, routes.chat_routes, self_check_runtime, semantic_writeback_runtime, shopping_list_runtime, speed_journal_runtime, stats_runtime, update_runtime, voice_identity_runtime

- `init_db(db_path)` — infra/db.py:155
- `migrate_db(db_path)` — infra/db.py:298
- `db_conn(project)` — infra/db.py:409
- `get_working_yaml(project)` — infra/db.py:424

## infra.project_layout (26 lines)
Creates the folder of a project with its files, settings and database when they are missing.

Used by: chat_route_runtime, context_runtime, main_impl

- `ensure_project_layout(pdir, brief)` — infra/project_layout.py:10

## infra.tool_runtime (341 lines)
Where files live (the mounts and the paths allowed in them) and the call to the local model.

Used by: attachments_runtime, cepuk_report_runtime, cepuk_watch_runtime, chat_conversation_router_runtime, correction_lesson_runtime, foundation_runtime, game_mode_runtime, infra.tools, lab_question_runtime, llm_runtime, made_files_runtime, memory_digest_runtime, memory_request_runtime, memory_runtime, mesh_chat_runtime, mesh_proof_runtime, mesh_utility_runtime, mission_runtime, model_profile_runtime, nightly_review_runtime, owner_facts_update_runtime, phone_help_runtime, phone_places_runtime, program_book_chat_runtime, reflection_runtime, routes.brand_routes, routes.files_routes, sandbox_policy_runtime, self_check_runtime, semantic_writeback_runtime, shopping_list_runtime, skills_registry_runtime, small_model_runtime, thinking_loop_runtime, workshop_runtime, workshop_tool_runtime

- The address of Ollama, read at the moment of the call. `ollama_base_url()` — infra/tool_runtime.py:92
- The size of the model's window: env OLLAMA_NUM_CTX, then the active profile, then `ollama_num_ctx()` — infra/tool_runtime.py:114
- The model for an ordinary answer: the one asked for, then env OLLAMA_MODEL, then `resolve_chat_model(requested)` — infra/tool_runtime.py:135
- `safe_join(root, rel_path)` — infra/tool_runtime.py:161
- The name from OWN_NAMES a resolved path lies in, "" for a file of the person. `own_name(project, path)` — infra/tool_runtime.py:188
- True for a resolved path nobody may read through Cepuk: what it keeps private, the memory, `kept_from_people(project, path)` — infra/tool_runtime.py:203
- `tool_read_file(project, path, mount, max_bytes)` — infra/tool_runtime.py:217
- Join all system messages into ONE leading system message (order kept). `merge_system_messages(messages)` — infra/tool_runtime.py:252
- One answer of the model. `form` is a JSON schema the answer has to fit, `patience` how many seconds it may take, `ollama_chat(messages, model, num_predict, temperature, form, patience, step, until, think)` — infra/tool_runtime.py:263

## infra.tools (162 lines)
The file tools: look, write, move, copy and delete inside the project's own folders.

Used by: attachments_runtime, llm_runtime, phone_files_runtime, program_book_chat_runtime, routes.upload_routes, table_tool_runtime, voice_identity_runtime, voice_retention_runtime, weather_runtime, workshop_tool_runtime

- `tool_list_dir(project, path, mount)` — infra/tools.py:24
- What the nearest existing folder above a missing path holds, for a model that misspelt a `what_is_there(project, path, mount, limit)` — infra/tools.py:33
- `tool_write_file(project, path, content, mount, max_chars)` — infra/tools.py:70
- `tool_delete_file(project, path, mount)` — infra/tools.py:89
- `tool_mkdir(project, path, mount)` — infra/tools.py:100
- `tool_delete_dir(project, path, mount)` — infra/tools.py:109
- `tool_move_file(project, src, dst, mount)` — infra/tools.py:122
- `tool_copy_file(project, src, dst, src_mount, dst_mount)` — infra/tools.py:135

## install_ledger_runtime (55 lines)
The journal of what the installation changed on this computer, read later by the removal.

Used by: engine_memory_runtime, install_script_runtime, uninstall_runtime

- `ledger_path(root)` — install_ledger_runtime.py:25
- Write down one change; ``ValueError`` for something the removal would not understand. `record(root, kind, where, target)` — install_ledger_runtime.py:29
- The entries in the order they were written. A damaged line does not hide the others. `read_ledger(root)` — install_ledger_runtime.py:41

## install_requirements_runtime (308 lines)
What this computer is and whether it can carry Cepuk: the first step of every installation.

Used by: engine_memory_runtime, install_script_runtime, mesh_chat_runtime, routes.chat_routes, this_computer_runtime

- The answer to «how do I put Cepuk on another computer». `how_to_install(language)` — install_requirements_runtime.py:111
- What the graphics card calls itself; "" when it cannot be asked. `card_name()` — install_requirements_runtime.py:172
- The facts everything else is decided on. `detect_machine()` — install_requirements_runtime.py:214
- What stands in the way, [] when nothing does. ``own_model`` is False when the settings `problems(machine, try_anyway, own_model)` — install_requirements_runtime.py:250
- The one model profile that fits (``model_profile_runtime.PROFILES``). `choose_profile(machine)` — install_requirements_runtime.py:279
- The stop in plain words, with the way around it where there is one. `message(found, language)` — install_requirements_runtime.py:294

## install_script_runtime (791 lines)
Installs Cepuk: the one installer for Linux, macOS and Windows.

Used by: cepuk_service_runtime, floating_icon_runtime

- `log_file()` — install_script_runtime.py:428
- `settings_file()` — install_script_runtime.py:432
- The profile this folder already has, "" when there is none we know. The settings are read `chosen_profile()` — install_script_runtime.py:443
- Where the model answers: another computer when the settings name one. `model_address()` — install_script_runtime.py:450
- `is_remote(address)` — install_script_runtime.py:458
- Add what is missing and leave everything the person has written as it is. `write_settings(profile, language)` — install_script_runtime.py:462
- `machine_words(machine)` — install_script_runtime.py:481
- For the log only: which Cepuk met which computer, so nobody has to be asked afterwards. `about_line(machine)` — install_script_runtime.py:486
- The folder itself or the nearest one above it that is already there. `existing(folder)` — install_script_runtime.py:499
- Where Ollama keeps its models: on Linux it runs as a user of its own. `models_folder()` — install_script_runtime.py:506
- Talks to the engine directly: a proxy of the system does not know this address. `local_session()` — install_script_runtime.py:517
- `engine_version(address)` — install_script_runtime.py:539
- `has_model(address, model)` — install_script_runtime.py:543
- A build that Ollama's own developers made calls itself 0.0.0 and counts as new. `new_enough(have, need)` — install_script_runtime.py:548
- `wait_for_engine(address, seconds, need)` — install_script_runtime.py:556
- The program itself; a fresh installation is not on the PATH of this window yet. `find_ollama()` — install_script_runtime.py:565
- `start_ollama(program)` — install_script_runtime.py:574
- The script of Ollama needs these; a fresh Linux often comes without them. `install_tools(names)` — install_script_runtime.py:589
- Download the model through the engine; "" when it is here, else the reason. The engine `pull_model(address, model, log, size_gb)` — install_script_runtime.py:607
- The desktop as the person sees it; Windows may keep it in OneDrive. `desktop_folder()` — install_script_runtime.py:659
- `write_shortcut(url)` — install_script_runtime.py:677
- List Cepuk among the installed apps of Windows, with its own way to remove it. `add_windows_app()` — install_script_runtime.py:696
- Without a screen Python would open a text browser inside this very window. `can_show_browser()` — install_script_runtime.py:714
- Take the name of the person out of a text that will be shown to strangers. `redact_personal(content)` — install_script_runtime.py:720
- The file for the forum. Of the server's log it shows only the start that has just failed: `write_report(machine, problem, server_log_from)` — install_script_runtime.py:739
- `main(argv)` — install_script_runtime.py:756

## lab_question_runtime (273 lines)
Lab question runtime — the question a lab mission asks its owner.

Used by: cepuk_watch_runtime, mission_runtime, routes.basic_routes

- `journal_path(project)` — lab_question_runtime.py:68
- How the question becomes buttons: the model's words, honest free on any doubt. `question_options(project, question)` — lab_question_runtime.py:117
- The question awaiting the owner now, or None: closed questions never resurface. `pending_question(project)` — lab_question_runtime.py:137
- Close the card of one mission: its current question joins the answered journal. `mark_answered(project, mission_id, question)` — lab_question_runtime.py:163
- The owner's answer leaves exactly once; only a delivered answer closes the card. `answer_from_chat(project, mission_id, text)` — lab_question_runtime.py:186
- True from 23:00 to 06:59 in the owner's own timezone: no chat pings by night. `is_quiet_hours(now)` — lab_question_runtime.py:198
- Tell the owner the question once: at night the line waits, the morning delivers it. `notify_owner(project, row, now)` — lab_question_runtime.py:217
- The morning pass: every stored night question reaches the owner exactly once. `deliver_notifications(project, now, waiting)` — lab_question_runtime.py:241

## lab_status_runtime (74 lines)
What the connected lab is busy with, read from the status file it leaves in the project.

Used by: context_runtime

- Items of <project files>/lab_status.json when it is fresh (read-only). `read_current_work_items(project, now, max_age_days)` — lab_status_runtime.py:48

## llm_runtime (670 lines)
One turn with the language model: builds the prompt, asks, and reads the answer into a plan or a reply.

Used by: chat_llm_runtime, chat_multi_request_runtime, planner_runtime

- `own_skills` names what the program does itself: the model may then answer with mode `llm_auto(project, user_id, session_id, context_path, message, app_obj, ui_language, asked_to_act, own_skills, done_already, look)` — llm_runtime.py:371

## made_files_runtime (325 lines)
Files that an answer brings: which ones the person can download, and whether a file it tells of is really there.

Used by: chat_exec_runtime, chat_jobs_runtime, infra.tool_runtime, llm_runtime, plan_answer_runtime, program_run_runtime, routes.basic_routes, table_tool_runtime, workshop_tool_runtime

- `card(root, path)` — made_files_runtime.py:84
- The files of the person that these words name. Of two files with one name the newer one is meant. `named_in(project, words)` — made_files_runtime.py:116
- The files to put under an answer: those it made, and those of the person that it names. `files_of(project, result, message)` — made_files_runtime.py:127
- What the model hears when its answer names a file that a plan of the last day was to make and that is not there; `never_came(project, reply)` — made_files_runtime.py:151
- The tables from which a new one was made: the talk has gone on with that one. `already_continued(project)` — made_files_runtime.py:173
- The file this program made last, when it is still there. `last_made(project)` — made_files_runtime.py:179
- Where the file lies that a model names without its folder; as it was said when no file has that name. `place_of(project, said)` — made_files_runtime.py:188
- The last table that was made from this one, or from one made from it; "" when there is none. `newest_from(project, source)` — made_files_runtime.py:200
- What is wrong with words about a file that this answer did not make, said to the model. `not_made(project)` — made_files_runtime.py:232
- The words about what was done, and where on this computer the made files lie. `with_the_place(project, calls, reply, language)` — made_files_runtime.py:239
- The files to put under an answer that is shown again, when the chat is opened anew. `said_before(project, reply, message)` — made_files_runtime.py:253
- What the model knows of the file made last: where it is, and how the person comes to it. `model_rule(project)` — made_files_runtime.py:260
- True when the words tell of a file as made, and it is not there. `tells_of_no_file(project, text)` — made_files_runtime.py:306
- The words without the file that is not there, and the truth in its place; other words stay as they are. `without_made_up_file(project, text, language)` — made_files_runtime.py:311

## made_formulas_runtime (166 lines)
Looks over the formulas of a table that a program has written, and puts their results beside them.

Used by: made_pages_runtime, program_run_runtime, workshop_runtime, workshop_tool_runtime

- What is wrong with the formulas of a made table, for the model that wrote the program. `faults(path)` — made_formulas_runtime.py:53
- A row that sums up the rows above it and does not come out as their sum: mostly it stands on the last of them. `total_off(path)` — made_formulas_runtime.py:81
- What a person would not see in a made table, because a chart lies on it or has no axes, for the model that wrote the program. `hidden(path)` — made_formulas_runtime.py:125
- Puts the results of the formulas into the file, for everything that shows a table and cannot count. `with_results(path)` — made_formulas_runtime.py:159

## made_pages_runtime (384 lines)
A page that Cepuk made is more than a picture of one: what the person writes into it stays, and a program beside it makes real files out of that.

Used by: page_trial_runtime, phone_access_runtime, program_run_runtime, routes.files_routes, workshop_runtime, workshop_tool_runtime

- The page as the browser gets it. One that keeps nothing and starts nothing stays as it is. `shown(page, path, language)` — made_pages_runtime.py:98
- A new page with what a phone needs to show it at a readable size, and a plain look when it brought none of its own. `dressed(text)` — made_pages_runtime.py:132
- `may(page, secret)` — made_pages_runtime.py:142
- One entry is kept, or taken away without a value. What another device changed since this page saw it is not written over. `keep(page, key, value, seen)` — made_pages_runtime.py:147
- `same(page, seen)` — made_pages_runtime.py:165
- The program beside the page works with what the page hands to it. An update may have taken the closed Python along: then it is got again. `run(project, root, page, program, data, language)` — made_pages_runtime.py:169
- The programs a page starts. `programs_of(text)` — made_pages_runtime.py:219
- How the entries of an example of page.json name their values. `names_in(example)` — made_pages_runtime.py:225
- What the model has to hear about the buttons of its page. `programs`: what lies beside it, by name; `wanted`: a file `wrong_in(text, name, programs, wanted)` — made_pages_runtime.py:260
- Every date in the text written as a date field of a page sends it, so that two texts can be compared. `one_way(text)` — made_pages_runtime.py:295
- The example of page.json in the forms that a browser really sends, "" when it has them already. `page`: the text of `as_sent(example, page, sends)` — made_pages_runtime.py:313
- The model tried its program with an example of page.json that names the values otherwise than its page does. That is `other_names(text, name, programs, example)` — made_pages_runtime.py:346
- Where there is but one button to add an entry and to make the file, it changes its meaning, and after a reload the `one_button(text, name, programs)` — made_pages_runtime.py:357
- The programs of a page of the person, which have to go along when it is changed. `beside(page)` — made_pages_runtime.py:368
- How the data looks that the person has written into this page already. `what_it_keeps(page)` — made_pages_runtime.py:374
- The new version of a page begins with the data of the old one. `hand_over(old, new)` — made_pages_runtime.py:380

## main (4 lines)
The entry point of the server: ``uvicorn main:app``.

Used by: chat_jobs_runtime, phone_access_runtime

## main_impl (53 lines)
The application itself: the FastAPI app, its routes and its background workers.

Used by: main

- A new home gets its memory before the first page asks for it, not with the first message. `prepare_home()` — main_impl.py:28

## main_parsing_runtime (108 lines)
Reads the JSON a model returned, also when it is slightly broken.

Used by: cepuk_report_runtime, cepuk_watch_runtime, correction_lesson_runtime, lab_question_runtime, llm_runtime, memory_digest_runtime, memory_request_runtime, mesh_chat_runtime, mission_runtime, nightly_review_runtime, notes_runtime, owner_facts_update_runtime, planner_runtime, program_book_runtime, reflection_runtime, self_check_runtime, semantic_writeback_runtime, shopping_list_runtime, skills_registry_runtime, thinking_loop_runtime, workshop_tool_runtime

- The first JSON object in the answer, whatever the model wrote around it, or None. `parse_model_json(raw, whole)` — main_parsing_runtime.py:64
- Calls written in the form a model was trained to, <function=name><parameter=path>… or JSON `native_calls(raw)` — main_parsing_runtime.py:89
- The entries of a list field. A model writes a single entry as a plain string now and then; `listed(value, by_comma)` — main_parsing_runtime.py:101

## main_route_registration_runtime (69 lines)
Connects every route module and the plugins to the application.

Used by: main_impl

- `register_main_routes(app)` — main_route_registration_runtime.py:11

## main_time_runtime (338 lines)
Answers the time, the date and the day of the week, and updates the summary of a talk later.

Used by: chat_conversation_router_runtime, chat_deterministic_runtime, chat_exec_runtime, chat_llm_runtime, chat_multi_request_runtime, chat_plan_runtime, main_impl, plan_answer_runtime, routes.chat_routes, routes.upload_routes, shopping_list_runtime, weather_runtime

- Remember the session-summary update to run after the reply, not inside it. `defer_session_summary_update(update_session_summary_if_needed, project, session_id, user_id, context_path, words_follow)` — main_time_runtime.py:34
- `pending_session_summary_updates()` — main_time_runtime.py:51
- Run the remembered updates. Called after a reply, outside the fast path. `flush_pending_session_summary_updates(exclude)` — main_time_runtime.py:66
- Start the background worker that runs the remembered updates, once. `start_session_summary_worker()` — main_time_runtime.py:82
- Stop the worker, wait for it, and empty the queue so nothing leaks into the next test. `stop_session_summary_worker()` — main_time_runtime.py:95
- The remembered updates after an upload: the words of the clip are asked about at once, so these leave the model to that answer. `flush_pending_behind_the_talk()` — main_time_runtime.py:126
- Handle natural language time question before normal user episode write. `handle_natural_time_question()` — main_time_runtime.py:293

## memory.commands (101 lines)
Write and delete the notes Cepuk keeps about a person (`semantic_notes`).

Used by: memory_request_runtime, semantic_writeback_runtime

- Several notes (title, content, tags) in one transaction: all of them or none. `add_semantic_notes(project, note_type, rows, user_id, context_path)` — memory/commands.py:48
- `add_semantic_note(project, note_type, title, content, tags, user_id, context_path)` — memory/commands.py:65
- `delete_semantic_notes_by_ids(project, user_id, context_path, ids)` — memory/commands.py:68
- `clear_session_summary(project, session_id, user_id, context_path)` — memory/commands.py:90

## memory_digest_runtime (202 lines)
Turns older parts of the talks into short digests, so that they can still be recalled later.

Used by: ops.memory_maintenance

- Summarize text using LLM and return structured result with summary, topics and importance. `llm_summarize(text)` — memory_digest_runtime.py:15
- Build digests from cool (older than min_age_seconds) episodes. `build_digests(project, user_id)` — memory_digest_runtime.py:58
- The digests of one person, newest first. `list_digests(project, user_id)` — memory_digest_runtime.py:148
- Demote importance of digests and topics that haven't been recalled recently. `demote_unused(project, user_id)` — memory_digest_runtime.py:164

## memory_embed_runtime (257 lines)
Search in the notes by meaning: vectors from a local embedding model, stored next to the notes.

Used by: context_runtime, game_mode_runtime, mesh_utility_runtime

- Embed texts via Ollama /api/embed. Any error -> [] (never raise). `embed(texts)` — memory_embed_runtime.py:57
- Embed semantic_notes of this user that have no vector yet (<= limit per call). `index_notes(project, user_id, limit)` — memory_embed_runtime.py:124
- Notes of this user similar to query by meaning, best first. `semantic_search(project, user_id, query, k, min_score, timeout, skip_report)` — memory_embed_runtime.py:155
- Wait for this module's own still-running background threads; safe when there are none. `join_background_threads(timeout)` — memory_embed_runtime.py:236

## memory_governance_runtime (153 lines)
The rules of forgetting: what is erased, what is only set aside, and what may still be recalled.

Used by: memory_retrieval_policy_runtime, memory_typed_runtime

- `normalize_memory_kind(value)` — memory_governance_runtime.py:110
- `normalize_forget_mode(value)` — memory_governance_runtime.py:121
- `is_hard_delete_mode(mode)` — memory_governance_runtime.py:126
- `forget_status_for_kind(kind, mode)` — memory_governance_runtime.py:130
- `is_retrievable_status(status)` — memory_governance_runtime.py:148
- `can_retrieve_row(row)` — memory_governance_runtime.py:152

## memory_maintenance_trigger_runtime (730 lines)
Cares for the memory while nobody talks to Cepuk: digests, topics, vectors and the thinking between talks.

Used by: cepuk_mentor_runtime, main_impl, ops.memory_maintenance, program_book_chat_runtime, reflection_runtime, self_check_runtime, update_runtime

- Whether background maintenance runs for this project: `memory_maintenance.auto` in the `memory_auto_enabled(project)` — memory_maintenance_trigger_runtime.py:23
- False while a chat answer is being formed (`speed_journal_runtime._ACTIVE`) or a model `model_is_free()` — memory_maintenance_trigger_runtime.py:33
- How many digests one pass may create: small by day, bigger by night (catch-up). `pass_limits(now)` — memory_maintenance_trigger_runtime.py:50
- Wall-clock budget of one pass, seconds: 180 s by day, 900 s by night. `pass_time_limit(now)` — memory_maintenance_trigger_runtime.py:57
- Get maintenance policy for a project/user pair. `get_policy(project, user_id)` — memory_maintenance_trigger_runtime.py:64
- Record the result of a maintenance run. `record_maintenance_result(project, user_id)` — memory_maintenance_trigger_runtime.py:101
- The people whose episodes this project holds — one maintenance line per one of `maintenance_users(project)` — memory_maintenance_trigger_runtime.py:156
- What the owner must see about this person's background memory: `maintenance_status(project, user_id)` — memory_maintenance_trigger_runtime.py:168
- One honest line per person with episodes: when the memory was last processed, how `maintenance_lines(project)` — memory_maintenance_trigger_runtime.py:226
- Adjust idle/messages thresholds from runs recorded AFTER the last policy change (see contract). `adapt_policy(project, user_id)` — memory_maintenance_trigger_runtime.py:254
- Check if maintenance is due for a project/user pair. `maintenance_due(project, user_id)` — memory_maintenance_trigger_runtime.py:287
- Run maintenance if it is due. `maybe_run_maintenance(project, user_id)` — memory_maintenance_trigger_runtime.py:418
- Iterate through all projects and users with episodes,  `maintenance_tick()` — memory_maintenance_trigger_runtime.py:546
- Start the background maintenance scheduler daemon thread. `start_maintenance_scheduler()` — memory_maintenance_trigger_runtime.py:650
- Stop the scheduler thread and wait for it to finish. `stop_maintenance_scheduler()` — memory_maintenance_trigger_runtime.py:718

## memory_recall_runtime (133 lines)
Recalls old talks when the question is about the past: digests first, then the words themselves.

Used by: chat_conversation_router_runtime, context_runtime, mesh_chat_runtime, reflection_runtime, thinking_loop_runtime

- `needs_deep_recall(message)` — memory_recall_runtime.py:37
- `parse_time_hint(query)` — memory_recall_runtime.py:61
- `recall_deep(project, user_id, query)` — memory_recall_runtime.py:87

## memory_request_runtime (411 lines)
What a person asks Cepuk to do with its memory: keep something, forget something, forget everything.

Used by: chat_deterministic_runtime, chat_phase_runtime, routes.chat_routes

- Do or prepare one request. "forget" in the result names what a yes would delete: `handle_memory_request(action, text, message, project, user_id, cpath, language, earlier)` — memory_request_runtime.py:234
- Wait for the yes to `reply`, which must already be stored as the last answer of this chat. `open_question(project, session_id, user_id, cpath, message, reply, forget)` — memory_request_runtime.py:307
- The forget question this chat is waiting on; one that is no longer the last word is closed. `waiting_question(project, session_id, user_id, cpath)` — memory_request_runtime.py:319
- Carry out a plain yes, take a plain no; anything else is not an answer to the question. `answer_waiting_question(project, session_id, user_id, cpath, message, language, cmd)` — memory_request_runtime.py:376
- /remember, /forget, /forget_all, /forget_except: the same work, the action already named. `handle_command(cmd, payload, project, user_id, cpath, language)` — memory_request_runtime.py:408

## memory_retrieval_policy_runtime (257 lines)
Chooses which entries of the lasting memory reach the model, in which order and how many.

Used by: context_runtime

- `retrieval_limits(overrides)` — memory_retrieval_policy_runtime.py:29
- `rank_typed_memory_rows(kind, rows)` — memory_retrieval_policy_runtime.py:60
- `collect_typed_memory_packet(project)` — memory_retrieval_policy_runtime.py:93
- `format_typed_memory_packet(packet)` — memory_retrieval_policy_runtime.py:192

## memory_runtime (231 lines)
Stores every turn of a talk and keeps the running summary of a long one.

Used by: chat_deterministic_runtime, chat_exec_runtime, chat_llm_runtime, chat_multi_request_runtime, chat_plan_runtime, context_runtime, lab_question_runtime, memory_digest_runtime, memory_recall_runtime, mesh_chat_runtime, phone_files_runtime, phone_help_runtime, plan_answer_runtime, program_book_chat_runtime, routes.basic_routes, routes.chat_routes, routes.upload_routes, update_runtime

- True for a memory line that is service chatter, not a turn of the person. `is_service_episode(content)` — memory_runtime.py:48
- Adds one episode and returns its id, so a caller can point a journal row at it. `add_episode(project, role, content, session_id, user_id, context_path, meta_text)` — memory_runtime.py:99
- `get_session_turns(conn, session_id, user_id, context_path)` — memory_runtime.py:119
- `save_session_summary(conn, sid, uid, cpath, turns, summary)` — memory_runtime.py:129
- `build_summary_update_text(project, session_id, user_id, context_path, last_n)` — memory_runtime.py:142
- True when the session summary of this conversation is due for an update. `summary_update_needed(project, session_id, user_id, context_path)` — memory_runtime.py:156
- `update_session_summary_if_needed(project, session_id, user_id, context_path)` — memory_runtime.py:179

## memory_schema_runtime (213 lines)
The tables of the lasting memory: people, facts, preferences, goals, relationships and project states.

Used by: correction_lesson_runtime, family_runtime, memory_request_runtime, memory_typed_runtime, nightly_review_runtime, owner_facts_update_runtime

- `memory_schema_tables()` — memory_schema_runtime.py:25
- `ensure_typed_memory_schema(project)` — memory_schema_runtime.py:185

## memory_secrets_runtime (28 lines)
Hides passwords, tokens and keys in a text before it is stored or shown.

Used by: context_runtime, memory_digest_runtime, memory_recall_runtime, memory_request_runtime

- Replace secrets in text with [СКРЫТО]. `redact_secrets(text)` — memory_secrets_runtime.py:6

## memory_topics_runtime (202 lines)
The catalogue of topics a person has talked about, built from the digests.

Used by: context_runtime, memory_digest_runtime, memory_recall_runtime, ops.memory_maintenance

- Topics of one digest row, whatever form the row carries. `parse_topics(value)` — memory_topics_runtime.py:11
- Digest ids of one topic row, as stored: JSON array of ints, or plain '5' / '5,6'. `parse_topic_ids(value)` — memory_topics_runtime.py:35
- Merge key only: lowercase, trim edges, multiple spaces -> one, 'ё' -> 'е'. `normalize_topic_name(name)` — memory_topics_runtime.py:53
- normalized merge key -> the first spelling of that topic as it was written `first_seen_spellings(project, user_id)` — memory_topics_runtime.py:59
- Rebuilds the whole topic catalog for one user: exactly one row per normalized topic. `rebuild_topics(project, user_id)` — memory_topics_runtime.py:85
- Returns list of topics ordered by importance desc; ties: the topic whose newest `list_topics(project, user_id)` — memory_topics_runtime.py:173

## memory_typed_runtime (588 lines)
Stores, lists, changes and erases the entries of the lasting memory.

Used by: cepuk_watch_runtime, correction_lesson_runtime, home_cards_runtime, memory_request_runtime, memory_retrieval_policy_runtime, owner_facts_update_runtime

- `list_entities(project)` — memory_typed_runtime.py:59
- `add_fact(project, subject, predicate, object, text)` — memory_typed_runtime.py:88
- `list_facts(project)` — memory_typed_runtime.py:142
- `add_preference(project, preference_key, preference_value)` — memory_typed_runtime.py:175
- `list_preferences(project)` — memory_typed_runtime.py:227
- `add_goal(project, title)` — memory_typed_runtime.py:256
- `list_goals(project)` — memory_typed_runtime.py:309
- `list_project_states(project)` — memory_typed_runtime.py:335
- `update_entity_status(project, entity_id, status)` — memory_typed_runtime.py:449
- `update_fact_status(project, fact_id, status)` — memory_typed_runtime.py:461
- `update_preference_status(project, preference_id, status)` — memory_typed_runtime.py:473
- `update_goal_status(project, goal_id, status)` — memory_typed_runtime.py:485
- `update_project_state_status(project, state_id, status)` — memory_typed_runtime.py:498
- `forget_typed_memory_by_id(project, kind, row_id)` — memory_typed_runtime.py:509

## memory_types_runtime (171 lines)
The vocabulary of the lasting memory: the kinds, statuses and sources an entry may have.

Used by: memory_governance_runtime, memory_typed_runtime

- `is_valid_memory_status(value)` — memory_types_runtime.py:152
- `is_valid_source_kind(value)` — memory_types_runtime.py:156
- `normalize_confidence(value)` — memory_types_runtime.py:160

## mesh_board_runtime (229 lines)
Mesh through the public board: the way of a card between homes that have never met.

Used by: mesh_chat_runtime, mesh_exchange_runtime, mesh_policy_runtime

- The address of the board; empty when the settings switch it off (``mesh.board: "off"``). `url()` — mesh_board_runtime.py:38
- Friends with a repository of their own stay among themselves; everybody else meets at the board. `used()` — mesh_board_runtime.py:47
- `state(project)` — mesh_board_runtime.py:56
- How the board knows an official build: the sha256 of its signed list of files. `build_sha()` — mesh_board_runtime.py:70
- One step with the board. Whoever calls it has asked the gate of Mesh before. `exchange(project)` — mesh_board_runtime.py:196
- The cards were tried in this step: say what held. `after_the_check(project)` — mesh_board_runtime.py:216
- How many homes took part within seven days, this one included, as the board said at the last step. `homes_seen(project)` — mesh_board_runtime.py:224

## mesh_card_runtime (674 lines)
A card of experience: what a home gives to its friends of its own free will.

Used by: mesh_board_runtime, mesh_chat_runtime, mesh_exchange_runtime, mesh_policy_runtime, mesh_proof_runtime, mesh_transport_runtime, mesh_utility_runtime, thinking_loop_runtime

- The folder mesh of a home: keys, offered cards, the outbox, the journal. `mesh_dir(project)` — mesh_card_runtime.py:70
- What is wrong with a card, each line with the name of the field; [] for a valid one. `validate_card(card)` — mesh_card_runtime.py:187
- The canonical JSON of the content: without the signature and without card_id itself. `canonical_json(card)` — mesh_card_runtime.py:205
- The address of a card (card_id): sha256 of its canonical content. `content_hash(card)` — mesh_card_runtime.py:211
- The pair of ed25519 keys of a home: made once and used again. `load_or_create_keys(project)` — mesh_card_runtime.py:232
- The name other homes see: ``mesh.house``, or one made from the key of this home. `house_name(project)` — mesh_card_runtime.py:266
- A copy of the card with the signature of the home: card_id and signature{key_id, value}. `sign_card(card, keys)` — mesh_card_runtime.py:286
- Is the signature of a card genuine, by our key with its key_id or by the given PEM? `verify_signature(card, public_key)` — mesh_card_runtime.py:314
- `journal_path(project)` — mesh_card_runtime.py:352
- The kinds of personal data found in any text of a card, source.ref and symptom_signature too. `card_findings(card, blocklist)` — mesh_card_runtime.py:388
- Take a card from a friend: {"ok": bool, "error": str}. `receive_card(project, card, public_key)` — mesh_card_runtime.py:430
- `verdicts_path(project)` — mesh_card_runtime.py:462
- Our verdict about a card, SEPARATE from what the card says. `record_verdict(project, card_id, verdict, note)` — mesh_card_runtime.py:466
- Cepuk OFFERS a card: signed, checked for privacy and put into proposed/. `propose_card(project, card)` — mesh_card_runtime.py:491
- What waits for the owner's answer and has not left yet. `pending_proposals(project)` — mesh_card_runtime.py:520
- The card offered last, which is the one the question is about. `latest_pending_card(project)` — mesh_card_runtime.py:525
- The outbox: only a card with the owner's yes gets here. `ready_to_send(project)` — mesh_card_runtime.py:542
- The owner's yes: the card moves to ready_to_send/. `approve_card(project, card_id)` — mesh_card_runtime.py:564
- The owner's no: the card stays at home in rejected/, the reason goes into the journal. `reject_card(project, card_id, reason)` — mesh_card_runtime.py:569
- The whole card and the question whether to send it, in the language of the talk. `format_proposal_for_owner(card, language)` — mesh_card_runtime.py:641

## mesh_chat_runtime (841 lines)
Cards of experience in the chat: the owner tells a case and answers the question about it.

Used by: routes.chat_routes

- The stems of the words in the examples of the skill mesh_card, the same the model reads. `card_prefixes()` — mesh_chat_runtime.py:168
- Does the message carry a word of those examples: not the meaning, only which way to go. `mentions_card(text)` — mesh_chat_runtime.py:183
- Does an offered card wait for an answer in this home. `waiting_for_answer(project)` — mesh_chat_runtime.py:191
- The model chose the card and asked back, although exactly one card waits for an answer and its `hedge_is_resolved(skill, slots, text, project)` — mesh_chat_runtime.py:208
- One call of the model: can the check be done as "say X and look for Y in the answer"? `probe_executability(probe_input, probe_expected)` — mesh_chat_runtime.py:302
- Did Cepuk ask about a card in his last answer. `asked_in(last_answer)` — mesh_chat_runtime.py:460
- The short way without the model: a card waits and the owner answered yes or no. `pending_card_answer(text, project, language, asked_just_now)` — mesh_chat_runtime.py:466
- One answer of the skill mesh_card: the whole card with its question, or what the yes or no did. `handle_mesh_card_decision(slots, text, project, user_id, session_id, cpath, language)` — mesh_chat_runtime.py:490
- Did the owner repeat one of the two offered answers, in any of the languages. `answer_to_choice_question(text)` — mesh_chat_runtime.py:519
- The answer to "how is Mesh doing?" in four to six whole sentences. `mesh_report_text(project, question, language)` — mesh_chat_runtime.py:799
- The skill mesh_report: what came from other homes, what is in the quarantine, on and off. `handle_mesh_report(slots, text, project, user_id, session_id, cpath, language)` — mesh_chat_runtime.py:821

## mesh_exchange_runtime (214 lines)
The calm hourly exchange of cards with other homes.

Used by: memory_maintenance_trigger_runtime, mesh_chat_runtime, mesh_policy_runtime

- Whether there is any way to another home: the repository of friends or the board. `reachable()` — mesh_exchange_runtime.py:47
- The owner chose anew, so the running hour no longer counts: drop the marks of all homes. `clear_step_marks(project)` — mesh_exchange_runtime.py:96
- One calm step of the exchange for the home ``project``; git runs only when it is due. `run_mesh_exchange(project, now)` — mesh_exchange_runtime.py:175

## mesh_policy_runtime (687 lines)
The owner's choice about Mesh, the manifest of an official build and the passport of a home.

Used by: cepuk_mentor_runtime, install_script_runtime, mesh_board_runtime, mesh_chat_runtime, mesh_exchange_runtime, mesh_proof_runtime, mesh_transport_runtime, plugin_runtime, routes.basic_routes, update_runtime

- The owner's choice: ``yes``, ``no`` or ``unset``. There is no default. `mesh_choice(project)` — mesh_policy_runtime.py:92
- Keep the owner's choice and write the event ``mesh_choice`` into the journal. `set_mesh_choice(project, choice)` — mesh_policy_runtime.py:101
- The date of the last choice, YYYY-MM-DD, from the journal; empty while there is none. `choice_date(project)` — mesh_policy_runtime.py:116
- A short explanation of Mesh and two equal answers, without a push in either direction. `choice_question(language)` — mesh_policy_runtime.py:210
- The reminder that a choice is open: said once, and empty after the choice. `pending_reminder(project, language)` — mesh_policy_runtime.py:218
- What Mesh is, and the question with its two answers for as long as nobody has chosen. `explain(project, language)` — mesh_policy_runtime.py:235
- The relative paths of the core files. `core_files(root)` — mesh_policy_runtime.py:254
- The core files that joined after 1.1.14. `later_files(root)` — mesh_policy_runtime.py:260
- The relative paths, with «/», of the Python files of the plugins: for every folder with a `plugin_files(root)` — mesh_policy_runtime.py:291
- Hex sha256 over the bytes of a PEM public key (the key's fingerprint). `release_key_fingerprint(public_pem)` — mesh_policy_runtime.py:349
- True only when the key (bytes / PEM text / path) hashes to the anchored fingerprint. `release_key_anchored(public_pem)` — mesh_policy_runtime.py:367
- Turn the explicit test-only mode on/off (honest tests with their own keys). `allow_test_release_key(enabled)` — mesh_policy_runtime.py:375
- Whether the test-only release-key mode is currently on. `release_key_test_enabled()` — mesh_policy_runtime.py:381
- Write ``release_manifest.json`` and its ed25519 signature ``release_manifest.sig``. `write_manifest(root, release_private_key)` — mesh_policy_runtime.py:412
- `why(key, language)` — mesh_policy_runtime.py:482
- Is the build intact: the manifest is whole, the signature genuine and no file changed. `verify_build(root, language)` — mesh_policy_runtime.py:486
- The part ``plugins`` of a manifest whose signature was really confirmed. `signed_plugin_hashes(root)` — mesh_policy_runtime.py:543
- The only gate of Mesh: the owner's yes AND an intact build AND a version that may take part. `mesh_gate(project, language)` — mesh_policy_runtime.py:588
- The state of Mesh for the owner: ``on`` and the reason, which is empty only when it is on. `mesh_status(project, language)` — mesh_policy_runtime.py:612
- The passport of a home: its key and the hash of the official build, signed with that key. `make_passport(project)` — mesh_policy_runtime.py:622
- Is a passport honest: all fields, the key, the signature by the public key and our build. `verify_passport(passport, sender_public_pem, official_build_id)` — mesh_policy_runtime.py:659

## mesh_proof_runtime (267 lines)
A foreign card is tried at home before it is used, and the result is kept as a signed proof.

Used by: mesh_board_runtime, mesh_chat_runtime, mesh_exchange_runtime, mesh_utility_runtime

- Ask the model the question of a card and write the proof; without an answer there is no proof. `run_card_check(project, card)` — mesh_proof_runtime.py:80
- Try the accepted cards that have no proof yet, ``most`` of them; stop as soon as the model does not answer. `check_unproven_cards(project, most)` — mesh_proof_runtime.py:104
- The proofs of the home: ``mesh/proofs.jsonl``, beside ``verdicts.jsonl``. `proofs_path(project)` — mesh_proof_runtime.py:125
- The last proof for this hash of a card, or None. `latest_proof(project, card_hash)` — mesh_proof_runtime.py:184
- Is the signature of a proof genuine; our PEM is found by its key_id. `verify_proof(row, public_key)` — mesh_proof_runtime.py:203
- May the card be used: only with a VALID proof ``confirmed``. `card_usable(project, card)` — mesh_proof_runtime.py:235
- The sorted card_id of the accepted cards with a valid proof. `usable_card_ids(project)` — mesh_proof_runtime.py:253

## mesh_transport_runtime (629 lines)
mesh-v0 step 2: card transport through a private git repo.

Used by: mesh_board_runtime, mesh_chat_runtime, mesh_exchange_runtime

- Whether the address of the shared repository is known; without it no card can travel. `configured()` — mesh_transport_runtime.py:51
- The other homes this one already sees, without a single call of git. `known_houses(project)` — mesh_transport_runtime.py:56
- Categories of hidden commands: delete / exfiltration / override_rules. `injection_findings(card)` — mesh_transport_runtime.py:202
- Categories of executable content a Mesh card must never carry: ``code`` (source), `executable_findings(card)` — mesh_transport_runtime.py:248
- All ready cards -> houses/<house>/ in the clone + git commit/push. `send_ready(project)` — mesh_transport_runtime.py:298
- Fetch the repo, quarantine every foreign house card, mark (not execute). `fetch_incoming(project)` — mesh_transport_runtime.py:456
- Marked cards: house, card_id, key_id, kind, flags, ts (latest per card). `quarantine_list(project)` — mesh_transport_runtime.py:554
- Move one card from the quarantine to received/, through every gate and in this order. `accept_quarantined(project, house, card_id)` — mesh_transport_runtime.py:576

## mesh_utility_runtime (249 lines)
An accepted card of Mesh gives the model a short hint.

Used by: chat_llm_runtime, context_runtime, mesh_chat_runtime

- `pending_path(project)` — mesh_utility_runtime.py:37
- `usage_path(project)` — mesh_utility_runtime.py:41
- The cards that may be used: accepted and with a valid proof. `usable_cards(project)` — mesh_utility_runtime.py:70
- The card the model finds similar, or None: nothing fits, the number is out of range or the `pick_card(project, message, ask)` — mesh_utility_runtime.py:139
- One hint for the model: what worked in another home, and what the hint is not. `hint_text(card)` — mesh_utility_runtime.py:171
- Write down that a card was used; returns the usage_id. `record_usage(project, card, message, session_id, answer_id)` — mesh_utility_runtime.py:184
- The hint and its usage_id when a similar usable card was found, or None. `experience_hint(project, message, session_id, ask)` — mesh_utility_runtime.py:208
- Put the answer_id into the waiting line and move it to usage.jsonl. `link_answer(project, usage_id, answer_id)` — mesh_utility_runtime.py:223
- How many answers were given with the hint of a card from another home. `used_answers(project)` — mesh_utility_runtime.py:247

## mission_runtime (539 lines)
Mission runtime — chat missions through the external lab-mission command.

Used by: cepuk_watch_runtime, chat_deterministic_runtime, home_cards_runtime, lab_question_runtime, program_book_chat_runtime, research_fetch_runtime, routes.chat_routes, self_check_runtime, status_page_runtime, thinking_loop_runtime, trash_runtime, update_runtime, voice_retention_runtime

- `mission_command_path()` — mission_runtime.py:34
- `run_mission_command(args, stdin_text)` — mission_runtime.py:39
- `mission_submit(text, user_id)` — mission_runtime.py:58
- `mission_status()` — mission_runtime.py:65
- `mission_answer(mission_id, text)` — mission_runtime.py:78
- `format_status_reply(status_doc, lang)` — mission_runtime.py:87
- A lab is the owner's own addition: a home without its command has none, and there the `lab_is_connected()` — mission_runtime.py:141
- `format_confirm_reply(mission_id, lang)` — mission_runtime.py:147
- The lab status in human counts and names: no ids, no machine words. `human_status_summary(status_doc, lang)` — mission_runtime.py:162
- Two to four plain sentences about the lab for any person: no ids, no tables. `human_lab_answer(summary, lang)` — mission_runtime.py:232
- What the lab asks the person, one line per waiting mission, under its human name. `waiting_questions(status_doc)` — mission_runtime.py:265
- The reply to a question about what the lab is doing, for any person. `handle_lab_status_request(project, user_id, lang, full)` — mission_runtime.py:276
- `plain_failure_reply(prefix, error, language)` — mission_runtime.py:296
- True only when the message can be a mission for the lab. `mission_intent_gate(text)` — mission_runtime.py:359
- `classify_mission_intent(text, pending, model)` — mission_runtime.py:419
- `is_owner(project, user_id)` — mission_runtime.py:443
- `known_pending()` — mission_runtime.py:456
- Carry out what was decided about a message to the lab; None when it is ordinary chat. `execute_decision(decision, text, project, user_id)` — mission_runtime.py:518
- The reply the chat shows to the owner: classify, then execute the right call. `handle_mission_message(raw_msg, project, user_id, session_id, cpath, pending)` — mission_runtime.py:532

## model_profile_runtime (150 lines)
Model profiles: which model Cepuk uses on this computer, through Ollama.

Used by: cepuk_mentor_runtime, context_runtime, game_mode_runtime, infra.tool_runtime, install_script_runtime, small_model_runtime

- env ``AGENT_CORE_MODEL_PROFILE`` > ``config/cepuk.yaml`` ``model_profile`` > ``own_server``. `active_profile_id()` — model_profile_runtime.py:97
- The fields of the active profile and its id as ``model_profile_id``. `active_profile()` — model_profile_runtime.py:111
- The line of the system prompt about the model that really answers and its window. `prompt_line(language)` — model_profile_runtime.py:139

## mp3_audio_runtime (146 lines)
The speech server answers each sentence group with its own MP3 file, each with its own Xing/Info header that declares only its own part.

Used by: tts_runtime

- `analyze(data)` — mp3_audio_runtime.py:76
- `merge_parts(parts)` — mp3_audio_runtime.py:97
- `merge(parts)` — mp3_audio_runtime.py:115

## network_way_runtime (48 lines)
By which way a device reaches this Cepuk: only what this computer can know for sure, for the map of the devices.

Used by: routes.computer_routes

- "here" at this computer itself, "home" straight in the home network, "tunnel" from outside through the router, `of(address, own)` — network_way_runtime.py:33

## nightly_review_runtime (538 lines)
The nightly review: Cepuk looks at its own mistakes of the day and learns from them.

Used by: cepuk_mentor_runtime, memory_maintenance_trigger_runtime

- How a line is known, in the words of the page; an entry of an older night stays as it is. `basis_label(basis, lang)` — nightly_review_runtime.py:58
- The events of the day with their time HH:MM: corrections, refusals, answers slower than 30 s, `collect_day_events(project, day_start_ts, day_end_ts)` — nightly_review_runtime.py:125
- Review a day of the project (`day`, today by default): honest lines, classes, lessons. `run_review(project)` — nightly_review_runtime.py:337
- `latest_review(project)` — nightly_review_runtime.py:373
- Tidy the lessons at night: merge doubles, archive old conclusions of its own. `tidy_lessons(project)` — nightly_review_runtime.py:407
- The last `days` calendar days: corrections, refusals, slow answers, broken lessons. `day_series(project, days)` — nightly_review_runtime.py:451
- The frequency of every CLASS of mistakes in the lessons of the last `weeks` weeks. `class_series(project, weeks)` — nightly_review_runtime.py:471
- Once a night, when the model is free and nobody has spoken for a while. `maybe_run_review(project)` — nightly_review_runtime.py:515

## notes_runtime (1006 lines)
The notes of the family: writing, finding, changing and deleting them in plain words.

Used by: chat_conversation_router_runtime, chat_deterministic_runtime, chat_phase_runtime, context_runtime, home_cards_runtime, program_book_chat_runtime, routes.chat_routes, routes.notes_routes

- The words a title or a point may use: the words of the note itself, in their order. `note_words(text)` — notes_runtime.py:83
- Whether every longer word of `words` was said in the message, in any form of it. `said_so(words, message)` — notes_runtime.py:92
- The message without the parts that name `others`, what the person wanted besides this note. `without_the_rest(message, others)` — notes_runtime.py:98
- The data file of the project, never in git: <project>/files/notes.json. `notes_path(project)` — notes_runtime.py:131
- Store one note and return it: the author is the person who wrote it. `add_note(project, user_id, title, text)` — notes_runtime.py:182
- The stored notes, newest first, as the date they were written says. `list_notes(project)` — notes_runtime.py:198
- The note whose words are nearest to `title`: an exact word first, then the same stem. `get_note(project, title)` — notes_runtime.py:204
- Change the text of a note, and its title when one is given; return it as it now stands. `update_note(project, note_id, text, title)` — notes_runtime.py:250
- Remove a note so that it is no longer in the list; the removed note is returned. `delete_note(project, note_id)` — notes_runtime.py:262
- The language of a message: the language whose words the message really uses. `detect_language(message)` — notes_runtime.py:290
- A title of at most MAX_TITLE_WORDS words, every word taken from the words of the note. `suggest_title(text, language)` — notes_runtime.py:332
- An explicit request to make a note: the note word and the act of writing it down. `is_note_request(text, language)` — notes_runtime.py:392
- The person speaks of the notes themselves («какие у меня заметки?»), not of a file name. `names_notes(text, language)` — notes_runtime.py:426
- True when the message belongs to the notes gate: a note asked for, or a question about `notes_gate_owns(text, language)` — notes_runtime.py:431
- One entry per note the message asks for: {"title": ..., "text": ...}. `note_requests(text, language)` — notes_runtime.py:452
- Points of the note: every word is a word of the note or a form of it. `bullet_points(text, language, llm_call)` — notes_runtime.py:517
- Ask once before removing several stored notes at the request of the owner. The notes stay `request_delete_confirmation(project, user_id, session_id, cpath, user_message, note_ids, language)` — notes_runtime.py:668
- Ask before deleting: the one note the person named, or all of them when none was named. `request_delete(project, user_id, session_id, cpath, user_message, title, language)` — notes_runtime.py:689
- Replace the text of the note the person named, or add to it, and answer. No such note, or `change_note(project, title, text, language, add)` — notes_runtime.py:827
- `handle_notes_request(raw_msg, project, user_id, session_id, cpath, llm_call)` — notes_runtime.py:850
- `apply_notes_answer(project, user_id, answer, session_id, language, llm_call)` — notes_runtime.py:926

## owner_facts_update_runtime (97 lines)
New owner statements supersede outdated profile facts.

Used by: semantic_writeback_runtime

- The model call, resolved at call time through the module that owns the transport, `ollama_chat(messages)` — owner_facts_update_runtime.py:20
- `add_new=False`: the statement is already kept in the person's own words, only what it `update_owner_facts(project, user_id, user_msg)` — owner_facts_update_runtime.py:74

## page_trial_runtime (267 lines)
A page that the workshop has written is opened and used before a person gets it: its fields are filled in, its buttons pressed, and it is opened a second time.

Used by: workshop_runtime

- Whether pages can be tried here. The engine is got once; without internet it just is not there. `make_ready(load)` — page_trial_runtime.py:54
- None: nothing is known. Else "errors", "runs", "sent" (the last call of a program, for each of the two people), "deaf", … `tried(text, language)` — page_trial_runtime.py:116
- What the model has to hear after the trial of its page. `hint`: what is only likely to be wrong. `wrong_in(text, name, told, hint)` — page_trial_runtime.py:214
- What is wrong with a page whose script cannot even be read. It comes before all else: what it lacks can only be seen when it runs. `cannot_run(text, name, told)` — page_trial_runtime.py:259
- What the page really hands to its program, once with words in its fields and once with numbers. `sends(told, program)` — page_trial_runtime.py:265

## panel_runtime (773 lines)
The wall panel: one calm page for the old kitchen tablet, and the small JSON it refreshes from.

Used by: routes.panel_routes

- The theme class of the page: the light palette for the Berlin daylight hours, else dark. `body_class(dt)` — panel_runtime.py:83
- The cards the plugins bring to the wall, with the two paths their own endpoints answer at: `plugin_panel_cards()` — panel_runtime.py:185
- The cards of the wall, in the order the person reads them: the core's own blocks first, `panel_keys()` — panel_runtime.py:205
- The shopping block as the panel shows it, read now — the answer a finger gets back `shopping_block(project, language, now)` — panel_runtime.py:212
- The blocks of the panel, each reduced to what a person reads from two metres, all read at `panel_blocks(project, language, now)` — panel_runtime.py:221
- The whole panel: HTML, CSS and the ES5 script in one answer, with no link pointing `render_panel_page(language, now, project)` — panel_runtime.py:725

## phone_access_runtime (382 lines)
Cepuk on the phones and tablets of the home.

Used by: computer_control_runtime, main_impl, phone_page_runtime, routes.computer_routes, routes.phone_routes

- `wanted()` — phone_access_runtime.py:73
- The settings of this home let the whole network in already, without any key. `open_to_all()` — phone_access_runtime.py:77
- Without the prints of their keys. `devices()` — phone_access_runtime.py:82
- The device this key belongs to. `known(key)` — phone_access_runtime.py:91
- Whether a device may control the computer; without a word about it the device is forgotten. `change(device, computer)` — phone_access_runtime.py:104
- `new_code()` — phone_access_runtime.py:120
- For the page with the code: whether any phone got as far as the door since the code was made, and how many devices are known. `arrived()` — phone_access_runtime.py:126
- A key for the device that knows the code of the screen, "" for every other one. A code works once. `join(said, about)` — phone_access_runtime.py:132
- What the browser says it runs on, for the list of the devices. `kind_of(agent)` — phone_access_runtime.py:149
- The device whose request is being answered, None at the computer itself. `asking()` — phone_access_runtime.py:158
- `may_control()` — phone_access_runtime.py:163
- Whether a request comes from the screen of this computer: not from the network, and not handed on by another server. `at_this_computer(scope)` — phone_access_runtime.py:168
- Where a request comes from, as a server in between says it. Good for a picture of the home, never for a right. `address_of(scope)` — phone_access_runtime.py:175
- Where the phones reach Cepuk, "" while the door is shut. `address()` — phone_access_runtime.py:276
- Let the phones of the home come, from now on and after every start. "" or why it did not work. `open_door()` — phone_access_runtime.py:341
- No phone comes any more; those that are known stay known for the next time. `close_door()` — phone_access_runtime.py:353
- Shut it without a word about the next start. `stop_phone_door()` — phone_access_runtime.py:361
- At the start of the program. The start does not wait for it. `start_phone_door()` — phone_access_runtime.py:369

## phone_app_runtime (188 lines)
The app for Android phones: every home gives it out itself, and one touch connects it to exactly this Cepuk.

Used by: phone_page_runtime, routes.computer_routes, routes.phone_help_routes, routes.phone_routes

- Notes the phone and tells whether the helper may work there. It is a switch of the home, no lock: what a phone may `helper_allowed(said, address)` — phone_app_runtime.py:78
- The id of the phone whose app asks from there, "" when it cannot be told: a browser on the same phone is no app. `known_at(address, agent)` — phone_app_runtime.py:103
- `phones()` — phone_app_runtime.py:112
- Switches the helper of one phone on or off; without ``helper`` the phone leaves the list. `change(key, helper)` — phone_app_runtime.py:116
- `there()` — phone_app_runtime.py:132
- What lies here to be given out: {"code": 11, "name": "1.1"}, or nothing. `version()` — phone_app_runtime.py:136
- `is_android(agent)` — phone_app_runtime.py:151
- Opens the app and nothing else: without the app the browser stays where it is. `link(home, code)` — phone_app_runtime.py:155
- The two buttons. ``join`` is the address of the second one; "" when a script puts it there. `steps(language, join)` — phone_app_runtime.py:166
- For a phone that may look at this Cepuk already. `page(language, agent, home, open_to_all)` — phone_app_runtime.py:173

## phone_files_runtime (103 lines)
Big files from the phone of a person: a video comes in small pieces, for hours and over broken lines, and is put together here.

Used by: routes.phone_help_routes

- How much of this file is here already. `arrived(mark, whole)` — phone_files_runtime.py:50
- One piece, also a broken one: what came counts. A piece that does not follow what is here changes nothing. `take(mark, name, at, whole, data, user)` — phone_files_runtime.py:61

## phone_help_runtime (1026 lines)
Cepuk works on the phone of the person: the app there tells what stands on the screen, as text, and gets one step back.

Used by: chat_jobs_runtime, llm_runtime, mesh_chat_runtime, routes.chat_routes, routes.phone_help_routes, skills_registry_runtime, small_model_runtime, stt_runtime

- Whether the message that is being answered came from the Cepuk app of a phone, which can do the work. `lend(phone, user, computer)` — phone_help_runtime.py:183
- `lent()` — phone_help_runtime.py:197
- `computer_open()` — phone_help_runtime.py:201
- `beside_the_message()` — phone_help_runtime.py:205
- The skill ``phone``: what is said to the person, the task the app begins with, and whether Cepuk itself shall be quiet or go. `begin(slots, message, language)` — phone_help_runtime.py:224
- `told(app, parts)` — phone_help_runtime.py:290
- The phone sends its screen and, if it was asked, the answer of the person. Back comes the one next step. `step(asked)` — phone_help_runtime.py:404
- `stop(name)` — phone_help_runtime.py:678
- Stop in the middle: asked later what was done there, Cepuk has to know how far it went. `stopped_by_the_person(name)` — phone_help_runtime.py:683
- The screen could not be reached or may not be touched. Kept in the talk, or the wish before it counts as done (31.12.). `came_to_nothing(asked)` — phone_help_runtime.py:695

## phone_page_runtime (259 lines)
The two pages of the phones: the one on the screen of the computer, with the code and the list of the devices, and the one a phone sees that has no key yet; and what Cepuk says about it in the chat.

Used by: phone_access_runtime, phone_app_runtime, routes.chat_routes, routes.phone_routes

- `whole(language, title, body)` — phone_page_runtime.py:133
- What a device without a key sees. The code of the picture stands behind # in the address: no server hears it, the page itself sends it. `for_a_phone(accepts, wrong, agent, home)` — phone_page_runtime.py:148
- `nothing_here(language)` — phone_page_runtime.py:168
- The page on the screen of the computer. Every time it is opened it shows a new code. `for_the_computer(language, trouble)` — phone_page_runtime.py:173
- The skill ``reach_cepuk``: how one talks to Cepuk on a phone or tablet. Opening it asks for a yes first. `handle_phone(slots, message, project, user_id, session_id, cpath, language)` — phone_page_runtime.py:224
- Whether this answer of Cepuk ended with the question whether phones may come in. `is_offer(said)` — phone_page_runtime.py:242
- A plain yes or no to that question; None for everything else. `answer_offer(message, last_answer, language)` — phone_page_runtime.py:248

## phone_places_runtime (324 lines)
What Cepuk knows of an app or a site on the phone: which press shows what.

Used by: phone_help_runtime, routes.phone_help_routes, stt_runtime

- The JSON of an answer, also when the model has put it into a frame of ```json. `answered(said)` — phone_places_runtime.py:56
- The site in a browser, else the app; "" for the home screen and the system, which are no place to learn. `place_of(app, parts, apps)` — phone_places_runtime.py:61
- `is_new(place)` — phone_places_runtime.py:87
- The apps Cepuk has been in, the last ones first: the ear knows their names from then on. `been_in(most)` — phone_places_runtime.py:91
- Other apps of the phone whose names sound like this one, as long as Cepuk has not been in it: «Cloud» is easily heard for a name close to it. `sound_alike(name, apps)` — phone_places_runtime.py:96
- The map as the model reads it beside the screen. `known(place)` — phone_places_runtime.py:105
- The person said no to looking around: it is not offered here again. `not_wanted(place)` — phone_places_runtime.py:134
- Only what the model names as the app's own words goes to the disk; without its answer nothing does. `keep(place, ways, toured)` — phone_places_runtime.py:148
- The person does not wait for this: the route sends the answer first and calls ``keep_waiting`` behind it. `keep_later(place, ways, toured)` — phone_places_runtime.py:171
- `keep_waiting()` — phone_places_runtime.py:179
- What can be pressed here by name; long lines and those with an address or a number are contents. `names_on(parts)` — phone_places_runtime.py:194
- Something is written here already: going to and fro could lose it. The address of the browser is no such thing. `filled(parts)` — phone_places_runtime.py:210
- `seen_after(via, press, before, parts)` — phone_places_runtime.py:215
- "yes", "later", "never", or "other": the person did not answer the offer but said what they want. `may_look(place, language, answer)` — phone_places_runtime.py:222
- `begin(place, first)` — phone_places_runtime.py:237
- Whether this press may be made only to see what is behind it: stricter than in a work the person has ordered. `only_shows(place, app, screen, part)` — phone_places_runtime.py:241
- The next step of the tour, or None when it is over. ``only_opens`` is the same judge that decides what needs a yes. `look(tour, place, app, screen, parts, only_opens)` — phone_places_runtime.py:268

## plain_text_runtime (29 lines)
Reads a text file the way it was written.

Used by: attachments_runtime, data_oddities_runtime, infra.tool_runtime, table_make_runtime, thinking_loop_runtime, workshop_runtime

- The text, and the name of the way it was written. `data` may be the beginning of a file and break off in a letter. `decoded(data)` — plain_text_runtime.py:16

## plan_answer_runtime (123 lines)
What the person hears about a plan of actions, and whether it waits for a yes.

Used by: chat_llm_runtime, chat_plan_runtime, routes.chat_routes

- The calls of a plan that only looks, run on the spot; None when it has to wait for a yes. `look_at()` — plan_answer_runtime.py:29
- The answer that puts what was found before the person, word for word. `answer_shown()` — plan_answer_runtime.py:47
- The answer to a plan and the id of the episode it was written to. `left`: files that were `answer_plan()` — plan_answer_runtime.py:71

## planner_action_normalization_runtime (126 lines)
Brings the actions a model wrote to the one shape the tools accept.

Used by: planner_runtime

## planner_runtime (53 lines)
Turns the answer of the model into a plan of actions the core can run.

Used by: chat_llm_runtime, chat_plan_runtime

- `postprocess_llm_plan_result(reply, needs, actions, meta, user_message, mode)` — planner_runtime.py:31
- Plan of one message as (reply, actions, meta); no actions means the model just answered. `plan_message(project, user_id, session_id, context_path, message)` — planner_runtime.py:45

## plugin_runtime (479 lines)
The plugin runtime: the core asks the plugins instead of importing one owner by name.

Used by: cepuk_watch_runtime, chat_conversation_router_runtime, context_runtime, home_cards_runtime, home_page_runtime, main_route_registration_runtime, panel_runtime, routes.chat_routes, skills_registry_runtime, thinking_loop_runtime

- The names of the plugin directories present: a directory counts when it carries `enabled_plugins(plugins_dir)` — plugin_runtime.py:136
- name -> reason (in Russian) for the plugins the signed-manifest gate refused on the `refused_plugins()` — plugin_runtime.py:149
- Attach the plugins found in the plugins directory: import each, keep the api its `load_plugins(app, plugins_dir)` — plugin_runtime.py:318
- Return the core to the state without any plugin. With a plugins_dir that directory `reset(plugins_dir)` — plugin_runtime.py:366
- The gates a plugin gave for this slot, in registration order: ``(name, gate)``. `chat_gates(slot)` — plugin_runtime.py:387
- ``fn(text, project) -> str`` of every plugin, in registration order. `followups()` — plugin_runtime.py:393
- Whether any plugin's command recognizer claims this message as its own command. `knows_message(text, language)` — plugin_runtime.py:399
- Whether a plugin asks the model to read this message. `may_mean_a_plugin(text)` — plugin_runtime.py:408
- The skill entries the plugins contributed, by skill name. `plugin_skills()` — plugin_runtime.py:414
- The home cards the plugins contributed: key -> handler, link, labels, seconds, silent. `home_cards()` — plugin_runtime.py:420
- Whether a card key answers at all: a core card always, a plugin card only while the `card_enabled(key)` — plugin_runtime.py:426
- The background steps a plugin gave for the watch, in registration order: `watch_steps()` — plugin_runtime.py:436
- What the plugins tell the model about their own state, in registration order: `context_blocks()` — plugin_runtime.py:443
- The current text of every plugin's context block, by key; a block that fails to read `read_context_blocks(project)` — plugin_runtime.py:450
- Let every attached plugin add its routes to this app. `register_routes(app)` — plugin_runtime.py:463
- The tools the plugins gave the thinking loop: name -> spec, run, private. `loop_tools()` — plugin_runtime.py:476

## program_book_chat_runtime (544 lines)
The manuals of programs in the talk: Cepuk is asked to read one, reads it by itself and answers from it.

Used by: action_format_runtime, main_impl, reflection_runtime, routes.chat_routes, thinking_loop_runtime, tool_validation_runtime

- `text(key, language)` — program_book_chat_runtime.py:176
- What to look up before the model thinks, when the question is about a program whose manual was read. `look_up_first(slots, message, language)` — program_book_chat_runtime.py:198
- The plan to read a manual, for which the person is asked; empty when there is nothing to ask about. `reading_asked_for(slots, said, project, user_id, language, message)` — program_book_chat_runtime.py:205
- The skill ``program_book`` where words are enough; empty when the model has to answer by itself. `handle_program_book(slots, message, project, user_id, session_id, cpath, language)` — program_book_chat_runtime.py:229
- After a talk: when a manual would have helped, offer to read it. Once for each program. `offer_after(talk, project, user_id, language, ask)` — program_book_chat_runtime.py:287
- The program whose manual this message of Cepuk offers to read, else empty. `offered_in(said)` — program_book_chat_runtime.py:307
- A plain yes or no to the offer: the yes was the agreement, nothing is asked twice. `answer_offer(yes, program, project, user_id, language)` — program_book_chat_runtime.py:316
- The manual as a tool for the model; none without a book. `tool_spec()` — program_book_chat_runtime.py:329
- What the manual says about a question, for the model to answer from; on a small model the answer itself. `look_up(program, question, language)` — program_book_chat_runtime.py:338
- Under an answer: the opened chapters and their addresses, so that a person can check it. `where_it_stands(steps, language)` — program_book_chat_runtime.py:364
- `validate_read_manual(args)` — program_book_chat_runtime.py:375
- `will_do(args, language)` — program_book_chat_runtime.py:388
- `was_done(args, language)` — program_book_chat_runtime.py:393
- `tool_read_manual(project, user_id, program, address, language)` — program_book_chat_runtime.py:397
- At the start of the home: what was still to be read is read on. `start_reading()` — program_book_chat_runtime.py:532
- `stop_reading()` — program_book_chat_runtime.py:538

## program_book_runtime (650 lines)
The books of programs: Cepuk reads the manual of a program from beginning to end and answers from it.

Used by: program_book_chat_runtime, routes.chat_routes, skills_registry_runtime, small_model_runtime

- `shelf()` — program_book_runtime.py:265
- `name_of(program)` — program_book_runtime.py:269
- The books on the shelf, each with what stands on its cover. `books()` — program_book_runtime.py:285
- The programs whose manual was read, as the person calls them. `names()` — program_book_runtime.py:299
- The name of the program on the cover of its book; empty when there is no such book. `the_book_of(program)` — program_book_runtime.py:304
- Whether a program whose manual was read is called by its name in this message. `named_in(message)` — program_book_runtime.py:309
- `forget(program)` — program_book_runtime.py:315
- Read every page of the manual that begins at this address, and keep it as the book of the program. `read_manual(program, address)` — program_book_runtime.py:416
- Look for the manual of a program as a person would: from an address one knows, along the links. `seek(program, language, ask)` — program_book_runtime.py:477
- The headings of the book these words lead to, the best first. `chapters(program, words, most)` — program_book_runtime.py:534
- What stands under these headings, in the order of the headings, as far as the room goes. `read(program, headings, chars, words)` — program_book_runtime.py:575
- What the book says about a question: the model names the words, looks at the headings they lead to and `find(program, question, ask, chars)` — program_book_runtime.py:615

## program_run_runtime (110 lines)
A program that lies among the files is started from the talk: on a phone, and where the person has no Python.

Used by: made_files_runtime, made_pages_runtime, routes.files_routes

- Whether the person can start it: not a program that a page beside it starts, for it waits for the data of the page. `can_run(path)` — program_run_runtime.py:50
- One start with the lines written so far. "said": its words with those lines; "asks": it waits for the next one; `run(project, root, path, lines, chance, brought)` — program_run_runtime.py:87

## progress_runtime (164 lines)
Short "what I am doing" lines for the chat page.

Used by: action_execution_runtime, chat_jobs_runtime, closed_python_runtime, computer_control_runtime, context_runtime, infra.tool_runtime, llm_runtime, program_book_chat_runtime, window_look_runtime, workshop_runtime, workshop_tool_runtime

- `bind(steps, language, stop, draft)` — progress_runtime.py:43
- `unbind()` — progress_runtime.py:51
- While this lasts the person has a stop button. `stoppable()` — progress_runtime.py:59
- `stopped()` — progress_runtime.py:71
- What `work` returns. Stopped as soon as the person presses the button: nobody waits for the call, which goes on `unless_stopped(work)` — progress_runtime.py:76
- The words for the person in an answer of the model that is still being written; "" while there are none, and for `reply_so_far(raw)` — progress_runtime.py:106
- While this lasts the person reads the answer as the model writes it. It is a draft: the program still looks `showing_words()` — progress_runtime.py:123
- What to call with the text of the model so far, or None when nobody reads along. `words_wanted()` — progress_runtime.py:136
- The sign that a call made through unless_stopped() is of no use any more, None for every other call. `break_off()` — progress_runtime.py:145
- The language the lines of the running job are written in. `language()` — progress_runtime.py:150
- `report(text)` — progress_runtime.py:155
- A line for one of the steps every answer goes through, in the language of the talk. `report_step(step)` — progress_runtime.py:162

## prompt_start_runtime (179 lines)
Reads the unchanging beginning of a long prompt once, so that the next answers start sooner.

Used by: infra.tool_runtime

- Drops what was planned for the quiet moment and waits for a reading already begun. `stop_reading_ahead()` — prompt_start_runtime.py:142
- Stands around one call of the model and prepares the next ones once all is quiet. `around(url, payload)` — prompt_start_runtime.py:153

## qr_code_runtime (104 lines)
A QR code for a short address, as an SVG picture.

Used by: phone_page_runtime

- The squares row by row, 1 is dark. `matrix(text)` — qr_code_runtime.py:65
- Dark on light in every theme, with the quiet border a camera needs. `svg(text)` — qr_code_runtime.py:99

## reflection_runtime (286 lines)
Thinking between conversations: Cepuk reads a finished talk again and may bring back a better idea.

Used by: context_runtime, memory_maintenance_trigger_runtime, routes.chat_routes, self_check_runtime

- The thoughts this person has not closed, the newest first. `thoughts(project, user_id)` — reflection_runtime.py:88
- What this person asked not to think about. `closed_topics(project, user_id)` — reflection_runtime.py:94
- Think about the last talk of this person if it is time to; the thought, or None. `think_once(project, user_id)` — reflection_runtime.py:178
- The step of the background scheduler: at most one talk of one person at a time. `think_between_talks(project)` — reflection_runtime.py:208
- The newest thought for the prompt of this person's next messages, a few times only. `reflection_context_block(project, user_id)` — reflection_runtime.py:233
- «дача» also means the thought about «дачный участок»: the endings do not count. `is_about(text, wanted)` — reflection_runtime.py:250
- Close what the person does not want thought about; the topic that was closed. `stop_thinking_about(project, user_id, topic)` — reflection_runtime.py:257
- What the person asked about the thinking: to stop it for a topic, or to tell of it. `handle_reflection_request(slots, decision_text, project, user_id, session_id, cpath, language)` — reflection_runtime.py:276

## research_fetch_runtime (462 lines)
Fetching sources without a model, and the throwaway sandbox it is done in.

Used by: trust_policy_runtime

- The built-in sources plus those of research/sources.json; a broken file leaves the built-in ones. `research_sources()` — research_fetch_runtime.py:73
- Let through only http(s) to a host of the list, itself or a subdomain of it. `allowed_host(url, hosts)` — research_fetch_runtime.py:102
- Our own topics: the state of the missions and the journal of the self-check. Never raises. `topics_from_project(project)` — research_fetch_runtime.py:141
- Fetch the allowed sources; anything outside the list is refused without a connection. `fetch_all(sources, fetch, journal_path, allowed_hosts)` — research_fetch_runtime.py:184
- A throwaway sandbox outside the project and its working folder: in the temporary folder of the `make_sandbox()` — research_fetch_runtime.py:240
- Delete a sandbox; anything else is refused. `cleanup_sandbox(path)` — research_fetch_runtime.py:258
- The folders that have to be readable for DNS to work inside the sandbox. `resolver_read_paths(resolv_conf)` — research_fetch_runtime.py:291
- The version of Landlock in this kernel; 0 when there is none. `landlock_abi()` — research_fetch_runtime.py:328
- Is there anything to confine the child process with: Landlock, or bwrap/unshare. `isolation_available()` — research_fetch_runtime.py:338
- Run a command in the sandbox under Landlock with a minimal environment. `run_restricted(argv, sandbox, timeout, extra_env)` — research_fetch_runtime.py:386
- The text without markup: script and style are dropped whole, then the tags and &nbsp;. `clean_text(markup)` — research_fetch_runtime.py:420
- At most max_bytes of utf-8, cut at the end of a line, with the flag truncated. `limit_text(text, max_bytes)` — research_fetch_runtime.py:428
- Note in research/state.json of the project that the round of this kind is done. `mark_research_run(kind, project, now)` — research_fetch_runtime.py:452

## routes.basic_routes (383 lines)
The chat page, the settings behind the gear, the health check and the version.

Used by: main_route_registration_runtime

- `healthz()` — routes/basic_routes.py:46
- `version()` — routes/basic_routes.py:51
- What the person is meant to catch up on when they open the window again. `chat_resume(project, user, after)` — routes/basic_routes.py:61
- What Cepuk wrote by himself after this line, for a chat that is already open. `chat_unasked(project, user, after)` — routes/basic_routes.py:140
- `home(request, project)` — routes/basic_routes.py:159
- The chat page saves the owner's Mesh choice and trust mode here — its own page route. `home_mesh_choice(request, project)` — routes/basic_routes.py:297
- What the settings show for removing Cepuk: the two ways and the command to start. `uninstall_info(lang)` — routes/basic_routes.py:345
- `register_basic_routes(app_obj)` — routes/basic_routes.py:382

## routes.brand_routes (158 lines)
The brand files of Cepuk and the HTTP types they are served with.

Used by: main_route_registration_runtime

- Type of a brand file by its extension; None for any other extension. `brand_content_type(name)` — routes/brand_routes.py:76
- The directory the brand files are served from. `brand_page_root()` — routes/brand_routes.py:81
- The directory the interface sounds are served from. `brand_sounds_root()` — routes/brand_routes.py:86
- Resolve a brand name inside `root`; anything outside it is not a brand file. `brand_file(root, name)` — routes/brand_routes.py:91
- Bytes of a brand file with the type of its extension, header exactly the mapped type. `brand_response(root, name, request)` — routes/brand_routes.py:105
- The intro page as it is served: local font only, no absolute address, a link home. `intro_html(text)` — routes/brand_routes.py:122
- `register_brand_routes(app_obj)` — routes/brand_routes.py:132

## routes.chat_jobs_routes (44 lines)
Long answers as jobs: the page starts one and asks for its progress.

Used by: main_route_registration_runtime

- `create_chat_job(req, request)` — routes/chat_jobs_routes.py:22
- `read_chat_job(job_id, after)` — routes/chat_jobs_routes.py:31
- `stop_chat_job(job_id)` — routes/chat_jobs_routes.py:39
- `register_chat_jobs_routes(app_obj)` — routes/chat_jobs_routes.py:43

## routes.chat_messages_routes (32 lines)
The messages the owner has to read, as the chat page reads them.

Used by: main_route_registration_runtime

- `incoming(request, project)` — routes/chat_messages_routes.py:24
- `register_chat_messages_routes(app_obj)` — routes/chat_messages_routes.py:31

## routes.chat_routes (1412 lines)
The road of one chat message: what was meant, which part of Cepuk answers, and what the person gets back.

Used by: main_route_registration_runtime

- One model call that decides which skill answers a wording the rules cannot settle. `understanding_answer(decision_text, project, user_id, session_id, cpath, language, command_ctx, stored_msg, left_to_us)` — routes/chat_routes.py:750
- The non-command path of the conversation router: a message that is not a `model_conversation(raw_msg, project, user_id, session_id, cpath, app_obj, semantic_writeback, req_debug, ui_language, asked_to_act, done_already)` — routes/chat_routes.py:1026
- A question about a file path is thought through, never run: name the file and the next step, `meta_answer(decision_text, project, user_id, session_id, cpath, language, stored_msg)` — routes/chat_routes.py:1051
- `register_chat_routes(app_obj, stats_for, semantic_writeback)` — routes/chat_routes.py:1084

## routes.computer_routes (193 lines)
Another computer of the home shows its screen to a phone (computer_screen_runtime.py): what its program asks for under /computer/, and the page of the phone under /computers.

Used by: main_route_registration_runtime

- `register_computer_routes(app)` — routes/computer_routes.py:57

## routes.files_routes (114 lines)
Hands a file of the person to the browser, which saves it like any other download or shows it when it is a page, and starts a program in the closed Python.

Used by: main_route_registration_runtime

- `run_program(asked)` — routes/files_routes.py:46
- `keep_for_a_page(asked)` — routes/files_routes.py:76
- `same_for_a_page(asked)` — routes/files_routes.py:83
- `run_for_a_page(asked)` — routes/files_routes.py:88
- `download_file(request, path, project, show)` — routes/files_routes.py:97
- `register_files_routes(app)` — routes/files_routes.py:113

## routes.floating_icon_routes (49 lines)
The switch for the icon on top of the screen, in the settings behind the gear.

Used by: main_route_registration_runtime

- `register_floating_icon_routes(app)` — routes/floating_icon_routes.py:23

## routes.home_routes (85 lines)
The /home page, its per-card endpoint and its JSON API.

Used by: main_route_registration_runtime

- `register_home_routes(app_obj)` — routes/home_routes.py:34

## routes.memory_routes (31 lines)
Search in the notes over HTTP.

Used by: main_route_registration_runtime

- `memory_search(req)` — routes/memory_routes.py:13
- `register_memory_routes(app_obj)` — routes/memory_routes.py:30

## routes.mind_routes (80 lines)
The /mind page and its JSON API: what Cepuk decided and what the mentor said.

Used by: main_route_registration_runtime

- `register_mind_routes(app_obj)` — routes/mind_routes.py:26

## routes.notes_routes (144 lines)
The notes page and the API behind it.

Used by: main_route_registration_runtime

- `register_notes_routes(app_obj)` — routes/notes_routes.py:104

## routes.panel_routes (98 lines)
The routes of the wall panel: GET /panel and GET /panel/api, and the shopping row.

Used by: main_route_registration_runtime

- `register_panel_routes(app_obj)` — routes/panel_routes.py:47

## routes.phone_help_routes (60 lines)
Where the Cepuk app of a phone asks for its next step (phone_help_runtime.py) and sends big files (phone_files_runtime.py).

Used by: main_route_registration_runtime

- `register_phone_help_routes(app)` — routes/phone_help_routes.py:19

## routes.phone_routes (86 lines)
The page with the code for a phone.

Used by: main_route_registration_runtime

- `register_phone_routes(app)` — routes/phone_routes.py:30

## routes.speed_routes (46 lines)
The page that shows how fast the answers are.

Used by: main_route_registration_runtime

- `register_speed_routes(app_obj)` — routes/speed_routes.py:25

## routes.status_json_routes (64 lines)
The plan that waits for an answer, in a form for programs.

Used by: main_route_registration_runtime

- Machine-readable status for UI. `status_json(project, user_id, session_id, context_path)` — routes/status_json_routes.py:16
- `register_status_json_routes(app_obj)` — routes/status_json_routes.py:63

## routes.status_page_routes (73 lines)
The page that shows what a connected lab is doing.

Used by: main_route_registration_runtime

- `register_status_page_routes(app_obj)` — routes/status_page_routes.py:57

## routes.tts_routes (36 lines)
Turns a text into speech for the chat page.

Used by: main_route_registration_runtime

- `register_tts_routes(app_obj)` — routes/tts_routes.py:14

## routes.update_routes (44 lines)
The version and the updates in the settings behind the gear.

Used by: main_route_registration_runtime

- `register_update_routes(app)` — routes/update_routes.py:33

## routes.upload_routes (189 lines)
Receives files and voice messages from the chat page.

Used by: main_route_registration_runtime

- `upload_file(file, project, path, user_id, session_id, context_path, language, duration, phone, background)` — routes/upload_routes.py:43
- `upload_retry(project, path, user_id, session_id, context_path, background)` — routes/upload_routes.py:141
- `register_upload_routes(app_obj)` — routes/upload_routes.py:188

## routes.voice_filler_routes (34 lines)
The short spoken phrases the page plays while an answer is being prepared.

Used by: main_route_registration_runtime

- `register_voice_filler_routes(app_obj)` — routes/voice_filler_routes.py:14

## routes.working_routes (36 lines)
Reads and writes the working notes of a project over HTTP.

Used by: main_route_registration_runtime

- `working_get(req)` — routes/working_routes.py:13
- `working_set(req)` — routes/working_routes.py:19
- `register_working_routes(app_obj)` — routes/working_routes.py:35

## sandbox_policy_runtime (83 lines)
Which steps of a plan wait for a yes, which never run, and which folders the chat may see.

Used by: llm_runtime, plan_answer_runtime

- The owner's points: the mission's desktop/documents plus any further point `owner_mount_names(project)` — sandbox_policy_runtime.py:46
- A step after which everything is as before: it can run at once, and the model goes on from what it found. `only_looks(action)` — sandbox_policy_runtime.py:57
- One «да» per plan: it is needed when at least one step of the plan needs the `plan_needs_approval(actions, project)` — sandbox_policy_runtime.py:63
- A step that must never run: any change of the owner's point, or copying out `action_denied(action, project)` — sandbox_policy_runtime.py:70

## self_check_runtime (1055 lines)
The nightly self-check: what Cepuk is meant to do, compared with what the data shows.

Used by: cepuk_mentor_runtime, memory_maintenance_trigger_runtime, research_fetch_runtime, routes.mind_routes

- The memory is looked after: the last pass is younger than 36 hours. Switched off is the `check_memory_maintenance(project, now)` — self_check_runtime.py:314
- Every note can be found: by its words and by its meaning. The two gaps are counted apart; `check_note_index(project, now)` — self_check_runtime.py:334
- The limits of the folder for voice messages: the section `self_check` of project.yaml, or `self_check_settings(project)` — self_check_runtime.py:355
- The folder for voice messages stays under its limit and does not grow too fast, or the `check_voice_inbox(project, now)` — self_check_runtime.py:370
- The memory exam runs every night and its score does not fall below that of the last night `check_night_exam(project, now)` — self_check_runtime.py:406
- No question to a person and no plan hangs longer than the time to answer it: otherwise the `check_pending_questions(project, now)` — self_check_runtime.py:467
- A question to the mentor and a disagreement do not wait longer than a day, or the channel `check_mentor_answers(project, now)` — self_check_runtime.py:500
- The promises of an action in Cepuk's replies of the last 24 hours: `find_promises(project, now)` — self_check_runtime.py:591
- Did the promise leave a trace in the data since after_ts: (yes or no, what is missing). `verify_promise(project, promise, after_ts)` — self_check_runtime.py:669
- What Cepuk said it did, against the data. `check_promises(project, now, extract)` — self_check_runtime.py:739
- Every check in turn, the promises first: {ts, date, ok, score, summary, lines, exam_score} `run_checks(project, now, extract)` — self_check_runtime.py:791
- `result_path(project)` — self_check_runtime.py:838
- `load_history(project)` — self_check_runtime.py:843
- Add a run to the journal of the nights, which keeps the last 14. `save_result(project, result)` — self_check_runtime.py:854
- Write a finding into self_check_findings.jsonl, one line for an unbroken series. `append_finding(project, check_id, ts, first_seen_ts, line)` — self_check_runtime.py:888
- The findings, the latest first, at most `limit`. `load_findings(project, limit)` — self_check_runtime.py:909
- Give the finding of the day that begins at its ts a verdict: '', 'real' or 'false_alarm'. `mark_finding(project, ts, verdict)` — self_check_runtime.py:916
- The hours from the first sight of a finding to now. `finding_age_hours(finding, now)` — self_check_runtime.py:940
- The state of the last night for the page of the mind: not_run (no run although its time `self_check_status(project, now)` — self_check_runtime.py:945
- Write every failing check into the journal of findings, and a decision only for `record_discrepancies(project, result)` — self_check_runtime.py:979
- Once a night, in the night hours of this home and only while the model is free: a `maybe_run_self_check(project, now)` — self_check_runtime.py:1024

## semantic_writeback_runtime (369 lines)
After an answer, picks out of the talk what is worth remembering and stores it, in the background.

Used by: chat_llm_runtime, main_impl, owner_facts_update_runtime, routes.chat_routes

- The model call, resolved at call time through the module that owns the transport. `ollama_chat(messages)` — semantic_writeback_runtime.py:20
- `extract_semantic_notes(user_msg)` — semantic_writeback_runtime.py:71
- One sentence that states something the user asserted, not a question about it. `is_assertion_part(part)` — semantic_writeback_runtime.py:117
- True if at least one sentence of the user's message is an assertion, not a question. `has_assertion(text)` — semantic_writeback_runtime.py:131
- 'Сейчас 07:20…' style notes: a clock time, or 'now/current time' together with a date. `is_time_snapshot(content)` — semantic_writeback_runtime.py:140
- Turn one answered message into semantic notes and owner facts. `semantic_writeback(project, user_id, context_path, user_msg, assistant_msg)` — semantic_writeback_runtime.py:159
- Remember the memory pass (semantic notes + owner facts) to run after the answer. `defer_semantic_writeback(project, user_id, context_path, user_msg, assistant_msg)` — semantic_writeback_runtime.py:214
- Remember to compare one thing the person asked to keep with the facts known so far: `defer_owner_facts(project, user_id, context_path, text)` — semantic_writeback_runtime.py:226
- Remember to read this message of the owner for a correction of the previous answer. `defer_correction_watch(project, user_id, session_id, message, previous_answer)` — semantic_writeback_runtime.py:235
- `pending_correction_watches()` — semantic_writeback_runtime.py:244
- `pending_semantic_writebacks()` — semantic_writeback_runtime.py:249
- Drop the remembered passes not run yet (used by tests, so the queue of one `clear_pending_semantic_writebacks()` — semantic_writeback_runtime.py:254
- Start the background worker that runs the remembered memory passes, once. `start_semantic_writeback_worker()` — semantic_writeback_runtime.py:265
- Stop the worker (used by tests so it does not drain the queue behind other tests). `stop_semantic_writeback_worker()` — semantic_writeback_runtime.py:280

## shopping_list_runtime (1420 lines)
Shopping list runtime — household helper, no LLM, no tools, no confirmation except for clearing the whole list.

Used by: action_status_runtime, chat_conversation_router_runtime, chat_multi_request_runtime, chat_phase_runtime, context_runtime, home_cards_runtime, memory_request_runtime, routes.chat_routes, routes.panel_routes, self_check_runtime, skills_registry_runtime

- `list_path(project)` — shopping_list_runtime.py:46
- The goods the rules read in the message, in its own words; more than goods may follow them. `goods_in(message, action)` — shopping_list_runtime.py:356
- `parse_shopping_intent(message, language, current_items)` — shopping_list_runtime.py:503
- Can the rules answer this message by themselves, without asking the model? `rules_confident(message, language, current_items)` — shopping_list_runtime.py:590
- Are the words of the model answer goods named in the message itself? `model_items_ok(items, message, language, current_items)` — shopping_list_runtime.py:687
- The short question that stands in place of an action when nothing is known. `clarify_question(language, action, word)` — shopping_list_runtime.py:757
- Decide what the message wants from the shopping list, and stay out of the rest. `resolve_shopping_intent(message, language, llm_call, current_items)` — shopping_list_runtime.py:820
- `add_items(project, items, user_id)` — shopping_list_runtime.py:936
- `list_items(project)` — shopping_list_runtime.py:956
- Take the named items off the list; returns the ones that really were on it. `remove_items(project, items, user_id)` — shopping_list_runtime.py:973
- `clear_list(project, user_id, confirmed)` — shopping_list_runtime.py:994
- `format_reply(decision, project, user_id, language, show_list, message)` — shopping_list_runtime.py:1089
- Language of the message: which language's vocabulary it actually uses. `detect_language(message)` — shopping_list_runtime.py:1132
- One-time cleanup: every open question of the list code older than the answer `close_stale_pending_questions(project)` — shopping_list_runtime.py:1183
- Answer a chat message about the shopping list, or None if it is not about it. `handle_shopping_request(raw_msg, project, user_id, session_id, cpath, llm_call, show_list)` — shopping_list_runtime.py:1216
- Apply the answer of a pending row of the list code. `apply_shopping_confirmation(project, user_id, answer, session_id, language, llm_call)` — shopping_list_runtime.py:1322

## skills_registry_runtime (1055 lines)
The skills registry as data + one model-based understanding of a message.

Used by: context_runtime, llm_runtime, mesh_chat_runtime, plugin_runtime, prompt_start_runtime, routes.chat_routes, weather_runtime

- Put the skills the plugins contribute into the registry: the core entries are the `sync_plugin_skills(skills)` — skills_registry_runtime.py:585
- The real callable behind a skill entry — registration proven by resolution. `skill_executor(name)` — skills_registry_runtime.py:602
- The skills this home really has now. An entry may name in ``needs`` a check of what it `available_skills()` — skills_registry_runtime.py:637
- True when the message names one of these skills by a WHOLE word of its name or `names_a_skill(text, names)` — skills_registry_runtime.py:701
- What every such prompt begins with, whatever the message: the registry in human words. `understanding_rules()` — skills_registry_runtime.py:770
- The model maps a message onto registry skills and slots; it gets one re-ask. `understand(text, context, llm_call, budget_seconds, language)` — skills_registry_runtime.py:962
- The skills of this home in human words, one after another; `names` limits which. `skill_labels(language, names)` — skills_registry_runtime.py:1039
- The «what can I do» line, built from the registry on every call — add an `skill_hint(language)` — skills_registry_runtime.py:1046

## skills_runtime (144 lines)
Finds the skill folder that fits a message and gives its instructions to the model.

Used by: context_runtime

- `skills_dir()` — skills_runtime.py:35
- `list_skills()` — skills_runtime.py:78
- `select_skill(message)` — skills_runtime.py:117
- `skill_context(skill)` — skills_runtime.py:137

## small_model_runtime (383 lines)
Short instructions for a computer without a graphics card.

Used by: chat_llm_runtime, chat_phase_runtime, context_runtime, foundation_runtime, llm_runtime, memory_request_runtime, phone_help_runtime, program_book_chat_runtime, prompt_start_runtime, routes.chat_routes, skills_registry_runtime, speed_journal_runtime, trash_runtime, workshop_runtime, workshop_tool_runtime

- Whether Cepuk runs on the processor alone; every other computer keeps the full texts. `active()` — small_model_runtime.py:35
- The plan for «throw a.zip away», when the message is nothing but that and names every file. `files_to_delete(decisions, message)` — small_model_runtime.py:181
- The short text about choosing a skill; the same for every message. `understanding_rules(skills)` — small_model_runtime.py:216
- The form (JSON schema) Ollama holds the choice of a skill to. The model still chooses alone; `answer_form(skills)` — small_model_runtime.py:257
- `about_a_phone_form()` — small_model_runtime.py:284
- The one question more, before an answer about the way in for phones. `about_a_phone(prompt, message)` — small_model_runtime.py:288
- What is said about this one message, after the rules. `understanding_message(text, context, file_came_along)` — small_model_runtime.py:295
- What stands first in every conversation, the same for every message. `talk_start()` — small_model_runtime.py:368
- `model_line()` — small_model_runtime.py:376
- `time_line(clock, weekday)` — small_model_runtime.py:382

## speed_journal_runtime (516 lines)
Remembers how long every answer took and what the time was spent on, never the words themselves.

Used by: attachments_runtime, infra.tool_runtime, llm_runtime, main_impl, main_time_runtime, memory_maintenance_trigger_runtime, memory_request_runtime, memory_runtime, nightly_review_runtime, owner_facts_update_runtime, phone_help_runtime, reflection_runtime, routes.chat_routes, semantic_writeback_runtime, skills_registry_runtime, speed_summary_runtime

- The name of the gate that answered: the shopping list, the multi-request, otherwise the model. `path_for_source(source)` — speed_journal_runtime.py:90
- `ensure_speed_journal_schema(project)` — speed_journal_runtime.py:95
- Start measuring this answer on the current thread. Called at the top of chat_auto. `bind_speed_request(project, user_id)` — speed_journal_runtime.py:159
- The sign that a person asks something while the memory pass on this thread has the model; None for `person_waits()` — speed_journal_runtime.py:198
- The memory pass leaves the model to the person and comes back when their answer is there. `step_aside()` — speed_journal_runtime.py:205
- True when no human answer is being formed and no model call is in flight, and the last `wait_for_human_quiet()` — speed_journal_runtime.py:220
- Begin one model call for the answer being formed on this thread. `model_call_started()` — speed_journal_runtime.py:250
- The model call for this answer ended after `seconds`; no-op for no bound answer. `model_call_done(seconds)` — speed_journal_runtime.py:296
- One speech-recognition call for the answer being formed on this thread ended after `stt_call_done(seconds)` — speed_journal_runtime.py:309
- Free the answer being formed on this thread from the model queue, on any outcome. `release_speed_request()` — speed_journal_runtime.py:345
- Queue one answer. The reply path never touches the database here. `record_chat_answer(project, user_id, path, total_seconds, model_seconds, model_calls, model_queue_seconds, model_queue_waited, message_len, ts, stt_seconds, stt_calls)` — speed_journal_runtime.py:360
- `pending_speed_journal_entries()` — speed_journal_runtime.py:393
- Write the queued answers. Called off the reply path, by the worker. `flush_pending_speed_journal()` — speed_journal_runtime.py:419
- The journal rows of the project inside the time window, oldest first. `speed_journal_rows(project, hours)` — speed_journal_runtime.py:458
- Start the background worker that writes the journal, once. `start_speed_journal_worker()` — speed_journal_runtime.py:472
- Stop the worker and empty the queue, so a stopped journal leaves nothing behind. `stop_speed_journal_worker()` — speed_journal_runtime.py:485

## speed_summary_runtime (167 lines)
Speed summary over the rows speed_journal_runtime wrote.

Used by: routes.speed_routes

- `median(values)` — speed_summary_runtime.py:50
- Nearest rank: the value at position ceil(p / 100 * len(values)) in the sorted values. `percentile(values, p)` — speed_summary_runtime.py:60
- `path_stats(values)` — speed_summary_runtime.py:69
- `summary(project, hours)` — speed_summary_runtime.py:93
- Today's median and today's slowest answer, in the time of the home, same definitions as summary. `speed_card(project, hours)` — speed_summary_runtime.py:115
- `render_speed_page(project, hours, language)` — speed_summary_runtime.py:147

## stats_runtime (33 lines)
Counts what is stored for one conversation: turns, notes and plans.

Used by: main_impl

## status_page_runtime (252 lines)
The data and the page of the lab status.

Used by: home_cards_runtime, routes.status_page_routes

- Forget the cached command answer; the next call reaches the command. `reset_status_cache()` — status_page_runtime.py:62
- Group -> missions, in GROUP_ORDER; each group keeps the mission objects as they are. `status_groups(doc)` — status_page_runtime.py:68
- mission_runtime.mission_status() served from cache for CACHE_TTL_SECONDS for all tabs. `cached_mission_status(now)` — status_page_runtime.py:81
- One complete self-contained HTML page for the owner's tablet and phone. `render_status_page(payload, language)` — status_page_runtime.py:211

## stt_runtime (433 lines)
Speech-to-text for chat voice messages: agent-core only calls the host OpenAI-compatible transcription server over HTTP.

Used by: attachments_runtime, chat_deterministic_runtime, routes.upload_routes

- The transcript is only a stock phrase — nothing was said on the clip. `is_whole_stock_phrase(text)` — stt_runtime.py:63
- The transcript is one or two filler words only ("ну", "ну-ну", "блин"): no phrase was said. `is_interjection(text)` — stt_runtime.py:68
- A clip shorter than SHORT_CLIP_MAX_SECONDS in an unknown language is asked for in the language `language_for_clip(language, duration, fallback)` — stt_runtime.py:77
- A stock phrase that is the whole transcript of a clip shorter than 2 s is a Whisper hallucination. `is_hallucination(text, duration)` — stt_runtime.py:104
- Seconds of the clip read from the file itself; None when the container cannot be read. `audio_duration(path)` — stt_runtime.py:197
- «я не знаю, что это такое» thirty times: Whisper goes round in circles on noise, nobody speaks so. `is_loop(text)` — stt_runtime.py:227
- Recognize the clip; a language that scores low_confidence is asked for once WITHOUT language. `transcribe(path, language, duration, expecting_answer)` — stt_runtime.py:333
- One machine-readable reason for a recognition failure; the page shows a human line per reason. `error_reason(error)` — stt_runtime.py:391
- Rewrite the Cyrillic look-alikes of the owner's name as the indeclinable Latin "Cepuk". `normalize_name(text)` — stt_runtime.py:424

## table_count_runtime (469 lines)
Counts the formulas of an Excel table without Excel, so that Cepuk can tell the results and a phone can show them.

Used by: made_formulas_runtime, table_make_runtime, table_runtime

- The results of all formulas that can be counted here, by sheet and cell (an error value is a `CellError`), `count(sheets, blocks)` — table_count_runtime.py:291
- A result as a person reads it: without the dust of the binary numbers behind the tenth digit. `shown(value)` — table_count_runtime.py:443
- (kind, text) of a result as the file keeps it beside the formula; None when it cannot be kept. `cached(value)` — table_count_runtime.py:459

## table_make_runtime (532 lines)
Makes Excel tables with formulas and a chart: a new one, or a copy of a file of the person with something added.

Used by: action_format_runtime, made_formulas_runtime, table_tool_runtime

- `is_formula(value)` — table_make_runtime.py:43
- The formula as Excel keeps it in the file; ValueError says to the model what cannot stand there. `checked_formula(formula)` — table_make_runtime.py:47
- Make the file `target`: a copy of `source` or new `rows`, then `cells` filled in, then the chart. `make_table(target, source, rows, cells, sheet, chart)` — table_make_runtime.py:403

## table_runtime (183 lines)
Shows an Excel table as text: its formulas, what is odd about them, and the cells with their letters and numbers.

Used by: attachments_runtime, table_make_runtime, table_tool_runtime

- `formula_of(cell)` — table_runtime.py:20
- The same for a sheet that has just been made. `odd_in(raw, results, formulas)` — table_runtime.py:126
- The table as text: first the formulas and what is odd about them, then the cells with their letters and numbers. `read_table(path)` — table_runtime.py:131

## table_tool_runtime (332 lines)
The tool make_table: reads what the model wrote for a table, tries it out, makes it, and tells the person in words.

Used by: action_format_runtime, llm_runtime, small_model_runtime, tool_validation_runtime

- What the program found in the Excel file they talk about, right beside the message: a small model does not `beside_the_message(files)` — table_tool_runtime.py:50
- The arguments in one shape; ValueError says to the model what is wrong with them. With rows for a file of the person `validate_make_table(args)` — table_tool_runtime.py:95
- A plan without the same table a second time, and without reading a table it has only just made: the person `once_each(actions)` — table_tool_runtime.py:150
- The numbers typed into a table that stand nowhere in the talk; counting on from one is no such number. `numbers_of_nobody(args, said)` — table_tool_runtime.py:198
- What would go wrong with this table, said to the model before anything is made; "" when it comes out well. `faults_of(project, args, said)` — table_tool_runtime.py:213
- Makes the file and tells in JSON where it is and what stands in it. `tool_make_table(project, path, source, rows, cells, sheet, chart)` — table_tool_runtime.py:249
- `will_do(args, language)` — table_tool_runtime.py:310
- The new table for the eyes of the person: its name, its beginning with the results, and what is not in it. `was_done(output, language)` — table_tool_runtime.py:315

## thinking_loop_runtime (713 lines)
The thinking loop: a plan, a tool, a look at the result, a correction.

Used by: routes.chat_routes

- Read a file inside the allowed places, or refuse honestly. `read_file(path, allowed_roots)` — thinking_loop_runtime.py:93
- The reading of a real run: the files of the person as the file tools read them, the `read_for_person(project, path)` — thinking_loop_runtime.py:110
- Risky work runs in the sandbox ``run_risk_work``; only its text and ok come back. `run_sandbox(project, argv, timeout)` — thinking_loop_runtime.py:130
- The state of this computer in numbers; the sandbox sees none of it. Only looking. `look_at_computer()` — thinking_loop_runtime.py:145
- What fills the home folder. The names in it are private, so only the owner hears them. `what_takes_space(project, user_id, path)` — thinking_loop_runtime.py:160
- A change of a file of the person is only offered: nothing is written, the person is asked. `propose_change(project, path, content)` — thinking_loop_runtime.py:174
- One file of the owner is offered for the trash; nothing happens before the yes. `propose_trash(project, user_id, path)` — thinking_loop_runtime.py:190
- The offered changes as actions of a plan; of two offers for one file the last one counts, `proposed_changes(steps)` — thinking_loop_runtime.py:214
- The files offered for the trash that are not in the question, which is about the last one. `left_for_later(steps)` — thinking_loop_runtime.py:229
- Search the memory for the loop: the found memories and lessons as text. `memory_search(query)` — thinking_loop_runtime.py:238
- What the model may choose from: the loop's own tools and those of the plugins. `tool_specs()` — thinking_loop_runtime.py:250
- The tools of a real run, with the project bound to the sandbox and to reading. `default_tools(project, user_id)` — thinking_loop_runtime.py:255
- The real model of the loop: ``call_model(prompt, tools)`` for ``run_thinking_loop``. `make_ollama_call_model(project, user_id)` — thinking_loop_runtime.py:499
- The last turns of this talk, short: «and now the rest» means nothing without them. `talk_before(project, session_id, user_id, context_path, task)` — thinking_loop_runtime.py:530
- Memory, then as often as needed a tool, a look and a correction, then the result. `run_thinking_loop(task)` — thinking_loop_runtime.py:554

## this_computer_runtime (261 lines)
What Cepuk knows about the computer it lives on: system, memory, graphics card, free disk space and what takes up the space in the home folder.

Used by: context_runtime, thinking_loop_runtime, trash_runtime

- The computer in a few lines, the free space as it is right now. `facts()` — this_computer_runtime.py:62
- The biggest folders and files of the home folder, or of a folder in it. Only names, sizes and dates: `what_takes_space(path, seconds)` — this_computer_runtime.py:171

## tool_dispatch_runtime (47 lines)
Run one planned action: check it, call its tool once, write the fact to the journal.

Used by: action_execution_runtime

- The tool's answer as text. Any failure is journaled and raised to the caller. `execute_action(project, action, user_id)` — tool_dispatch_runtime.py:26

## tool_registry_runtime (37 lines)
The tools a planned action can use: public name -> the function that does the work.

Used by: tool_dispatch_runtime

- The function behind a tool name; ValueError for a name that is not a tool. `tool_function(name)` — tool_registry_runtime.py:32

## tool_validation_runtime (112 lines)
The shape every tool action must have before it may run.

Used by: llm_runtime, tool_dispatch_runtime

- One shape for the ways a model writes an action: `name` or `tool`, and arguments `normalize_action_schema(action)` — tool_validation_runtime.py:27
- `validate_action(action)` — tool_validation_runtime.py:87

## tool_validation_weather_runtime (101 lines)
Checks the arguments of the weather tool before it runs.

Used by: tool_validation_runtime, weather_runtime

- `validate_weather_action(name, args)` — tool_validation_weather_runtime.py:29

## trash_runtime (375 lines)
Puts one file of the person into the trash of the computer, after their yes.

Used by: action_format_runtime, plan_answer_runtime, thinking_loop_runtime, tool_validation_runtime

- What the plan has to know of the file, so that after the yes it is surely the same one. `offer(path)` — trash_runtime.py:82
- The file that is meant: the one at this path, else every file of exactly this name in the `offers(path)` — trash_runtime.py:103
- A plan that deletes what is not in Cepuk's folder means a file of the person. That one goes to `instead_of_deleting(project, user_id, actions)` — trash_runtime.py:154
- What lies in the nearest folder that exists, for a name that was not quite right. `names_near(path)` — trash_runtime.py:196
- `user_id` is who said yes, not who stands in the plan. `tool_trash_file(project, user_id, path, size, changed, inode)` — trash_runtime.py:312
- `validate_trash(args)` — trash_runtime.py:325
- The whole path from the home folder; a sign nobody can see could make one name look like another. `shown_path(args)` — trash_runtime.py:349
- `will_do(args, language)` — trash_runtime.py:370
- `was_done(args, language)` — trash_runtime.py:374

## trust_mode_runtime (210 lines)
How much Cepuk does by itself is chosen by its owner.

Used by: context_runtime, routes.basic_routes, trust_policy_runtime

- The chosen mode: ``question``, ``hybrid`` or ``trust``; ``question`` by default. `trust_mode(project)` — trust_mode_runtime.py:158
- Keep the choice; an unknown mode is a ``ValueError``. `set_trust_mode(project, mode)` — trust_mode_runtime.py:164
- The short name of a mode. `mode_label(mode, language)` — trust_mode_runtime.py:178
- What the mode does without asking and what it asks about. `mode_explanation(mode, language)` — trust_mode_runtime.py:183
- The question of the card: three equal modes with their names and explanations. `question_text(language)` — trust_mode_runtime.py:196
- One line for the system prompt: the mode and what Cepuk asks about in it. For the model to `prompt_line(project, language)` — trust_mode_runtime.py:205

## trust_policy_runtime (384 lines)
Whether to ask before an action is decided by the code, from the class of the action.

Used by: action_format_runtime, sandbox_policy_runtime, thinking_loop_runtime

- A dangerous class: a card in every mode. `is_dangerous(class_name)` — trust_policy_runtime.py:226
- The class of an offered action; an unknown one gets the strictest. `action_class(action)` — trust_policy_runtime.py:231
- Is a card needed? Never for reading, always for danger, by the mode for the rest. `needs_card(action, project)` — trust_policy_runtime.py:260
- One question for a plan: a card is needed when any of its actions needs one. `plan_needs_card(actions, project)` — trust_policy_runtime.py:276
- The three lines of a card: what will be done, why, and what is at stake. `card_lines(action, project, language)` — trust_policy_runtime.py:293
- Risky work (foreign code, downloads, checks) in a throwaway isolated place; only text comes `run_risk_work(project, argv, timeout)` — trust_policy_runtime.py:313
- The platform, whether anything can confine a process, and ONLY what was really found: `isolation_state()` — trust_policy_runtime.py:373

## tts_runtime (263 lines)
Text-to-speech for chat answers: agent-core only calls the host OpenAI-compatible speech server over HTTP.

Used by: attachments_runtime, chat_honesty_runtime, context_runtime, llm_runtime, main_time_runtime, phone_help_runtime, routes.tts_routes, voice_fillers_runtime, weather_runtime

- The text of an answer with only words left: letters, digits, spaces and the punctuation of a `words_only(text)` — tts_runtime.py:46
- Drop markdown code blocks and inline code, keep only the words of each block, collapse `clean_text(text)` — tts_runtime.py:59
- The script that dominates the text decides the voice: more Cyrillic than Latin letters -> ru, `guess_language(text)` — tts_runtime.py:119
- Text cut into sentences: sentence-ending punctuation, also when the next sentence starts right after it `split_sentences(text)` — tts_runtime.py:126
- Every sentence is read aloud in its own request, so every group is one sentence and the speech `sentence_groups(text)` — tts_runtime.py:157
- `synthesize_mixed(text)` — tts_runtime.py:185
- `synthesize(text, language)` — tts_runtime.py:233

## uninstall_runtime (439 lines)
Removes Cepuk from this computer.

Used by: routes.basic_routes

- `text(key, language)` — uninstall_runtime.py:155
- The two ways, in the order in which the window and the settings show them. `variant_labels(language)` — uninstall_runtime.py:160
- What a person starts in order to remove the Cepuk of this folder. `uninstall_command()` — uninstall_runtime.py:165
- One answer from the window; "" when nobody is there to give one. `ask(question)` — uninstall_runtime.py:174
- `agrees(question)` — uninstall_runtime.py:183
- `ask_variant(language)` — uninstall_runtime.py:187
- Memory and settings in one archive beside the folder, readable only for its owner. `save_copy()` — uninstall_runtime.py:195
- The icons the journal remembers; returns those that could not be removed. `remove_shortcuts()` — uninstall_runtime.py:216
- Take this folder's Cepuk off the list of installed apps. `remove_windows_app()` — uninstall_runtime.py:226
- The programs and models the journal calls ``added`` (by us) or ``used`` (here before). `installed(kind)` — uninstall_runtime.py:241
- `remove_model(model)` — uninstall_runtime.py:258
- Delete a file, a link or a whole folder; True when it is gone. One file in use does not `remove(path)` — uninstall_runtime.py:266
- Delete the release and what was made beside it; returns what could not be deleted. `remove_program(files)` — uninstall_runtime.py:294
- Windows never deletes a file in use, so whatever still runs from this folder is stopped. `stop_programs_of_folder()` — uninstall_runtime.py:312
- Windows: delete what this very program holds open, its own Python, once it has ended. `finish_after_exit(paths)` — uninstall_runtime.py:325
- Everything was asked before: from here on nothing is asked, only done and reported. `uninstall(variant, language, copy, model_too)` — uninstall_runtime.py:345
- `main(argv)` — uninstall_runtime.py:412

## update_install_runtime (339 lines)
The second half of an update: a process of its own that swaps the files of Cepuk.

Used by: cepuk_service_runtime, computer_control_runtime, floating_icon_runtime, program_book_chat_runtime, uninstall_runtime, update_runtime

- `update_dir()` — update_install_runtime.py:48
- Whether a release may write this path: inside the folder and nothing of the person's. `allowed(rel)` — update_install_runtime.py:52
- The files a release consists of; [] for a build made before there was such a list. `read_list(folder)` — update_install_runtime.py:61
- `read_json(path)` — update_install_runtime.py:70
- `write_json(path, data)` — update_install_runtime.py:78
- The kept copies that are whole, oldest first. `backups()` — update_install_runtime.py:101
- `run_job()` — update_install_runtime.py:262
- `helper_alive(pid)` — update_install_runtime.py:304
- Whether an update is under way: its process lives or was asked to start just now. `job_running()` — update_install_runtime.py:308
- Finish what a power cut interrupted. A folder left between two versions gets the kept files `recover()` — update_install_runtime.py:316

## update_runtime (750 lines)
How Cepuk learns about a new version of itself and gets it.

Used by: main_impl, mesh_policy_runtime, program_book_chat_runtime, routes.chat_routes, routes.update_routes

- `text(key, language)` — update_runtime.py:222
- ``{"ok": True, "index": …}`` only when ``sig_b64`` is the ed25519 signature of exactly `verify_release_list(raw, sig_b64, public_pem)` — update_runtime.py:233
- May this version take part in Mesh? Not when it was recalled or is older than the list's `version_gate(version, index, language)` — update_runtime.py:274
- The installed version; "" in a checkout of the source code. `core_version()` — update_runtime.py:289
- The last list that passed the signature check; {} before the first one. `load_index()` — update_runtime.py:297
- `auto_update_enabled()` — update_runtime.py:310
- `set_auto_update(enabled)` — update_runtime.py:314
- Fetch the list now. "" or the reason why this home still knows only the old one. `check()` — update_runtime.py:362
- The newest release that is newer than this one and was not recalled. `offer()` — update_runtime.py:383
- `recalled()` — update_runtime.py:393
- `notes_of(version, language)` — update_runtime.py:399
- Get the offered version and hand over to the installing process, which stops this server a `install(asked_by, auto)` — update_runtime.py:541
- Go back to the version before the last update. `rollback(asked_by)` — update_runtime.py:548
- `previous_version()` — update_runtime.py:553
- `result_text(result, language)` — update_runtime.py:560
- After the restart: say in the chat how the update went, once, and remember a version that `tell_result()` — update_runtime.py:569
- One turn of the background look: the daily check, then the installation if it is allowed, `look_once()` — update_runtime.py:624
- `start_update_watch()` — update_runtime.py:662
- `stop_update_watch()` — update_runtime.py:671
- What there is to say about the version, from the list this home already has. `report(language)` — update_runtime.py:681
- Whether this answer of Cepuk ended with the offer to update. `is_offer(said)` — update_runtime.py:694
- Do what was asked and say what comes of it. `act(action, asked_by, language)` — update_runtime.py:700
- The skill ``core_update``: the model read what the person wants into the slot ``action``. `handle_core_update(slots, message, project, user_id, session_id, cpath, language)` — update_runtime.py:718
- Everything the settings gear shows about the version. `page_state(language)` — update_runtime.py:735

## voice_fillers_runtime (129 lines)
Short natural phrases the agent says while it is working, per language, for the hands-free talk mode.

Used by: routes.voice_filler_routes

- The phrases of one group in one language. `phrase_pool(group, language)` — voice_fillers_runtime.py:68
- A comma-separated list of recently said phrases. A phrase can itself contain commas, `parse_recent(raw, group, language)` — voice_fillers_runtime.py:73
- One phrase of the group in the conversation language, never one of the last 3 recently said. `pick(group, language, recent)` — voice_fillers_runtime.py:91
- `cache_dir(project)` — voice_fillers_runtime.py:101
- `cache_path(phrase, language, project)` — voice_fillers_runtime.py:105
- Audio of one filler phrase: synthesized once through tts_runtime and kept as a file; `audio_for(phrase, language, project)` — voice_fillers_runtime.py:110

## voice_identity_runtime (110 lines)
Identity card for every family voice clip: who brought it, when, how long, what was said.

Used by: routes.upload_routes, voice_retention_runtime

- Write the identity card next to the clip and return its path relative to the files mount. `write_card(project, rel_path, user_id, has_speech, text, duration, ts)` — voice_identity_runtime.py:42
- The stored card for a signed clip, or None when there is no card or it cannot be read. `read_card(project, rel_path)` — voice_identity_runtime.py:53
- Re-sign old clips that have no card from their upload episode. `recover_cards(project)` — voice_identity_runtime.py:69

## voice_retention_runtime (309 lines)
The sliding voice window and the cleanup of the family voice inbox.

Used by: routes.chat_routes

- Limits from the ``voice_retention`` section of project.yaml, same read pattern as `retention_settings(project)` — voice_retention_runtime.py:30
- What the retention rules would delete and keep, without touching the disk. `plan_cleanup(project, now)` — voice_retention_runtime.py:95
- The same plan as ``plan_cleanup``; with ``apply=True`` really deletes ``delete`` files `run_cleanup(project, apply, now)` — voice_retention_runtime.py:163
- On a person's request: delete exactly THIS person's clips and cards, whatever their `delete_for_user(project, user_id)` — voice_retention_runtime.py:184
- How much of each person's voice is stored and for how long, or — on the person's own `handle_voice_library_request(slots, text, project, user_id, session_id, cpath, language)` — voice_retention_runtime.py:270

## weather_runtime (1049 lines)
The weather: the forecast from Open-Meteo, the place of the home, and advice on clothing.

Used by: cepuk_mentor_runtime, cepuk_report_runtime, chat_conversation_router_runtime, chat_multi_request_runtime, clothing_runtime, context_runtime, home_cards_runtime, home_page_runtime, lab_question_runtime, memory_request_runtime, routes.chat_routes, routes.home_routes, routes.status_page_routes, semantic_writeback_runtime, shopping_list_runtime, speed_summary_runtime, status_page_runtime

- The timezone the forecast is spoken in: the owner's setting, else the system zone. `timezone()` — weather_runtime.py:188
- The place the forecast is taken for: the town said in the chat, else the settings; `home_place(project)` — weather_runtime.py:204
- `place_path(project)` — weather_runtime.py:216
- The home as the person named it in the chat, in full; empty when it was never said. `said_home(project)` — weather_runtime.py:220
- Forget the home named in the chat; a place written into the settings stays. `forget_home(project)` — weather_runtime.py:229
- The question for the town, in the language of the page or of the answer. `city_ask(language)` — weather_runtime.py:238
- Whether this answer of Cepuk was the question for the town. `is_city_ask(text)` — weather_runtime.py:243
- The town a person named: (place, error). `find_place(name, language)` — weather_runtime.py:248
- The skill ``home_city``: remember the town of the home and answer with its weather. `handle_home_city(slots, project, language)` — weather_runtime.py:318
- `cache_path(project)` — weather_runtime.py:338
- `cache_key(lat, lon, hours)` — weather_runtime.py:342
- `load_cache(project, key, now_ts)` — weather_runtime.py:346
- `save_cache(project, key, data, now_ts)` — weather_runtime.py:368
- Forecast for a place: parsed hourly/daily values, cached per key for 1800 s. `forecast(lat, lon, hours, project, window, town)` — weather_runtime.py:490
- Chat tool: forecast of the asked window + deterministic clothing advice. `tool_weather_outfit(project, message, language, lat, lon, people, start, end, hours, mount, now, day, place)` — weather_runtime.py:589
- A short plain question about the forecast or the clothes for it, clear without the model. `is_weather_question(msg)` — weather_runtime.py:694
- Whether the rules know every word of the question, so that it surely names no other place. `is_plain_question(msg)` — weather_runtime.py:705
- «Weather or clothes?» is no question: one answer tells both and says which town it means. `nothing_to_ask(decision)` — weather_runtime.py:725
- The places the model read in the message: [""] when it named none, HOME for the home. `asked_places(decisions)` — weather_runtime.py:732
- True when the message is about what the agent itself said or sent, or about its own `is_answer_complaint(msg)` — weather_runtime.py:785
- A message that asks for the forecast or for the clothing advice. `is_weather_request(msg)` — weather_runtime.py:818
- `followup_records_path(project)` — weather_runtime.py:827
- `load_followup_records(project)` — weather_runtime.py:835
- Remember that this chat got a weather answer, so a bare follow-up can be gated, the town it `note_weather_answer(project, session_id, user_id, cpath, ts, town, when)` — weather_runtime.py:846
- `weather_was_just_told(project, session_id, user_id, cpath, now_ts)` — weather_runtime.py:903
- A short message that names no weather, but names a day or a part of the day, and `is_weather_followup(msg, project, session_id, user_id, cpath, now_ts, max_age_seconds)` — weather_runtime.py:914
- Answer a weather / what-to-wear question without the model. `handle_natural_weather_question()` — weather_runtime.py:934

## window_look_runtime (264 lines)
Sees the window the person works in, as text, when they ask about it at the small icon.

Used by: chat_jobs_runtime, llm_runtime, routes.chat_routes, skills_registry_runtime, small_model_runtime, thinking_loop_runtime

- `possible()` — window_look_runtime.py:127
- The message that is being answered came with this window; ``None`` when it did not, 0 when it was `lend(window)` — window_look_runtime.py:131
- `lent()` — window_look_runtime.py:138
- The name of the window the message was written over, as its bubble names it; not what stands in it. `title()` — window_look_runtime.py:142
- What the model has to know about this one message: a question like «what is missing here?» can be about `beside_the_message()` — window_look_runtime.py:153
- `model_rule()` — window_look_runtime.py:159
- `look()` — window_look_runtime.py:167
- The window in words: first what it is and where the cursor stands, then part by part. `told(seen)` — window_look_runtime.py:238

## workshop_runtime (1396 lines)
The workshop: Cepuk solves a task by writing a program, running it, looking at what came out, and putting it right.

Used by: llm_runtime, program_run_runtime, workshop_tool_runtime

- Whether a file can have this name, on every system. `is_a_name(said)` — workshop_runtime.py:247
- The program as the person gets it. One that prints nothing, or waits by itself already, stays as it is. `stays_open(program)` — workshop_runtime.py:263
- A copy for the program. What is packed is packed anew without pressing: the closed Python unpacks slowly. Text `put_in(source, folder)` — workshop_runtime.py:273
- How a file begins, as text; what is no text is named as such. `beginning(path, room)` — workshop_runtime.py:337
- The numbers in the words that stand nowhere in what was given or printed, not even with more places. `from_nowhere(words, seen)` — workshop_runtime.py:681
- Numbers that the words give to somebody else than the program did: (number, the name said, the line printed). Only `mixed_up(words, printed)` — workshop_runtime.py:734
- The programs that the pages start. `beside_the_pages(folder, makes)` — workshop_runtime.py:762
- Solve the task in the empty `folder`. "ok", "words" for the person, "error": the last thing that went wrong, `work(folder, said, task, files, makes, language, tell, chat, before)` — workshop_runtime.py:1085

## workshop_tool_runtime (410 lines)
The tool workshop: takes a task from the talk into the workshop, and brings back the words and the files.

Used by: action_format_runtime, llm_runtime, program_run_runtime, small_model_runtime, thinking_loop_runtime, tool_validation_runtime

- What the model has to know about it; "" where there can be no workshop. `model_rule()` — workshop_tool_runtime.py:72
- The arguments in one shape; ValueError says to the model what is wrong with them. `validate_workshop(args)` — workshop_tool_runtime.py:83
- A question that can be answered now: nothing is kept and nothing is loaded for it. `is_look(args)` — workshop_tool_runtime.py:103
- The words of the person go along, those before them in `talk`, and the files they brought: what the model leaves out can be read there. `with_the_talk(actions, said, language, talk)` — workshop_tool_runtime.py:108
- A plan that makes only a table out of nothing makes the page instead that the values are typed into, when the person `with_a_page(actions, said)` — workshop_tool_runtime.py:120
- What the workshop could not begin with, said to the model; "" when it can. `faults_of(project, args)` — workshop_tool_runtime.py:163
- The same plan for a program without the files that nobody spoke of and that are not there; "" for any other plan. `without_invented(project, plan, spoken)` — workshop_tool_runtime.py:180
- Whether nothing is wrong with the plan but perhaps the names of what the person gets. `only_a_name(wrong)` — workshop_tool_runtime.py:199
- A program or page that the model only wrote down, a new one or one from the workshop, said to the model; "" when `untried(project, actions, said)` — workshop_tool_runtime.py:204
- Does the work and tells in JSON what came out; ValueError when it could not even begin. `tool_workshop(project, task, files, makes, said, language, before)` — workshop_tool_runtime.py:312
- `will_do(args, language)` — workshop_tool_runtime.py:391
- What the workshop has to say to the person, and honestly so when nothing came out. `was_done(output, language)` — workshop_tool_runtime.py:398
