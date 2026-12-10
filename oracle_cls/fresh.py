"""FRESH-PROBE: classification items from post-cutoff Java bug-fix commits, built like the package's GitBug-Java rows.

The Zenodo package ships the GitBug-Java inputs (`inputs_gitbug_java.csv`) and the classes they came from
(`gitbug_classes/<owner-repo-commit>/*.java`), but not the extraction script. The rules below were read off those two
(FRESH-PROBE-PREP, 2026-11-14; agreement measured by `scripts/fresh_probe.py fidelity`, see docs/fresh_probe.md):

  cut        the CUT file after its package line (licence headers dropped), with every Javadoc comment (/** ... */)
             removed (the text only: indentation and line break stay) and the non-wildcard imports removed, leading
             whitespace stripped. Other comments (// and /* */) stay. [The package keeps a different number of blank
             lines in the file header; from the first type declaration on, the text is the same.]
  mut        the method of the CUT called LAST in (test prefix body + assertion); for overloads the FIRST declared one;
             from the start of its declaration line (annotation-only lines dropped) to its closing brace, taken from
             `cut` (so without its Javadoc).
  docstring  that method's Javadoc as in the source ("/**" ... "*/"; annotation-only and // lines may sit between),
             or "" if it has none (the paper's filter then drops the record, oracle_cls.data.passes_filter).
  tp / assertion
             one record per single-line assertion statement (`assert...(...);`, custom assert* helpers included) of
             EVERY method of `<CUT>Test` (the package also uses helper methods): tp = the declaration line(s)
             (annotation-only lines dropped) + every non-blank body line before the assertion that holds no `assert...(`
             call + the text before `assert` on the assertion line (its indentation, or e.g. "Assert."), then
             "\\n\\n}"; assertion = the statement from `assert...(` to the end of the line. Purely line-based, as in
             the package: a multi-line assertion is dropped from later prefixes and gets no record of its own.
  package_name / test_class
             the CUT's package and the test class's simple name.

Agreement on the package's own GitBug-Java data: 99.5% of its records reproduced; on matched records mut and
docstring 98.5% identical, cut 100% identical from the first type declaration on.

Pure functions, no I/O beyond what the caller passes in.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass

ASSERT_RE = re.compile(r"\bassert\w*\s*\(")
NON_METHOD_WORDS = {"if", "for", "while", "switch", "catch", "synchronized", "return", "new", "else", "try", "do",
                    "throw", "case", "assert", "super", "this"}
TYPE_KW = re.compile(r"\b(class|interface|enum|record)\s+(\w+)")


# ----------------------------------------------------------------------------- lexical masking
def _spans(src: str) -> list[tuple[str, int, int]]:
    """Lexical spans: ("comment", a, b) for // and /* */ comments, ("literal", a, b) for the inside of string, char
    and text-block literals."""
    spans = []
    i, n = 0, len(src)
    while i < n:
        c = src[i]
        if src.startswith("//", i):
            j = src.find("\n", i)
            j = n if j < 0 else j
            spans.append(("comment", i, j))
            i = j
        elif src.startswith("/*", i):
            j = src.find("*/", i + 2)
            j = n if j < 0 else j + 2
            spans.append(("comment", i, j))
            i = j
        elif src.startswith('"""', i):
            j = src.find('"""', i + 3)
            while j > 0 and src[j - 1] == "\\":
                j = src.find('"""', j + 1)
            j = n if j < 0 else j + 3
            spans.append(("literal", i + 3, j - 3))
            i = j
        elif c in "\"'":
            j = i + 1
            while j < n and src[j] != c and src[j] != "\n":
                j += 2 if src[j] == "\\" else 1
            spans.append(("literal", i + 1, j))
            i = j + 1
        else:
            i += 1
    return spans


def mask(src: str) -> str:
    """Same-length copy of `src` with comments and string / char / text-block contents blanked (newlines kept), so
    braces, parentheses and keywords can be found by position without being fooled by literals or comments."""
    out = list(src)
    for _, a, b in _spans(src):
        for k in range(a, min(b, len(src))):
            if out[k] != "\n":
                out[k] = " "
    return "".join(out)


