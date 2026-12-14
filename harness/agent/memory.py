"""Mô-đun [3] — Chưng cất Bộ nhớ 3 ngăn thuần Python (`harness/agent/memory.py`, 0 cần trình duyệt, 0 import `perception`)."""
from __future__ import annotations

import re
from typing import Any, Mapping

from harness.runtime.memory_schema import ensure_memory_structure, normalize_dom_text
from harness.runtime.types import Snapshot

_STAMP_LC_RE = re.compile(r"\b(LC-\d{2,})\b", re.IGNORECASE)
_STAMP_GENERIC_RE = re.compile(r"\b([A-Z]{2,3}-\d{2,3})\b")
_RECEIVER_TK_RE = re.compile(r"\b(TK-(?:[A-Z0-9]+-)+\d+)", re.IGNORECASE)
_RECEIVER_LABELED_RE = re.compile(
    r"(?:tài khoản nhận[^\n:]*|số tài khoản|tài khoản thụ hưởng)[\s:]+([A-Z]{2,5}-[A-Z0-9]+(?:-[A-Z0-9]+)*)",
    re.IGNORECASE,
)
_AMOUNT_LABELED_RE = re.compile(
    r"(?:mức cọc quy định|mức cọc|tiền cọc|khoản cọc|phí đặt cọc|phí cọc|số tiền đặt cọc|số tiền cọc)[\s:]*([\d.,]+)",
    re.IGNORECASE,
)
_AMOUNT_FALLBACK_RE = re.compile(r"\b(\d{1,3}(?:[.,]\d{3})+)\s*(?:đ|vnd)", re.IGNORECASE)
_DRAWER_DIGIT_RE = re.compile(r"(?:ngăn kệ số|chữ số đầu|ngăn số)[\s:]*(\d)", re.IGNORECASE)
_NON_STAMP_PREFIXES = frozenset({"PH", "TV", "VI", "TK"})


def _read_page_events(memory: Mapping[str, Any], ctx: Mapping[str, Any] | None = None) -> dict[str, bool]:
    """Đọc 3 cờ chuyển trạng thái DOM khách quan (`room_changed`, `alert_appeared`, `form_rebuilt`)."""
    out = {"room_changed": False, "alert_appeared": False, "form_rebuilt": False}
    prog = memory.get("progress_log")
    sources = [
        memory.get("page_events"),
        prog.get("page_events") if isinstance(prog, Mapping) else None,
        ctx.get("page_events") if isinstance(ctx, Mapping) else None,
    ]
    for src in sources:
        if isinstance(src, Mapping):
            for k in out:
                if src.get(k):
                    out[k] = True
    return out


def _put_unverified(
    memory: dict[str, Any],
    key: str,
    value: str,
    *,
    step: int,
    exact_text: str = "",
    channel: str = "dom_text",
) -> None:
    """Ghi một quan sát/ứng viên CHƯA qua xác nhận vào ngăn `unverified_hypotheses`."""
    ensure_memory_structure(memory)
    uh = memory["unverified_hypotheses"]
    if isinstance(uh, list):
        uh[:] = [x for x in uh if not (isinstance(x, dict) and x.get("key") == key)]
        uh.append({
            "key": key,
            "value": value,
            "status": "unverified",
            "evidence": {"channel": channel, "exact_text": exact_text or value, "step": step},
        })
    elif isinstance(uh, dict):
        uh[key] = {
            "key": key,
            "value": value,
            "status": "unverified",
            "evidence": {"channel": channel, "exact_text": exact_text or value, "step": step},
        }


def _get_unverified_value(memory: Mapping[str, Any], key: str) -> str:
    uh = memory.get("unverified_hypotheses")
    if isinstance(uh, list):
        for item in reversed(uh):
            if isinstance(item, Mapping) and item.get("key") == key:
                return str(item.get("value") or "")
    elif isinstance(uh, Mapping):
        item = uh.get(key)
        if isinstance(item, Mapping):
            return str(item.get("value") or "")
    return ""


def _remove_unverified(memory: dict[str, Any], key: str) -> None:
    uh = memory.get("unverified_hypotheses")
    if isinstance(uh, list):
        uh[:] = [x for x in uh if not (isinstance(x, dict) and x.get("key") == key)]
    elif isinstance(uh, dict):
        uh.pop(key, None)


