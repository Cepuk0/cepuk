"""Begins a program inside the closed Python: its folder is the current one, and an error names only the program's own lines."""

import builtins
import difflib
import inspect
import os
import sys
import traceback

os.chdir("/work")
os.environ.update(HOME="/work", TMPDIR="/tmp")
sys.path.insert(0, "/more")
sys.path.insert(0, "/work")
sys.argv = [sys.argv[1]]
with open(sys.argv[0], encoding="utf-8") as file:
    text = file.read()
_input = builtins.input


def _asked(*words):
    """Tells that it was asked in vain, also where the program itself passes over it."""
    try:
        return _input(*words)
    except EOFError:
        print("EOFError: EOF when reading a line", file=sys.stderr)
        raise


def _really_has(error):
    """What a thing can do, for a program that took a name of it for granted."""
    thing = error.obj
    if thing is None or error.name is None:
        return ""
    kind, told = thing if isinstance(thing, type) else type(thing), []
    names = [name for name in dir(thing) if not name.startswith("_") and name != error.name]
    for name in sorted(names, key=lambda name: -difflib.SequenceMatcher(None, name, error.name).ratio()):  # the nearest first
        try:
            can = callable(getattr(kind, name, None))
            told.append(name + (str(inspect.signature(getattr(thing, name))).replace("(self, ", "(") if can else ""))
        except (AttributeError, TypeError, ValueError):
            told.append(name + "()")
    return f"What {kind.__name__} really has: " + ", ".join(told)[:900] if told else ""


builtins.input = _asked
try:
    exec(compile(text, sys.argv[0], "exec"), {"__name__": "__main__", "__file__": sys.argv[0]})
except SystemExit:
    raise
except BaseException as error:
    sys.stdout.flush()
    traceback.print_exception(type(error), error, error.__traceback__.tb_next, limit=-6)
    if isinstance(error, AttributeError):
        print(_really_has(error), file=sys.stderr)
    sys.exit(1)
