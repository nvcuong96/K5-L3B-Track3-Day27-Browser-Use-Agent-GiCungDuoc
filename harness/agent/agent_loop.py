"""Mô-đun [6] — Vòng suy luận 1 bước gọi LLM thật có đo lường (`harness/agent/agent_loop.py`)."""
from __future__ import annotations

from typing import Any, Callable, Mapping

from harness.runtime.types import Snapshot, StepContext

_VALID_ACTION_TYPES = frozenset({
    "click_ref",
    "fill_ref",
    "select_ref",
    "check_ref",
    "navigate",
    "visual_triage_shelf",
    "set_lock_wheels",
    "request_handoff",
    "handoff",
    "wait",
    "done",
})


def _extract_valid_action(resp: Any) -> dict[str, Any] | None:
    if not isinstance(resp, Mapping):
        return None
    parsed = resp.get("parsed")
    if isinstance(parsed, Mapping) and str(parsed.get("type") or "").strip() in _VALID_ACTION_TYPES:
        return dict(parsed)
    return None


def run_agent_step(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    llm_tools: Mapping[str, Callable[..., Any]],
) -> dict[str, Any] | None:
    """Thực thi vòng suy luận 1 bước qua `llm_tools` (tối đa 3 lần gọi/bước, có retry sửa JSON / tránh gọi thị giác khi chưa có ảnh)."""
    sys_p = llm_tools["compose_system_prompt"](route.get("context_id"))
    user_text = str(ctx.get("compressed_prompt") or "")
    model = str(route.get("model") or "")
    effort = str(route.get("reasoning_effort") or "default")
    max_out = route.get("max_output_tokens")
    temp = route.get("temperature")
    send_img = bool(route.get("send_image", False) and not route.get("use_visual_decision", False))
    img_count = sum(1 for r in (snapshot.get("refs") or []) if isinstance(r, Mapping) and r.get("role") == "img")

    resp = llm_tools["call_chat"](
        system_prompt=sys_p,
        user_text=user_text,
        model=model,
        reasoning_effort=effort,
        max_output_tokens=max_out,
        temperature=temp,
        send_image=send_img,
    )
    action = _extract_valid_action(resp)
    if action is not None:
        # Chặn gọi visual_triage_shelf khi chưa có ảnh kệ trên trang (tránh VISION_FAILED tức thì)
        if action.get("type") == "visual_triage_shelf" and img_count < 2:
            fix_prompt = (
                f"{user_text}\n\n"
                "[LƯU Ý]: Trang hiện chưa hiển thị ảnh trên kệ (chưa bật đèn hoặc đang mở cận cảnh che kệ). "
                "KHÔNG gọi `visual_triage_shelf` lúc này — hãy chọn 1 hành động `click_ref` hợp lệ để bật đèn hoặc đóng cận cảnh."
            )
            retry_vis = llm_tools["call_chat"](
                system_prompt=sys_p,
                user_text=fix_prompt,
                model=model,
                reasoning_effort=effort,
                max_output_tokens=max_out,
                temperature=temp,
                send_image=False,
            )
            fixed = _extract_valid_action(retry_vis)
            if fixed is not None and fixed.get("type") != "visual_triage_shelf":
                return fixed
            return {"type": "wait", "reason": "chưa có ảnh kệ để gọi visual_triage_shelf"}
        return action

    # Nếu câu trả lời đầu tiên lỗi JSON hoặc thiếu khóa "type" hợp lệ -> thử sửa lại 1 lần (vẫn <= 2/3 calls/bước)
    raw_txt = str(resp.get("text") or "") if isinstance(resp, Mapping) else ""
    repair_prompt = (
        f"{user_text}\n\n"
        f"[SỬA ĐỊNH DẠNG]: Phản hồi trước không phải JSON hành động hợp lệ ({raw_txt[:120]!r}). "
        "Hãy trả về DUY NHẤT 1 JSON object hợp lệ với trường \"type\" thuộc 1 trong 8 mẫu đã quy định."
    )
    retry_resp = llm_tools["call_chat"](
        system_prompt=sys_p,
        user_text=repair_prompt,
        model=model,
        reasoning_effort=effort,
        max_output_tokens=max_out,
        temperature=temp,
        send_image=False,
    )
    return _extract_valid_action(retry_resp)