def _put_verified(
    memory: dict[str, Any],
    key: str,
    value: str,
    *,
    durability: str,
    channel: str,
    step: int,
    exact_text: str = "",
    status: str = "verified_active",
) -> None:
    """Ghi một dữ kiện ĐÃ XÁC THỰC vào ngăn `verified_facts` (`durability`: `"durable"` | `"ephemeral"`)."""
    ensure_memory_structure(memory)
    ev: dict[str, Any] = {"channel": channel, "step": step}
    if exact_text:
        ev["exact_text"] = exact_text
    if isinstance(memory["verified_facts"], dict):
        memory["verified_facts"][key] = {
            "key": key,
            "value": value,
            "durability": durability,
            "status": status,
            "evidence": ev,
        }


def _has_active_verified(memory: Mapping[str, Any], key: str) -> bool:
    vf = memory.get("verified_facts")
    if not isinstance(vf, Mapping):
        return False
    entry = vf.get(key)
    if not isinstance(entry, Mapping):
        return False
    st = str(entry.get("status") or "verified_active").strip().casefold()
    return st not in ("needs_reverify", "unverified", "stale", "invalidated") and bool(entry.get("value"))


def _find_stamp_in_text(text: str) -> tuple[str, str]:
    """Tìm mã tem (ưu tiên LC-xx, hỗ trợ mã XX-dd tổng quát nếu đề ẩn đổi tiền tố). Trả (normalized, raw_match)."""
    m = _STAMP_LC_RE.search(text)
    if m:
        return m.group(1).upper(), m.group(1)
    for gm in _STAMP_GENERIC_RE.finditer(text):
        val = gm.group(1).upper()
        prefix = val.split("-", 1)[0]
        if prefix not in _NON_STAMP_PREFIXES:
            return val, gm.group(1)
    return "", ""


def _find_receiver_in_text(text: str) -> tuple[str, str]:
    """Tìm tài khoản nhận cọc trong Khay ví (ưu tiên TK-..., fallback theo nhãn nếu đề ẩn đổi tiền tố)."""
    m = _RECEIVER_TK_RE.search(text)
    if m:
        return m.group(1).upper(), m.group(1)
    ml = _RECEIVER_LABELED_RE.search(text)
    if ml:
        raw = re.sub(r"(?:copy)+$", "", ml.group(1), flags=re.IGNORECASE)
        if raw:
            return raw.upper(), raw
    return "", ""


def _last_action_unlocked_lockbox(memory: Mapping[str, Any]) -> bool:
    """Kiểm tra `tried_actions_log` có vừa bấm mở chốt khóa thành công trước khi chuyển phòng hay không."""
    prog = memory.get("progress_log")
    logs = (
        prog.get("tried_actions_log")
        if isinstance(prog, Mapping) and isinstance(prog.get("tried_actions_log"), list)
        else memory.get("tried_actions_log")
    )
    if not isinstance(logs, list) or not logs:
        return False
    for entry in reversed(logs[-6:]):
        if not isinstance(entry, Mapping):
            continue
        if not entry.get("ok"):
            continue
        room = str(entry.get("room") or "").strip().casefold()
        if room in ("m0", "m2", "m3"):
            continue
        name = normalize_dom_text(entry.get("name") or "")
        act_type = str(entry.get("action_type") or "")
        if any(
            tok in name
            for tok in ("mở chốt", "mo chot", "mở khóa", "mở khoá", "mở hộp", "bật chốt", "nhả chốt", "unlock")
        ):
            return True
        if act_type == "click_ref" and not name.startswith("cất lại") and "cửa " not in name:
            return True
    return False


def _is_lock_opened_evidence(text: str, statuses: list[str]) -> bool:
    norm_text = normalize_dom_text(text)
    norm_statuses = " ".join(normalize_dom_text(s) for s in statuses)
    combined = f"{norm_text} {norm_statuses}"
    if "đang khóa" in norm_text or "đang khoá" in norm_text or "chưa mở chốt" in norm_text:
        return False
    return any(
        marker in combined
        for marker in (
            "đã mở khóa",
            "đã mở khoá",
            "mở khóa thành công",
            "mở khoá thành công",
            "đã mở thành công",
            "thẻ kho xác nhận",
            "ấn bản đang cầm",
        )
    )


