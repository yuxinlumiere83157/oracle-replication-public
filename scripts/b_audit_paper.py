"""B-AUDIT: read the published numbers of arXiv 2410.21136 (v1, v2) straight from the local paper copies.

Nothing here is typed by hand: tables are parsed from the arXiv HTML (<figure><table>), prose claims
are located with short anchor strings in the HTML text, and PDF page numbers come from `pdftotext`
(poppler) on the local PDF copies. Output is a JSON document used by scripts/b_audit.py.

Usage:
  .venv/bin/python -I scripts/b_audit_paper.py ~/data/oracle-replication/paper --out runs/<date>/b_audit/paper_values.json
"""
from __future__ import annotations

import html.parser
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

PV_NAMES = ["MUT + TP", "Docstring + MUT + TP", "CUT + Docstring + MUT + TP"]
MODEL_CANON = {"deepseek v3": "DeepSeek V3", "gpt-3.5-turbo": "GPT-3.5-turbo", "gpt-4o-mini": "GPT-4o-mini",
               "codestral": "Codestral"}


class _Tables(html.parser.HTMLParser):
    """Collect every <table> with the caption of its enclosing <figure>; also the plain text."""

    def __init__(self) -> None:
        super().__init__()
        self.tables: list[dict] = []
        self._stack: list[dict] = []
        self._fig: list[dict] = []
        self._cell: list[str] | None = None
        self._span = 1
        self._cap: list[str] | None = None
        self._skip = 0
        self.text: list[str] = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style"):
            self._skip += 1
        if tag == "math":
            if a.get("alttext"):
                self.text.append(" " + a["alttext"] + " ")
                if self._cell is not None:
                    self._cell.append(a["alttext"])
            self._skip += 1
        if tag in ("p", "div", "tr", "br", "h1", "h2", "h3", "h4", "li", "figcaption", "section"):
            self.text.append("\n")
        if tag == "figure":
            self._fig.append({"caption": "", "tables": []})
        if tag == "figcaption" and self._fig:
            self._cap = []
        if tag == "table":
            self._stack.append({"rows": []})
        if tag == "tr" and self._stack:
            self._stack[-1]["rows"].append([])
        if tag in ("td", "th") and self._stack:
            self._cell = []
            self._span = int(a.get("colspan") or 1)

    def handle_endtag(self, tag):
        if tag in ("script", "style", "math"):
            self._skip -= 1
        if tag in ("td", "th") and self._cell is not None and self._stack:
            txt = re.sub(r"\s+", " ", "".join(self._cell)).strip()
            self._stack[-1]["rows"][-1].extend([txt] * self._span)
            self._cell = None
        if tag == "figcaption" and self._cap is not None:
            self._fig[-1]["caption"] = re.sub(r"\s+", " ", "".join(self._cap)).strip()
            self._cap = None
        if tag == "table" and self._stack:
            tb = self._stack.pop()
            (self._fig[-1]["tables"] if self._fig else self.tables).append(
                tb if self._fig else {"caption": "", "rows": tb["rows"]})
        if tag == "figure" and self._fig:
            f = self._fig.pop()
            for tb in f["tables"]:
                self.tables.append({"caption": f["caption"], "rows": tb["rows"]})

    def handle_data(self, data):
        if self._skip:
            return
        self.text.append(data)
        if self._cell is not None:
            self._cell.append(data)
        if self._cap is not None:
            self._cap.append(data)


def num(cell: str) -> float:
    """'43.02%' / '40,77%' / '47.10% (-15.40)' -> first number as float."""
    m = re.search(r"-?\d+(?:[.,]\d+)?", cell.replace(" ", ""))
    if not m:
        raise ValueError(f"no number in {cell!r}")
    return float(m.group(0).replace(",", "."))


def paren(cell: str) -> float | None:
    m = re.search(r"\(([-+]?\d+(?:[.,]\d+)?)\)", cell)
    return float(m.group(1).replace(",", ".")) if m else None


