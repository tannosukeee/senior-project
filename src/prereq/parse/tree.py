"""Parse a normalized prerequisite clause into an AND/OR tree.

Precedence, lowest to highest (observed in the CSC/MATH catalog, see ADR 0002):
  1. ";"                       top-level groups, joined by the conjunction after the semicolon
  2. "one of the following:"   always an OR list
  3. comma lists               Oxford-comma style: the word before the last item decides AND/OR
  4. " and "
  5. " or "                    binds TIGHTER than "and" (opposite of boolean precedence)

Leaves: COURSE, CONSENT, STANDING, PLACEMENT, GE, OTHER.
OTHER is the safety net: anything not recognised. A tree that contains OTHER is
"partial", and the evaluator treats OTHER as unknown instead of guessing.

Tree shape (plain JSON so the web page can use it directly):
  {"op": "AND"|"OR", "args": [...]}
  {"leaf": "COURSE", "code": "CSC 2001"}
  {"leaf": "STANDING", "level": "junior"}
  {"leaf": "CONSENT"} / {"leaf": "PLACEMENT"} / {"leaf": "GE", "text": ...} / {"leaf": "OTHER", "text": ...}
"""

import re

from prereq.parse.normalize import normalize

GRADE_RE = re.compile(r",?\s*with (?:a )?grades? of [A-D][+-]?\s*-?\s*or better", re.I)
CATALOG_NOTE_RE = re.compile(r"\s*\([^()]*catalogs?\)", re.I)
CODE_RE = re.compile(r"^((?:[A-Z]{2,4}/)*[A-Z]{2,4}) (\d{3,4}[A-Z]?)$")
LEVELS = ["freshman", "sophomore", "junior", "senior", "graduate"]


def strip_modifiers(s):
    """Remove grade requirements and old-catalog notes. Returns (text, removed)."""
    removed = [m.group(0).strip(" ,") for m in GRADE_RE.finditer(s)]
    removed += [m.group(0).strip() for m in CATALOG_NOTE_RE.finditer(s)]
    s = GRADE_RE.sub("", s)
    s = CATALOG_NOTE_RE.sub("", s)
    return normalize(s), removed


def split_top(s, sep):
    """Split on `sep` but not inside parentheses."""
    parts, depth, cur, i = [], 0, "", 0
    while i < len(s):
        ch = s[i]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if depth == 0 and s.startswith(sep, i):
            parts.append(cur)
            cur = ""
            i += len(sep)
            continue
        cur += ch
        i += 1
    parts.append(cur)
    return [p.strip() for p in parts]


def strip_conj(s):
    """'and X' -> ('AND', 'X'); 'or X' -> ('OR', 'X'); 'X' -> (None, 'X')."""
    m = re.match(r"^(and|or)\s+(.*)$", s, re.I | re.S)
    if m:
        return m.group(1).upper(), m.group(2).strip()
    return None, s


def make(op, args):
    args = [a for a in args if a is not None]
    flat = []
    for a in args:  # AND(AND(x,y),z) -> AND(x,y,z)
        if a.get("op") == op:
            flat.extend(a["args"])
        else:
            flat.append(a)
    return flat[0] if len(flat) == 1 else {"op": op, "args": flat}


def leaf(text, resolve):
    t = text.strip().strip(".").strip()
    t = re.sub(r"^(?:completion of|admission into)\s+", lambda m: m.group(0), t, flags=re.I)
    m = CODE_RE.match(t)
    if m:
        return {"leaf": "COURSE", "code": resolve(m.group(1).split("/"), m.group(2))}
    low = t.lower()
    if low.startswith("consent of"):
        return {"leaf": "CONSENT", "text": t}
    m = re.match(r"^(freshman|sophomore|junior|senior|graduate) standing", low)
    if m:
        return {"leaf": "STANDING", "level": m.group(1), "text": t}
    if "placement" in low:
        return {"leaf": "PLACEMENT", "text": t}
    if "ge area" in low:
        return {"leaf": "GE", "text": t}
    return {"leaf": "OTHER", "text": t}


def parse_or(s, resolve):  # level 5
    return make("OR", [leaf(p, resolve) for p in split_top(s, " or ")])


def parse_and(s, resolve):  # level 4
    return make("AND", [parse_or(p, resolve) for p in split_top(s, " and ")])


def parse_list(s, resolve):  # level 3: comma list
    items = split_top(s, ",")
    if len(items) == 1:
        return parse_and(s, resolve)
    # Strip the conjunction from EVERY item: "A, B, or C, or consent" has two.
    ops = []
    for k, it in enumerate(items):
        op, items[k] = strip_conj(it)
        if op:
            ops.append(op)
    op = ops[-1] if ops else "OR"
    return make(op, [parse_and(i, resolve) for i in items if i])


CHAIN_RE = re.compile(r",?\s+(and|or)\s+(?=one of the following:)", re.I)


def parse_segment(s, resolve):  # level 2: "one of the following:"
    # Two lists in one group: "One of the following: A, B, or C, and one of the following: D or E"
    pieces = CHAIN_RE.split(s)
    if len(pieces) > 1:
        args = [parse_segment(pieces[0], resolve)]
        ops = []
        for i in range(1, len(pieces), 2):
            ops.append(pieces[i].upper())
            args.append(parse_segment(pieces[i + 1], resolve))
        return make("OR" if ops[-1] == "OR" else "AND", args)
    m = re.search(r"one of the following:\s*", s, re.I)
    if not m:
        return parse_list(s, resolve)
    before, after = s[: m.start()].strip().rstrip(","), s[m.end() :]
    choice = make("OR", [parse_and(i, resolve) for i in [strip_conj(x)[1] for x in split_top(after, ",")] if i])
    if not before:
        return choice
    before = re.sub(r"[,\s]*\b(and|or)$", "", before, flags=re.I).strip()
    joiner = "OR" if re.search(r"\bor\s*$", s[: m.start()], re.I) else "AND"
    return make(joiner, [parse_list(before, resolve), choice])


def parse(text, resolve):
    """Full parse. Returns (tree, status) where status is 'ok' or 'partial'."""
    s, _ = strip_modifiers(text)
    s = s.rstrip(".").strip()
    groups = split_top(s, ";")
    ops, args = [], []
    for g in groups:
        op, g = strip_conj(g)
        if op:
            ops.append(op)
        if g:
            args.append(parse_segment(g, resolve))
    top = "OR" if ops and ops[-1] == "OR" else "AND"
    tree = make(top, args)
    status = "partial" if has_other(tree) else "ok"
    return tree, status


def has_other(t):
    if "leaf" in t:
        return t["leaf"] == "OTHER"
    return any(has_other(a) for a in t["args"])
