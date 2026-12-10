"""FRESH-PROBE-EXEC: pure helpers of the execution check of the fresh probe (rules: docs/fresh_exec_rules.md).

Builds the source texts that are compiled and run inside the network-less container, classifies the runner's
per-invocation results and applies the pre-registered keep rule K1-K5. No I/O, no subprocess: the orchestration lives in
scripts/fresh_exec.py, the container side in scripts/fresh_exec/.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from . import fresh as F

TP_SUFFIX = "\n\n}"
TEST_ANNOTATIONS = {"Test", "ParameterizedTest", "RepeatedTest", "TestFactory", "TestTemplate"}
IMPORT_RE = re.compile(r"^[ \t]*import\s+(static\s+)?[\w.]+(\.\*)?\s*;[ \t]*$", re.M)
PACKAGE_RE = re.compile(r"^[ \t]*package\s+[\w.]+\s*;[ \t]*$", re.M)


def lf(s: str) -> str:
    return s.replace("\r\n", "\n")


# ----------------------------------------------------------------------------- record test (REC)
def record_method(tp: str, assertion: str) -> str:
    """The record as one method: tp without its "\\n\\n}" suffix + the assertion + "\\n}" (what the model is shown)."""
    if not tp.endswith(TP_SUFFIX):
        raise ValueError("tp does not end with the package suffix")
    return tp[: -len(TP_SUFFIX)] + assertion + "\n}"


def find_members(src: str, test_class: str, name: str) -> list[F.Member]:
    return [m for m in F.members(src, test_class, nested=True) if m.name == name]


def splice_record(test_src: str, test_class: str, method: str, tp: str, assertion: str) -> dict:
    """Replace the record's method (first non-annotation declaration line .. closing brace) by the record text.
    Returns the new source and 1-based line numbers: method start, assertion line, method end."""
    src = lf(test_src)
    ms = find_members(src, test_class, method)
    if len(ms) != 1:
        raise ValueError(f"record method {method} found {len(ms)} times")
    m = ms[0]
    first_line = tp.split("\n", 1)[0]
    if not src[m.decl_start:].startswith(first_line):
        raise ValueError("record declaration line differs from the test file")
    rec = record_method(tp, assertion)
    start = src[: m.decl_start].count("\n") + 1
    return dict(src=src[: m.decl_start] + rec + src[m.end + 1:], start_line=start,
                assert_line=start + tp[: -len(TP_SUFFIX)].count("\n"), end_line=start + rec.count("\n"))


def method_lines(test_src: str, test_class: str, method: str) -> tuple[int, int]:
    src = lf(test_src)
    m = find_members(src, test_class, method)[0]
    start = src[: m.decl_start].count("\n") + 1
    return start, start + src[m.decl_start: m.end + 1].count("\n")


def annotations(src: str, mem: F.Member) -> list[str]:
    """Annotation names written before a member or on its header, multi-line annotation arguments included (scan back
    from the body's opening brace over balanced parentheses to the previous `;`, `{` or `}` outside them)."""
    m = F.mask(src)
    k, depth = mem.open_brace - 1, 0
    while k >= 0:
        ch = m[k]
        if ch == ")":
            depth += 1
        elif ch == "(":
            depth -= 1
        elif depth == 0 and ch in ";{}":
            break
        k -= 1
    return re.findall(r"@([\w.]+)", m[k + 1: mem.open_brace])


def is_junit_test(src: str, mem: F.Member) -> bool:
    return any(a.split(".")[-1] in TEST_ANNOTATIONS for a in annotations(src, mem))


def methods_to_run(test_src: str, test_class: str, method: str) -> list[str]:
    """The record's method if it is a JUnit test, else the JUnit test methods of the class that call it."""
    src = lf(test_src)
    mem = find_members(src, test_class, method)[0]
    if is_junit_test(src, mem):
        return [method]
    mk = F.mask(src)
    pat = re.compile(r"\b" + re.escape(method) + r"\s*\(")
    return sorted({c.name for c in F.members(src, test_class, nested=True)
                   if c.name != method and is_junit_test(src, c) and pat.search(mk[c.open_brace: c.end])})


# ----------------------------------------------------------------------------- wrong code (WC)
def _member_by_text(src: str, cls: str, text: str) -> F.Member:
    hits = [m for m in F.members(src, cls) if F.strip_javadoc(src[m.decl_start: m.end + 1]) == text]
    if len(hits) != 1:
        raise ValueError(f"MUT text found {len(hits)} times")
    return hits[0]


def splice_wc(post_src: str, pre_src: str, cut_class: str, cc_mut: str, wc_mut: str) -> str:
    """The fix commit's CUT file with only the MUT replaced by the parent's version of it (as the item's WC cut)."""
    post, pre = lf(post_src), lf(pre_src)
    pm = _member_by_text(post, cut_class, cc_mut)
    qm = _member_by_text(pre, cut_class, wc_mut)
    return post[: pm.decl_start] + pre[qm.decl_start: qm.end + 1] + post[pm.end + 1:]


def import_union(src: str, other: str) -> str:
    """Attempt 2: add the import lines of `other` that `src` lacks, after src's last import (or its package line)."""
    have = {" ".join(x.group(0).split()) for x in IMPORT_RE.finditer(src)}
    extra = [x.group(0).strip() for x in IMPORT_RE.finditer(lf(other)) if " ".join(x.group(0).split()) not in have]
    if not extra:
        return src
    last = list(IMPORT_RE.finditer(src)) or list(PACKAGE_RE.finditer(src))
    at = last[-1].end() if last else 0
    return src[:at] + "\n" + "\n".join(extra) + src[at:]


def render_template(text: str, package: str, group: str, artifact: str, version: str) -> str:
    """Attempt 2: `src/main/java-templates` files with the replacer tokens substituted (jackson-style)."""
    for k, v in (("@package@", package), ("@projectversion@", version), ("@projectgroupid@", group),
                 ("@projectartifactid@", artifact)):
        text = text.replace(k, v)
    return text


# ----------------------------------------------------------------------------- dependency resolution (sanitised pom)
POM_KEEP = ("modelVersion", "parent", "groupId", "artifactId", "version", "properties", "dependencyManagement",
            "dependencies", "profiles")
PROFILE_KEEP = ("id", "activation", "properties", "dependencies", "dependencyManagement")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def sanitise_pom(xml_text: str) -> tuple[str, dict]:
    """Keep only what dependency resolution needs (no build, plugins, extensions, repositories); drop the project's
    own artifact and SNAPSHOT dependencies; a SNAPSHOT parent becomes the range of releases below it."""
    root = ET.fromstring(xml_text)
    ns = root.tag[1:].split("}")[0] if root.tag.startswith("{") else ""
    q = (lambda t: f"{{{ns}}}{t}") if ns else (lambda t: t)
    info: dict = {"dropped": [], "parent_range": None}
    for ch in list(root):
        if _local(ch.tag) not in POM_KEEP:
            root.remove(ch)
    for prof in root.iter(q("profile")):
        for ch in list(prof):
            if _local(ch.tag) not in PROFILE_KEEP:
                prof.remove(ch)
    par = root.find(q("parent"))
    txt = lambda e, t: (e.findtext(q(t)) or "").strip()  # noqa: E731
    group = txt(root, "groupId") or (txt(par, "groupId") if par is not None else "")
    artifact = txt(root, "artifactId")
    if par is not None:
        rp = par.find(q("relativePath"))
        if rp is None:
            rp = ET.SubElement(par, q("relativePath"))
        rp.text = ""
        pv = par.find(q("version"))
        if pv is not None and pv.text and pv.text.strip().endswith("-SNAPSHOT"):
            rel = pv.text.strip()[: -len("-SNAPSHOT")]
            pv.text = f"[{rel.split('.')[0]}.0.0,{rel})"
            info["parent_range"] = pv.text
    for deps in list(root.iter(q("dependencies"))):
        for d in list(deps):
            g, a, v = txt(d, "groupId"), txt(d, "artifactId"), txt(d, "version")
            if (g == group and a == artifact) or "SNAPSHOT" in v:
                deps.remove(d)
                info["dropped"].append(f"{g}:{a}:{v}")
    if ns:
        ET.register_namespace("", ns)
    info.update(group=group, artifact=artifact, version=txt(root, "version"))
    return ET.tostring(root, encoding="unicode"), info


def pom_property(xml_text: str, name: str) -> str:
    m = re.search(rf"<{re.escape(name)}>([^<]*)</{re.escape(name)}>", xml_text)
    return m.group(1).strip() if m else ""


def jvm_args_from_pom(xml_text: str) -> list[str]:
    """The project's surefire argLine pom property, kept only if it is a plain list of -D / -X options."""
    for name in ("surefire.argLine", "argLine"):
        v = pom_property(xml_text, name)
        if v:
            toks = v.split()
            if toks and all(re.fullmatch(r"-(D[\w.\-]+(=[^\s$]*)?|X[\w:+\-=.]+)", t) for t in toks):
                return toks
            return []
    return []


# ----------------------------------------------------------------------------- outcomes and keep rule
ASSERTION_FAIL = ("assert_fail", "error_at_assertion")


def record_frame(frames: list, top: str, method: str, start: int, end: int) -> list | None:
    """The innermost frame [class, method, file, line] in the record's method (or one of its lambdas) within the
    record's lines."""
    for cls, meth, _file, line in frames:
        if not (cls == top or cls.startswith(top + "$")):
            continue
        if (meth == method or meth.startswith(f"lambda${method}$")) and isinstance(line, int) and start <= line <= end:
            return [cls, meth, _file, line]
    return None


def classify(ev: dict, top: str, method: str, start: int, assert_line: int, end: int) -> str:
    """Outcome of one finished invocation (docs/fresh_exec_rules.md §4)."""
    st = ev.get("status")
    if st == "SUCCESSFUL":
        return "pass"
    if st in ("ABORTED", "SKIPPED"):
        return "aborted"
    fr = record_frame(ev.get("frames") or [], top, method, start, end)
    if fr is None:
        return "setup_error"
    if fr[3] == assert_line:
        return "assert_fail" if ev.get("assertion_error") else "error_at_assertion"
    if fr[3] < assert_line:
        return "fail_before_assertion"
    return "setup_error"


def variant_summary(events: list[dict], top: str, method: str, start: int, assert_line: int, end: int,
                    timed_out: bool) -> dict:
    """Per variant: outcome counts, cc_pass (all pass/aborted and >= 1 pass), wc_assert_fails (>= 1 assert-level)."""
    outs = [classify(e, top, method, start, assert_line, end) for e in events
            if e.get("kind") == "test" or (e.get("kind") == "container" and e.get("status") == "FAILED")]
    if timed_out:
        outs.append("timeout")
    counts: dict[str, int] = {}
    for o in outs:
        counts[o] = counts.get(o, 0) + 1
    passes = counts.get("pass", 0) > 0 and all(o in ("pass", "aborted") for o in outs)
    return dict(counts=counts, invocations=len(outs), cc_pass=passes,
                wc_assert_fails=any(o in ASSERTION_FAIL for o in outs),
                wc_assert_fails_strict=any(o == "assert_fail" for o in outs))


def verdict(run: dict) -> dict:
    """K1-K4 of one run of one pair. `run` holds construction_ok, built (cc_rec, wc_rec) and the REC summaries."""
    if not run.get("construction_ok"):
        return dict(keep=False, reason="K1 construction check failed")
    if not (run.get("built", {}).get("cc_rec") and run.get("built", {}).get("wc_rec")):
        return dict(keep=False, reason="K2 does not build within two attempts")
    if not run["cc_rec"]["cc_pass"]:
        return dict(keep=False, reason="K3 record test does not pass on CC")
    if not run["wc_rec"]["wc_assert_fails"]:
        return dict(keep=False, reason="K4 record assertion does not fail on WC")
    return dict(keep=True, reason="kept")


def keep_decision(run1: dict, run2: dict | None) -> dict:
    """K1-K5 over two independent runs: the first run's verdict, unless the second disagrees on K2-K4 (flaky)."""
    v1 = verdict(run1)
    if run2 is None:
        return dict(v1, k5="no second run")
    v2 = verdict(run2)
    if (v1["keep"], v1["reason"]) != (v2["keep"], v2["reason"]):
        return dict(keep=False, reason="K5 verdict differs between the two runs", k5="differs",
                    run1=v1["reason"], run2=v2["reason"])
    return dict(v1, k5="same")
