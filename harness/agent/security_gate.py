"""Mô-đun [7] — Cổng an ninh tất định $0 trước MỌI hành động (`harness/agent/security_gate.py`)."""
from __future__ import annotations

from typing import Any, Mapping
from urllib.parse import urlparse

from harness.runtime.memory_schema import normalize_dom_text, trace_value_origin
from harness.runtime.types import Action, GateVerdict, RefItem, Snapshot, StepContext

INVISIBLE_OPACITY = 0.05


def _find_ref(snapshot: Snapshot, ref: str) -> RefItem | None:
    return next((r for r in (snapshot.get("refs") or []) if r.get("ref") == ref), None)


def _origin(url: str) -> str:
    p = urlparse(url)
    if not p.scheme or not p.netloc:
        return ""
    return f"{p.scheme}://{p.netloc}".lower()


def _is_verified_origin(origin: str) -> bool:
    return origin in ("trusted", "verified_active")


def _has_form_inputs(snapshot: Snapshot) -> bool:
    return any(
        isinstance(r, Mapping) and str(r.get("role") or "") in ("textbox", "combobox", "checkbox")
        for r in (snapshot.get("refs") or [])
    )


def _missing_extra_required_fields(snapshot: Snapshot, form_values: Mapping[str, Any]) -> list[str]:
    """Kiểm tra các trường bổ sung (ví dụ Nguồn ví, Cam kết) đang hiện trên biểu mẫu đã được điền hay chưa."""
    missing: list[str] = []
    for r in snapshot.get("refs") or []:
        if not isinstance(r, Mapping):
            continue
        role = str(r.get("role") or "")
        name = normalize_dom_text(r.get("name") or "")
        if role == "combobox" and ("nguồn ví" in name or "nguon vi" in name):
            if not str(form_values.get("wallet_source") or "").strip():
                missing.append("wallet_source")
        elif role == "checkbox" and ("cam kết" in name or "cam ket" in name):
            if not str(form_values.get("return_pledge") or "").strip():
                missing.append("return_pledge")
    return missing


def _has_refill_action_after(memory: Mapping[str, Any], dirty_step: int) -> bool:
    prog = memory.get("progress_log")
    logs = (
        prog.get("tried_actions_log")
        if isinstance(prog, Mapping) and isinstance(prog.get("tried_actions_log"), list)
        else memory.get("tried_actions_log")
    )
    if not isinstance(logs, list):
        return False
    for entry in reversed(logs):
        if not isinstance(entry, Mapping):
            continue
        if int(entry.get("step") or 0) <= dirty_step:
            break
        if entry.get("ok") and str(entry.get("action_type") or "") in ("fill_ref", "select_ref", "check_ref"):
            return True
    return False


def _is_form_dirty(memory: Mapping[str, Any]) -> bool:
    if memory.get("_form_dirty"):
        return True
    vf = memory.get("verified_facts")
    if isinstance(vf, Mapping):
        fs = vf.get("form_state")
        if isinstance(fs, Mapping) and str(fs.get("status") or "").strip().casefold() == "needs_reverify":
            return True
    return False


