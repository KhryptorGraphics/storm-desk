"""``storm-research`` — the STORM research pipelines from a shell.

    storm-research check                       which keys are set, which providers/retrievers can run
    storm-research providers | retrievers      the registries
    storm-research research "TOPIC" [options]  run STORM Wiki to completion and print where the article is

``research`` blocks until the run finishes (minutes), printing each stage to stderr, then prints the
``article_dir`` and the files in it.  Exit status 0 on success, 1 when the run failed or was cancelled.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

from . import service as S


def _models(pairs):
    out = {}
    for p in pairs or []:
        role, sep, model = p.partition("=")
        if not sep or role not in S.STORM_ROLES:
            raise SystemExit(f"--model wants ROLE=MODEL with ROLE one of {', '.join(S.STORM_ROLES)}")
        out[role] = model
    return out


def _research(a) -> int:
    fields = {
        "topic": a.topic, "retriever": a.retriever, "lm_provider": a.provider, "lm_models": _models(a.model),
        "search_top_k": a.search_top_k, "retrieve_top_k": a.retrieve_top_k, "max_thread_num": a.max_thread_num,
        "max_conv_turn": a.max_conv_turn, "max_perspective": a.max_perspective,
    }
    job_id = S.start_storm(fields)
    print(f"job {job_id}: {a.topic}", file=sys.stderr)
    seen = 0
    while True:
        st = S.run_status(job_id, last_events=10_000)
        for ev in st["recent_events"][seen:]:
            print(f"  [{ev['stage']}] {ev['message']}", file=sys.stderr)
        seen = len(st["recent_events"])
        if st["status"] in S.TERMINAL:
            break
        time.sleep(2)
    if st["status"] != "completed":
        print(f"run {st['status']}: {st.get('error') or ''}", file=sys.stderr)
        return 1
    art = S.get_article(job_id, inline=False)
    print(json.dumps({"job_id": job_id, "article_dir": art["article_dir"], "article_path": art["article_path"],
                      "files": sorted(os.listdir(art["article_dir"])), "citations": len(art["citations"])},
                     indent=2))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="storm-research", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check", help="which keys are set (never their values)")
    sub.add_parser("providers", help="LLM providers and their default models")
    sub.add_parser("retrievers", help="search retrievers and the keys they need")
    r = sub.add_parser("research", help="run STORM Wiki to completion")
    r.add_argument("topic")
    r.add_argument("--provider", default="nvidia")
    r.add_argument("--retriever", default="searxng")
    r.add_argument("--model", action="append", metavar="ROLE=MODEL", help="per-role model override (repeatable)")
    r.add_argument("--search-top-k", type=int, default=3)
    r.add_argument("--retrieve-top-k", type=int, default=3)
    r.add_argument("--max-conv-turn", type=int, default=3)
    r.add_argument("--max-perspective", type=int, default=3)
    r.add_argument("--max-thread-num", type=int, default=4)
    a = ap.parse_args(argv)
    if a.cmd == "check":
        print(json.dumps(S.check_secrets(), indent=2))
    elif a.cmd == "providers":
        print(json.dumps(S.list_providers(), indent=2))
    elif a.cmd == "retrievers":
        print(json.dumps(S.list_retrievers(), indent=2))
    else:
        return _research(a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
