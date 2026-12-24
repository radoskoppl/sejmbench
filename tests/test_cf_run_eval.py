"""Tests for the counterfactual runner (scripts/cf_run_eval.py).

Issue #22 AC3 needs the runner to execute the class-balanced V2 flip pool
(``divisions_cf_v2.jsonl``), but the runner historically hardcoded the #15
pool filename (``divisions_cf.jsonl``). These tests pin:

* ``--jsonl`` overrides the pool path (V2 pool is runnable), while the
  default stays ``<cf-dump>/divisions_cf.jsonl`` (zero #15 regression);
* ``--dry-run`` is a server-free preflight: it loads the population,
  reports count + well-formedness, and exits 0 WITHOUT contacting the
  server or writing any output — so the pool can be verified before the
  GPU window is committed;
* a malformed row (missing a field the run loop needs) is reported, not
  silently passed to the server loop.

The runner is a GPU integration tool (it POSTs to a basal server), so the
tests exercise the offline ``--dry-run`` path via subprocess; the live
server path is unchanged and covered by the #15 spike record.
"""
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, "scripts", "cf_run_eval.py")


def _row(term, sitting, vn, clubs=("Club A", "Club B"), votes=("za", "przeciw")):
    return {"term": term, "sitting": sitting, "votingNumber": vn,
            "votes": [{"club": c, "vote": v} for c, v in zip(clubs, votes)]}


def _write_jsonl(path, rows):
    with open(path, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")


def _run(args, cwd=ROOT):
    return subprocess.run([sys.executable, RUNNER] + args,
                          capture_output=True, text=True, cwd=cwd, timeout=120)


def test_dry_run_reports_population_and_wellformedness(tmp_path):
    jpath = tmp_path / "pool.jsonl"
    _write_jsonl(jpath, [_row(10, 1, 27), _row(10, 2, 5), _row(9, 3, 11)])
    r = _run(["--jsonl", str(jpath), "--dry-run"])
    assert r.returncode == 0, r.stderr
    assert "population: 3 items" in r.stderr
    assert "well-formed 3" in r.stderr
    assert "malformed 0" in r.stderr


def test_dry_run_flags_malformed_rows(tmp_path):
    good = _row(10, 1, 27)
    bad = {"term": 10, "sitting": 2, "votingNumber": 5}  # missing "votes"
    jpath = tmp_path / "pool.jsonl"
    _write_jsonl(jpath, [good, bad])
    r = _run(["--jsonl", str(jpath), "--dry-run"])
    assert r.returncode == 0, r.stderr
    assert "well-formed 1" in r.stderr
    assert "malformed 1" in r.stderr
    assert "malformed row indices" in r.stderr


def test_jsonl_override_reads_specified_file(tmp_path):
    # A pool at a non-default name/path must be readable via --jsonl.
    jpath = tmp_path / "divisions_cf_v2.jsonl"
    _write_jsonl(jpath, [_row(10, 1, i) for i in range(1, 6)])
    r = _run(["--jsonl", str(jpath), "--dry-run"])
    assert r.returncode == 0, r.stderr
    assert "population: 5 items" in r.stderr


def test_default_path_unchanged_missing_jsonl_errors(tmp_path):
    # Backward compatibility: with no --jsonl, the runner still looks for
    # <cf-dump>/divisions_cf.jsonl and fails clearly when it is absent.
    empty = tmp_path / "cfdump"
    empty.mkdir()
    r = _run(["--cf-dump", str(empty), "--dry-run"])
    assert r.returncode == 1
    assert "divisions_cf.jsonl" in r.stderr
    assert "cf_build.py" in r.stderr


def test_dry_run_no_server_contact_and_no_output(tmp_path):
    # --dry-run must short-circuit BEFORE the server loop and before any
    # output dir / status.json is created, even with an unreachable server.
    jpath = tmp_path / "pool.jsonl"
    _write_jsonl(jpath, [_row(10, 1, 27)])
    outdir = tmp_path / "should-not-exist"
    r = _run(["--jsonl", str(jpath), "--dry-run",
              "--server", "http://localhost:1", "--out", str(outdir)])
    assert r.returncode == 0, r.stderr
    assert not outdir.exists(), "dry-run must not create the output dir"
    assert "DONE" not in r.stderr  # the run loop never executed


def test_dry_run_default_pool_name_is_divisions_cf(tmp_path):
    # The default (no --jsonl) resolves to <cf-dump>/divisions_cf.jsonl;
    # placing a pool there and dry-running proves the default path works.
    cfdump = tmp_path / "cfdump"
    cfdump.mkdir()
    _write_jsonl(cfdump / "divisions_cf.jsonl", [_row(10, 1, 27), _row(10, 2, 5)])
    r = _run(["--cf-dump", str(cfdump), "--dry-run"])
    assert r.returncode == 0, r.stderr
    assert "population: 2 items" in r.stderr