def code_only(src: str) -> str:
    """Code with every comment removed and whitespace collapsed (literal contents kept): two method versions that
    differ only in comments or layout give the same string."""
    parts, last = [], 0
    for kind, a, b in _spans(src):
        if kind == "comment":
            parts.append(src[last:a])
            parts.append(" ")
            last = b
    parts.append(src[last:])
    return " ".join("".join(parts).split())


def match_brace(m: str, open_idx: int) -> int:
    """Index of the brace closing m[open_idx] in masked text m (or len(m)-1 if unbalanced)."""
    depth = 0
    for k in range(open_idx, len(m)):
        if m[k] == "{":
            depth += 1
        elif m[k] == "}":
            depth -= 1
            if depth == 0:
                return k
    return len(m) - 1


def line_start(s: str, i: int) -> int:
    return s.rfind("\n", 0, i) + 1


# ----------------------------------------------------------------------------- cut


def strip_javadoc(src: str) -> str:
    """Remove every /** ... */ comment that is a comment (not inside a string literal); keep everything else."""
    m = mask(src)
    out, last = [], 0
    for jd in re.finditer(r"/\*\*", src):
        a = jd.start()
        if a < last or m[a] != " ":  # inside a removed comment already, or code (masked comments are blank)
            continue
        if src.startswith("/**/", a):
            continue
        b = src.find("*/", a + 3)
        if b < 0:
            break
        out.append(src[last:a])
        last = b + 2
    out.append(src[last:])
    return "".join(out)


HEADER_RE = re.compile(r"^[ \t]*(package\s+[\w.]+\s*;|import\s+(static\s+)?[\w.]+\s*;)[ \t]*$", re.M)


def normalise_cut(src: str) -> str:
    """Package `cut` rule: everything up to and including the package line dropped (licence headers), Javadoc
    removed, non-wildcard imports removed, leading whitespace stripped."""
    s = src.replace("\r\n", "\n")
    pm = re.search(r"^[ \t]*package\s+[\w.]+\s*;[ \t]*$", mask(s), re.M)
    if pm:
        s = s[pm.end():]
    s = strip_javadoc(s)
    s = HEADER_RE.sub("", s)
    return s.lstrip()


def package_of(src: str) -> str:
    m = re.search(r"^\s*package\s+([\w.]+)\s*;", mask(src), re.M)
    return m.group(1) if m else ""


# ----------------------------------------------------------------------------- members
@dataclass
class Member:
    name: str
    decl_start: int       # start of the first non-annotation declaration line
    open_brace: int
    end: int              # index of the closing brace
    header: str           # masked header text (modifiers ... parameters ... throws)
    nparams: int


def _top_type(m: str, name: str | None) -> tuple[int, int] | None:
    for t in TYPE_KW.finditer(m):
        if name is None or t.group(2) == name:
            ob = m.find("{", t.end())
            if ob < 0:
                return None
            return ob, match_brace(m, ob)
    return None


def _nparams(params: str) -> int:
    p = params.strip()
    if not p:
        return 0
    depth, n = 0, 1
    for ch in p:
        if ch in "<([":
            depth += 1
        elif ch in ">)]":
            depth -= 1
        elif ch == "," and depth == 0:
            n += 1
    return n


def members(src: str, type_name: str | None = None, nested: bool = False) -> list[Member]:
    """Methods and constructors declared directly in the body of type `type_name` (first type if None); with
    nested=True also those of nested types (e.g. JUnit 5 @Nested test classes)."""
    m = mask(src)
    span = _top_type(m, type_name)
    if span is None:
        return []
    return _members_in(src, m, span[0], span[1], nested)


