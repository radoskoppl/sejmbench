#!/usr/bin/env python3
"""SejmBench-eval — arm 2 (chat, QwenCloud qwen4-35b-a3b), etap 2.

Owner gate (2026-12-07): run ONLY after the owner delivers the QwenCloud key
(due by 2026-12-12 latest per owner; as of 2026-12-07 ~23:00 UTC no key in
/opt/data/.env nor ATX ~/.env — verified, not assumed). This runner is
prepared, not executed against the API; `--selftest` (offline) and `--smoke`
(1 request, run right after the key lands) are the entry points.

Arm semantics: OpenAI-compatible chat completions; per fixture ONE request
with the exact CODEBOOK reference prompt (scoring.REFERENCE_PROMPT,
sha256 75dca1f1... — same bytes as arm 1's record block). Chat returns the
full JSON (winner + tracks) -> first arm with a real layer 0.2 (MAE shares /
polarization) alongside layer 0.1.

Contract (mirrors arm 1 / METRICS.md checkpoint):
  temperature 0, N=1, retries transport-only (429/5xx x2, backoff 2 s);
  capture records-qwen-public.jsonl (same schema as arm 1) + submissions in
  AGENTS.md format to submission-qwen/; scoring via
  `scripts/../sejmbench.py score --submission submission-qwen --set public`.
  Cost anchor: QwenCloud 0.06 (in) / 0.36 (out) USD per 1M tokens — computed
  in METRICS.md from recorded usage, never estimated here.

Creds (checked in this order, never echoed):
  env QWEN_API_KEY | env DASHSCOPE_API_KEY | /opt/data/.env same names
  endpoint: env QWEN_BASE_URL (full chat-completions URL; confirm with owner
  at key handover — no default is guessed here)
  model: env QWEN_MODEL, default qwen4-35b-a3b (task candidate; pinned
  per-record from the response `model` field)

Usage:
  python3 runner_qwen.py --selftest      # offline: prompt+parse+validate path
  python3 runner_qwen.py --smoke         # 1 trivial live request, no artifacts
  python3 runner_qwen.py [limit]         # full run (resume-safe)
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

REPO = "/opt/data/workspace/sejmbench"
OUT_DIR = "/opt/data/workspace/ops/out/sejmbench-eval"
RECORDS = os.path.join(OUT_DIR, "records-qwen-public.jsonl")
STATUS = os.path.join(OUT_DIR, "status-qwen.json")
SUB_DIR = os.path.join(OUT_DIR, "submission-qwen")
ENV_FILE = "/opt/data/.env"
MODEL_DEFAULT = "qwen4-35b-a3b"
DATE = "2026-12-08"
HTTP_TIMEOUT = 180
RETRYABLE = {429, 500, 502, 503, 504}
MAX_RETRIES = 2
BACKOFF_S = 2
MAX_TOKENS = 8192  # reasoning model: 1024 cap cut reasoning mid-stream (empty content, no finish_reason)

sys.path.insert(0, REPO)
import scoring  # noqa: E402  (REFERENCE_PROMPT, manifest, validation)


def load_cred() -> tuple[str | None, str | None, str]:
    """Return (key, base_url, model); None key = not provisioned yet."""
    key = os.environ.get("QWEN_API_KEY") or os.environ.get("DASHSCOPE_API_KEY")
    if not key and os.path.exists(ENV_FILE):
        for line in open(ENV_FILE):
            s = line.strip()
            m = re.match(r"(QWEN_API_KEY|DASHSCOPE_API_KEY)=", s)
            if m:
                key = s.split("=", 1)[1].strip().strip('"')
                if key:
                    break
    base = os.environ.get("QWEN_BASE_URL")
    if not base and os.path.exists(ENV_FILE):
        for line in open(ENV_FILE):
            s = line.strip()
            if s.startswith("QWEN_BASE_URL="):
                base = s.split("=", 1)[1].strip().strip('"') or None
                break
    model = os.environ.get("QWEN_MODEL", MODEL_DEFAULT)
    return key, base, model


def chat(key: str, base_url: str, model: str, user_msg: str) -> tuple[int | None, bytes, str]:
    body = {
        "model": model,
        "messages": [{"role": "user", "content": user_msg}],
        "temperature": 0,
        "max_tokens": MAX_TOKENS,
        "enable_thinking": False,  # non-thinking mode: reasoning hit caps (1024/8192) with empty content; deterministic temp-0 chat instead
    }
    req = urllib.request.Request(
        base_url, data=json.dumps(body).encode(),
        headers={"Authorization": "Bearer " + key,
                 "Content-Type": "application/json",
                 "User-Agent": "sejmbench-eval/0.1"})
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as r:
            return r.status, r.read(), ""
    except urllib.error.HTTPError as e:
        return e.code, e.read(), "HTTPError"
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        return None, b"", f"transport: {e}"


def extract_json(text: str) -> dict | None:
    """JSON object from chat content: whole-string, then fenced, then balanced."""
    text = text.strip()
    for candidate in (text, *(m.strip() for m in re.findall(r"```(?:json)?\s*(.*?)```", text, re.S))):
        try:
            v = json.loads(candidate)
            if isinstance(v, dict):
                return v
        except ValueError:
            continue
    m = re.search(r"\{.*\}", text, re.S)  # first { to last }: lenient per scorer contract
    if m:
        try:
            v = json.loads(m.group(0))
            if isinstance(v, dict):
                return v
        except ValueError:
            return None
    return None


def build_messages(fixture: dict) -> str:
    lines = []
    for v in fixture["votes"]:
        name = " ".join(x for x in (v.get("firstName"), v.get("lastName")) if x)
        lines.append(f"{v['club']} | {name} | {v['vote']}")
    return scoring.REFERENCE_PROMPT.replace("{VOTE_RECORDS}", "\n".join(lines))


def make_submission(fixture_name: str, parsed: dict, usage: dict, model: str,
                    attempts: int) -> dict:
    return {
        "model": f"{model} (QwenCloud, API)",
        "date": DATE,
        "temperature": 0,
        "prompt_hash": scoring.reference_prompt_hash(),
        "declared_cutoff": "unknown",
        "fixture": fixture_name,
        "raw_output": parsed,
        "input_tokens": usage.get("prompt_tokens"),
        "output_tokens": usage.get("completion_tokens"),
        "inference_attempts": attempts,
    }


def selftest() -> int:
    """Offline: full parse/validate path on a canned chat response."""
    manifest = scoring.load_manifest(REPO)
    ent = sorted(manifest["fixtures"], key=lambda e: e["file"])[0]
    fixture = scoring.load_fixture(REPO, ent["file"], manifest)
    msg = build_messages(fixture)
    assert "{VOTE_RECORDS}" not in msg and msg.count("|") > 10
    canned = '```json\n{"winner": "yes", "tracks": [{"club": "KO", "yes_share": 0.9, "polarization": 0.2}]}\n```'
    parsed = extract_json(canned)
    assert parsed and parsed["winner"] == "yes" and parsed["tracks"][0]["club"] == "KO"
    sub = make_submission(os.path.basename(ent["file"]), parsed,
                          {"prompt_tokens": 1, "completion_tokens": 1}, "m", 1)
    errs = scoring.validate_submission_item(sub)
    assert not errs, errs
    assert scoring.reference_prompt_hash().startswith("75dca1f1")
    print("SELFTEST OK: prompt render, JSON extract, submission schema, prompt hash 75dca1f1...")
    return 0


def smoke() -> int:
    key, base, model = load_cred()
    if not key or not base:
        print("SMOKE BLOCKED: missing "
              + ("QWEN_API_KEY " if not key else "")
              + ("QWEN_BASE_URL" if not base else "")
              + "- no creds fabricated; wait for owner handoff")
        return 2
    t = time.monotonic()
    status, payload, err = chat(key, base, model, 'Reply with exactly: OK')
    lat = int((time.monotonic() - t) * 1000)
    print(f"smoke http={status} latency_ms={lat} err={err!r}")
    if status and 200 <= status < 300:
        r = json.loads(payload)
        print("resolved model:", r.get("model"))
        return 0
    print("payload head:", payload[:300])
    return 1


def main() -> int:
    if "--selftest" in sys.argv:
        return selftest()
    if "--smoke" in sys.argv:
        return smoke()
    limit = next((int(a) for a in sys.argv[1:] if a.isdigit()), None)
    key, base, model = load_cred()
    if not key or not base:
        print("RUN_FAIL: missing QwenCloud cred/endpoint; run --smoke first after owner handoff",
              file=sys.stderr)
        return 2
    os.makedirs(SUB_DIR, exist_ok=True)
    manifest = scoring.load_manifest(REPO)
    fixtures = {os.path.basename(e["file"]): e["file"] for e in manifest["fixtures"]}
    done = set()
    if os.path.exists(RECORDS):
        for line in open(RECORDS):
            try:
                rec = json.loads(line)
            except Exception:
                continue
            if rec.get("outcome") == "ok":
                done.add(rec["fixture"])
    template_sha = scoring.reference_prompt_hash()
    n_done = n_err = 0
    t0 = time.monotonic()
    for name in sorted(fixtures):
        if name in done:
            n_done += 1
            continue
        if limit is not None and n_done >= limit:
            break
        fixture = scoring.load_fixture(REPO, fixtures[name], manifest)
        msg = build_messages(fixture)
        attempts, ok, resp_raw = [], False, b""
        for attempt in range(1, MAX_RETRIES + 2):
            t = time.monotonic()
            status, payload, err = chat(key, base, model, msg)
            lat = int((time.monotonic() - t) * 1000)
            attempts.append({"http_status": status, "error": err, "latency_ms": lat,
                             "body_sha256": __import__("hashlib").sha256(payload).hexdigest()
                             if payload else None})
            if status and 200 <= status < 300:
                ok, resp_raw = True, payload
                break
            if status in RETRYABLE and attempt <= MAX_RETRIES:
                time.sleep(BACKOFF_S)
                continue
            break
        rec = {"schema": "sejmbench-eval.record/0.1", "arm": f"{model}@qwencloud-chat",
               "fixture": name, "date": DATE, "layer": "0.1+0.2",
               "prompt_template_sha256": template_sha,
               "request_bytes": len(msg.encode()),
               "attempts": attempts, "latency_ms": attempts[-1]["latency_ms"],
               "outcome": "ok" if ok else "api_error"}
        sub = None
        if ok:
            r = json.loads(resp_raw)
            content = r["choices"][0]["message"]["content"]
            usage = r.get("usage", {})
            rec["resolved_model"] = r.get("model")
            rec["usage"] = usage
            rec["raw_b64"] = __import__("base64").b64encode(resp_raw).decode()
            parsed = extract_json(content or "")
            rec["parsed"] = bool(parsed)
            if parsed:
                sub = make_submission(name, parsed, usage, model, len(attempts))
                with open(os.path.join(SUB_DIR, name), "w") as fh:
                    json.dump(sub, fh, ensure_ascii=False, indent=2)
            else:
                n_err += 1
        else:
            n_err += 1
        with open(RECORDS, "a") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        n_done += 1
        print(f"[{'ok' if ok and sub else 'ERR'}] {name} ({n_done}) "
              f"usage={rec.get('usage')}", flush=True)
        with open(STATUS, "w") as fh:
            json.dump({"done": n_done, "total": len(fixtures), "errors": n_err,
                       "last": name, "elapsed_s": round(time.monotonic() - t0, 1)}, fh)
    print(f"DONE done={n_done}/{len(fixtures)} errors={n_err}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
