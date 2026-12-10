"""FRESH-REV: pure helpers of the revised fresh probe (docs/fresh_exec_rules.md amendments 3-7).

CC-validity and pair type over two execution runs, the capped selection of the CC+CA and paired sets, the matched
control, the paid unit order, and static extraction flags (MUT overloads / call arity / bracket balance). No I/O.
"""
from __future__ import annotations

import collections
import re

from . import fresh as F
from . import fresh_exec as X

# amendment 3: F5 with word stems (the frozen v1 regex stays in scripts/fresh_probe.py for the v1 rebuild)
EXCLUDE_SUBJECT_V2 = re.compile(
    r"(?i)\b(backport\w*|cherry[- ]?pick\w*|revert\w*|merge[sd]?|refactor\w*|optimi[sz]\w*|performance|perf|"
    r"javadoc\w*|typos?|clean ?ups?|checkstyle|sonar\w*|format(s|ted|ting)?|renam(e|es|ed|ing)|deprecat\w*)\b")
CAP_PER_COMMIT = 3          # amendment 4: <= 3 per commit; one per test method by construction; no per-repo cap
SENSITIVITY_REPO_CAP = 8    # amendment 4: repository-capped sensitivity subset


# ----------------------------------------------------------------------------- candidate sets
def best_per_key(pairs: list[dict], key) -> list[dict]:
    """One pair per key (test method): the best-ranked (smallest rank), returned in rank order."""
    best: dict = {}
    for p in sorted(pairs, key=lambda p: p["rank"]):
        best.setdefault(key(p), p)
    return sorted(best.values(), key=lambda p: p["rank"])


# ----------------------------------------------------------------------------- CC-validity and type (amendment 4)
def _run_cc(run: dict | None) -> bool:
    """One run: K1, CC-REC built (attempt used, else the last attempt run), K3."""
    return bool(run and run.get("construction_ok") and (run.get("built") or {}).get("cc_rec")
                and (run.get("cc_rec") or {}).get("cc_pass"))


def _run_k4(run: dict) -> str:
    """WC side of one run of a CC-valid pair: pass (K2 + K4), fail (WC builds, assertion holds), wc_not_built."""
    if not (run.get("built") or {}).get("wc_rec"):
        return "wc_not_built"
    return "pass" if (run.get("wc_rec") or {}).get("wc_assert_fails") else "fail"


def cc_decision(run1: dict, run2: dict | None) -> dict:
    """CC-valid (the CC+CA item alone) and the pair type over the two runs.
    type `paired` = the v2 keep rule K1-K5 holds; `cc_only` with k4 = fail / wc_not_built / flaky otherwise."""
    keep = X.keep_decision(run1, run2)
    if run2 is None:
        return dict(cc_valid=False, type=None, k4=None, reason="no second run", keep_reason=keep["reason"])
    c1, c2 = _run_cc(run1), _run_cc(run2)
    if not (c1 and c2):
        reason = "CC verdict differs between the two runs" if c1 != c2 else keep["reason"]
        return dict(cc_valid=False, type=None, k4=None, reason=reason, keep_reason=keep["reason"])
    if keep["keep"]:
        return dict(cc_valid=True, type="paired", k4="pass", reason="paired", keep_reason=keep["reason"])
    k1, k2 = _run_k4(run1), _run_k4(run2)
    k4 = k1 if k1 == k2 else "flaky"
    return dict(cc_valid=True, type="cc_only", k4=k4, reason=f"cc_only ({k4})", keep_reason=keep["reason"],
                strict=False)


# ----------------------------------------------------------------------------- selection, order, matching
def select_cc_set(cands: list[dict], decisions: dict[str, dict], cap_per_commit: int = CAP_PER_COMMIT) -> list[dict]:
    """The CC+CA set: CC-valid candidates in seeded rank order within each repository, <= cap_per_commit per commit
    (one per test method holds by construction of the candidate set). `cands`: dicts with pair_id, repo, commit, rank."""
    out, used = [], collections.Counter()
    for c in sorted(cands, key=lambda c: (c["repo"], c["rank"])):
        d = decisions.get(c["pair_id"])
        if not d or not d["cc_valid"]:
            continue
        if used[c["commit"]] >= cap_per_commit:
            continue
        used[c["commit"]] += 1
        out.append(dict(c, type=d["type"], k4=d["k4"]))
    return out


def unit_order(selected: list[dict]) -> list[dict]:
    """Round-robin over repositories in name order, each repository's pairs in seeded rank order."""
    by: dict[str, list[dict]] = collections.defaultdict(list)
    for c in sorted(selected, key=lambda c: (c["repo"], c["rank"])):
        by[c["repo"]].append(c)
    out, i = [], 0
    while any(i < len(v) for v in by.values()):
        for repo in sorted(by):
            if i < len(by[repo]):
                out.append(by[repo][i])
        i += 1
    return out


