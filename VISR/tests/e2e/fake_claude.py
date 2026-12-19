#!/usr/bin/env python3
"""Stands in for `claude -p` in the end-to-end test: records its arguments and prompt, and
streams a fixed verdict in Claude Code's stream-json format."""
import json
import os
import sys

prompt = sys.stdin.read()
out = os.environ.get("FAKE_CLAUDE_LOG", "/tmp/fake_claude.log")
with open(out, "a", encoding="utf-8") as f:
    f.write(json.dumps({"args": sys.argv[1:], "prompt": prompt}) + "\n")
answer = os.environ.get("FAKE_CLAUDE_ANSWER", "VERDICT: UPGRADE\nBetter ring.\n+ 20 life\n> Equip it.")
for chunk in (answer[:10], answer[10:]):
    print(json.dumps({"type": "stream_event", "event": {"type": "content_block_delta",
                                                        "delta": {"type": "text_delta", "text": chunk}}}), flush=True)
print(json.dumps({"type": "result", "result": answer, "total_cost_usd": 0, "duration_ms": 5}), flush=True)
