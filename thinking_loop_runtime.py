"""The thinking loop: a plan, a tool, a look at the result, a correction.

A task without a ready skill is not answered from a template in one step: Cepuk thinks in a loop
and shows its steps.

THE MODEL UNDERSTANDS: it chooses the next step and the tool and decides when the task is done.
The code only CARRIES OUT the choice, GIVES BACK what came of it, so that the model can correct
itself, and keeps things SAFE: files are read only in allowed places, risky work runs only in the
sandbox ``run_risk_work``, and every change is offered on a card with Yes and No.

The memory takes part in every loop: before the plan come the known facts, talks and lessons;
afterwards a lesson is written, and an approach that worked becomes a draft of a Mesh card
without anything personal.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import main_parsing_runtime
import plain_text_runtime
import program_book_chat_runtime
import window_look_runtime
from core_context import APP_ROOT, PROJECTS_ROOT

# The folder of the workshop: the loop puts its working copies there and may read them.
WORKSHOP_DIR = Path(
    os.environ.get("AGENT_CORE_WORKSHOP_DIR", str(PROJECTS_ROOT / "_workshop"))
).resolve()

# The tools of the loop with their arguments, as the model reads them. The web is not among them.
TOOL_SPECS: List[Dict[str, Any]] = [
    {"name": "memory_search",
     "description": "Найти в памяти: факты, эпизоды, прошлые попытки, уроки.",
     "args": {"query": "что искать"}},
    {"name": "read_file",
     "description": "Прочитать файл человека, файл мастерской или код и документы самой программы.",
     "args": {"path": "путь к файлу"}},
    {"name": "run_sandbox",
     "description": "Выполнить команду в одноразовой изолированной песочнице; наружу — только текст.",
     "args": {"argv": ["список", "аргументов"]}},
    {"name": "look_at_computer",
     "description": "Посмотреть на компьютер, где живёт Cepuk: свободное место на дисках, память, видеокарта, система.",
     "args": {}},
    {"name": "what_takes_space",
     "description": "Узнать, какие папки и файлы занимают больше всего места в домашней папке человека или в папке "
                    "внутри неё: имена и размеры. Только смотрит, ничего не открывает и не удаляет. По имени не видно, "
                    "нужна ли вещь: советуй, что проверить; не пиши команд (rm, очистка кэша) и слов «без риска», «смело». "
                    "Попросит удалить один файл — посмотри здесь точный путь и предложи его через propose_trash.",
     "args": {"path": "папка внутри домашней, пусто — вся домашняя папка"}},
    {"name": "look_at_window",
     "description": "Посмотреть на окно программы, в котором человек сейчас работает: что там написано, какие поля и "
                    "кнопки и где они. Только смотрит: нажать или вписать ничего не может. Объясни человеку сам, просто "
                    "и по шагам: что это, что нажать и где оно; кнопки называй точно так, как они подписаны в окне. "
                    "Чего в окне не видно, то скажи как совет из общих знаний, а не как увиденное.",
     "args": {}},
    {"name": "propose_change",
     "description": "Предложить изменение файла — ТОЛЬКО карточкой «Да/Нет», на диск ничего не пишется.",
     "args": {"path": "какой файл человека", "content": "что записать"}},
    {"name": "propose_trash",
     "description": "Предложить убрать в корзину ОДИН файл человека из его домашней папки — только если человек просит "
                    "удалить именно его. Человека спросят «да/нет», до «да» ничего не происходит. Папки и насовсем — "
                    "нельзя: объясни, как сделать это в файловом менеджере, без команд. Не для файлов в папке Cepuk.",
     "args": {"path": "точный путь от домашней папки, например Downloads/старое.iso"}},
]


# --------------------------------------------------------------------------- tools

def _real(path: str) -> str:
    return os.path.realpath(os.path.abspath(str(path)))


def _under_any(real_path: str, roots: List[str]) -> bool:
    for root in roots:
        try:
            root_real = os.path.realpath(os.path.abspath(str(root)))
        except (OSError, ValueError):
            continue
        if real_path == root_real:
            return True
        try:
            if os.path.commonpath([real_path, root_real]) == root_real:
                return True
        except ValueError:
            continue
    return False


def read_file(path: str, allowed_roots: List[str]) -> Dict[str, Any]:
    """Read a file inside the allowed places, or refuse honestly."""
    real_path = _real(path)
    if not _under_any(real_path, allowed_roots):
        return {"ok": False, "error": "вне разрешённых мест"}
    try:
        return {"ok": True, "text": plain_text_runtime.decoded(Path(real_path).read_bytes())[0]}
    except OSError as exc:
        return {"ok": False, "error": f"не смог прочитать: {exc}"}


def _files_place(project: str) -> Path:
    from core_context import project_dir  # noqa: WPS433 (lazy, to keep the start light)

    return (project_dir(project) / "files").resolve()


def read_for_person(project: str, path: str) -> Dict[str, Any]:
    """The reading of a real run: the files of the person as the file tools read them, the
    workshop, and the code and documents of the program. Private things, the memory, the
    settings and the keys stay closed, whoever asks."""
    from infra.tool_runtime import KEPT_BY_THE_PROGRAM, kept_from_people, tool_read_file  # noqa: WPS433

    files = _files_place(project)
    places = [files, WORKSHOP_DIR, APP_ROOT]
    found = next((place / path for place in places if (place / path).is_file()), files / path)
    real_path = Path(_real(str(found)))
    if real_path.is_relative_to(files):
        try:
            return {"ok": True, "text": tool_read_file(project, str(real_path.relative_to(files)))}
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
    if not real_path.is_relative_to(WORKSHOP_DIR) and kept_from_people(project, real_path):
        return {"ok": False, "error": KEPT_BY_THE_PROGRAM}
    return read_file(str(real_path), [str(WORKSHOP_DIR), str(APP_ROOT)])


def run_sandbox(project: str, argv: List[str], timeout: int = 60) -> Dict[str, Any]:
    """Risky work runs in the sandbox ``run_risk_work``; only its text and ok come back."""
    import trust_policy_runtime as tp  # noqa: WPS433 (lazy: brings Landlock along)

    try:
        raw = tp.run_risk_work(project, list(argv or []), timeout)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "text": "", "error": f"песочница не запустилась: {exc}"}
    raw = raw or {}
    out = {"ok": bool(raw.get("ok")), "text": str(raw.get("text") or "")}
    if not out["ok"] and raw.get("text"):
        out["error"] = str(raw.get("text"))
    return out


def look_at_computer() -> Dict[str, Any]:
    """The state of this computer in numbers; the sandbox sees none of it. Only looking."""
    import this_computer_runtime  # noqa: WPS433

    return {"ok": True, "text": this_computer_runtime.facts()}


def _only_for_the_owner(what: str) -> Dict[str, Any]:
    """The refusal to anyone else. The loop says it itself: the ordinary talk was not there and would tell it wrongly."""
    return {"ok": False, "owner_only": True,
            "error": f"{what} Cepuk может только по просьбе хозяина этого компьютера, а просит сейчас другой человек. Объясни "
                     "ему это от себя, прямо и коротко, без приветствия; хозяин может попросить сам. На то в его "
                     "просьбе, что уже узнал, ответь. Другого пути не ищи и не советуй"}


def what_takes_space(project: str, user_id: str, path: str) -> Dict[str, Any]:
    """What fills the home folder. The names in it are private, so only the owner hears them."""
    import mission_runtime  # noqa: WPS433
    import this_computer_runtime  # noqa: WPS433

    if not mission_runtime.is_owner(project, user_id):
        return _only_for_the_owner("смотреть, что лежит в домашней папке, и убирать оттуда файлы")
    return this_computer_runtime.what_takes_space(path)


_OFFERED = ("предложено, но ЕЩЁ НЕ записано: человека спросят «да/нет». Больше ничего запускать не надо; "
            "в answer скажи, что получилось и что ты предлагаешь записать, а не что записал")


def propose_change(project: str, path: str, content: str) -> Dict[str, Any]:
    """A change of a file of the person is only offered: nothing is written, the person is asked.

    A place that is not the person's is refused at once, so that the model can choose another."""
    from infra.tool_runtime import own_name  # noqa: WPS433

    files = _files_place(project)
    target = Path(_real(str(files / path)))
    if not str(path).strip() or target == files or not target.is_relative_to(files):
        return {"ok": False, "error": "менять можно только файлы в рабочей папке человека"}
    if own_name(project, target):
        return {"ok": False, "error": "это мои собственные записи, как файл их не меняют"}
    return {"ok": True, "needs_approval": True, "text": _OFFERED,
            "card": {"what": target.relative_to(files).as_posix(), "preview": content}}


