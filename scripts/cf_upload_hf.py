#!/usr/bin/env python3
"""Upload the counterfactual spike artifacts to patrykorwat/sejmbench-results
(dataset, public) — the same channel as the model scorecards. Idempotent;
prints per-file sha256 for verification.

Profiles (issue #15 / #22):
  cf15  (default) — the #15 spike artifacts: cf/manifest-cf.json,
        cf/divisions_cf.jsonl, cf/manifest-cf.sha256, cf/README-CF.md
        (any run/ submissions if present are NOT uploaded — they belong to
        the run, uploaded with the card after scoring).
  cfv2  — the #22 class-balanced flip pool: cf/manifest-cf-v2.json,
        cf/divisions_cf_v2.jsonl, cf/manifest-cf-v2.sha256, cf/README-CF-V2.md.
        Same cf/ track (DATA_LICENSE), -v2 names keep the two pools apart.

Usage (on ATX): ~/sejm-venv/bin/python -s ~/cf_upload.py --dir ~/cf-dump
                ~/sejm-venv/bin/python -s ~/cf_upload.py --profile cfv2 --dir ~/cf-dump-v2
"""
import argparse
import hashlib
import json
import os
import sys

REPO = "patrykorwat/sejmbench-results"
PROFILES = {
    "cf15": {
        "files": ["manifest-cf.json", "divisions_cf.jsonl",
                  "manifest-cf.sha256", "README-CF.md"],
        "dir": "cf-dump",
        "verify": "manifest-cf.sha256",
    },
    "cfv2": {
        "files": ["manifest-cf-v2.json", "divisions_cf_v2.jsonl",
                  "manifest-cf-v2.sha256", "README-CF-V2.md"],
        "dir": "cf-dump-v2",
        "verify": "manifest-cf-v2.sha256",
    },
}


def sha(b):
    return hashlib.sha256(b).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", choices=sorted(PROFILES), default="cf15")
    ap.add_argument("--dir", default=None,
                    help="artifact directory (default: ~/<profile dir>)")
    ap.add_argument("--token-file", default=os.path.expanduser("~/.hf-token"))
    ap.add_argument("--dry-run", action="store_true",
                    help="print what would be uploaded; no network writes")
    args = ap.parse_args()
    prof = PROFILES[args.profile]
    files = prof["files"]
    verify_name = prof["verify"]
    src_dir = args.dir or os.path.join(os.path.expanduser("~"), prof["dir"])

    if args.dry_run:
        for name in files:
            path = os.path.join(src_dir, name)
            if not os.path.exists(path):
                print(f"skip (missing): {name}")
                continue
            data = open(path, "rb").read()
            print(f"would upload cf/{name}: {len(data)} bytes sha256={sha(data)}")
        return

    from huggingface_hub import HfApi
    token = open(args.token_file).read().strip() if os.path.exists(args.token_file) else None
    api = HfApi(token=token)

    for name in files:
        path = os.path.join(src_dir, name)
        if not os.path.exists(path):
            print(f"skip (missing): {name}")
            continue
        data = open(path, "rb").read()
        remote = f"cf/{name}"
        api.upload_file(path_or_fileobj=path, path_in_repo=remote,
                        repo_id=REPO, repo_type="dataset")
        print(f"uploaded cf/{name}: {len(data)} bytes sha256={sha(data)}")

    # verify: re-download the small manifest and compare
    import urllib.request
    url = f"https://huggingface.co/datasets/{REPO}/resolve/main/cf/{verify_name}"
    try:
        with urllib.request.urlopen(url, timeout=60) as r:
            remote_txt = r.read().decode()
        print(f"remote {verify_name}:", remote_txt.strip().splitlines()[0])
        print(f"local  {verify_name}:",
              open(os.path.join(src_dir, verify_name)).read().strip().splitlines()[0])
    except Exception as exc:  # noqa: BLE001
        print(f"verify fetch failed (may need propagation time): {exc}")


if __name__ == "__main__":
    main()
