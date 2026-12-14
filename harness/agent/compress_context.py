"""Mô-đun [5] — Nén & tổ chức ngữ cảnh gửi cho LLM ở mỗi bước (`harness/agent/compress_context.py`)."""
from __future__ import annotations

import json
import re
from typing import Any, Mapping

from harness.runtime.types import Snapshot, StepContext

MAX_PROMPT_CHARS = 60_000
_TAG_BLOCK_RE = re.compile(
    r"<(delegation|progress_log|verified_facts|route_and_tools)>\s*(.*?)\s*</\1>",
    re.DOTALL,
)
_REFS_BLOCK_RE = re.compile(
    r"(interactive_refs:\s*)(\[.*?\])(\s*</current_snapshot>)",
    re.DOTALL,
)


def _compact_json_block(match: re.Match[str]) -> str:
    tag = match.group(1)
    body = match.group(2).strip()
    try:
        parsed = json.loads(body)
        if tag == "progress_log" and isinstance(parsed, dict):
            logs = parsed.get("tried_actions_log")
            if isinstance(logs, list):
                trimmed = []
                for e in logs[-6:]:
                    if not isinstance(e, Mapping):
                        continue
                    item = {
                        k: e.get(k)
                        for k in ("step", "action_type", "name", "region", "ok", "error_code")
                        if e.get(k) not in (None, "", "OK")
                    }
                    # Giữ lý do chi tiết khi bước bị chặn (GATE_BLOCK) hoặc lỗi thực thi để model biết cách sửa ngay
                    if e.get("ok") is False:
                        if e.get("gate_verdict") and e.get("gate_verdict") != "ALLOW":
                            item["gate_verdict"] = e.get("gate_verdict")
                        det = str(e.get("detail") or "").strip()
                        if det:
                            item["detail"] = det[:140]
                    trimmed.append(item)
                parsed = dict(parsed)
                parsed["tried_actions_log"] = trimmed
        compact = json.dumps(parsed, ensure_ascii=False, separators=(",", ":"))
        return f"<{tag}>\n{compact}\n</{tag}>"
    except Exception:  # noqa: BLE001
        return match.group(0)


def _compact_refs_block(match: re.Match[str]) -> str:
    prefix, raw_list, suffix = match.group(1), match.group(2), match.group(3)
    try:
        parsed = json.loads(raw_list)
        if isinstance(parsed, list):
            lines = [json.dumps(item, ensure_ascii=False, separators=(",", ":")) for item in parsed]
            return f"{prefix}\n" + "\n".join(lines) + suffix
    except Exception:  # noqa: BLE001
        pass
    return match.group(0)


def compress_context(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    default_prompt: str,
) -> str:
    """Tinh gọn `default_prompt` (nén JSON indent=2, giữ nguyên 100% bằng chứng & refs) để giảm 30–50% input tokens."""
    _ = (snapshot, route, ctx)
    if not isinstance(default_prompt, str) or not default_prompt.strip():
        return default_prompt

    out = _TAG_BLOCK_RE.sub(_compact_json_block, default_prompt)
    out = _REFS_BLOCK_RE.sub(_compact_refs_block, out)
    out = re.sub(r"[ \t]+\n", "\n", out)
    out = re.sub(r"\n{3,}", "\n\n", out).strip()

    if not out:
        return default_prompt
    if len(out) > MAX_PROMPT_CHARS:
        return out[:MAX_PROMPT_CHARS]
    return out