def repo_capped(selected: list[dict], cap: int = SENSITIVITY_REPO_CAP) -> set[str]:
    """Sensitivity subset: the first `cap` pairs per repository in rank order (pair ids)."""
    out, used = set(), collections.Counter()
    for c in sorted(selected, key=lambda c: (c["repo"], c["rank"])):
        if used[c["repo"]] < cap:
            used[c["repo"]] += 1
            out.add(c["pair_id"])
    return out


def quotas(fresh_units: list[dict]) -> dict[tuple, int]:
    return dict(collections.Counter((u["repo"], u["type"]) for u in fresh_units))


def match(fresh_units: list[dict], control_selected: list[dict]) -> list[dict]:
    """Amendment 5: each fresh unit (in unit order) gets the control pair of the same repository and type at the same
    position of the control's capped rank order; None when the control has too few."""
    pools: dict[tuple, list[dict]] = collections.defaultdict(list)
    for c in sorted(control_selected, key=lambda c: (c["repo"], c["rank"])):
        pools[(c["repo"], c["type"])].append(c)
    pos: collections.Counter = collections.Counter()
    out = []
    for u in fresh_units:
        k = (u["repo"], u["type"])
        i = pos[k]
        pos[k] += 1
        out.append(dict(fresh=u, control=pools[k][i] if i < len(pools[k]) else None))
    return out


# ----------------------------------------------------------------------------- static extraction flags (finding 6)
def _call_args(text: str, name: str) -> int | None:
    """Argument count of the LAST call `name(` in text (literals and comments masked), None if not called."""
    mt = F.mask(text)
    calls = list(re.finditer(r"(?<![\w.])" + re.escape(name) + r"\s*\(|\.\s*" + re.escape(name) + r"\s*\(", mt))
    if not calls:
        return None
    k = calls[-1].end() - 1
    depth, j, inner = 0, k, []
    while j < len(mt):
        ch = mt[j]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                break
        if depth >= 1 and j > k:
            inner.append(ch)
        j += 1
    s = re.sub(r"<[\w\s,?.\[\]]*>", "", "".join(inner))  # generic type arguments (one level)
    return F._nparams(s) if s.strip() else 0


def _mut_signature(mut: str) -> tuple[str, int, bool] | None:
    """(name, parameter count, varargs) of a MUT text (its declaration up to the body's opening brace)."""
    m = F.mask(mut)
    ob = m.find("{")
    head = m[: ob if ob >= 0 else len(m)]
    hm = re.search(r"\b(\w+)\s*\(((?:[^()]|\([^()]*\))*)\)\s*(throws\s+[\w.,\s<>]+)?\s*$", head, re.S)
    if not hm:
        return None
    return hm.group(1), F._nparams(hm.group(2)), "..." in hm.group(2)


def static_flags(cut: str, mut: str, tp: str, assertion: str) -> dict:
    """Static checks of one record, comparable across strata (package records included):
    overloaded       the MUT's name is declared more than once in the class under test
    call_args        argument count of the last call of the MUT's name in prefix + assertion (None: not called)
    arity_matches    the MUT's parameter count fits that call (varargs: >= params - 1); the shown method can be the
                     called one. Same-count overloads cannot be told apart statically (lower bound).
    other_overload_fits  arity does not match, and another overload of the same name has the call's count
    prefix_balanced  Q1: () {} [] balanced in the prefix once literals and comments are masked"""
    sig = _mut_signature(mut)
    body = tp[: -len(X.TP_SUFFIX)] if tp.endswith(X.TP_SUFFIX) else tp
    mk = F.mask(tp)
    balanced = all(mk.count(a) == mk.count(b) for a, b in ("()", "{}", "[]"))
    if sig is None:
        return dict(mut_name="", overloaded=None, mut_params=None, call_args=None, arity_matches=None,
                    other_overload_fits=None, prefix_balanced=balanced)
    name, npar, var = sig
    try:
        same = [m for m in F.members(cut) if m.name == name]
    except Exception:  # noqa: BLE001 - static check of untrusted text; a parse failure is reported as unknown
        same = []
    n_args = _call_args(body + "\n" + assertion, name)
    fits = (lambda np_, v: n_args is not None and (n_args == np_ or (v and n_args >= np_ - 1)))
    matches = fits(npar, var)
    other = (not matches) and any(m.nparams == n_args for m in same if n_args is not None) and len(same) > 1
    return dict(mut_name=name, overloaded=len(same) > 1, mut_params=npar, call_args=n_args, arity_matches=matches,
                other_overload_fits=other, prefix_balanced=balanced)
