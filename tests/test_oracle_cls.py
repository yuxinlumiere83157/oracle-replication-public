"""Unit tests for the classification task pieces (no network, no downloaded data)."""
import csv
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from oracle_cls import data, decode, prompt  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "smoke_items.jsonl"


def test_decode_basic():
    d = decode.decode
    for s in ["Correct", "correct.", "**Correct**", "True", "true.", "Yes", '"Valid"', "Correct\n"]:
        assert d(s) == "correct", s
    for s in ["Incorrect", "incorrect", "False.", "No", "Wrong", "Invalid", "Not correct", "not true"]:
        assert d(s) == "incorrect", s
    # d2: longer text is not searched for keywords; it waits for the human audit table (P5, finding 6)
    for s in ["", None, "Maybe", "assertEquals(1, x)", "It is either correct or wrong", "The assertion is correct",
              "The assertion is not correct", "Incorrect. The correct assertion would be assertFalse(b);"]:
        assert d(s) is None, s


def test_classify_file_labels():
    c = data.classify_file
    assert c("inputs_jsoup") == ("jsoup", "CC+CA", "correct", None)
    assert c("inputs_jsoup_wrong_code_correct_assertions") == ("jsoup", "WC+CA", "correct", "2")
    assert c("inputs_jsoup_correct_code_wrong_assertions") == ("jsoup", "CC+WA", "incorrect", "3")
    assert c("inputs_jsoup_wrong_code_wrong_assertions") == ("jsoup", "WC+WA", "incorrect", "4")
    assert c("inputs_gitbug_java")[1] == "RQ2-original"
    assert c("inputs_gitbug_java_anonymous_methods_and_vars")[1] == "RQ2-names+vars"


def test_prompt_structure():
    it = dict(cut="class A {}", docstring="/** d */", mut="int f() {}", tp="void test0() {}", assertion="assertTrue(b);")
    p1, p2, p3 = (prompt.render(it, pv) for pv in (1, 2, 3))
    assert "class A" not in p1 and "/** d */" not in p1
    assert p2.startswith("/** d */\nint f() {}") and "class A" not in p2
    assert p3.startswith("class A {}\n\n/** d */\nint f() {}")
    for p in (p1, p2, p3):
        # cls-v2 (PAID-FORMAT, D23): the cls-v1 prompt, then one blank line and the answer-format line
        assert p.endswith(prompt.INSTRUCTION + "\n\nassertTrue(b);\n\n" + prompt.ANSWER_LINE)
        assert p.index("void test0") < p.index(prompt.INSTRUCTION)
    assert prompt.INSTRUCTION.endswith("Answer with only one word")


def _write_csv(path, rows, with_case=None):
    header = ["", "cut", "docstring", "mut", "tp", "assertion", "package_name", "test_class"]
    if with_case:
        header.append("experiment_case")
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        for i, r in enumerate(rows):
            w.writerow([i, *r] + ([with_case] if with_case else []))


def test_sampling_filter_cap_and_determinism(tmp_path):
    rows = [(f"class C{i} {{\n}}", "/** d */" if i % 5 else "", "int f() {}", f"void t{i}() {{}}", "assertTrue(x);", "p", "T")
            for i in range(50)]
    _write_csv(tmp_path / "inputs_demo_wrong_code_correct_assertions.csv", rows, with_case="2")
    p = tmp_path / "inputs_demo_wrong_code_correct_assertions.csv"
    n, nf, mism, sel = data.sample_file(p, seed="s", cap=7)
    assert (n, nf, mism) == (50, 40, 0)  # every 5th row has an empty docstring
    assert len(sel) == 7 and all(r["scenario"] == "WC+CA" and r["label"] == "correct" for r in sel)
    # the 7 selected are exactly the 7 smallest ranks among filtered rows
    ranks = sorted(data.rank_key("s", "demo", "WC+CA", i) for i in range(50) if i % 5)
    assert [r["rank"] for r in sel] == ranks[:7]
    assert data.sample_file(p, seed="s", cap=7)[3] == sel
    assert data.sample_file(p, seed="other", cap=7)[3] != sel
    items = data.materialise(tmp_path, [sel[0]["id"]])
    assert items[0].ordinal == sel[0]["ordinal"] and items[0].experiment_case == "2"


def test_fixture_is_well_formed():
    items = data.load_items(FIX)
    assert len(items) >= 8
    scen = {it["scenario"] for it in items}
    assert {"CC+CA", "WC+CA", "CC+WA", "WC+WA"} <= scen
    for it in items:
        assert data.passes_filter(data.Item(**it))
        assert it["label"] == ("incorrect" if it["scenario"].endswith("WA") else "correct")
        assert it["id"] == f"{it['repo']}|{it['scenario']}|{it['ordinal']}"
        json.dumps(it)


def test_aggregate_denominators():
    from oracle_cls.aggregate import summarise

    def row(repo, scen, hit, decoded, refusal=False):
        return dict(model="m", pv=1, repo=repo, scenario=scen, hit=hit, decoded=decoded, refusal=refusal,
                    input_tokens=10, output_tokens=1, reasoning_tokens=None, served_model="m", error=None)

    rows = [row("a", "CC+CA", True, "correct"), row("a", "CC+CA", False, "incorrect"),
            row("b", "CC+CA", False, None), row("b", "CC+CA", False, None, refusal=True),
            row("a", "CC+WA", True, "incorrect"), row("b", "CC+WA", True, "incorrect")]
    s = summarise(rows)
    cc = next(x for x in s["by_scenario"] if x["scenario"] == "CC+CA")
    assert (cc["n"], cc["hits"], cc["refusals"], cc["unparsed"], cc["answered"]) == (4, 1, 1, 1, 2)
    assert cc["acc_all"] == 0.25 and cc["acc_valid"] == 0.5 and cc["coverage"] == 0.5
    assert cc["acc_all_repo_mean"] == (0.5 + 0.0) / 2
    o = s["overall"][0]
    assert o["overall_pooled"] == 3 / 6  # Eq. 1 pooled over items
    assert o["overall_repo_mean"] == (2 / 3 + 1 / 3) / 2