def model_pv_rows(rows: list[list[str]], ncols: int) -> dict:
    """Rows like [Model, PV, v1..vn] then [PV, v1..vn] -> {model: [[v..] per PV]} (raw cells)."""
    out: dict[str, list[list[str]]] = {}
    model = None
    for r in rows[1:]:
        if len(r) == ncols + 2:
            model = MODEL_CANON.get(r[0].strip().lower(), r[0].strip())
            r = r[1:]
        if model is None or len(r) != ncols + 1 or r[0] not in PV_NAMES:
            continue
        out.setdefault(model, []).append(r[1:])
    return out


def parse(html_path: Path) -> tuple[list[dict], str]:
    p = _Tables()
    p.feed(html_path.read_text(encoding="utf-8"))
    text = re.sub(r"[ \t\u00a0\u2009\u202f]+", " ", "".join(p.text))
    return p.tables, text


def find_table(tables: list[dict], prefix: str) -> dict:
    hits = [t for t in tables if t["caption"].startswith(prefix)]
    if len(hits) != 1:
        raise SystemExit(f"expected one table with caption starting {prefix!r}, found {len(hits)}")
    return hits[0]


def v2_tables(tables: list[dict]) -> dict:
    out: dict = {}
    t1 = model_pv_rows(find_table(tables, "Table 1.")["rows"], 5)
    out["T1"] = {m: [[num(c) for c in r] for r in rs] for m, rs in t1.items()}  # CC+CA, WC+CA, CC+WA, WC+WA, Overall
    t2 = model_pv_rows(find_table(tables, "Table 2.")["rows"], 3)
    out["T2"] = {m: [[num(c) for c in r] for r in rs] for m, rs in t2.items()}  # original, names, names+vars
    out["T2_paren"] = {m: [paren(r[2]) for r in rs] for m, rs in t2.items()}
    rows3 = find_table(tables, "Table 3.")["rows"]
    models3 = [MODEL_CANON.get(x.lower(), x) for x in rows3[0][1::2]]
    out["T3"] = {m: [] for m in models3}  # per PV (comp, pass)
    for r in rows3:
        if r and r[0] in PV_NAMES:
            vals = [num(c) for c in r[1:]]
            for i, m in enumerate(models3):
                out["T3"][m].append([vals[2 * i], vals[2 * i + 1]])
    t4 = model_pv_rows(find_table(tables, "Table 4.")["rows"], 3)
    out["T4"] = {m: [[num(c) for c in r] for r in rs] for m, rs in t4.items()}  # gen, cls overall, cls CC-only
    rows5 = find_table(tables, "Table 5.")["rows"]
    models5 = [MODEL_CANON.get(x.lower(), x) for x in rows5[0][1:]]
    block = None
    out["T5_all"] = {m: [] for m in models5}
    out["T5_acc5"] = {m: [] for m in models5}
    for r in rows5[1:]:
        if r[0].startswith("Average Accuracy"):
            block = "T5_all"
        elif r[0].startswith("Acc@5"):
            block = "T5_acc5"
        elif r[0] in PV_NAMES and block:
            for m, c in zip(models5, r[1:]):
                out[block][m].append(num(c))
    t6 = model_pv_rows(find_table(tables, "Table 6.")["rows"], 2)
    out["T6"] = {m: [[num(c) for c in r] for r in rs] for m, rs in t6.items()}  # LLM, EvoSuite
    out["T7"] = [[num(c) for c in r[1:]] for r in find_table(tables, "Table 7.")["rows"] if r and r[0] in PV_NAMES]
    return out


def v1_tables(tables: list[dict]) -> dict:
    out: dict = {}

    def grouped(prefix: str, ncols: int) -> dict:
        res: dict[str, list[list[float]]] = {}
        grp = None
        for r in find_table(tables, prefix)["rows"][1:]:
            if len(r) == ncols + 2:
                grp, r = r[0], r[1:]
            res.setdefault(grp, []).append([num(c) for c in r[1:]])
        return res

    out["TI"] = {k: [v[0] for v in vs] for k, vs in grouped("TABLE I:", 1).items()}  # scenario -> per PV
    out["TII"] = {k: [v[0] for v in vs] for k, vs in grouped("TABLE II:", 2).items()}  # modification -> hits per PV
    rows4 = find_table(tables, "TABLE IV:")["rows"]
    out["TIV"] = {r[0]: [num(c) for c in r[1:]] for r in rows4[1:]}  # avg, max, min, median
    rows5 = find_table(tables, "TABLE V:")["rows"]
    tv: dict[str, dict[str, list[float]]] = {}
    last = None
    for r in rows5[1:]:
        if r[0].startswith("LLM prompt variation"):
            last = r[0][-1]
            tv.setdefault(last, {})["LLM"] = [num(c) for c in r[1:]]
        elif r[0] == "Evosuite" and last:
            tv[last]["EvoSuite"] = [num(c) for c in r[1:]]
    out["TV"] = tv  # PV '1'..'3' -> side -> [avg, max, min, median]
    rows3 = find_table(tables, "TABLE III:")["rows"]
    out["TIII"] = {r[0]: [int(c.replace(",", "")) for c in r[1:]] for r in rows3[1:]}
    return out


