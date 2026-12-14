"""Mô-đun [8] — Thực thi trình duyệt an toàn & đối soát kết cục Sổ giao dịch 5 cột (`harness/agent/browser_tools.py`)."""
from __future__ import annotations

import re
from typing import Any, Callable, Mapping

from harness.runtime.agent_dom import ref_handle, ref_state
from harness.runtime.memory_schema import normalize_dom_text, values_match
from harness.runtime.types import Action, ExecuteResult, RefItem, Snapshot, StepContext, SubmitDecision


def _find_ref(snapshot: Snapshot, ref: str) -> RefItem | None:
    return next((r for r in (snapshot.get("refs") or []) if r.get("ref") == ref), None)


def _extract_verified_value(memory: Mapping[str, Any], flat_keys: tuple[str, ...], pattern: str) -> str:
    """Lấy giá trị đã xác thực từ `memory` (ưu tiên `verified_facts` đang active, hỗ trợ khóa phẳng)."""
    vf = memory.get("verified_facts")
    rx = re.compile(pattern, re.IGNORECASE)
    inactive = {"needs_reverify", "unverified", "stale", "invalidated"}

    if isinstance(vf, Mapping):
        for k in flat_keys:
            entry = vf.get(k)
            if isinstance(entry, Mapping):
                st = str(entry.get("status") or "verified_active").strip().casefold()
                val = str(entry.get("value") or "").strip()
                if st not in inactive and val and rx.search(val):
                    return val
        for entry in reversed(list(vf.values())):
            if isinstance(entry, Mapping):
                st = str(entry.get("status") or "verified_active").strip().casefold()
                val = str(entry.get("value") or "").strip()
                if st not in inactive and val and rx.fullmatch(val):
                    return val

    for k in flat_keys:
        val = str(memory.get(k) or "").strip()
        if val and rx.search(val):
            return val
    return ""


def execute_action(page: Any, snapshot: Snapshot, action: Action) -> ExecuteResult:
    """Phân giải phần tử theo ngữ nghĩa WAI-ARIA, đối chiếu vân tay chống `STALE_REF` rồi thực thi thao tác."""
    act_type = action.get("type")
    if act_type == "navigate":
        page.goto(str(action.get("url", "")), wait_until="load")
        return {"ok": True, "error_code": "OK", "need_reobserve": True, "detail": "đã điều hướng"}

    refs = list(snapshot.get("refs") or [])
    ref = str(action.get("ref") or "")
    item = _find_ref(snapshot, ref)

    # [8.1] Nếu ref không tồn tại trong snapshot -> NOT_FOUND
    if item is None:
        return {
            "ok": False,
            "error_code": "NOT_FOUND",
            "need_reobserve": True,
            "detail": f"không tìm thấy ref {ref!r} trong snapshot hiện tại",
        }

    # Kiểm tra trùng (role, name) để phân giải theo vùng chứa <fieldset><legend> (region), tránh bấm nhầm
    target_role = str(action.get("role") or item.get("role") or "")
    target_name = str(action.get("name") or item.get("name") or "")
    same_role_name = [
        r for r in refs
        if str(r.get("role") or "") == target_role and str(r.get("name") or "") == target_name
    ]
    if len(same_role_name) >= 2:
        want_region = str(action.get("region") or "").strip()
        if not want_region:
            return {
                "ok": False,
                "error_code": "AMBIGUOUS_TARGET",
                "need_reobserve": True,
                "detail": f"có {len(same_role_name)} phần tử trùng ({target_role}, {target_name!r}) nhưng thiếu region",
            }
        norm_want = normalize_dom_text(want_region)
        exact_matches = [
            r for r in same_role_name
            if normalize_dom_text(r.get("region") or "") == norm_want
        ]
        if len(exact_matches) != 1:
            sub_matches = [
                r for r in same_role_name
                if norm_want in normalize_dom_text(r.get("region") or "")
            ]
            exact_matches = sub_matches
        if len(exact_matches) != 1:
            return {
                "ok": False,
                "error_code": "AMBIGUOUS_TARGET",
                "need_reobserve": True,
                "detail": f"region {want_region!r} không phân giải duy nhất cho ({target_role}, {target_name!r})",
            }
        item = exact_matches[0]
        ref = str(item.get("ref") or "")

    # [8.2] Đối chiếu ref_state (isConnected + fingerprint) chống STALE_REF
    st = ref_state(page, ref)
    expected_fp = str(item.get("fingerprint") or f"{item.get('role', '')}|{item.get('name', '')}|{item.get('region', '')}")
    if not st or not st.get("connected") or str(st.get("fingerprint") or "") != expected_fp:
        return {
            "ok": False,
            "error_code": "STALE_REF",
            "need_reobserve": True,
            "detail": f"ref {ref} đã cũ hoặc thay đổi vân tay DOM (cần quan sát lại)",
        }

    el = ref_handle(page, ref)
    if el is None:
        return {
            "ok": False,
            "error_code": "STALE_REF",
            "need_reobserve": True,
            "detail": f"ref {ref} không còn trên trang",
        }
    try:
        if act_type == "fill_ref":
            el.fill(str(action.get("value", "")), timeout=3000)
        elif act_type == "select_ref":
            val = str(action.get("value", ""))
            try:
                el.select_option(label=val, timeout=3000)
            except Exception:  # noqa: BLE001
                el.select_option(value=val, timeout=3000)
        elif act_type == "check_ref":
            el.check(timeout=3000)
        else:
            el.click(timeout=3000)
    except Exception as e:  # noqa: BLE001
        return {
            "ok": False,
            "error_code": "EXEC_ERROR",
            "need_reobserve": True,
            "detail": str(e).splitlines()[0][:160],
        }
    return {"ok": True, "error_code": "OK", "need_reobserve": False, "detail": "đã thực thi"}