def propose_trash(project: str, user_id: str, path: str) -> Dict[str, Any]:
    """One file of the owner is offered for the trash; nothing happens before the yes."""
    import mission_runtime  # noqa: WPS433
    import trash_runtime as trash  # noqa: WPS433

    if not mission_runtime.is_owner(project, user_id):
        return _only_for_the_owner("убирать файлы с этого компьютера")
    try:
        cards = trash.offers(path)
    except ValueError as exc:
        error = str(exc)
        if error == trash.NOT_THERE:
            error += (f". What is there: {trash.names_near(path) or 'nothing to show'}. Почему его нет, неизвестно, и гадать "
                      "не надо: ни «уже удалён», ни «в другом месте». В answer одно-два предложения на языке человека: такого "
                      "файла там нет, поэтому ничего не удалено; если есть похожее имя, спроси, не его ли имели в виду")
        return {"ok": False, "error": error}
    if len(cards) > 1:
        return {"ok": False, "error": "файлов с таким именем несколько: " + ", ".join(card["path"] for card in cards)
                                      + ". Спроси человека, какой из них"}
    return {"ok": True, "needs_approval": True, "card": cards[0],
            "text": "предложено, файл ещё на месте: человека спросят «да/нет». Назвал ли человек ещё файлы? Тогда "
                    "предложи и их, по одному: программа спросит про последний и напомнит остальные. Иначе сразу done"}


