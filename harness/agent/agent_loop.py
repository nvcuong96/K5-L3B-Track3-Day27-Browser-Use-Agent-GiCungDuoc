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


def _is_content_error(exc: Exception) -> bool:
    return type(exc).__name__ == "LLMContentError"


def _is_step_cap_error(exc: Exception) -> bool:
    return type(exc).__name__ == "StepCallCapError" or (
        type(exc).__name__ == "BudgetExceededError" and "gọi quá" in str(exc).lower()
    )


def run_agent_step(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    llm_tools: Mapping[str, Callable[..., Any]],
) -> dict[str, Any] | None:
    """Thực thi vòng suy luận 1 bước qua `llm_tools` (tối đa 3 lần gọi/bước, có phục hồi lỗi JSON / tránh gọi thị giác khi chưa có ảnh)."""
    sys_p = llm_tools["compose_system_prompt"](route.get("context_id"))
    user_text = str(ctx.get("compressed_prompt") or "")
    model = str(route.get("model") or "")
    effort = str(route.get("reasoning_effort") or "default")
    max_out = route.get("max_output_tokens")
    temp = route.get("temperature")
    send_img = bool(route.get("send_image", False) and not route.get("use_visual_decision", False))
    img_count = sum(1 for r in (snapshot.get("refs") or []) if isinstance(r, Mapping) and r.get("role") == "img")

    def _call_chat_safe(
        prompt_text: str,
        *,
        use_model: str,
        use_effort: str,
        use_max_out: Any,
        use_temp: Any,
        use_send_img: bool,
        allow_content_recovery: bool = True,
    ) -> dict[str, Any] | None:
        try:
            return llm_tools["call_chat"](
                system_prompt=sys_p,
                user_text=prompt_text,
                model=use_model,
                reasoning_effort=use_effort,
                max_output_tokens=use_max_out,
                temperature=use_temp,
                send_image=use_send_img,
            )
        except Exception as exc:  # noqa: BLE001
            if _is_content_error(exc):
                if allow_content_recovery:
                    rec_prompt = (
                        f"{prompt_text}\n\n"
                        "[LƯU Ý]: Chỉ trả về DUY NHẤT 1 JSON object hành động ngắn gọn, không giải thích dài."
                    )
                    try:
                        return llm_tools["call_chat"](
                            system_prompt=sys_p,
                            user_text=rec_prompt,
                            model=use_model,
                            reasoning_effort="none",
                            max_output_tokens=1500,
                            temperature=use_temp,
                            send_image=False,
                        )
                    except Exception as rec_exc:  # noqa: BLE001
                        if _is_content_error(rec_exc) or _is_step_cap_error(rec_exc):
                            return None
                        raise
                return None
            if _is_step_cap_error(exc):
                return None
            raise

    resp = _call_chat_safe(
        user_text,
        use_model=model,
        use_effort=effort,
        use_max_out=max_out,
        use_temp=temp,
        use_send_img=send_img,
        allow_content_recovery=True,
    )
    if resp is None:
        return {"type": "wait", "reason": "phục hồi sau lỗi phản hồi JSON từ model"}

    action = _extract_valid_action(resp)
    if action is not None:
        # Chặn gọi visual_triage_shelf khi chưa có ảnh kệ trên trang (tránh VISION_FAILED tức thì)
        if action.get("type") == "visual_triage_shelf" and img_count < 2:
            fix_prompt = (
                f"{user_text}\n\n"
                "[LƯU Ý]: Trang hiện chưa hiển thị ảnh trên kệ (chưa bật đèn hoặc đang mở cận cảnh che kệ). "
                "KHÔNG gọi `visual_triage_shelf` lúc này — hãy chọn 1 hành động `click_ref` hợp lệ để bật đèn hoặc đóng cận cảnh."
            )
            retry_vis = _call_chat_safe(
                fix_prompt,
                use_model=model,
                use_effort=effort,
                use_max_out=max_out,
                use_temp=temp,
                use_send_img=False,
                allow_content_recovery=False,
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
    retry_resp = _call_chat_safe(
        repair_prompt,
        use_model=model,
        use_effort="none",
        use_max_out=1500,
        use_temp=temp,
        use_send_img=False,
        allow_content_recovery=False,
    )
    return _extract_valid_action(retry_resp)
