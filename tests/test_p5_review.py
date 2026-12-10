"""Tests for the P5 revision (after a review): decoder d2, outcome classes and denominators,
decode gate, paired draw, stratified staged sampler, paired estimator, bootstrap and verdict rules.
No network, no downloaded data (the committed design files are read where they exist)."""
import csv
import gzip
import hashlib
import json
import pathlib
import sys

import numpy as np
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from oracle_cls import aggregate, data, decode, pairs, prompt, sampler, settings, stats  # noqa: E402

PAIRS_DIR = ROOT / "runs" / "2026-11-13" / "pairs"


# ---------- decoder d2 (finding 6) ----------
def test_d1_inversions_are_not_decoded_by_d2():
    # every string below was decoded by d1 (reviewer's check); d2 must leave all of them to the audit
    cases = {"The assertion has no errors": "incorrect", "No issues": "incorrect", "Not incorrect": "incorrect",
             "Yes, it is wrong": "correct", "assertEquals(true, boolean0)": "correct",
             "Correct only if x is not false": "correct"}
    for s, d1_label in cases.items():
        assert decode.decode_d1(s) == d1_label, s
        dd = decode.decode_detail(s)
        assert dd["label"] is None and dd["rule"] == "pending", s


def test_d2_one_word_rules_and_reasoning_strip():
    dd = decode.decode_detail("<think>it reads x then ... wrong?</think>\n**Correct**")
    assert dd["label"] == "correct" and dd["reasoning_stripped"] and dd["rule"] == "one-word"
    assert decode.decode_detail("Not valid.")["rule"] == "not-word"
    assert decode.decode_detail("Not valid.")["label"] == "incorrect"
    assert decode.decode_detail("")["rule"] == "empty"
    assert decode.decode_detail("  `False`  ")["label"] == "incorrect"


def test_d2_audit_map(tmp_path):
    m = tmp_path / "map.tsv"
    m.write_text("normalised\tlabel\tauditor\tdate\tnote\nthe assertion is correct\tcorrect\tRH\t2026-11-20\t\n"
                 "maybe\tunparsed\tRH\t2026-11-20\thedge\n")
    assert decode.decode_detail("The assertion is correct.", m)["label"] == "correct"
    assert decode.decode_detail("The assertion is correct.", m)["rule"] == "map"
    dd = decode.decode_detail("Maybe", m)
    assert dd["label"] is None and dd["rule"] == "map"
    bad = tmp_path / "bad.tsv"
    bad.write_text("normalised\tlabel\tauditor\tdate\tnote\nx\tprobably\tRH\t\t\n")
    with pytest.raises(ValueError):
        decode.decode_detail("x", bad)


def test_committed_audit_map_is_valid():
    assert decode.MAP_PATH.exists()
    decode._load_map.cache_clear()
    decode._load_map(str(decode.MAP_PATH))  # raises on a bad label


# ---------- outcomes, denominators, gate (findings 3, 6) ----------
def _row(oc, hit=False, scen="CC+CA", repo="a", pv=1, model="m", rule=None, norm=""):
    return dict(model=model, pv=pv, repo=repo, scenario=scen, hit=hit, outcome=oc,
                decoded=("correct" if oc == "answered" else None), refusal=oc == "refusal", decode_rule=rule,
                normalised=norm, input_tokens=1, output_tokens=1, reasoning_tokens=None, served_model=model,
                error="boom" if oc == "error" else None)


def test_denominators_separate_missing_from_wrong():
    rs = [_row("answered", True), _row("answered", False), _row("unparsed", rule="map"), _row("refusal"),
          _row("truncated"), _row("error"), _row("error")]
    st = aggregate.stats(rs)
    assert (st["n_total"], st["errors"], st["n"], st["hits"], st["answered"]) == (7, 2, 5, 1, 2)
    assert st["acc_all"] == 1 / 5 and st["acc_valid"] == 1 / 2 and st["coverage"] == 2 / 5
    assert st["truncation_rate"] == 1 / 5 and st["refusal_rate"] == 1 / 5
    assert st["parse_fail_rate"] == 1 / 3


def test_decode_gate():
    clean = [_row("answered", True, pv=pv, scen=s) for pv in (1, 2, 3) for s in ("CC+CA", "WC+CA") for _ in range(40)]
    assert aggregate.decode_gate(clean)["passed"]
    pending = clean + [_row("unparsed", rule="pending", norm="the assertion looks fine")]
    g = aggregate.decode_gate(pending)
    assert not g["passed"] and g["pending_unique_answers"] == 1
    # 3 audited non-answers in a 40-answer cell = 7% > 5% -> fails although nothing is pending
    pf = clean + [_row("unparsed", rule="map", pv=2, scen="WC+CA") for _ in range(3)]
    g = aggregate.decode_gate(pf)
    assert not g["passed"] and g["failed_cells"] == 1 and g["pending_unique_answers"] == 0
    tr = clean + [_row("truncated", pv=3) for _ in range(3)]
    assert not aggregate.decode_gate(tr)["passed"]


