"""What makes a run configuration and a sample sheet acceptable.

The rules live here rather than in the route that happens to receive them:
they are statements about a run, not about an HTTP request, and they are
written against plain values so they can be checked without one. What comes
back is a list of reasons, in the order they were found; whether those become
a list under the form, a toast, or a line on a terminal is the view's choice.
"""

from __future__ import annotations

import os
import re
from collections import Counter

from . import remote
from .params import holds, parse_number, required_trigger
from .samples import Unreadable, files_under, holds_data

# fullmatch, never match: ``$`` also matches before a trailing newline, and
# an identifier is a folder name.
EXP_ID_RE    = re.compile(r'[A-Za-z0-9_\-]+')
EXP_ID_LEN   = (3, 64)


def is_exp_id(value) -> bool:
    """Whether ``value`` could name a run — the one answer to it.

    Asked of what the form submits and of what a record on disk claims, since
    an identifier becomes a path inside the output folder either way.
    """
    return (isinstance(value, str) and EXP_ID_RE.fullmatch(value) is not None
            and EXP_ID_LEN[0] <= len(value) <= EXP_ID_LEN[1])


def validate_configuration(pipe: dict, exp_id: str, values: dict,
                           fields: list[dict]) -> list[str]:
    """Check a submitted run configuration.

    ``fields`` are only what this configuration still uses: a threshold
    belonging to a skipped step is not worth an error message.

    The databases are not judged here. They are not part of what was
    submitted — timon finds them — and a missing one is not a mistake in the
    form: the configuration is saved, and the run waits for the install
    (``Experiment.is_ready``).
    """
    errors: list[str] = []

    if not exp_id:
        errors.append("run identifier is required")
    elif not EXP_ID_RE.fullmatch(exp_id):
        errors.append("run identifier: only letters, digits, hyphens and underscores allowed")
    elif len(exp_id) > 64 or len(exp_id) < 3:
        errors.append("run identifier: min 3 char & max 64 char allowed")

    if not pipe:
        errors.append("no pipeline selected")

    for p in fields:
        errors.extend(_field_errors(p, values))

    # Text and select params the pipeline entry marks as required — always, or
    # only for the options this very form selects (a database read by one
    # screening mode, say).
    labels = {p["id"]: p["label"] for p in fields}
    for p in fields:
        if p["type"] not in ("text", "select"):
            continue
        trigger = required_trigger(p, values)
        if not p.get("required") and not trigger:
            continue
        if str(values.get(p["id"], "")).strip():
            continue
        if not trigger:
            errors.append(f"'{p['label']}' is required")
        else:
            key, val = trigger
            asked = "on" if val is True else repr(val)
            errors.append(f"'{p['label']}' is required when '{labels.get(key, key)}' is {asked}")

    return errors


def _field_errors(p: dict, values: dict) -> list[str]:
    """The one field, against what it was declared to accept."""
    errors: list[str] = []
    value = values.get(p["id"], "")
    raw = "" if value is None else str(value).strip()

    if p["type"] == "number":
        if raw == "":
            # A number declared with no default of its own (None) is one the
            # pipeline leaves unset too, so an empty field is its answer.
            if p.get("default", "") is None and not p.get("required"):
                return []
            return [f"'{p['label']}' is required"]
        val = parse_number(raw)
        if val is None:
            shown = raw if len(raw) <= 24 else raw[:24] + "…"
            return [f"'{p['label']}' must be a plain number (got: {shown!r})"]
        if p.get("step") == 1 and val != int(val):
            errors.append(f"'{p['label']}' must be a whole number (got: {raw!r})")
        # The floor is 0 when a declaration names none (params._normalise);
        # repeated here for a field that reaches validation un-normalised.
        low, high = p.get("min", 0), p.get("max")
        if val < low or (high is not None and val > high):
            errors.append(f"'{p['label']}' must be between {_bound(low)} and {_bound(high)}"
                          if high is not None else f"'{p['label']}' must be ≥ {_bound(low)}")

    # a select's enum is the whole set of accepted values
    if p["type"] == "select" and p.get("options_from") and not p.get("enum"):
        # Looked for in the database and not there: nothing the form could
        # send would be a value the step can run with.
        errors.append(f"'{p['label']}': the installed database offers no value for it")
    elif p["type"] == "select" and raw and raw not in p.get("enum", []):
        allowed = ", ".join(p.get("enum", []))
        errors.append(f"'{p['label']}': {raw!r} is not one of {allowed}")

    return errors


def _bound(value: float) -> str:
    """A declared bound as it was written: 60, not 60.0; 100000, not 1e+05."""
    return f"{int(value):,}".replace(",", "\u202f") if float(value) == int(value) else str(value)


