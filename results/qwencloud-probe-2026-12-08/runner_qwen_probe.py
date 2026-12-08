#!/usr/bin/env python3
"""Probe driver: run runner_qwen's harness path for OTHER QwenCloud models.

Usage: python3 runner_qwen_probe.py <model_id>
Writes to tag-separated artifacts (never touches arm-2 qwen4-35b files):
  records-qwenprobe-<tag>-public.jsonl / status-...json / submission-qwenprobe-<tag>/
Cred/endpoint from /opt/data/.env via runner_qwen.load_cred (QWEN_MODEL env override).
"""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("rq", os.path.join(HERE, "runner_qwen.py"))
rq = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rq)

model = sys.argv[1]
tag = model.replace(".", "")
os.environ["QWEN_MODEL"] = model
rq.RECORDS = os.path.join(HERE, f"records-qwenprobe-{tag}-public.jsonl")
rq.STATUS = os.path.join(HERE, f"status-qwenprobe-{tag}.json")
rq.SUB_DIR = os.path.join(HERE, f"submission-qwenprobe-{tag}")
sys.exit(rq.main())