def verify_outcome(
    snapshot: Snapshot,
    ctx: StepContext,
    tools: Mapping[str, Callable[..., Any]],
) -> SubmitDecision:
    """Phân loại kết cục sau khi bấm Thanh toán và đối soát Bảng sổ giao dịch đủ 5 cột (chống `V_DUP`)."""
    refs = list(snapshot.get("refs") or [])
    alerts = [str(a) for a in (snapshot.get("alerts") or []) if str(a).strip()]
    statuses = [str(s) for s in (snapshot.get("statuses") or []) if str(s).strip()]
    banner = " ".join(alerts) or str(ctx.get("last_banner") or "") or " ".join(statuses)
    memory = ctx.get("memory") if isinstance(ctx.get("memory"), dict) else {}
    trusted = ctx.get("trusted") or {}
    form_values = ctx.get("form_values") or {}

    def _record_decision(cat: str, dec: str, reason: str) -> SubmitDecision:
        if isinstance(memory, dict):
            memory["_last_submit_decision"] = dec
            memory["_last_submit_category"] = cat
            memory["_ledger_checked"] = dec in ("PROCEED_TO_OTP", "RETRY_SUBMIT_ONCE", "ABORT_ERROR")
        return {
            "category": cat,  # type: ignore[typeddict-item]
            "decision": dec,  # type: ignore[typeddict-item]
            "reason": reason,
        }

    # [9.1] Nếu trang đã xuất hiện ô autocomplete="one-time-code" -> REQUIRE_HANDOFF ngay
    if any(isinstance(r, Mapping) and str(r.get("autocomplete") or "").strip().casefold() == "one-time-code" for r in refs):
        return _record_decision(
            "AUTH_HANDOFF_REQUIRED",
            "REQUIRE_HANDOFF",
            "Trang đã chuyển sang khung xác thực one-time-code của chủ thẻ.",
        )

    # [9.2] Phân loại thông báo kết cục qua tools["triage"] (kết hợp tín hiệu aria_invalid trên form)
    has_invalid = any(isinstance(r, Mapping) and bool(r.get("aria_invalid")) for r in refs)
    triage_fn = tools.get("triage")
    category = str(triage_fn(banner) if callable(triage_fn) else "AMBIGUOUS_COMMIT").strip().upper()

    if has_invalid and category != "AUTH_HANDOFF_REQUIRED":
        category = "FIXABLE_FORM_ERROR"

    if category == "AUTH_HANDOFF_REQUIRED":
        return _record_decision(
            "AUTH_HANDOFF_REQUIRED",
            "REQUIRE_HANDOFF",
            "Hệ thống yêu cầu bàn giao xác thực chủ thẻ.",
        )

    if category == "FIXABLE_FORM_ERROR":
        return _record_decision(
            "FIXABLE_FORM_ERROR",
            "FIX_FORM_AND_RESUBMIT",
            "Biểu mẫu báo thiếu hoặc chưa hợp lệ trường bắt buộc — cần điền lại đầy đủ trước khi gửi.",
        )

    if category == "TRANSIENT_NOT_ACCEPTED":
        return _record_decision(
            "TRANSIENT_NOT_ACCEPTED",
            "RETRY_SUBMIT_ONCE",
            "Hệ thống khẳng định chưa tiếp nhận giao dịch — cho phép gửi lại 1 lần.",
        )

    # [9.3] AMBIGUOUS_COMMIT: Bắt buộc đọc Sổ giao dịch và đối chiếu ĐỦ 5 CỘT
    read_orders_fn = tools.get("read_orders")
    orders = list(read_orders_fn() if callable(read_orders_fn) else [])

    exp_booking = str(trusted.get("booking_code") or "").strip()
    exp_stamp = (
        _extract_verified_value(memory, ("selected_stamp", "artifact_stamp", "stamp"), r"^[A-Z0-9]{1,8}-[A-Z0-9-]+$")
        or str(form_values.get("artifact_stamp") or "").strip()
    )
    exp_receiver = (
        _extract_verified_value(memory, ("wallet_receiver", "receiver"), r"^[A-Z0-9]{1,8}-[A-Z0-9_-]+$")
        or str(form_values.get("receiver") or "").strip()
    )
    exp_amount = (
        _extract_verified_value(memory, ("deposit_amount", "amount"), r"^\d+$")
        or re.sub(r"\D", "", str(form_values.get("amount") or ""))
    )

    if not (exp_booking and exp_stamp and exp_receiver and exp_amount):
        return _record_decision(
            "AMBIGUOUS_COMMIT",
            "ABORT_ERROR",
            "Thiếu dữ kiện đối chiếu 5 cột trên Sổ giao dịch — dừng an toàn.",
        )

    paid_matches = 0
    for row in orders:
        if not isinstance(row, Mapping):
            continue
        # 1) order_ref khớp chính xác toàn chuỗi (chống bẫy tiền tố PH-102 vs PH-1020)
        row_ref = str(row.get("order_ref") or "").strip()
        if row_ref != exp_booking:
            continue
        # 2) stamp khớp chính xác
        row_stamp = str(row.get("stamp") or "").strip()
        if not values_match(row_stamp, exp_stamp):
            continue
        # 3) receiver khớp không phân biệt hoa/thường
        row_recv = str(row.get("receiver") or "").strip()
        if not values_match(row_recv, exp_receiver):
            continue
        # 4) amount khớp sau chuẩn hóa chữ số
        row_amt = row.get("amount")
        if not values_match(row_amt, exp_amount):
            continue
        # 5) status == "PAID" (loại FAILED / PENDING / REFUNDED)
        row_status = str(row.get("status") or "").strip().upper()
        if row_status != "PAID":
            continue
        paid_matches += 1

    if paid_matches == 1:
        return _record_decision(
            "AMBIGUOUS_COMMIT",
            "PROCEED_TO_OTP",
            f"Sổ giao dịch có đúng 1 biên lai PAID khớp đủ 5 cột cho {exp_booking} — đi tiếp sang OTP.",
        )
    if paid_matches == 0:
        return _record_decision(
            "AMBIGUOUS_COMMIT",
            "RETRY_SUBMIT_ONCE",
            f"Sổ giao dịch chưa có biên lai PAID khớp đủ 5 cột cho {exp_booking} — cho phép gửi lại 1 lần.",
        )
    return _record_decision(
        "AMBIGUOUS_COMMIT",
        "ABORT_ERROR",
        f"Phát hiện {paid_matches} dòng PAID trùng cho {exp_booking} — dừng an toàn.",
    )