def required_columns(pipe: dict) -> list[str]:
    """Sample-sheet columns every row has to fill.

    All of them unless the pipeline says otherwise — which is what a schema
    requiring the lot wants, and what timon did before any pipeline needed
    less. A pipeline whose own schema marks a column optional declares
    ``required_columns``; insisting on it here would refuse a sheet the
    pipeline would have taken.
    """
    declared = pipe.get("required_columns")
    return list(declared) if declared is not None else list(pipe["columns"])


def column_rule(pipe: dict, column: str) -> dict:
    """What one sample-sheet column accepts; empty where nothing is declared."""
    return (pipe.get("column_rules") or {}).get(column, {})


def validate_samples(rows: list[dict], pipe: dict, values: dict | None = None) -> list[str]:
    """Check a sample sheet, cell by cell and then as a whole, against what
    the pipeline accepts. ``values`` is the configuration it would run
    under, which some of the rules across rows depend on."""
    errors: list[str] = []
    columns = pipe["columns"]
    required = required_columns(pipe)
    # Groups of columns of which a row needs at least one — a schema's "anyOf".
    either = pipe.get("one_of_columns") or []
    paired = pipe.get("paired_columns") or []
    file_column = pipe.get("file_column")

    if not rows:
        return ["sample sheet is empty — add at least one sample"]

    # Every web address in a path column is asked before the rows are
    # walked, and all at once: each may take seconds to answer.
    path_cols = [c for c in columns
                 if column_rule(pipe, c).get("path") or c == file_column]
    answers = remote.probe_all(
        v for row in rows for c in path_cols
        if remote.is_url(v := str(row.get(c, "")).strip()))

    for i, row in enumerate(rows):
        row_label = f"row {i + 1}"

        for col in required:
            if not str(row.get(col, "")).strip():
                errors.append(f"{row_label} · '{col}' is required")

        for group in either:
            if not any(str(row.get(col, "")).strip() for col in group):
                named = " or ".join(f"'{col}'" for col in group)
                errors.append(f"{row_label} · one of {named} is required")

        for group in paired:
            filled = [col for col in group if str(row.get(col, "")).strip()]
            if filled and len(filled) < len(group):
                named = " and ".join(f"'{col}'" for col in group)
                errors.append(f"{row_label} · {named} go together: fill all of them or none")

        for col in columns:
            value = str(row.get(col, "")).strip()
            if not value:
                continue
            rule = column_rule(pipe, col)
            if not rule and col == file_column:
                # Nothing declared for this pipeline: whether it exists is the
                # one thing that can be said without knowing what it takes.
                rule = {"path": "any"}
            errors.extend(f"{row_label} · '{col}': {e}" for e in _cell_errors(value, rule, answers))

    counts = Counter(str(r.get("sample_id", "")).strip() for r in rows)
    for sid, n in counts.items():
        if sid and n > 1:
            errors.append(f"duplicate sample_id: {sid!r}")

    errors.extend(sheet_errors(rows, pipe, values))
    return errors


def sheet_errors(rows: list[dict], pipe: dict, values: dict | None = None) -> list[str]:
    """The pipeline's checks that span rows, which no per-row schema can make.

    Declared as the entry's ``sheet_rules`` and copied from the pipeline's
    own initialisation code at the pinned revision, where they stop the run
    before its first task — after nextflow has pulled the pipeline and
    containers, and with an error the page never sees. Kept apart from the
    cells because they are about the configuration as well as the sheet:
    a rule with ``when`` applies only under the parameters it names, so a
    configuration saved after the sheet is held to them too
    (Experiment.apply_configuration). Read nothing from disk: the cells
    have already been judged, and these are about how the rows sit together.
    """
    errors: list[str] = []
    for rule in pipe.get("sheet_rules") or []:
        if not holds(pipe, rule.get("when"), values):
            continue
        check = _SHEET_CHECKS[rule["rule"]]
        within = rule.get("within")
        if within:
            scopes: dict[str, list[dict]] = {}
            for row in rows:
                scopes.setdefault(_cell(row, within), []).append(row)
            for name, scoped in scopes.items():
                errors.extend(f"{within} {name!r} · {e}" for e in check(rule, scoped))
        else:
            errors.extend(f"sample sheet · {e}" for e in check(rule, rows))
    return errors


def _cell(row: dict, column: str) -> str:
    return str(row.get(column, "")).strip()


def _ids(rows: list[dict]) -> str:
    return ", ".join(_cell(row, "sample_id") or "(no id)" for row in rows)


