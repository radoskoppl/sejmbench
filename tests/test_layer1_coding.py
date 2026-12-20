"""Unit tests: layer-1 hand-coding sheets + agreement metrics (#2).

Pins the instrument semantics: deterministic sheets (row_id = stable hash,
blind to the classifier, different seeded order per pass), strict label
validation (unknown bucket is an error; blank = not coded yet), and the
agreement math (Cohen's kappa on hand-computed examples).
"""

import csv
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))), "scripts"))

import layer1_agreement as ag  # noqa: E402
import layer1_coding_sheets as sheets  # noqa: E402


# --- sheets ------------------------------------------------------------------

def test_sample_has_200_unique_row_ids():
    rows = sheets.read_sample()
    assert len(rows) == 200
    assert len({r["row_id"] for r in rows}) == 200


def test_row_id_is_order_independent_hash():
    import unicodedata
    assert sheets.row_id("całość projektu ustawy") == sheets.row_id("całość projektu ustawy")
    assert sheets.row_id("całość projektu ustawy") != sheets.row_id("całość projektu uchwały")
    # NFC-normalized: canonically equivalent strings share an id
    assert sheets.row_id("całość") == sheets.row_id(unicodedata.normalize("NFD", "całość"))


def test_committed_sheets_match_regeneration():
    rows = sheets.read_sample()
    files = sheets.paths()
    for p, path in files.items():
        committed = open(path, encoding="utf-8", newline="").read()
        assert sheets.sheet_structure_ok(committed, sheets.sheet_text(rows, p))


def test_sheet_structure_allows_coded_cells():
    rows = sheets.read_sample()
    blank = sheets.sheet_text(rows, 1)
    coded = blank.replace(",,\r\n", ",bill_whole,\r\n", 1)
    assert coded != blank
    assert sheets.sheet_structure_ok(coded, blank)


def test_sheet_structure_rejects_changed_description():
    rows = sheets.read_sample()
    blank = sheets.sheet_text(rows, 1)
    import io
    parsed = list(csv.reader(io.StringIO(blank, newline="")))
    parsed[1][1] = parsed[1][1] + " (edited)"
    buf = io.StringIO(newline="")
    csv.writer(buf).writerows(parsed)
    assert not sheets.sheet_structure_ok(buf.getvalue(), blank)


def test_sheet_shape_is_blind_and_blank():
    rows = sheets.read_sample()
    text = sheets.sheet_text(rows, 1)
    parsed = list(csv.DictReader(text.splitlines()))
    assert len(parsed) == 200
    assert list(parsed[0].keys()) == ["row_id", "description", "bucket", "notes"]
    assert all(r["bucket"] == "" and r["notes"] == "" for r in parsed)
    assert all("divisions" not in k for k in parsed[0])


def test_pass_orders_differ():
    rows = sheets.read_sample()
    o1 = [r["row_id"] for r in csv.DictReader(sheets.sheet_text(rows, 1).splitlines())]
    o2 = [r["row_id"] for r in csv.DictReader(sheets.sheet_text(rows, 2).splitlines())]
    assert sorted(o1) == sorted(o2)
    assert o1 != o2


def test_sheet_is_deterministic():
    rows = sheets.read_sample()
    assert sheets.sheet_text(rows, 1) == sheets.sheet_text(rows, 1)
    assert sheets.sheet_text(rows, 2) == sheets.sheet_text(rows, 2)


# --- kappa / comparison math -------------------------------------------------

def test_kappa_perfect_agreement():
    a = ["x", "x", "y", "y"]
    assert ag.cohen_kappa(a, list(a)) == 1.0


def test_kappa_hand_computed():
    # po = 0.5; totals x=6/8, y=2/8 -> pe = 0.5625 + 0.0625 = 0.625
    # kappa = (0.5 - 0.625) / (1 - 0.625) = -1/3
    a = ["x", "x", "x", "x"]
    b = ["x", "x", "y", "y"]
    assert ag.cohen_kappa(a, b) == -0.3333


def test_kappa_empty_is_none():
    assert ag.cohen_kappa([], []) is None


def test_compare_ignores_uncoded_rows():
    left = {"a": "x", "b": None, "c": "y"}
    right = {"a": "x", "b": "x", "c": "z"}
    c = ag.compare(left, right)
    assert c["n"] == 2
    assert c["agreement_count"] == 1
    assert c["disagreement_ids"] == ["c"]


