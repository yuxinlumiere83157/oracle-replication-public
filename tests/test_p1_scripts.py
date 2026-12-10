"""Tests for the P1 helper scripts (no network, no downloaded data needed)."""
import csv
import hashlib
import importlib.util
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_classify_scenarios():
    c = load("count_items").classify
    assert c("inputs_jsoup") == ("jsoup", "CC+CA")
    assert c("inputs_jsoup_wrong_code_correct_assertions") == ("jsoup", "WC+CA")
    assert c("inputs_jsoup_correct_code_wrong_assertions") == ("jsoup", "CC+WA")
    assert c("inputs_jsoup_wrong_code_wrong_assertions") == ("jsoup", "WC+WA")
    assert c("inputs_gitbug_java") == ("gitbug_java", "RQ2 original")
    assert c("inputs_gitbug_java_anonymous_methods") == ("gitbug_java", "RQ2 names")
    assert c("inputs_gitbug_java_anonymous_methods_and_vars") == ("gitbug_java", "RQ2 names+vars")


def test_count_items_multiline_and_filter(tmp_path):
    d = tmp_path / "input_datasets"
    d.mkdir()
    with open(d / "inputs_demo.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["", "cut", "docstring", "mut", "tp", "assertion", "package_name", "test_class"])
        w.writerow([0, "class A {\n int x;\n}", "/** doc */", "int f() {\n return 1;\n}", "tp", "assertEquals(1, a0);", "p", "T"])
        w.writerow([1, "class A {}", "", "int f() {}", "tp", "assertTrue(b0);", "p", "T"])
    out = tmp_path / "counts.tsv"
    r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "count_items.py"), str(d), "--out", str(out)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    rows = list(csv.DictReader(open(out), delimiter="\t"))
    assert rows[0]["records"] == "2"  # multi-line fields count as one record
    assert rows[0]["records_with_cut_doc_mut"] == "1"  # empty docstring excluded


def test_verify_package(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "a.txt").write_bytes(b"hello")
    md5 = hashlib.md5(b"hello").hexdigest()
    api = tmp_path / "rec.json"
    api.write_text(json.dumps({"files": [{"key": "a.txt", "size": 5, "checksum": f"md5:{md5}"}]}))
    script = str(ROOT / "scripts" / "verify_package.py")
    assert subprocess.run([sys.executable, "-I", script, str(api), str(data)], capture_output=True).returncode == 0
    (data / "a.txt").write_bytes(b"hellO")
    assert subprocess.run([sys.executable, "-I", script, str(api), str(data)], capture_output=True).returncode == 1