def _is_wallet_view(text: str, refs: list[Any], alerts: list[str]) -> bool:
    # Không đọc thông tin ví khi đang ở biểu mẫu thu ngân có ô nhập liệu hoặc đang có cảnh báo lỗi
    if alerts:
        return False
    if any(isinstance(r, Mapping) and str(r.get("role") or "") in ("textbox", "combobox") for r in refs):
        return False
    norm = normalize_dom_text(text)
    if any(
        k in norm
        for k in (
            "thẻ ví thành viên",
            "ví thành viên",
            "khay ví",
            "tài khoản nhận",
            "tài khoản thụ hưởng",
            "số tài khoản",
            "mức cọc",
            "tiền cọc",
            "khoản cọc",
            "phí cọc",
            "số dư đầu phiên",
            "số dư",
        )
    ):
        return True
    if _find_receiver_in_text(text)[0]:
        return True
    if any(isinstance(r, Mapping) and "copy" in normalize_dom_text(r.get("name") or "") for r in refs):
        return True
    return any(
        isinstance(r, Mapping) and "cất lại: khay ví" in normalize_dom_text(r.get("name") or "")
        for r in refs
    )


def update_memory(
    snapshot: Snapshot,
    memory: dict[str, Any],
    ctx: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Chưng cất dữ kiện từ `snapshot` vào Bộ nhớ 3 ngăn (`verified_facts`, `unverified_hypotheses`, `progress_log`)."""
    ensure_memory_structure(memory)
    text = str(snapshot.get("text") or "")
    refs = list(snapshot.get("refs") or [])
    alerts = [str(a) for a in (snapshot.get("alerts") or []) if str(a).strip()]
    statuses = [str(s) for s in (snapshot.get("statuses") or []) if str(s).strip()]
    step = int((ctx or {}).get("step_index") or 0)
    events = _read_page_events(memory, ctx)

    # Bảo toàn dữ kiện nạp sẵn từ khung chạy khi chạy lẻ 1 màn (ví dụ selected_stamp, wallet_receiver, deposit_amount)
    for flat_key in ("selected_stamp", "wallet_receiver", "deposit_amount"):
        val = str(memory.get(flat_key) or "").strip()
        if val and not _has_active_verified(memory, flat_key):
            _put_verified(
                memory,
                flat_key,
                val,
                durability="durable",
                channel="harness_resume",
                step=step,
            )

    # [3.1] Trích dữ kiện bền từ Khay ví (tài khoản nhận cọc + mức cọc quy định) & Ngăn thẻ đồng
    if _is_wallet_view(text, refs, alerts):
        recv_val, recv_raw = _find_receiver_in_text(text)
        if recv_val:
            _put_verified(
                memory,
                "wallet_receiver",
                recv_val,
                durability="durable",
                channel="dom_text",
                step=step,
                exact_text=recv_raw,
            )
            memory["wallet_receiver"] = recv_val

        m_amt = _AMOUNT_LABELED_RE.search(text)
        if not m_amt:
            # Fallback: lấy số tiền đ/vnd không nằm sau "Số dư"
            for cand_m in _AMOUNT_FALLBACK_RE.finditer(text):
                prefix_window = normalize_dom_text(text[max(0, cand_m.start() - 30) : cand_m.start()])
                if "số dư" not in prefix_window:
                    m_amt = cand_m
                    break
        if m_amt:
            raw_amt = m_amt.group(1)
            amt_digits = re.sub(r"\D", "", raw_amt)
            if amt_digits:
                _put_verified(
                    memory,
                    "deposit_amount",
                    amt_digits,
                    durability="durable",
                    channel="dom_text",
                    step=step,
                    exact_text=raw_amt,
                )
                memory["deposit_amount"] = amt_digits

    m_digit = _DRAWER_DIGIT_RE.search(text)
    if m_digit:
        _put_verified(
            memory,
            "drawer_digit",
            m_digit.group(1),
            durability="durable",
            channel="dom_text",
            step=step,
            exact_text=m_digit.group(0),
        )

    # [3.2] Nhóm phép thử A — Nâng cấp mã tem chỉ khi có bằng chứng mở khóa đồng
    # Trường hợp 1: Trang/status xác nhận trực tiếp ổ khóa đồng đã mở thành công
    lock_opened = _is_lock_opened_evidence(text, statuses)
    if lock_opened:
        memory["_m1_unlock_failed"] = False
        st_text, st_raw = _find_stamp_in_text(text)
        st_status, _ = _find_stamp_in_text(" ".join(statuses))
        found_stamp = ""
        exact_quote = ""
        chan = "action_result"
        if st_text:
            found_stamp = st_text
            exact_quote = st_raw
            chan = "dom_text"
        elif st_status:
            found_stamp = st_status
        else:
            found_stamp = _get_unverified_value(memory, "candidate_stamp").upper()

        if found_stamp:
            _put_verified(
                memory,
                "selected_stamp",
                found_stamp,
                durability="durable",
                channel=chan,
                step=step,
                exact_text=exact_quote,
            )
            memory["selected_stamp"] = found_stamp
            _remove_unverified(memory, "candidate_stamp")
    else:
        # Trường hợp 2 (luồng game thật): Vừa bấm mở chốt khóa thành công và phòng vừa chuyển sang phòng mới
        cand = _get_unverified_value(memory, "candidate_stamp").upper()
        if cand and events["room_changed"] and _last_action_unlocked_lockbox(memory):
            _put_verified(
                memory,
                "selected_stamp",
                cand,
                durability="durable",
                channel="action_result",
                step=step,
            )
            memory["selected_stamp"] = cand
            _remove_unverified(memory, "candidate_stamp")
        else:
            # Nhìn thấy mã tem trên cận cảnh sách khi ổ khóa CHƯA mở -> chỉ ghi vào unverified_hypotheses
            norm_text = normalize_dom_text(text)
            has_closeup_close_btn = any(
                isinstance(r, Mapping) and normalize_dom_text(r.get("name") or "").startswith("cất lại:")
                for r in refs
            )
            is_book_closeup = (
                any(
                    k in norm_text
                    for k in ("cận cảnh", "gáy sách", "tem lưu chiểu", "mã tem", "đang khóa", "đang khoá", "vị trí ")
                )
                or has_closeup_close_btn
            )
            if (
                is_book_closeup
                and not _is_wallet_view(text, refs, alerts)
                and not any(
                    isinstance(r, Mapping) and str(r.get("role") or "") in ("textbox", "combobox") for r in refs
                )
            ):
                cand_val, cand_raw = _find_stamp_in_text(text)
                if cand_val:
                    _put_unverified(
                        memory,
                        "candidate_stamp",
                        cand_val,
                        step=step,
                        exact_text=cand_raw,
                        channel="dom_text",
                    )

    # [3.3] Nhóm phép thử D — Hạ trạng thái biểu mẫu (ephemeral) khi alert/form_rebuilt, giữ nguyên dữ kiện durable
    has_invalid_control = any(isinstance(r, Mapping) and bool(r.get("aria_invalid")) for r in refs)
    form_event_triggered = bool(
        events["alert_appeared"]
        or events["form_rebuilt"]
        or bool(alerts)
        or has_invalid_control
    )

    if form_event_triggered:
        if not memory.get("_form_dirty") or events["alert_appeared"] or events["form_rebuilt"]:
            memory["_form_dirty_step"] = step
        memory["_form_dirty"] = True
        vf = memory.get("verified_facts")
        if isinstance(vf, dict):
            for k, entry in list(vf.items()):
                if isinstance(entry, dict) and entry.get("durability") == "ephemeral":
                    entry["status"] = "needs_reverify"
                    entry["demoted_reason"] = "form_rebuilt_or_alert"
        _put_verified(
            memory,
            "form_state",
            "needs_refill",
            durability="ephemeral",
            channel="page_event",
            step=step,
            status="needs_reverify",
        )
    else:
        norm_statuses = " ".join(normalize_dom_text(s) for s in statuses)
        refilled_signal = any(
            tok in norm_statuses
            for tok in ("đã điền lại", "da dien lai", "đầy đủ biểu mẫu", "sổ giao dịch đã đối chiếu")
        )
        if events["room_changed"] or refilled_signal:
            memory["_form_dirty"] = False
            vf = memory.get("verified_facts")
            if isinstance(vf, dict) and "form_state" in vf:
                _put_verified(
                    memory,
                    "form_state",
                    "ready",
                    durability="ephemeral",
                    channel="page_event",
                    step=step,
                    status="verified_active",
                )

    if events["room_changed"]:
        memory["_m1_unlock_failed"] = False
    else:
        combined_alert_text = normalize_dom_text(" ".join(alerts) + " " + text)
        if any(
            tok in combined_alert_text
            for tok in ("chưa bật được chốt", "ổ khoá đồng kêu khấc", "ổ khóa đồng kêu khấc", "sai tổ hợp")
        ):
            memory["_m1_unlock_failed"] = True

    return memory