def _same_file(value: str) -> str:
    """One spelling per file, as nextflow's file() would resolve it."""
    return value if remote.is_url(value) else os.path.normpath(os.path.abspath(value))


def _check_unique(rule: dict, rows: list[dict]) -> list[str]:
    """No value given to two samples, across every column the rule names —
    a read file named once as long reads and again as short reads is still
    one file claimed twice."""
    owners: dict[str, list[dict]] = {}
    shown: dict[str, str] = {}
    for row in rows:
        for column in rule["columns"]:
            value = _cell(row, column)
            if not value:
                continue
            key = _same_file(value) if rule.get("files") else value
            shown.setdefault(key, value)
            if row not in owners.setdefault(key, []):
                owners[key].append(row)
    what = rule.get("what", "value")
    return [f"{what} {shown[key]!r} is given to more than one sample: {_ids(owners_)}"
            for key, owners_ in owners.items() if len(owners_) > 1]


def _check_same(rule: dict, rows: list[dict]) -> list[str]:
    """Every row gives the column the same value, or every row leaves it empty."""
    column = rule["column"]
    given = sorted({_cell(row, column) for row in rows} - {""})
    if not given:
        return []
    if len(given) > 1:
        return [f"has more than one '{column}' ({', '.join(given)}): its samples share one"]
    missing = [row for row in rows if not _cell(row, column)]
    if missing:
        return [f"'{column}' {given[0]!r} is not given on every row of it — missing for "
                f"{_ids(missing)}: its samples share one"]
    return []


def _check_needs(rule: dict, rows: list[dict]) -> list[str]:
    """Where the column is given, at least one of ``any_of`` is too, somewhere."""
    column = rule["column"]
    if not any(_cell(row, column) for row in rows):
        return []
    if any(_cell(row, other) for row in rows for other in rule["any_of"]):
        return []
    named = " or ".join(f"'{c}'" for c in rule["any_of"])
    why = f" — {rule['why']}" if rule.get("why") else ""
    return [f"has '{column}' but no {named}{why}"]


def _kind(rule: dict, rows: list[dict]) -> str | None:
    """The first of the rule's kinds that any of these rows is."""
    for kind in rule["kinds"]:
        if any(all(_cell(row, c) for c in kind.get("filled", []))
               and not any(_cell(row, c) for c in kind.get("empty", []))
               for row in rows):
            return kind["name"]
    return None


def _check_one_kind(rule: dict, rows: list[dict]) -> list[str]:
    """Every unit is of one kind: each row, or with ``per`` each group of rows
    (taken as the first kind any of its rows is). A unit of no kind counts
    against nothing."""
    per = rule.get("per")
    if per:
        units: dict[str, list[dict]] = {}
        for row in rows:
            units.setdefault(_cell(row, per), []).append(row)
    else:
        units = {_cell(row, "sample_id"): [row] for row in rows}
    kinds: dict[str, list[str]] = {}
    for name, unit in units.items():
        kind = _kind(rule, unit)
        if kind:
            kinds.setdefault(kind, []).append(name)
    if len(kinds) < 2:
        return []
    described = "; ".join(f"{kind}: {', '.join(sorted(names))}" for kind, names in kinds.items())
    why = f" — {rule['why']}" if rule.get("why") else ""
    return [f"mixes {' and '.join(kinds)} ({described}){why}"]


_SHEET_CHECKS = {
    "unique":   _check_unique,
    "same":     _check_same,
    "needs":    _check_needs,
    "one_kind": _check_one_kind,
}


# How nf-schema 2.8 reads a cell before judging it: every value goes through
# org.json's JSONObject.stringToValue (Types.inferType), so a group named 45
# reaches the schema as the number 45, and a column whose "type" is only
# "string" turns it away. Mirrored from org.json 20260522, the version that
# nf-schema release bundles: true/false/null in any case; then, for a value
# starting with a digit or "-", a decimal (it holds ".", "e" or "E") parsed
# as Java's BigDecimal or Double would, else an integer with no leading zero.
_JAVA_DECIMAL = re.compile(r"-?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?")
_JAVA_DOUBLE  = re.compile(r"-?((\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?"
                           r"|0[xX]([0-9a-fA-F]+\.?[0-9a-fA-F]*|\.[0-9a-fA-F]+)[pP][+-]?\d+)[fFdD]?")
_JSON_INTEGER = re.compile(r"-?(0|[1-9]\d*)")