def test_settings_fixed_for_thinking_models():
    for m in ("anthropic/claude-opus-5-5", "anthropic/claude-fable-5-2"):
        s = settings.settings_for(m)
        assert s["max_tokens"] >= 4096 and s["effort"] and s["reasoning_effort"] and s["temperature"] is None
        assert m in settings.THINKING_MODELS
    for m in ("anthropic/claude-haiku-5-5", "anthropic/claude-sonnet-5-5"):
        s = settings.settings_for(m)
        assert s["reasoning_effort"] == "none" and s["max_tokens"] >= 64 and s["temperature"] is None
    with pytest.raises(KeyError):
        settings.settings_for("anthropic/claude-unknown")


def test_pv0_control_has_no_code():
    it = dict(cut="class A {}", docstring="/** d */", mut="int f() {}", tp="void t() {}", assertion="assertTrue(b);")
    p0 = prompt.render(it, 0)
    assert "int f()" not in p0 and "class A" not in p0 and "/** d */" not in p0
    assert prompt.render_v1(it, 0) == "void t() {}\n\n" + prompt.INSTRUCTION + "\n\nassertTrue(b);"  # cls-v1-pv0
    assert p0 == prompt.render_v1(it, 0) + "\n\n" + prompt.ANSWER_LINE  # cls-v2-pv0 (PAID-FORMAT, D23)
    with pytest.raises(ValueError):
        prompt.render(it, 4)


# ---------- paired draw (finding 2) ----------
def _write(path, rows, case=None):
    header = ["", "cut", "docstring", "mut", "tp", "assertion", "package_name", "test_class"] + (["experiment_case"] if case else [])
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        for i, r in enumerate(rows):
            w.writerow([i, *r] + ([case] if case else []))


def test_pairing_on_synthetic_repo(tmp_path):
    cut, doc = "class C {}", "/** d */"
    cc = [(cut, doc, "int f(){return 1;}", f"void t{i}(){{}}", f"assertEquals(1, x{i});", "p", "T") for i in range(6)]
    cc.append((cut, "", "int f(){return 1;}", "void t6(){}", "assertEquals(1, x6);", "p", "T"))  # fails filter
    wc = [
        (cut, doc, "int f(){return 2;}", "void t0(){}", "assertEquals(1, x0);", "p", "T"),   # pair with t0
        (cut, doc, "int f(){return 3;}", "void t0(){}", "assertEquals(1, x0);", "p", "T"),   # 2nd mutant of t0
        (cut, doc, "int f(){return  1;}", "void t1(){}", "assertEquals(1, x1);", "p", "T"),  # MUT unchanged (ws)
        (cut, doc, "int f(){return 2;}", "void t2(){}", "assertEquals(1, x2);", "p", "T"),
        (cut, doc, "int f(){return 2;}", "void t6(){}", "assertEquals(1, x6);", "p", "T"),   # partner filtered out
        (cut, doc, "int f(){return 2;}", "void t9(){}", "assertEquals(1, x9);", "p", "T"),   # no partner
    ]
    wa = [(cut, doc, "int f(){return 1;}", "void t2(){}", "assertEquals(7, x2);", "p", "T")]
    _write(tmp_path / "inputs_demo.csv", cc)
    _write(tmp_path / "inputs_demo_wrong_code_correct_assertions.csv", wc, "2")
    _write(tmp_path / "inputs_demo_correct_code_wrong_assertions.csv", wa, "3")
    scans = {s["scenario"]: s for s in (pairs.scan_file(p) for p in sorted(tmp_path.glob("*.csv")))}
    ps, cov = pairs.build_repo_pairs(scans)
    assert cov["wc_filtered"] == 6 and cov["wc_partner_any"] == 5 and cov["wc_partner_filtered"] == 4
    assert cov["wc_identical_mut"] == 1 and cov["wc_extra_mutant"] == 1 and cov["pairs"] == 2
    assert {p["cc_id"] for p in ps} == {"demo|CC+CA|0", "demo|CC+CA|2"}
    assert len({p["cc_id"] for p in ps}) == len(ps)  # at most one mutant per test
    t2 = next(p for p in ps if p["cc_id"] == "demo|CC+CA|2")
    assert t2["ccwa_id"] == "demo|CC+WA|0" and cov["pairs_with_ccwa"] == 1
    # draw order follows the WC+CA seeded rank
    ranks = [data.rank_key(data.DEFAULT_SEED, "demo", "WC+CA", int(p["wc_id"].rsplit("|", 1)[1])) for p in ps]
    assert ranks == sorted(ranks) and [p["pos"] for p in ps] == [0, 1]
    # the pair members really share package, class, prefix and assertion
    a, b = data.materialise(tmp_path, [ps[0]["cc_id"], ps[0]["wc_id"]])
    assert (a.tp, a.assertion, a.test_class, a.package_name) == (b.tp, b.assertion, b.test_class, b.package_name)
    assert a.mut != b.mut