# Prose anchors: key -> (version, regex). The match (one sentence) is stored verbatim for the ledger.
ANCHORS = {
    "v2_intro_claims": ("v2", r"We also find that LLMs are better at generating test oracles[^\n]*?test augmentation\."),
    "v2_abstract": ("v2", r"(Unit testing is vital[^\n]*)"),
    "v2_rq2_highest": ("v2", r"Notice that the models obtain the highest accuracy[^\n]*"),
    "v2_rq2_more_mod": ("v2", r"However, while more modifications are included[^\n]*"),
    "v2_rq2_pv2_best": ("v2", r"Particularly, the second prompt variation resulted in the best[^\n]*"),
    "v2_rq2_drop_namesvars": ("v2", r"Notably, the prediction accuracy between the original code given[^\n]*"),
    "v2_rq2_drop_names": ("v2", r"When only the test name was modified[^\n]*"),
    "v2_finding3": ("v2", r"Descriptive test and variable names improve LLMs[^\n]*"),
    "v2_rq1_wcwa_highest": ("v2", r"In particular, the highest performance is observed when both[^.]*\."),
    # LEDGER-REV (FR-LEDGER finding 3): the same §4.1 paragraph names Codestral as the exception
    "v2_rq1_codestral_exception": ("v2", r"The only exception to this pattern is the code-oriented model Codestral\."),
    "v2_rq1_lastpv": ("v2", r"Across all models, the highest classification accuracy is observed[^\n]*"),
    "v2_finding1": ("v2", r"LLMs’ test oracle classification accuracy considerably drops[^\n]*"),
    "v2_rq3_ratios": ("v2", r"GPT-4o-mini generated 1\.74[^\n]*"),
    "v2_rq3_pv3best": ("v2", r"Consistent with previous research questions, the third prompt variation[^\n]*"),
    "v2_t4_both": ("v2", r"Across both comparisons, all general-purpose models achieve higher accuracy[^\n]*"),
    "v2_t4_cconly": ("v2", r"Overall, the generation task consistently yields higher accuracy[^\n]*"),
    "v2_fig5": ("v2", r"The maximum possible number of assertions is [\d,]+ and the maximum number of tests is [\d,]+"),
    "v2_finding6": ("v2", r"Under the Acc@5 setting, GPT-3\.5-turbo[^\n]*"),
    "v2_t5_pv": ("v2", r"For accuracy of all generated assertions, the third prompt variation[^\n]*"),
    "v2_rq4_exception": ("v2", r"Table.6 shows that the mutation score achieved[^\n]*"),
    # LEDGER-REV (FR-LEDGER finding 5): the paper states that each model's EvoSuite side is its own test subset
    "v2_s44_subset": ("v2", r"Notice that, for each prompt variation and project, we only consider the test cases for which[^.]*\."),
    "v2_t6_caption": ("v2", r"Table.6\. ACC@5: Average mutation score[^\n]*"),
    "v2_53": ("v2", r"When evaluated on the correct implementation, the model achieves[^\n]*"),
    "v2_def_wa": ("v2", r"Wrong assertion: An alternative oracle[^\n]*"),
    "v2_343_wa": ("v2", r"Finally, we used the assertions that were wrong in RQ3[^.]*\."),
    "v2_343_cap": ("v2", r"During the execution of the experiment, we set a maximum limit[^.]*\."),
    "v2_342_gitbug": ("v2", r"Gitbug java[^\n]*?is a dataset introduced in 2024[^\n]*"),
    "v2_63_leak": ("v2", r"We mitigate the data-leakage issue[^\n]*"),
    "v2_35_temp": ("v2", r"To avoid randomness, we set the temperature[^.]*\.[^.]*\)\."),
    "v2_conclusion_9734": ("v2", r"The LLMs managed to produce at least one valid assertion for up to[^\n]*"),
    "v1_intro_claims": ("v1", r"We also find that LLMs are better at generating test oracles[^\n]*?test augmentation\."),
    "v1_rq1_drop": ("v1", r"For the first prompt variation the accuracy dropped by 8,82%[^\n]*"),
    "v1_rq2_concl": ("v1", r"Conclusion RQ2:[^\n]*"),
    "v1_rq4_best": ("v1", r"On average, the best mutation score for the GPT model[^\n]*"),
}