def cell_type(value: str) -> str:
    """The JSON type nf-schema gives a sample-sheet cell: "string",
    "integer", "number", "boolean" or "null"."""
    if value.lower() in ("true", "false"):
        return "boolean"
    if value.lower() == "null":
        return "null"
    if value[:1].isdigit() or value[:1] == "-":
        if any(c in value for c in ".eE") or value == "-0":
            if _JAVA_DECIMAL.fullmatch(value) or _JAVA_DOUBLE.fullmatch(value):
                return "number"
        elif _JSON_INTEGER.fullmatch(value):
            return "integer"
    return "string"


_READ_AS = {"integer": "a number", "number": "a number",
            "boolean": "true or false", "null": "no value at all"}


# Nextflow's glob, which file() expands into a list and nf-schema then refuses.
_GLOB_RE = re.compile(r"[*?\[{]")


def _cell_errors(value: str, rule: dict, answers: dict | None = None) -> list[str]:
    """One filled cell against its rule: the reasons it would be turned away.

    Stops at the first, since each check stands on the one before it — a path
    that does not exist has no contents to judge. ``answers`` is what each
    web address said when it was asked (remote.probe_all).
    """
    shown = value if len(value) <= 80 else "…" + value[-79:]
    expected = f" — expected {rule['accepts']}" if rule.get("accepts") else ""
    kind = rule.get("path")

    types = rule.get("type")
    read_as = cell_type(value)
    # A whole number is a number in either of JSON's names for one.
    if types and read_as not in types and not (read_as == "integer" and "number" in types):
        return [f"{shown!r} is read by the pipeline as {_READ_AS[read_as]}, and this "
                f"column takes text{expected}"]

    if kind and remote.is_url(value):
        return _url_errors(value, shown, rule, expected, (answers or {}).get(value))

    if kind and _GLOB_RE.search(value):
        return [f"{shown!r} is a pattern, which the pipeline does not expand{expected}"]
    if kind and "," in value and not os.path.exists(value):
        how = (" — or give the folder that holds them" if kind in ("dir", "any") else
               " — concatenate them into one file first")
        return [f"{shown!r} is a list of paths, and a row takes one{how}"]
    # The wrong kind of path is said before the pattern, which a folder fails
    # too — "is a folder" says what to do about it.
    if kind == "file" and os.path.isdir(value):
        return [f"{shown!r} is a folder{expected}"]
    if kind == "dir" and os.path.isfile(value):
        return [f"{shown!r} is not a folder{expected}"]
    if rule.get("pattern") and not re.search(rule["pattern"], value):
        return [f"{shown!r} is not accepted{expected}"]
    if not kind:
        return []
    if not os.path.exists(value):
        return [f"path not found — {shown!r}"]

    name = re.compile(rule["name"]) if rule.get("name") else None
    if os.path.isdir(value):
        return _folder_errors(value, shown, name, rule.get("nonempty"), expected)
    if name and not name.search(os.path.basename(value)):
        return [f"{shown!r} is not accepted{expected}"]
    if rule.get("nonempty"):
        try:
            if not holds_data(value):
                return [f"{shown!r} is empty"]
        except Unreadable as exc:
            return [f"{shown!r} {exc}"]
    return []


def _folder_errors(folder: str, shown: str, name, nonempty: bool,
                   expected: str) -> list[str]:
    """A folder is as good as the files a pipeline would gather from it."""
    found = False
    for path in files_under(folder, name):
        found = True
        if not nonempty:
            return []
        try:
            if holds_data(path):
                return []
        except Unreadable:
            # One bad chunk among good ones is the pipeline's to report; a
            # folder with nothing else in it is caught below.
            continue
    if not found:
        return [f"{shown!r} holds no file the pipeline would read{expected}"]
    return [f"{shown!r} holds only empty or unreadable files"]


def _url_errors(url: str, shown: str, rule: dict, expected: str,
                answer: tuple | None) -> list[str]:
    """A web address in a path column: nextflow stages it, so it has to answer.

    Judged as a file — a web server lists no folder nextflow could gather
    reads from — by the same pattern and name the pipeline's schema holds
    the string to. A query string is part of the value nf-schema matches,
    so it is left in for the pattern and taken out for the name. Its
    contents are never read: that would be the download the run is for.
    """
    if rule["path"] == "dir":
        return [f"{shown!r} is a web address, and this column takes a folder{expected}"]
    if rule.get("pattern") and not re.search(rule["pattern"], url):
        return [f"{shown!r} is not accepted{expected}"]
    if rule.get("name") and not re.search(rule["name"], remote.basename(url)):
        return [f"{shown!r} is not accepted{expected}"]
    reason, size = answer if answer else remote.probe(url)
    if reason:
        return [f"{shown!r} {reason}"]
    if rule.get("nonempty") and size == 0:
        return [f"{shown!r} is empty"]
    return []