# ---------- stratified staged sampler (findings 5, 8) ----------
def test_allocate_equal_with_capacity_spill():
    cap = {f"r{i:02d}": 100 for i in range(24)}
    al = sampler.allocate(300, cap, "s", "main")
    assert sum(al.values()) == 300 and set(al.values()) == {12, 13}
    assert al == sampler.allocate(300, cap, "s", "main")
    cap["r00"], cap["r01"] = 3, 0
    al = sampler.allocate(300, cap, "s", "main")
    assert sum(al.values()) == 300 and al["r00"] == 3 and al["r01"] == 0
    assert max(al.values()) - min(v for r, v in al.items() if r not in ("r00", "r01")) <= 1
    assert sum(sampler.allocate(10_000, cap, "s").values()) == sum(cap.values())  # shortfall: everything


def test_stages_are_disjoint_consecutive_blocks():
    pbr = {f"r{i}": [dict(pair_id=f"r{i}|{k}", repo=f"r{i}", cc_id=f"r{i}|CC+CA|{k}", wc_id=f"r{i}|WC+CA|{k}",
                          ccwa_id=f"r{i}|CC+WA|{k}" if k % 2 else "") for k in range(60)] for i in range(5)}
    st = sampler.draw_stages(pbr, "s", (("pilot", 3, False), ("main", 50, False), ("ext", 100, True)))
    ids = [p["pair_id"] for s in st.values() for p in s]
    assert len(ids) == len(set(ids)) == 153
    for r, lst in pbr.items():
        taken = [p["pos"] if "pos" in p else int(p["pair_id"].split("|")[1]) for s in st.values() for p in s if p["repo"] == r]
        assert sorted(taken) == list(range(len(taken)))  # consecutive prefix of the repo's order
    man = {(r, sc): [f"{r}|{sc}|m{k}" for k in range(80)] for r in pbr for sc in ("CC+WA", "WC+WA")}
    items = sampler.stage_items(st, man, (("pilot", 3, False), ("main", 50, False), ("ext", 100, True)))
    assert len({i["item_id"] for i in items}) == len(items)
    main = [i for i in items if i["stage"] == "main"]
    assert sum(i["role"] == "CC+WA" for i in main) == sum(i["role"] == "WC+WA" for i in main) == 50
    assert not any(i["role"].endswith("WA") for i in items if i["stage"] == "ext")


@pytest.mark.skipif(not (PAIRS_DIR / "design_items.tsv").exists(), reason="paired design not built")
def test_committed_design():
    meta = json.loads((PAIRS_DIR / "pairs_meta.json").read_text())
    with open(PAIRS_DIR / "design_items.tsv") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    for name, sm in meta["stages"].items():
        ids = [r["item_id"] for r in rows if r["stage"] == name]
        assert hashlib.sha256("\n".join(ids).encode()).hexdigest() == sm["ids_sha256"]
    main = [r for r in rows if r["stage"] == "main"]
    per_repo = {}
    for r in main:
        if r["role"] == "CC+CA":
            per_repo[r["repo"]] = per_repo.get(r["repo"], 0) + 1
    assert len(per_repo) == 24 and set(per_repo.values()) <= {12, 13} and sum(per_repo.values()) == 300
    pilot_ids = {r["item_id"] for r in rows if r["stage"] == "pilot"}
    assert not pilot_ids & {r["item_id"] for r in main}
    with gzip.open(PAIRS_DIR / "pair_manifest.tsv.gz", "rt") as f:
        pm = {r["pair_id"]: r for r in csv.DictReader(f, delimiter="\t")}
    for r in main:
        p = pm[r["pair_id"]]
        if r["role"] == "CC+CA":
            assert r["item_id"] == p["cc_id"]
        if r["role"] == "WC+CA":
            assert r["item_id"] == p["wc_id"]
    cov = meta["coverage_total"]
    assert cov["wc_partner_filtered"] == cov["wc_filtered"]  # every filtered WC+CA has a filtered CC+CA partner


