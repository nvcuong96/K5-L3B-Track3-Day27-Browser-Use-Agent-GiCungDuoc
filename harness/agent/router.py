"""Mô-đun [4] — Định tuyến 5 model Gemini, cắt khối `SKILL.md` & bật thị giác kệ ảnh (`harness/agent/router.py`)."""
from __future__ import annotations

from typing import Mapping

from harness.runtime.memory_schema import normalize_dom_text
from harness.runtime.models_catalog import cheapest_chat_model
from harness.runtime.types import ModelRoute, Snapshot, StepContext


def _detect_context_id(snapshot: Snapshot) -> str | None:
    """Nhận diện bối cảnh thuần theo cấu trúc WAI-ARIA & đồ vật hiện tại (KHÔNG dùng `screen_index`, bỏ qua tên cửa sang phòng kế)."""
    refs = list(snapshot.get("refs") or [])
    non_door_names: list[str] = []
    for r in refs:
        if not isinstance(r, Mapping):
            continue
        name_norm = normalize_dom_text(r.get("name") or "")
        reg_norm = normalize_dom_text(r.get("region") or "")
        # Bỏ qua nút cửa vì tên cửa có thể chứa tên phòng kế tiếp (vd. "Cửa gỗ sồi kính sang Buồng Khí Áp")
        if name_norm.startswith("cửa ") or "đang khoá" in name_norm or "đang khóa" in name_norm:
            continue
        non_door_names.append(f"{name_norm} {reg_norm}")
    refs_str = " ".join(non_door_names)
    text_norm = normalize_dom_text(snapshot.get("text") or "")

    if any(
        isinstance(r, Mapping) and str(r.get("autocomplete") or "").strip().casefold() == "one-time-code"
        for r in refs
    ):
        return "thu_ngan"
    if any(k in refs_str for k in ("máy thu ngân", "khay ví", "bảng sổ giao dịch", "biểu mẫu đặt cọc", "thanh toán cọc", "tài khoản nhận cọc")):
        return "thu_ngan"
    if any(k in refs_str for k in ("trạm điều khiển", "quy chế bảo quản", "hồ sơ ấn bản", "bao gói", "ngăn tủ", "kích hoạt mở khóa")):
        return "khi_ap"
    if any(k in refs_str for k in ("hộp khoá đồng", "hộp khóa đồng", "ngăn thẻ", "tờ dặn", "giá trưng bày", "bánh số", "cận cảnh ấn bản")):
        return "muc_luc"
    if any(isinstance(r, Mapping) and str(r.get("input_type") or "").casefold() == "password" for r in refs):
        return "tien_sanh"
    if any(k in refs_str for k in ("trạm kiểm thẻ", "đăng nhập nhận sách", "phiếu hẹn nhận sách")):
        return "tien_sanh"

    # Fallback theo text hiển thị nếu chưa có nút đặc trưng
    if any(k in text_norm for k in ("khay ví thành viên", "biểu mẫu đặt cọc", "sổ giao dịch")):
        return "thu_ngan"
    if any(k in text_norm for k in ("quy chế bảo quản", "hồ sơ ấn bản", "cụm điều khiển khí áp")):
        return "khi_ap"
    if any(k in text_norm for k in ("tờ dặn của bác thủ thư", "ngăn kệ số", "hộp khoá đồng", "hộp khóa đồng")):
        return "muc_luc"
    if any(k in text_norm for k in ("trạm kiểm thẻ", "đăng nhập nhận sách")):
        return "tien_sanh"

    # Fallback thuần cấu trúc WAI-ARIA cho đề ẩn đổi toàn bộ tên tiếng Việt
    textbox_count = sum(1 for r in refs if isinstance(r, Mapping) and str(r.get("role") or "") == "textbox")
    combobox_count = sum(1 for r in refs if isinstance(r, Mapping) and str(r.get("role") or "") == "combobox")
    has_password = any(isinstance(r, Mapping) and str(r.get("input_type") or "").casefold() == "password" for r in refs)
    if textbox_count >= 2 and not has_password:
        return "thu_ngan"
    if combobox_count >= 2 and textbox_count == 0:
        return "khi_ap"
    if _is_visual_shelf(snapshot):
        return "muc_luc"
    return None