def _members_in(src: str, m: str, ob: int, cb: int, nested: bool) -> list[Member]:
    out: list[Member] = []
    k = ob + 1
    seg_start = k
    while k < cb:
        ch = m[k]
        if ch in ";":
            seg_start = k + 1
        elif ch == "}":
            seg_start = k + 1
        elif ch == "{":
            end = match_brace(m, k)
            header = m[seg_start:k]
            if TYPE_KW.search(header) and "(" not in header.split("class")[0][-1:]:
                if nested:
                    out += _members_in(src, m, k, end, nested)
            else:
                hm = re.search(r"\b(\w+)\s*\(((?:[^()]|\([^()]*\))*)\)\s*(throws\s+[\w.,\s<>]+)?\s*$", header, re.S)
                pre = header[: hm.start()] if hm else ""
                if hm and hm.group(1) not in NON_METHOD_WORDS and "=" not in pre and "->" not in header:
                    # first declaration line: skip leading blank / annotation-only lines
                    pos = seg_start + (len(header) - len(header.lstrip()))
                    while True:
                        ls = line_start(src, pos)
                        le = src.find("\n", pos)
                        le = len(src) if le < 0 else le
                        line_m = m[ls:le].strip()
                        if line_m.startswith("@") and not re.search(r"\b" + re.escape(hm.group(1)) + r"\s*\(", line_m) \
                                and _annotation_only(line_m) and le < k:
                            pos = le + 1
                            while pos < k and m[pos] in " \t\n":
                                pos += 1
                            continue
                        break
                    out.append(Member(hm.group(1), line_start(src, pos), k, end, header, _nparams(hm.group(2))))
            seg_start = end + 1
            k = end
        k += 1
    return out


def _annotation_only(line: str) -> bool:
    """True if the masked line consists only of annotations (e.g. `@Test`, `@Timeout(5)`, `@Test @Disabled`)."""
    s = re.sub(r"@[\w.]+(\s*\((?:[^()]|\([^()]*\))*\))?", "", line)
    return s.strip() == ""


def javadoc_before(src: str, mem: Member) -> str:
    """The /** ... */ directly before the member's declaration (annotation-only lines, // comment lines and
    whitespace may sit between, as in the package's rows)."""
    head = src[:mem.decl_start]
    j = len(head.rstrip())
    # walk back over annotation-only and // lines (comments are not annotations, so the source text can be used)
    while True:
        ls = head.rfind("\n", 0, j) + 1
        line = head[ls:j].strip()
        if (line.startswith("@") and _annotation_only(line)) or line.startswith("//"):
            j = len(head[:ls].rstrip())
            continue
        break
    end = j - 2
    if end < 0 or head[end:j] != "*/":
        return ""
    start = src.rfind("/**", 0, end)
    if start < 0 or src[start:end].count("/*") != 1:
        return ""
    return src[start:end + 2]


# ----------------------------------------------------------------------------- test rows
@dataclass
class Row:
    cut: str
    docstring: str
    mut: str
    tp: str
    assertion: str
    package_name: str
    test_class: str
    test_method: str
    mut_name: str
    assert_index: int     # 0-based index of the assertion inside its test method

    def as_dict(self) -> dict:
        return asdict(self)


def _assertion_on_line(line: str, mline: str) -> tuple[int, str] | None:
    """(column, statement) if the line holds one complete single-line assertion statement."""
    a = ASSERT_RE.search(mline)
    if not a:
        return None
    rest_m = mline[a.start():].rstrip()
    if not rest_m.endswith(";"):
        return None
    depth = 0
    for ch in rest_m:
        depth += ch == "("
        depth -= ch == ")"
    if depth != 0:
        return None
    return a.start(), line[a.start():].strip()


TEST_ANNOTATIONS = ("Test", "ParameterizedTest", "RepeatedTest", "TestFactory", "TestTemplate")


def is_test_method(test_src: str, mem: Member) -> bool:
    m = mask(test_src)
    before = m[max(0, mem.decl_start - 400): mem.decl_start]
    annos = re.findall(r"@(\w+)", before.split(";")[-1].split("}")[-1]) + \
        re.findall(r"@(\w+)", m[mem.decl_start:mem.open_brace])
    return any(a in TEST_ANNOTATIONS for a in annos)


def test_methods(test_src: str, test_class: str, only_annotated: bool = False) -> list[tuple[Member, str]]:
    """(member, method text) of every method of the test class (the package also uses helper methods that hold
    assertions); only_annotated=True keeps JUnit test methods only."""
    out = []
    for mem in members(test_src, test_class, nested=True):
        if only_annotated and not is_test_method(test_src, mem):
            continue
        out.append((mem, test_src[mem.decl_start: mem.end + 1]))
    return out


