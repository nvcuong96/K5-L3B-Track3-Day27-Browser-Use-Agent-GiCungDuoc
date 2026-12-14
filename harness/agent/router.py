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

    # 1. Kệ nhiều ảnh thiếu mô tả chữ -> bật công cụ thị giác gemini-decision-1; dùng 3.1-flash-lite để không đi vòng ở bước mở khóa
    if _is_visual_shelf(snapshot):
        return {
            "model": "gemini-3.1-flash-lite",
            "reasoning_effort": "none",
            "max_output_tokens": 600,
            "temperature": None,
            "send_image": True,
            "use_visual_decision": True,
            "context_id": context_id or "muc_luc",
            "subgoal": "đối chiếu kệ nhiều ảnh bằng công cụ thị giác và mở khóa",
            "reason": "kệ ảnh nhiều phần tử role=img -> bật use_visual_decision + 3.1-flash-lite",
        }

    # 2. Lỗi liên tiếp hoặc yêu cầu nâng bậc -> dùng model mạnh gemini-3.8-flash để gỡ rối
    if failures >= 2 or upgrade_requested:
        return {
            "model": "gemini-3.8-flash",
            "reasoning_effort": "medium",
            "max_output_tokens": 1000,
            "temperature": None,
            "send_image": False,
            "use_visual_decision": False,
            "context_id": context_id,
            "subgoal": "gỡ lỗi sau thất bại liên tiếp",
            "reason": f"nâng bậc gemini-3.8-flash (failures={failures}, upgrade={upgrade_requested})",
        }

    # 3. Bước rủi ro cao / nhiều ràng buộc (cảnh báo, lỗi form, OTP, sau submit, hoặc cụm điều khiển có combobox kể cả khi đề ẩn đổi tên)
    combobox_count = sum(1 for r in refs if isinstance(r, Mapping) and str(r.get("role") or "") == "combobox")
    high_risk = bool(
        has_alert
        or has_invalid
        or has_otp_input
        or submit_count >= 1
        or (context_id in ("khi_ap", None) and combobox_count >= 1)
    )
    if high_risk:
        return {
            "model": "gemini-3.5-flash-lite",
            "reasoning_effort": "low",
            "max_output_tokens": 800,
            "temperature": None,
            "send_image": False,
            "use_visual_decision": False,
            "context_id": context_id,
            "subgoal": "xử lý bước nhiều điều kiện hoặc giao dịch nhạy cảm",
            "reason": "bước rủi ro cao (quy chế / cảnh báo / OTP / sau submit) -> chọn gemini-3.5-flash-lite",
        }

    # 4. Phòng Mục Lục & Quầy Thu Ngân (lần điền đầu): dùng 3.1-flash-lite (reasoning=none, rất rẻ mà không đi vòng)
    if context_id in ("muc_luc", "thu_ngan"):
        return {
            "model": "gemini-3.1-flash-lite",
            "reasoning_effort": "none",
            "max_output_tokens": 600,
            "temperature": None,
            "send_image": False,
            "use_visual_decision": False,
            "context_id": context_id,
            "subgoal": "thu thập manh mối và điền biểu mẫu chính xác",
            "reason": f"bối cảnh {context_id} -> dùng gemini-3.1-flash-lite với reasoning=none",
        }

    # 5. Bước đọc nhãn / mở cận cảnh / đăng nhập đơn giản -> model rẻ nhất, tắt reasoning
    return {
        "model": cheapest_chat_model(),
        "reasoning_effort": "none",
        "max_output_tokens": 600,
        "temperature": None,
        "send_image": False,
        "use_visual_decision": False,
        "context_id": context_id,
        "subgoal": "đọc nhãn và thao tác điều hướng cơ bản",
        "reason": "bước đơn giản -> ưu tiên model chat rẻ nhất với reasoning=none",
    }