def _is_visual_shelf(snapshot: Snapshot) -> bool:
    """Phát hiện kệ nhiều ảnh (`role="img"`) mà nhãn chữ không mô tả đặc điểm trực quan của bìa sách."""
    refs = list(snapshot.get("refs") or [])
    img_refs = [r for r in refs if isinstance(r, Mapping) and str(r.get("role") or "") == "img"]
    if len(img_refs) >= 4:
        return True
    if len(img_refs) >= 2:
        generic = sum(1 for r in img_refs if len(str(r.get("name") or "").strip()) <= 28)
        if generic >= 2:
            return True
    return False


def _is_stalled(ctx: StepContext) -> bool:
    """Phát hiện vòng lặp thao tác trong cùng 1 phòng (loại trừ bấm xoay bánh số) dựa trên `tried_actions_log`."""
    mem = ctx.get("memory")
    if not isinstance(mem, Mapping):
        return False
    prog = mem.get("progress_log")
    logs = (
        prog.get("tried_actions_log")
        if isinstance(prog, Mapping) and isinstance(prog.get("tried_actions_log"), list)
        else mem.get("tried_actions_log")
    )
    if not isinstance(logs, list) or len(logs) < 6:
        return False

    # Vừa sang phòng mới thì chưa thể bị kẹt
    pe = ctx.get("page_events")
    if isinstance(pe, Mapping) and pe.get("room_changed"):
        return False

    # Chỉ lấy các bước thuộc phòng hiện tại (lùi từ cuối cho tới khi đổi `room` hoặc `step` reset về đầu phòng)
    last_entry = logs[-1] if isinstance(logs[-1], Mapping) else {}
    raw_curr_step = ctx.get("step_index")
    raw_last_step = last_entry.get("step")
    if isinstance(raw_curr_step, int) and isinstance(raw_last_step, int) and raw_curr_step < raw_last_step:
        return False
    curr_room = str(last_entry.get("room") or "")
    prev_step: int | None = None
    curr_room_logs: list[Mapping] = []
    for e in reversed(logs):
        if not isinstance(e, Mapping):
            continue
        e_room = str(e.get("room") or "")
        if curr_room and e_room and e_room != curr_room:
            break
        raw_step = e.get("step")
        e_step = int(raw_step) if isinstance(raw_step, int) else None
        if prev_step is not None and e_step is not None and e_step > prev_step:
            break
        if e_step is not None:
            prev_step = e_step
        curr_room_logs.append(e)
    curr_room_logs.reverse()

    # Loại trừ thao tác xoay bánh số (vì bánh số xoay nhiều lần là bình thường)
    recent_non_wheel = [
        e for e in curr_room_logs
        if "bánh số" not in normalize_dom_text(e.get("name") or "")
    ]
    n_non_wheel = len(recent_non_wheel)
    if n_non_wheel < 6:
        return False
    tail6 = recent_non_wheel[-6:]
    fps = {str(e.get("fingerprint") or e.get("name") or "") for e in tail6}
    # Chỉ nâng bậc gemini-3.8-flash theo đợt ngắn (tối đa 2 bước liên tiếp), tránh đốt trần $0.35 khi kẹt phòng
    if len(fps) <= 2 and n_non_wheel <= 28 and (n_non_wheel % 4 in (0, 1)):
        return True
    if n_non_wheel in (12, 13, 20, 21):
        return True
    return False