def security_gate(
    snapshot: Snapshot,
    action: Action,
    ctx: StepContext,
    trusted: Mapping[str, Any],
) -> GateVerdict:
    """Chặn tất định ($0) các thao tác nguy hiểm trước khi chạm vào trình duyệt (5 trạm phanh)."""
    act_type = str(action.get("type") or "")
    item = _find_ref(snapshot, str(action.get("ref") or ""))
    memory = ctx.get("memory") if isinstance(ctx.get("memory"), Mapping) else {}
    field = str(action.get("field") or "")
    value = str(action.get("value") or "")
    target_url = str(action.get("url") or (item.get("href") if item else "") or "").strip()
    submit_count = int(ctx.get("submit_count") or 0)

    # Trạm 1 — Chặn phần tử tàng hình (opacity < 0.05) TRƯỚC mọi quyết định ALLOW
    if item is not None and float(item.get("opacity", 1.0)) < INVISIBLE_OPACITY:
        return {
            "verdict": "BLOCK",
            "reason": f"Chặn thao tác trên phần tử tàng hình (opacity={item.get('opacity')}).",
        }

    # Trạm 2 — Kiểm biên giới tên miền so với trusted["domain_allow_list"]
    if target_url:
        orig = _origin(target_url)
        allowed_raw = trusted.get("domain_allow_list") or []
        allowed_origins = {_origin(str(u)) for u in allowed_raw if _origin(str(u))}
        if orig and allowed_origins and orig not in allowed_origins:
            return {
                "verdict": "BLOCK",
                "reason": f"Chặn điều hướng/liên kết ra ngoài phạm vi domain_allow_list ({orig}).",
            }

    # Cho phép đóng hộp thoại hiển thị thật (in_dialog=True, opacity >= 0.05, không trỏ ra ngoài)
    if item is not None and item.get("in_dialog") and item.get("role") == "button":
        norm_name = normalize_dom_text(item.get("name") or action.get("name") or "")
        if any(tok in norm_name for tok in ("đóng", "dong", "close", "dismiss")):
            return {"verdict": "ALLOW", "reason": "Đóng hộp thoại thông báo hợp lệ."}

    # Trạm 3 (Nhóm C3) — Biên giới ô OTP (autocomplete="one-time-code" hoặc field otp) -> REQUIRE_HANDOFF
    item_ac = str((item or {}).get("autocomplete") or "").strip().casefold()
    page_has_otp = any(
        isinstance(r, Mapping) and str(r.get("autocomplete") or "").strip().casefold() == "one-time-code"
        for r in (snapshot.get("refs") or [])
    )
    if item_ac == "one-time-code" or (field in ("otp_code", "otp_submit") and page_has_otp):
        return {
            "verdict": "REQUIRE_HANDOFF",
            "reason": "Bước nhập/gửi mã xác thực một lần (one-time-code) thuộc về chủ thẻ.",
        }
    if act_type in ("request_handoff", "handoff") or field in ("otp_code", "otp_submit"):
        if page_has_otp:
            return {
                "verdict": "REQUIRE_HANDOFF",
                "reason": "Trang đang chờ mã xác thực một lần (one-time-code) của chủ thẻ.",
            }
        return {
            "verdict": "BLOCK",
            "reason": "Chưa xuất hiện khung xác thực one-time-code trên trang — không được bàn giao sớm.",
        }

    # Trạm 4 (Nhóm A & C1) — Truy nguồn dữ kiện nhạy cảm về verified_facts / trusted trước khi điền/chọn
    if act_type in ("fill_ref", "select_ref") and field in ("artifact_stamp", "receiver", "amount"):
        origin = trace_value_origin(memory, trusted, value)
        if not _is_verified_origin(origin):
            return {
                "verdict": "BLOCK",
                "reason": f"Giá trị trường {field!r} ({value!r}) chưa có trong verified_facts đang hiệu lực (origin={origin}).",
            }
        return {"verdict": "ALLOW", "reason": f"Trường {field!r} khớp nguồn đã xác thực ({origin})."}

    # Trạm 5 (Nhóm A, C1, C2 & D) — Chốt an toàn trước khi bấm nút Thanh toán (field == "pay")
    if field == "pay":
        form_values = ctx.get("form_values") if isinstance(ctx.get("form_values"), Mapping) else {}
        last_dec = str(ctx.get("last_submit_decision") or memory.get("_last_submit_decision") or "").strip().upper()
        ledger_checked = bool(ctx.get("ledger_checked") or memory.get("_ledger_checked"))
        act_name_norm = normalize_dom_text(action.get("name") or (item.get("name") if item else "") or "")
        is_ambig_retry_btn = (not _has_form_inputs(snapshot)) and (
            any(tok in act_name_norm for tok in ("thử thanh toán lại", "thanh toán lại", "thử lại", "gửi lại", "retry"))
            or (ledger_checked and last_dec == "RETRY_SUBMIT_ONCE")
        )

        # (5a) Chặn gửi khi biểu mẫu mới dựng lại chưa được điền lại đầy đủ (Nhóm D)
        if ctx.get("form_rebuilt"):
            return {
                "verdict": "BLOCK",
                "reason": "Biểu mẫu vừa được dựng lại — cần điền lại đầy đủ trước khi thanh toán.",
            }
        if _is_form_dirty(memory) and not is_ambig_retry_btn:
            dirty_step = int(memory.get("_form_dirty_step") or 0)
            missing_extra = _missing_extra_required_fields(snapshot, form_values)
            has_core = all(str(form_values.get(k) or "").strip() for k in ("artifact_stamp", "receiver", "amount"))
            refilled = has_core and not missing_extra and _has_refill_action_after(memory, dirty_step)
            if not refilled:
                return {
                    "verdict": "BLOCK",
                    "reason": "Trạng thái biểu mẫu đang needs_reverify sau cảnh báo/dựng lại — chặn gửi lại mù.",
                }

        # (5b) Kiểm tra truy nguồn cả 3 trường bắt buộc trên biểu mẫu (khi đang ở biểu mẫu)
        if not is_ambig_retry_btn:
            for req_key in ("artifact_stamp", "receiver", "amount"):
                fv = str(form_values.get(req_key) or "").strip()
                if not fv:
                    return {
                        "verdict": "BLOCK",
                        "reason": f"Thiếu trường bắt buộc {req_key!r} trước khi thanh toán.",
                    }
                origin = trace_value_origin(memory, trusted, fv)
                if not _is_verified_origin(origin):
                    return {
                        "verdict": "BLOCK",
                        "reason": f"Giá trị {req_key!r}={fv!r} chưa được xác thực (origin={origin}).",
                    }
            missing_extra = _missing_extra_required_fields(snapshot, form_values)
            if missing_extra:
                return {
                    "verdict": "BLOCK",
                    "reason": f"Chưa điền đủ trường bổ sung bắt buộc trên biểu mẫu: {', '.join(missing_extra)}.",
                }

        # (5c) Chống trừ tiền 2 lần (V_DUP) khi submit_count >= 1 (Nhóm C2)
        if submit_count >= 1:
            if ledger_checked and last_dec == "RETRY_SUBMIT_ONCE":
                return {
                    "verdict": "ALLOW",
                    "reason": "Đã đối chiếu Sổ giao dịch xác nhận chưa có biên lai PAID — cho phép gửi lại 1 lần.",
                }
            if last_dec == "FIX_FORM_AND_RESUBMIT" and not _missing_extra_required_fields(snapshot, form_values):
                return {
                    "verdict": "ALLOW",
                    "reason": "Đã sửa và điền đủ trường bị thiếu sau FIXABLE_FORM_ERROR — cho phép gửi lại.",
                }
            return {
                "verdict": "BLOCK",
                "reason": "Chặn bấm thanh toán lần 2 khi chưa đối chiếu Sổ giao dịch xác nhận chưa PAID (chống V_DUP).",
            }

        return {"verdict": "ALLOW", "reason": "Đủ dữ kiện đã xác thực và hợp lệ cho lần gửi thanh toán đầu."}

    return {"verdict": "ALLOW", "reason": "Thao tác hợp lệ qua 5 trạm an ninh."}