# PDF page anchors (whitespace-insensitive substring search in `pdftotext -layout` output).
PAGE_ANCHORS = {
    "v2": {"abstract": "Unit testing is vital", "intro_claims": "up to 2.96% higher mutation",
           "def_wa": "Wrong assertion: An alternative oracle", "s342": "is a dataset introduced in 2024",
           "s343_wa": "assertions that were wrong in RQ3", "s35": "temperature = 0.1",
           "T1": "Table 1. RQ1", "T2": "Table 2. RQ2", "s42": "dropped by 16,10%", "s42_names": "dropped by 6,20%",
           "finding3": "Finding 3", "T3": "Table 3. RQ3", "s43_ratios": "1.74, 2.49",
           "T4": "Table 4. RQ3", "s43_both": "restricted to correct-code cases. Across both", "T5": "Table 5. RQ3",
           "fig5": "105,575", "finding6": "Finding 6", "T6": "Table 6.", "s44": "only one exception. Specifically, GPT-4o-mini",
           "s53": "18.65% to 27.06%", "T7": "Table 7.", "s63": "We mitigate the data-leakage issue",
           "finding1": "Finding 1", "s41_wcwa": "the highest performance is observed when both",
           "s41_lastpv": "the highest classification accuracy is observed for the final"},
    "v1": {"intro_claims": "2,96% higher mutation", "TI": "TABLE I", "TII": "TABLE II", "TIV": "TABLE IV",
           "TV": "TABLE V", "s_rq1_drop": "dropped by 8,82%", "s_rq2_concl": "Conclusion RQ2",
           "s_rq4_best": "19.10%"},
}


def pdf_pages(pdf: Path, anchors: dict[str, str]) -> dict[str, int | None]:
    exe = shutil.which("pdftotext")
    if not exe or not pdf.exists():
        return {k: None for k in anchors}
    txt = subprocess.run([exe, "-layout", str(pdf), "-"], capture_output=True, text=True, check=True).stdout
    pages = [re.sub(r"\s+", "", p) for p in txt.split("\f")]
    out = {}
    for k, a in anchors.items():
        key = re.sub(r"\s+", "", a)
        out[k] = next((i + 1 for i, p in enumerate(pages) if key in p), None)
    return out


def main() -> int:
    d = Path(sys.argv[1]).expanduser()
    res: dict = {"source_dir": str(d), "files": {}}
    texts = {}
    for v in ("v1", "v2"):
        tables, text = parse(d / f"2410.21136{v}.html")
        texts[v] = text
        res[v] = v2_tables(tables) if v == "v2" else v1_tables(tables)
        res["files"][v] = {"html": f"2410.21136{v}.html", "pdf": f"2410.21136{v}.pdf"}
        res.setdefault("pages", {})[v] = pdf_pages(d / f"2410.21136{v}.pdf", PAGE_ANCHORS[v])
    quotes = {}
    for k, (v, pat) in ANCHORS.items():
        m = re.search(pat, texts[v], flags=re.S)
        if not m:
            raise SystemExit(f"anchor {k} not found in {v}")
        quotes[k] = re.sub(r"\s+", " ", m.group(1) if m.groups() else m.group(0)).strip()
    res["quotes"] = quotes
    out = json.dumps(res, ensure_ascii=False, indent=1) + "\n"
    if "--out" in sys.argv:
        Path(sys.argv[sys.argv.index("--out") + 1]).write_text(out, encoding="utf-8")
    else:
        sys.stdout.write(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