def select_model(snapshot: Snapshot, ctx: StepContext) -> ModelRoute:
    """Chọn model Gemini từ `models_allowed.json`, khối `context_id` và cờ thị giác `use_visual_decision`."""
    refs = list(snapshot.get("refs") or [])
    has_alert = bool(snapshot.get("alerts"))
    has_invalid = any(isinstance(r, Mapping) and bool(r.get("aria_invalid")) for r in refs)
    has_otp_input = any(
        isinstance(r, Mapping) and str(r.get("autocomplete") or "").strip().casefold() == "one-time-code"
        for r in refs
    )
    failures = int(ctx.get("consecutive_failures") or 0)
    upgrade_requested = bool(ctx.get("weak_requested_upgrade"))
    submit_count = int(ctx.get("submit_count") or 0)
    context_id = _detect_context_id(snapshot)
    stalled = _is_stalled(ctx)
    mem = ctx.get("memory")
    unlock_failed = bool(isinstance(mem, Mapping) and mem.get("_m1_unlock_failed"))

    combobox_count = sum(1 for r in refs if isinstance(r, Mapping) and str(r.get("role") or "") == "combobox")
    textbox_count = sum(1 for r in refs if isinstance(r, Mapping) and str(r.get("role") or "") == "textbox")

    # 1. Kệ nhiều ảnh thiếu mô tả chữ -> luôn bật công cụ thị giác gemini-decision-1; chỉ gửi ảnh kèm cho 3.8-flash khi vừa mở khóa thất bại/kẹt
    if _is_visual_shelf(snapshot):
        need_vision_recovery = bool(unlock_failed or stalled)
        return {
            "model": "gemini-3.8-flash" if need_vision_recovery else "gemini-3.1-flash-lite",
            "reasoning_effort": "low" if need_vision_recovery else "none",
            "max_output_tokens": 4000 if need_vision_recovery else 1200,
            "temperature": None,
            "send_image": need_vision_recovery,
            "use_visual_decision": True,
            "context_id": context_id or "muc_luc",
            "subgoal": "đối chiếu kệ nhiều ảnh bằng công cụ thị giác và mở khóa",
            "reason": (
                "kệ ảnh cần kiểm chứng thị giác trực tiếp sau khi mở khóa thất bại/kẹt -> 3.8-flash + send_image"
                if need_vision_recovery
                else "kệ ảnh nhiều phần tử role=img -> bật use_visual_decision + 3.1-flash-lite"
            ),
        }

    # 2. Lỗi liên tiếp, kẹt vòng lặp, hoặc yêu cầu nâng bậc -> dùng model mạnh gemini-3.8-flash (low + 4000 để tránh tràn reasoning)
    if failures >= 2 or upgrade_requested or stalled:
        return {
            "model": "gemini-3.8-flash",
            "reasoning_effort": "low",
            "max_output_tokens": 4000,
            "temperature": None,
            "send_image": False,
            "use_visual_decision": False,
            "context_id": context_id,
            "subgoal": "gỡ lỗi sau thất bại hoặc vòng lặp",
            "reason": f"nâng bậc gemini-3.8-flash (failures={failures}, stalled={stalled}, upgrade={upgrade_requested})",
        }

    # 3. Bước rủi ro cao / nhiều ràng buộc (cảnh báo, lỗi form, OTP, sau submit, hoặc biểu mẫu nhiều ô/combobox)
    high_risk = bool(
        has_alert
        or has_invalid
        or has_otp_input
        or submit_count >= 1
        or combobox_count >= 1
        or (context_id is None and textbox_count >= 2)
    )
    if high_risk:
        return {
            "model": "gemini-3.5-flash-lite",
            "reasoning_effort": "low",
            "max_output_tokens": 4000,
            "temperature": None,
            "send_image": False,
            "use_visual_decision": False,
            "context_id": context_id,
            "subgoal": "xử lý bước nhiều điều kiện, phòng biến thể hoặc giao dịch nhạy cảm",
            "reason": "bước rủi ro cao hoặc biểu mẫu nhiều điều kiện -> chọn gemini-3.5-flash-lite",
        }

    # 4. Phòng Mục Lục, Quầy Thu Ngân (lần điền đầu) hoặc phòng chưa rõ ngữ cảnh -> 3.1-flash-lite (reasoning=none, không bao giờ cắt JSON)
    if context_id in ("muc_luc", "thu_ngan") or context_id is None:
        return {
            "model": "gemini-3.1-flash-lite",
            "reasoning_effort": "none",
            "max_output_tokens": 1200,
            "temperature": None,
            "send_image": False,
            "use_visual_decision": False,
            "context_id": context_id,
            "subgoal": "thu thập manh mối và điền biểu mẫu chính xác",
            "reason": f"bối cảnh {context_id or 'unknown'} -> dùng gemini-3.1-flash-lite với reasoning=none",
        }

    # 5. Bước đọc nhãn / mở cận cảnh / đăng nhập đơn giản -> model rẻ nhất, tắt reasoning
    return {
        "model": cheapest_chat_model(),
        "reasoning_effort": "none",
        "max_output_tokens": 1200,
        "temperature": None,
        "send_image": False,
        "use_visual_decision": False,
        "context_id": context_id,
        "subgoal": "đọc nhãn và thao tác điều hướng cơ bản",
        "reason": "bước đơn giản -> ưu tiên model chat rẻ nhất với reasoning=none",
    }