def cut_calls(text: str, names: set[str]) -> list[str]:
    mt = mask(text)
    return [c.group(1) for c in re.finditer(r"\b(\w+)\s*\(", mt) if c.group(1) in names]


def pick_member(cands: list[Member], call_text: str, name: str, rule: str = "first") -> Member:
    """Overloads: rule "first" = the first declared (the package's choice in most overload cases, see
    docs/fresh_probe.md); rule "arity" = the one whose parameter count equals the argument count of the last call."""
    if len(cands) == 1 or rule == "first":
        return cands[0]
    mt = mask(call_text)
    calls = list(re.finditer(r"\b" + re.escape(name) + r"\s*\(", mt))
    if calls:
        k = calls[-1].end() - 1
        depth, args, j = 0, 0, k
        inner = ""
        while j < len(mt):
            ch = mt[j]
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    break
            if depth >= 1 and j > k:
                inner += ch
            j += 1
        nargs = _nparams(inner) if inner.strip() else 0
        for c in cands:
            if c.nparams == nargs:
                return c
    return cands[0]


def extract_rows(cut_src: str, test_src: str, cut_class: str, test_class: str) -> list[Row]:
    """Package-style rows for one (CUT file, test file)."""
    cut_src = cut_src.replace("\r\n", "\n")
    test_src = test_src.replace("\r\n", "\n")
    cut = normalise_cut(cut_src)
    cut_members = members(cut, cut_class)
    src_members = members(cut_src, cut_class)
    by_name: dict[str, list[tuple[Member, Member | None]]] = {}
    for i, mm in enumerate(cut_members):
        sm = src_members[i] if i < len(src_members) and src_members[i].name == mm.name else None
        by_name.setdefault(mm.name, []).append((mm, sm))
    names = set(by_name)
    pkg = package_of(cut_src)
    rows: list[Row] = []
    for mem, text in test_methods(test_src, test_class):
        mtext = mask(text)
        rel_open = mem.open_brace - mem.decl_start
        nl = text.find("\n", rel_open)
        header_lines = text[: nl if nl >= 0 else len(text)].split("\n")
        body = text[nl + 1:] if nl >= 0 else ""
        body_m = mtext[nl + 1:] if nl >= 0 else ""
        blines, bmlines = body.split("\n"), body_m.split("\n")
        if blines and blines[-1].strip() == "}":  # closing brace line of the method
            blines, bmlines = blines[:-1], bmlines[:-1]
        kept: list[str] = []
        k_assert = 0
        for line, mline in zip(blines, bmlines):
            if not line.strip():
                continue
            if not ASSERT_RE.search(mline):
                kept.append(line)
                continue
            hit = _assertion_on_line(line, mline)
            if hit is None:  # an assertion that spans lines: dropped from later prefixes, no record of its own
                k_assert += 1
                continue
            col, stmt = hit
            tp = "\n".join(header_lines + kept + [line[:col]]) + "\n\n}"
            body_text = "\n".join(kept + [line[:col]]) + "\n" + stmt
            calls = cut_calls(body_text, names)
            if calls:
                name = calls[-1]
                mm, sm = pick_member([c[0] for c in by_name[name]], body_text, name), None
                for c in by_name[name]:
                    if c[0] is mm:
                        sm = c[1]
                mut = cut[mm.decl_start: mm.end + 1]
                doc = javadoc_before(cut_src, sm) if sm is not None else ""
                rows.append(Row(cut, doc, mut, tp, stmt, pkg, test_class, mem.name, name, k_assert))
            k_assert += 1
    return rows


def ws(s: str) -> str:
    return " ".join(s.split())


def cut_from_type(cut: str) -> str:
    """The cut from its first type declaration on (the part the package reproduces exactly)."""
    m = mask(cut)
    t = TYPE_KW.search(m)
    return cut[line_start(cut, t.start()):] if t else cut


def sha(*parts: str) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(p.encode())
        h.update(b"\x00")
    return h.hexdigest()