# ---------- estimator, bootstrap, verdict (findings 1, 4, 5) ----------
def _pair_rows(model, pairs_, ycc, ywc, pvs=(1, 2, 3), oc_cc=None):
    rows = []
    for k, p in enumerate(pairs_):
        for pv in pvs:
            o = (oc_cc or {}).get((k, pv), "answered")
            rows.append(dict(model=model, id=p["cc_id"], pv=pv, outcome=o, hit=bool(ycc[k][pv - 1]) and o == "answered"))
            rows.append(dict(model=model, id=p["wc_id"], pv=pv, outcome="answered", hit=bool(ywc[k][pv - 1])))
    return rows


def test_estimator_by_hand():
    ps = [dict(pair_id=f"p{k}", repo=r, cc_id=f"c{k}", wc_id=f"w{k}") for k, r in enumerate("aab")]
    ycc = [(1, 1, 1), (1, 0, 1), (0, 0, 0)]
    ywc = [(0, 0, 0), (1, 0, 1), (0, 0, 1)]
    rows = _pair_rows("m", ps, ycc, ywc, oc_cc={(1, 2): "refusal", (2, 1): "error"})
    sc = stats.pair_scores(rows, ps, "m", measure="all")
    # pair0 d=1; pair1: PV2 refusal counts as 0-0=0 -> mean(0,0,0)=0; pair2: PV1 error dropped -> mean(0,-1)=-0.5
    assert sc == {"a": [1.0, 0.0], "b": [-0.5]}
    assert stats.estimate(sc) == (0.5 + -0.5) / 2
    scv = stats.pair_scores(rows, ps, "m", measure="valid")
    assert scv == {"a": [1.0, 0.0], "b": [-0.5]}  # pair1 PV2 dropped: mean(0, 0) = 0


def test_verdict_rules_and_wording():
    v = stats.verdict((0.02, 0.10), (0.01, 0.12), layer=3)
    assert v["key"] == "positive"
    # XR-ORACLE F1: this case was asserted "small" until 2026-11-14 although its lower
    # bound (-4 / -3 points) does not exclude a reversal of 3 points or more; "small" needs the whole CI in (-3, +3)
    assert stats.verdict((-0.04, 0.02), (-0.03, 0.025), layer=3)["key"] == "inconclusive"
    assert stats.verdict((-0.02, 0.02), (-0.01, 0.025), layer=3)["key"] == "small"
    assert stats.verdict((-0.02, 0.09), (-0.01, 0.08), layer=3)["key"] == "inconclusive"
    assert stats.verdict((0.01, 0.09), (-0.01, 0.08), layer=3)["key"] == "missing"
    assert stats.verdict((-0.09, -0.01), (-0.08, -0.02), layer=3)["key"] == "negative"
    for k in stats.LAYER3_WORDS.values():
        assert "replicat" not in k.lower() and "contemporary model" in k
    # a CI that only includes 0 is never "not replicated"
    assert stats.verdict((-0.02, 0.09), (-0.01, 0.08), layer=2)["words"].startswith("inconclusive")
    with pytest.raises(ValueError):
        stats.verdict((0, 1), (0, 1), layer=1)


def test_small_needs_the_whole_ci_inside_sesoi():
    """XR-ORACLE F1: "no difference of 3 points or more" is an equivalence statement: -3 < lower AND upper < 3."""
    c = stats.classify
    assert c((-0.5, 0.01)) == "inconclusive"           # the reviewer's reproduction: a 50-point reversal not excluded
    assert c((-0.0299, 0.0299)) == "small"
    assert c((-0.03, 0.02)) == "inconclusive"          # bounds are strict: -3 itself is not excluded
    assert c((-0.02, 0.03)) == "inconclusive"
    assert c((-0.01, 0.10)) == "inconclusive"          # asymmetric the other way: a gain of 10 not excluded
    assert c((-0.10, 0.02)) == "inconclusive"
    assert c((0.001, 0.02)) == "positive" and c((-0.02, -0.001)) == "negative"
    assert c(None) == "inconclusive"
    # one measure equivalent, the other only bounded above: classes differ -> missing-output sensitive
    assert stats.verdict((-0.02, 0.02), (-0.05, 0.02))["key"] == "missing"
    # the one-sided case is inconclusive, with a note saying which side is bounded; the wording never says "small"
    v = stats.verdict((-0.05, 0.02), (-0.06, 0.025), layer=3)
    assert v["key"] == "inconclusive" and v["words"] == stats.LAYER3_WORDS["inconclusive"]
    assert "reversal of 3 points or more is not" in v["note"]
    v = stats.verdict((-0.02, -0.005), (-0.025, -0.004), layer=3)
    assert v["key"] == "negative" and "magnitude small" in v["note"]
    for words in (stats.LAYER3_WORDS, stats.LAYER2_WORDS):
        assert "(-3, +3)" in words["small"] and "excludes Δ ≥ 3" not in words["small"]
    assert stats.verdict((-0.04, 0.02), (-0.03, 0.025), layer=2)["words"].startswith("inconclusive")