def proposed_changes(steps: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The offered changes as actions of a plan; of two offers for one file the last one counts,
    and only the last file offered for the trash is asked about."""
    texts: Dict[str, str] = {}
    trash: List[Dict[str, Any]] = []
    for step in steps or []:
        card = (step.get("observation") or {}).get("card")
        if step.get("tool") == "propose_change" and card:
            texts[card["what"]] = card["preview"]
        elif step.get("tool") == "propose_trash" and card:
            trash = [{"name": "trash_file", "args": card}]
    return [{"name": "write_file", "args": {"path": path, "content": text, "mount": "files"}}
            for path, text in texts.items()] + trash


def left_for_later(steps: List[Dict[str, Any]]) -> List[str]:
    """The files offered for the trash that are not in the question, which is about the last one."""
    import trash_runtime as trash  # noqa: WPS433

    offered = [trash.shown_path(card) for step in steps or [] if step.get("tool") == "propose_trash"
               and (card := (step.get("observation") or {}).get("card"))]
    return [path for path in dict.fromkeys(offered) if path != offered[-1]]


def memory_search(query: str, *, project: str = "agent_core", user_id: str = "") -> Dict[str, Any]:
    """Search the memory for the loop: the found memories and lessons as text."""
    return {"ok": True, "text": _default_recall(project, user_id, query)}


def _plugin_tools() -> Dict[str, Dict[str, Any]]:
    """Tools the attached plugins gave the loop: name -> spec, run, private."""
    import plugin_runtime  # noqa: WPS433

    return plugin_runtime.loop_tools()


def tool_specs() -> List[Dict[str, Any]]:
    """What the model may choose from: the loop's own tools and those of the plugins."""
    return TOOL_SPECS + program_book_chat_runtime.tool_spec() + [tool["spec"] for tool in _plugin_tools().values()]


def default_tools(project: str, user_id: str = "") -> Dict[str, Callable[..., Any]]:
    """The tools of a real run, with the project bound to the sandbox and to reading."""
    tools = {
        "memory_search": lambda **a: memory_search(str(a.get("query", "")), project=project, user_id=user_id),
        "read_file": lambda **a: read_for_person(project, str(a.get("path", ""))),
        "run_sandbox": lambda **a: run_sandbox(project, a.get("argv") or []),
        "look_at_computer": lambda **a: look_at_computer(),
        "what_takes_space": lambda **a: what_takes_space(project, user_id, str(a.get("path") or "")),
        "propose_change": lambda **a: propose_change(project, str(a.get("path", "")), str(a.get("content", ""))),
        "propose_trash": lambda **a: propose_trash(project, user_id, str(a.get("path") or "")),
    }
    if window_look_runtime.lent():
        tools["look_at_window"] = lambda **a: window_look_runtime.look()
    if program_book_chat_runtime.tool_spec():
        tools["read_the_manual"] = lambda **a: program_book_chat_runtime.look_up(
            str(a.get("program") or ""), str(a.get("question") or ""), str(a.get("language") or ""))
    for name, tool in _plugin_tools().items():
        tools[name] = lambda _run=tool["run"], **a: _run(project, user_id, a)
    return tools


# --------------------------------------------------------------------------- memory

def _render_recall(data: Any) -> str:
    """The dict of ``recall_deep`` as readable text for the first prompt."""
    if not isinstance(data, dict):
        return str(data or "")
    lines: List[str] = []
    for digest in (data.get("digests") or [])[:3]:
        summ = str((digest or {}).get("summary") or "").strip()
        if summ:
            lines.append(f"- сводка: {summ}")
    for episode in (data.get("episodes") or [])[:6]:
        content = str((episode or {}).get("content") or "").strip()
        if content:
            lines.append(f"- эпизод: {content[:300]}")
    return "\n".join(lines)


def _render_lessons(lessons: Any) -> str:
    lines: List[str] = []
    for lesson in (lessons or [])[:5]:
        how = str((lesson or {}).get("how_to_act") or "").strip()
        if how:
            lines.append(f"- урок: {how}")
    return "\n".join(lines)


def _default_recall(project: str, user_id: str, task: str) -> str:
    """What is already known: the deep recall and the lessons from corrections, each one guarded."""
    parts: List[str] = []
    try:
        import memory_recall_runtime as mr  # noqa: WPS433

        parts.append(_render_recall(mr.recall_deep(project, user_id, task)))
    except Exception:  # noqa: BLE001
        pass
    try:
        import correction_lesson_runtime as cl  # noqa: WPS433

        parts.append(_render_lessons(cl.lessons_for_situation(project, user_id, task)))
    except Exception:  # noqa: BLE001
        pass
    return "\n".join(p for p in parts if p)


# --------------------------------------------------------------------------- the Mesh card

def _profile_words(project: str) -> List[str]:
    """The words of the owner's profile, to be taken out of a public draft."""
    words: List[str] = []
    try:
        from core_context import project_dir

        path = project_dir(project) / "files" / "private" / "owner_profile.json"
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            for value in _walk_strings(data):
                for word in str(value).split():
                    if len(word) >= 4:
                        words.append(word.lower())
    except Exception:  # noqa: BLE001
        pass
    return words


def _walk_strings(node: Any):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for value in node.values():
            yield from _walk_strings(value)
    elif isinstance(node, (list, tuple)):
        for value in node:
            yield from _walk_strings(value)


def _scrub_personal(project: str, text: str) -> str:
    cleaned = str(text or "")
    for word in _profile_words(project):
        cleaned = cleaned.replace(word, "").replace(word.capitalize(), "")
    return " ".join(cleaned.split())


def _draft_card(project: str, steps: List[Dict[str, Any]], answer: str) -> Dict[str, Any]:
    """The draft of an experience without anything personal: the tools used and what came of them."""
    method = " -> ".join(str(step.get("tool", "")) for step in steps) or "один шаг"
    probe_input = _scrub_personal(project, method)
    probe_expected = _scrub_personal(project, answer)
    return {
        "kind": "experience",
        "symptom_signature": f"повторяемый приём думающего цикла: {method}",
        "what_failed": "",
        "what_worked": probe_expected or "задача решена циклом",
        "limitations": "приём получен домашним Cepuk в думающем цикле; проверять на своей машине",
        "env": {"model": "cepuk-local", "quant": "local", "ram_gb": "n/a", "vram_gb": "n/a",
                "cepuk": "thinking_loop"},
        "verification_probe": {"input": probe_input, "expected": probe_expected or "done"},
        "source": {"kind": "thinking_loop", "project": project},
    }


# --------------------------------------------------------------------------- the loop

# How much of the talk before the task is shown: the last turns, and the beginning of each.
_TURNS, _TURN = 4, 500  # the last ones; of as many before them only the beginning
_EARLIER = 200

_LAST_WORD = (
    "ШАГИ КОНЧИЛИСЬ, инструментов больше нет. Если ответ виден в наблюдениях — скажи его: "
    '{"done": true, "answer": "..."}. Если его там нет — не выдумывай: {"done": true, "unknown": true}.'
)

_SEEN_ALREADY = ("этот шаг ты только что сделал, второй раз он не запущен: ответь по тому, что уже видно "
                 "выше, или сделай другой шаг")

_NOTHING_WAS_DONE = ("ты пишешь, что удалил или переместил файл, но этого НЕ было: сам ты ничего не удаляешь. Если человек "
                     "просит удалить файл, предложи его через propose_trash, иначе ответь done и скажи правду")

# These only look or offer; every other tool may really have done what the answer tells.
_LOOKS_OR_OFFERS = {"memory_search", "read_file", "look_at_computer", "what_takes_space", "look_at_window",
                    "read_the_manual", "propose_change", "propose_trash"}


def _invented_deed(answer: str, steps: List[Dict[str, Any]]) -> bool:
    import chat_honesty_runtime as honesty  # noqa: WPS433

    return honesty.claims_a_deed(answer) and all(
        step["tool"] in _LOOKS_OR_OFFERS and not step["observation"].get("needs_approval") for step in steps)


_BROKEN_STEP = "твой JSON оборвался, шаг не выполнен: ответь одним КОРОТКИМ целым JSON, без длинных списков"


_ANSWER_LANGUAGE = {
    "ru": "Ответ человеку (answer) пиши по-русски.",
    "de": "Ответ человеку (answer) пиши ТОЛЬКО по-немецки (auf Deutsch).",
    "en": "Ответ человеку (answer) пиши ТОЛЬКО по-английски (in English).",
}


# The road to this loop is chosen by one short look at the message, and that look errs now and then.
_HAND_OVER = (
    "Здесь видно только сам компьютер и мастерскую. Если на самом деле речь о другом — о файле или данных человека (посчитать, "
    "сравнить, найти ошибку, где лежит сделанный файл), о новой программе, таблице или просто о разговоре, или из слов выше не ясно, что именно сделать, — ничего не ищи и "
    'сразу ответь {"hand_over": true}: на это ответит обычный разговор, у него есть для этого свои средства.')


def _build_prompt(task: str, memory_text: str, history: List[Dict[str, Any]], language: str = "ru",
                  before: str = "", may_leave: bool = False) -> str:
    from datetime import datetime  # noqa: WPS433

    sections = [
        f"ЗАДАЧА: {task}",
        f"СЕЙЧАС: {datetime.now():%Y-%m-%d %H:%M}",
        "ЧТО Я УЖЕ ЗНАЮ (память до плана):\n" + (memory_text or "(пусто)"),
    ]
    if before:
        sections.insert(1, "РАЗГОВОР ПЕРЕД ЭТИМ (чтобы понять, о чём речь; сделанное заново не делай):\n" + before)
    if history:
        sections.append("ХОД — что пробовал и что ВЫШЛО (исправься по наблюдению):")
        for index, observation in enumerate(history, 1):
            seen = {key: value for key, value in observation.items() if key != "source"}
            sections.append(f"шаг {index}: " + json.dumps(seen, ensure_ascii=False))
    sections.append(
        "Думай шагами и исправляйся по наблюдению. Если задачу надо посчитать, проверить "
        "или изучить: сделай пробный запуск инструментом, посмотри наблюдение, затем "
        "ВТОРОЙ независимый запуск ради проверки результата — и только когда уверен, "
        "отвечай done с итоговым ответом. Прочитанное и увиденное (письмо, файл, память, "
        "состояние компьютера) второй раз не проверяй: ответ уже виден в наблюдении — сразу done. Для приветствия, болтовни или вопроса, где "
        "действий не нужно, — сразу done без инструментов."
    )
    if may_leave:
        sections.append(_HAND_OVER)
    sections.append(
        'Ответь ОДНИМ JSON: либо {"done": true, "answer": "...", "repeatable": true/false}, '
        'либо {"tool": "<имя>", "args": { ... }} (один инструмент на шаг). '
        "Названий инструментов, шагов и наблюдений в answer не упоминай: человек их не видит. "
        + _ANSWER_LANGUAGE.get(language, _ANSWER_LANGUAGE["en"])
    )
    return "\n\n".join(sections)


def _invoke(tools: Dict[str, Callable[..., Any]], name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    fn = tools.get(name)
    if fn is None:
        return {"ok": False, "error": f"нет инструмента {name}"}
    try:
        out = fn(**(args or {}))
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"исключение инструмента: {exc}"}
    if isinstance(out, dict):
        return out
    return {"ok": True, "text": str(out)}


# --------------------------------------------------------------------------- the model of the loop

def _tool_catalog(tool_names: List[str]) -> str:
    lines: List[str] = []
    specs = tool_specs()
    for spec in specs:
        if spec.get("name") in tool_names:
            lines.append(f"- {spec['name']}: {spec.get('description', '')} "
                         f"args={json.dumps(spec.get('args', {}), ensure_ascii=False)}")
    for name in tool_names:
        if not any(spec.get("name") == name for spec in specs):
            lines.append(f"- {name}")
    return "\n".join(lines)


def _as_step(call: Dict[str, Any]) -> Dict[str, Any]:
    """A call in the form a model was trained to, as a step of the loop. Between its marks everything is text, a list too."""
    wanted = next((spec.get("args") or {} for spec in tool_specs() if spec.get("name") == call["tool"]), {})
    args = dict(call["args"])
    for key, value in args.items():
        if isinstance(wanted.get(key), list) and isinstance(value, str) and value.lstrip().startswith("["):
            try:
                args[key] = json.loads(value)
            except ValueError:
                pass
    return {"tool": call["tool"], "args": args}


def make_ollama_call_model(project: str, user_id: str = "") -> Callable[[str, Dict[str, Any]], Dict[str, Any]]:
    """The real model of the loop: ``call_model(prompt, tools)`` for ``run_thinking_loop``.

    The answer is read as one step, ``{"done":..}`` or ``{"tool":..,"args":..}``. An answer that is no
    JSON is the honest result as text, and the loop ends without inventing a step.
    """
    def call_model(prompt: str, tools: Dict[str, Any]) -> Dict[str, Any]:
        tool_names = list((tools or {}).keys()) or [str(s.get("name", "")) for s in tool_specs()]
        # How to answer and in which language stands last, where a small model still keeps it in mind.
        rest, _, how = prompt.rpartition("\n\n")
        full = "\n\n".join(part for part in (
            rest, "ДОСТУПНЫЕ ИНСТРУМЕНТЫ (только эти имена):\n" + _tool_catalog(tool_names), how) if part)
        try:
            from infra.tool_runtime import ollama_chat  # noqa: WPS433 (lazy: brings the network along)

            raw = str(ollama_chat([{"role": "user", "content": full}]) or "")
        except Exception:  # noqa: BLE001 (the network or the model is down: the loop stops honestly)
            return {"done": True, "answer": ""}
        decision = main_parsing_runtime.parse_model_json(raw, whole=True) or {}
        if any(key in decision for key in ("done", "tool", "answer", "hand_over")):
            return decision
        calls = main_parsing_runtime.native_calls(raw)
        if calls:  # the form of a call the model was trained to
            return _as_step(calls[0])
        if decision or raw.lstrip().startswith(("{", "```")) or "<tool_call>" in raw or "<function=" in raw:
            return {"broken": True}  # the step broke off in the middle: a person does not see it
        return {"done": True, "answer": raw.strip()}

    return call_model


def talk_before(project: str, session_id: str, user_id: str, context_path: str, task: str) -> str:
    """The last turns of this talk, short: «and now the rest» means nothing without them."""
    import context_runtime  # noqa: WPS433
    import foundation_runtime  # noqa: WPS433

    turns = context_runtime.talk_so_far(
        foundation_runtime.get_last_episodes(project, session_id, user_id, context_path), task)
    turns = turns[-2 * _TURNS:]
    return "\n".join(f"{'человек' if turn['role'] == 'user' else 'ты'}: {turn['content'][:_TURN if left <= _TURNS else _EARLIER]}"
                     for left, turn in zip(range(len(turns), 0, -1), turns))


def _never_ran(project: str, args: Dict[str, Any], said: str) -> bool:
    """Whether this is a new program that the model only wrote down."""
    import workshop_tool_runtime  # noqa: WPS433

    return isinstance(args, dict) and bool(workshop_tool_runtime.untried(project, [{"name": "write_file", "args": args}], said))


def _answered(steps: List[Dict[str, Any]]) -> str:
    """The words for the person, when the last look has them already: there is nothing left to think about."""
    return str(steps[-1]["observation"].get("answer") or "") if steps else ""


def run_thinking_loop(
    task: str,
    *,
    project: str,
    user_id: str,
    tools: Dict[str, Callable[..., Any]],
    call_model: Callable[[str, Dict[str, Any]], Dict[str, Any]],
    emit: Optional[Callable[[str], None]] = None,
    max_steps: int = 4,
    recall: Optional[Callable[[str, str, str], str]] = None,
    record_lesson_fn: Optional[Callable[..., Any]] = None,
    propose_card_fn: Optional[Callable[..., Any]] = None,
    language: str = "ru",
    before: str = "",
    first: str = "",
    first_args: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Memory, then as often as needed a tool, a look and a correction, then the result.

    The model thinks and chooses the step; the code carries it out, returns the result and guards
    the limits. ``first`` is a look the message itself already asks for: it is taken before the model
    thinks and is none of its steps.
    """
    tools = tools or {}
    progress: List[str] = []
    steps: List[Dict[str, Any]] = []

    def emit_line(line: str) -> None:
        progress.append(line)
        if emit is not None:
            emit(line)

    # The memory before the plan: once, before the first call of the model.
    memory_text = recall(project, user_id, task) if recall is not None else _default_recall(project, user_id, task)

    emit_line("думаю…")

    history: List[Dict[str, Any]] = []
    answer = ""
    finished = False
    cannot = False
    repeatable = False
    needs_approval = False
    told = False

    if first in tools:
        observation = _invoke(tools, first, first_args or {})
        steps.append({"tool": first, "args": first_args or {}, "ok": bool(observation.get("ok")), "observation": observation})
        history.append({"tool": first, **observation})

    limit = max(int(max_steps), 0)
    tool_steps = 0
    while tool_steps < limit and not _answered(steps):
        may_leave = not first and not needs_approval and not any(step["observation"].get("owner_only") for step in steps)
        prompt = _build_prompt(task, memory_text, history, language, before, may_leave=may_leave)
        decision = call_model(prompt, tools)
        decision = decision if isinstance(decision, dict) else {}

        if decision.get("done"):
            if not told and _invented_deed(str(decision.get("answer") or ""), steps):
                told = True
                history.append({"ok": False, "error": _NOTHING_WAS_DONE})
                tool_steps += 1
                continue
            finished = True
            answer = str(decision.get("answer") or "")
            cannot = bool(decision.get("cannot"))
            repeatable = bool(decision.get("repeatable"))
            break

        if decision.get("hand_over") and may_leave:
            break

        if decision.get("broken"):
            history.append({"ok": False, "error": _BROKEN_STEP})
            tool_steps += 1
            continue

        tool_name = decision.get("tool")
        if not tool_name:
            answer = str(decision.get("answer") or "")
            break

        args = decision.get("args") or {}
        if steps and (steps[-1]["tool"], steps[-1]["args"]) == (str(tool_name), args):
            history.append({"tool": str(tool_name), "ok": False, "error": _SEEN_ALREADY})
            tool_steps += 1
            continue

        if tool_name == "propose_change" and not first and not needs_approval and _never_ran(project, args, f"{before}\n{task}"):
            break  # the ordinary talk has a workshop, where a new program is made and tried

        emit_line(f"пробую {tool_name}…")
        observation = _invoke(tools, str(tool_name), args)
        ok = bool(observation.get("ok"))
        if observation.get("needs_approval"):
            needs_approval = True
        steps.append({"tool": str(tool_name), "args": args, "ok": ok,
                      "observation": observation})
        history.append({"tool": str(tool_name), **observation})
        tool_steps += 1
        emit_line("вышло ok" if ok else "не вышло, поправляю")

    # The steps are used up, yet the answer often lies in what was seen: let the model say it.
    if _answered(steps):
        finished, answer = True, _answered(steps)
    elif tool_steps and tool_steps >= limit and not needs_approval:
        decision = call_model(_build_prompt(task, memory_text, history, language, before) + "\n\n" + _LAST_WORD, tools)
        decision = decision if isinstance(decision, dict) else {}
        if decision.get("done") and str(decision.get("answer") or "").strip() and not decision.get("unknown"):
            finished = True
            answer = str(decision["answer"])
            cannot = bool(decision.get("cannot"))
            repeatable = bool(decision.get("repeatable"))

    if _invented_deed(answer, steps):
        import chat_honesty_runtime as honesty  # noqa: WPS433

        answer, repeatable = honesty.without_claimed_deed(answer, language), False

    result: Dict[str, Any] = {
        "answer": answer,
        "steps": steps,
        "finished": finished,
        "progress": progress,
        "needs_approval": needs_approval,
    }

    # Only an approach that worked and can be repeated leaves a lesson: the answer to a single
    # question or an honest "not possible", kept as a rule, would get in the way later. What a
    # private tool has seen (mail, an open window, the names in the home folder) is written down nowhere,
    # and what stands in a manual is in its book already.
    private_tools = {"what_takes_space", "propose_trash", "look_at_window", "read_the_manual"} | {name for name, tool in _plugin_tools().items() if tool["private"]}
    read_private = any(step["tool"] in private_tools for step in steps)
    if finished and repeatable and not cannot and not read_private:
        detection = {"error_class": "thinking_loop", "what_i_did": task,
                     "how_to_act": answer, "example": answer}
        try:
            if record_lesson_fn is not None:
                record_lesson_fn(project, user_id, detection, quote=answer)
            else:
                import correction_lesson_runtime as cl  # noqa: WPS433

                cl.record_lesson(project, user_id, detection, quote=answer)
        except Exception:  # noqa: BLE001
            pass

        # It is also the draft of a Mesh card, without anything personal.
        card = _draft_card(project, steps, answer)
        try:
            if propose_card_fn is not None:
                propose_card_fn(project, card)
            else:
                import mesh_card_runtime as mc  # noqa: WPS433

                mc.propose_card(project, card)
        except Exception:  # noqa: BLE001
            pass

    return result