def test_compare_all_blank_is_none():
    assert ag.compare({"a": None}, {"a": None}) is None


# --- strict validation -------------------------------------------------------

def _write(path, rows):
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["row_id", "description", "bucket", "notes"])
        for r in rows:
            w.writerow(r)


def test_read_sheet_rejects_unknown_bucket(tmp_path):
    p = tmp_path / "p.csv"
    _write(p, [["L1-a", "d", "bogus_bucket", ""]])
    try:
        ag.read_sheet(str(p), {"L1-a"}, ["bill_whole", "unspecified"])
    except ValueError as exc:
        assert "unknown bucket" in str(exc)
    else:
        raise AssertionError("unknown bucket accepted")


def test_read_sheet_rejects_row_set_mismatch(tmp_path):
    p = tmp_path / "p.csv"
    _write(p, [["L1-a", "d", "", ""]])
    try:
        ag.read_sheet(str(p), {"L1-a", "L1-b"}, ["unspecified"])
    except ValueError:
        pass
    else:
        raise AssertionError("row set mismatch accepted")


def test_read_sheet_rejects_duplicate_row_id(tmp_path):
    p = tmp_path / "p.csv"
    _write(p, [["L1-a", "d", "", ""], ["L1-a", "d2", "", ""]])
    try:
        ag.read_sheet(str(p), {"L1-a"}, ["unspecified"])
    except ValueError:
        pass
    else:
        raise AssertionError("duplicate row_id accepted")


# --- end-to-end metrics on a synthetic sample --------------------------------

def test_compute_end_to_end(tmp_path, monkeypatch):
    # three-row synthetic universe; ids follow the sheet id scheme
    descs = ["całość projektu ustawy", "wniosek o odrzucenie", "nie wiem co to"]
    ids = [sheets.row_id(d) for d in descs]
    sample = tmp_path / "sample.csv"
    with open(sample, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["description", "divisions"])
        for d in descs:
            w.writerow([d, 3])
    p1 = tmp_path / "pass1.csv"
    p2 = tmp_path / "pass2.csv"
    # pass1: code matches the classifier exactly; pass2 disagrees on row 2
    _write(p1, [[ids[0], descs[0], "bill_whole", ""],
                [ids[1], descs[1], "rejection", ""],
                [ids[2], descs[2], "unspecified", ""]])
    _write(p2, [[ids[0], descs[0], "bill_whole", ""],
                [ids[1], descs[1], "unspecified", ""],
                [ids[2], descs[2], "unspecified", ""]])
    monkeypatch.setattr(ag, "SAMPLE_PATH", str(sample))
    monkeypatch.setattr(ag, "SHEET_PATHS", {1: str(p1), 2: str(p2)})
    m = ag.compute()
    assert m["status"] == "complete"
    assert m["rows_total"] == 3 and m["coded_both"] == 3
    assert m["pass1_vs_pass2"]["agreement_count"] == 2
    assert [x["row_id"] for x in m["pass1_vs_pass2"]["disagreements"]] == [ids[1]]
    assert m["code_vs_pass1"]["agreement_rate"] == 1.0
    assert m["code_vs_pass2"]["agreement_count"] == 2


def test_compute_pending_when_one_blank(tmp_path, monkeypatch):
    descs = ["całość projektu ustawy"]
    ids = [sheets.row_id(d) for d in descs]
    sample = tmp_path / "sample.csv"
    with open(sample, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["description", "divisions"])
        w.writerow([descs[0], 3])
    p1 = tmp_path / "pass1.csv"
    p2 = tmp_path / "pass2.csv"
    _write(p1, [[ids[0], descs[0], "bill_whole", ""]])
    _write(p2, [[ids[0], descs[0], "", ""]])
    monkeypatch.setattr(ag, "SAMPLE_PATH", str(sample))
    monkeypatch.setattr(ag, "SHEET_PATHS", {1: str(p1), 2: str(p2)})
    m = ag.compute()
    assert m["status"] == "pending_hand_coding"
    assert m["coded_pass1"] == 1 and m["coded_pass2"] == 0
    assert m["pass1_vs_pass2"] is None
    assert m["code_vs_pass1"]["n"] == 1
    assert m["code_vs_pass2"] is None


def test_committed_metrics_match_recomputation():
    committed = open(ag.METRICS_PATH, encoding="utf-8").read()
    assert committed == ag.dump(ag.compute())