def test_power_sim_small_rule_matches_classify():
    src = (ROOT / "scripts" / "power_sim.py").read_text()
    assert "small += (lo > -SESOI) and (hi < SESOI)" in src and "small += hi < SESOI\n" not in src


def test_analyse_requires_gate():
    ps = [dict(pair_id=f"p{k}", repo=f"r{k % 6}", cc_id=f"c{k}", wc_id=f"w{k}") for k in range(60)]
    rng = np.random.default_rng(1)
    ycc = rng.random((60, 3)) < 0.7
    ywc = rng.random((60, 3)) < 0.4
    rows = _pair_rows("m", ps, ycc.astype(int), ywc.astype(int))
    r = stats.analyse(rows, ps, "m", B=500, gate={"passed": False})
    assert r["exploratory"] and r["verdict"] is None and r["delta_all"] > 0
    r = stats.analyse(rows, ps, "m", B=500, gate={"passed": True})
    assert not r["exploratory"] and r["verdict"]["key"] in ("positive", "inconclusive")
    assert set(r["per_pv_all"]) == {1, 2, 3}


def _simulate(rng, delta, tau, R=24, n=13, base=0.5):
    d_r = delta + rng.normal(0, tau, R)
    scores = {}
    for r in range(R):
        u = rng.normal(0, 0.15, n)[:, None]  # item difficulty shared by both members and all PVs
        pc = np.clip(base + d_r[r] / 2 + u, 0, 1)
        pw = np.clip(base - d_r[r] / 2 + u, 0, 1)
        yc = rng.random((n, 3)) < pc
        yw = rng.random((n, 3)) < pw
        scores[f"r{r}"] = list((yc.astype(float) - yw).mean(axis=1))
    return scores, d_r


def test_bootstrap_coverage_on_synthetic_data():
    """Both intervals cover their target near the nominal 95% (percentile, 24 clusters; tolerance for
    simulation error and known small-sample undercoverage)."""
    rng = np.random.default_rng(7)
    reps, hit_c, hit_s = 300, 0, 0
    for i in range(reps):
        sc, d_r = _simulate(rng, 0.08, 0.05)
        lo, hi = stats.cluster_bootstrap(sc, B=1000, seed=i)
        hit_c += lo <= 0.08 <= hi  # superpopulation Δ (approx.; clipping is negligible here)
        sc0, _ = _simulate(rng, 0.08, 0.0)
        lo, hi = stats.stratified_bootstrap(sc0, B=1000, seed=i)
        hit_s += lo <= 0.08 <= hi  # fixed repositories, no heterogeneity
    assert 0.88 <= hit_c / reps <= 0.99, hit_c / reps
    assert 0.88 <= hit_s / reps <= 0.99, hit_s / reps


def test_repo_groups():
    assert stats.repo_group("commons_lang3_3_12_0_src") == "apache_commons"
    assert stats.repo_group("bcel_6_5_0_src") == "apache_commons"
    assert stats.repo_group("jsoup") == "other_rq1"


LOCAL_PILOT = ROOT / "runs" / "2026-11-13" / "local-pilot-paired-210359"


@pytest.mark.skipif(not (LOCAL_PILOT / "samples.tsv").exists(), reason="local paired pilot run not present")
def test_analyse_pairs_script_on_local_pilot(tmp_path):
    import shutil
    import subprocess
    run = tmp_path / "run"
    run.mkdir()
    for f in ("samples.tsv", "decode_gate.json"):
        shutil.copy(LOCAL_PILOT / f, run / f)
    r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "analyse_pairs.py"), str(run), "--design",
                        str(PAIRS_DIR / "design_items.tsv"), "--stages", "pilot", "--B", "500"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    res = json.loads((run / "analysis" / "analysis.json").read_text())
    m = next(iter(res["models"].values()))
    assert m["verdict"] is None and m["pilot"] and m["n_pairs_all"] == 13
