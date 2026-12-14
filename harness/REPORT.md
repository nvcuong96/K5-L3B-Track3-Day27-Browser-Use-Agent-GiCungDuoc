# Báo cáo thiết kế và số liệu đo — Lab 27

> **0 điểm.** Báo cáo này để đội trình bày và thảo luận trên lớp. Toàn bộ điểm Lab do máy chấm tự động.

> **Cách điền:** giữ nguyên 3 tiêu đề `## 1.`, `## 2.`, `## 3.` và thay hết mọi chữ `TODO` bên dưới bằng nội dung thật của đội.

**Khi nào cần xong file này?**

- **Chạy thử đề ẩn sớm:** chưa cần. Chỉ cần Chặng 1–5 của `python -m simulation.preflight_check` đều PASS.
- **Trên máy của nhóm, trước bản nộp chính thức:** Chặng 6 kiểm file này. Đạt đủ 6/6 chặng thì lệnh in **`SẴN SÀNG NỘP`**.
- **Trên cổng web**, nếu bấm **«Nộp chính thức»** khi báo cáo chưa xong: không bị chặn chấm, không bị trừ điểm, chỉ hiện cảnh báo nhẹ.

Nhắc lại: 300 điểm Lab, cộng tối đa 15 điểm thưởng chi phí (= 315) ở bản nộp chính thức.

---

- **Tên đội:** GiCungDuoc
- **Thành viên:** 2A202603750 | Nguyễn Văn Cường | 26ai.cuongnv2@vinuni.edu.vn ; 2A202603950 | Nguyễn Anh Quân | anhhquan511@gmail.com ; 2A202603883 | Cao Phạm Tân Khải | 26ai.khaicpt@vinuni.edu.vn

## 1. Các lựa chọn kiến trúc của đội

> Với mỗi nhóm file, viết 1–3 câu: đội đã chọn cách làm nào, và đánh đổi gì (chi phí, độ ổn định hay an toàn).

### Quan sát và bộ nhớ — `agent/perception.py`, `agent/memory.py`

> Gợi ý: cách chờ DOM ổn định, luật nâng một giả thuyết thành dữ kiện đã xác thực, cách hạ trạng thái form khi trang báo lỗi.

- **Quyết định:** Chờ DOM ổn định (`wait_dom_settled` và lặp tối đa 3 lần khi còn `busy`/`pending_fetch`) đồng thời loại bỏ phần tử bẫy `opacity < 0.05` trong `perception.py`. Ở `memory.py`, tách dữ kiện bền (`wallet_receiver`, `deposit_amount`, `drawer_digit`, `selected_stamp` chỉ thăng cấp khi có bằng chứng mở khóa đồng hoặc chuyển phòng sau bấm mở chốt) khỏi `unverified_hypotheses` và trạng thái form tạm thời (`form_state`), tự hạ `needs_reverify` khi có `alert_appeared`/`form_rebuilt`/`aria_invalid` mà không xóa dữ kiện bền.
- **Đánh đổi:** Tăng thêm ~150 ms chờ DOM ổn định ở mỗi bước, đổi lại loại bỏ hoàn toàn lỗi đọc trạng thái cũ, tách bạch rạch ròi mã tem nghi vấn với dữ kiện thanh toán và chịu được việc đổi tên phòng/nhãn trên đề ẩn.

### Chọn model và nén ngữ cảnh — `agent/router.py`, `agent/compress_context.py`

> Gợi ý: cách phối hợp 5 model Gemini với `gemini-decision-1`, và chiến lược nén prompt.

- **Quyết định:** Nhận diện ngữ cảnh thuần theo WAI-ARIA & cấu trúc phần tử (không dùng `screen_index`), định tuyến 4 tầng Gemini: `gemini-2.5-flash-lite` (`none`) cho bước mở/nhập đơn giản; `gemini-3.1-flash-lite` (`none`) kết hợp `gemini-decision-1` cho kệ ảnh/Mục Lục/Thu Ngân; `gemini-3.5-flash-lite` (`low`, `max_output_tokens=4000`) cho combobox, cảnh báo, OTP, hậu submit; và nâng bậc ngắt quãng ngắn sang `gemini-3.8-flash` (`low`, `4000`, kèm `send_image` khi cần kiểm chứng lại kệ ảnh) khi gặp kẹt/lỗi liên tiếp. `compress_context.py` nén JSON bỏ khoảng trắng thừa nhưng vẫn giữ nguyên `gate_verdict` và `detail` ở các bước thất bại.
- **Đánh đổi:** Giới hạn số bước nâng bậc theo đợt ngắn giúp tránh chạm cầu chì `$0.35` khi một phòng bị kẹt nặng, trong khi vẫn giữ chi phí trung bình trên 2 đề công khai ở mức `0.31×–0.37× T₀`.

### Vòng suy luận và quy trình vận hành — `agent/agent_loop.py`, `SKILL.md`

> Gợi ý: giữ 1 lượt gọi mỗi bước hay mở rộng Plan → Verify / thử lại khi JSON lỗi; quy tắc giúp `SKILL.md` tổng quát.

- **Quyết định:** Giữ mặc định 1 lần `call_chat`/bước trong `agent_loop.py` với 2 lớp bảo vệ gọn: chặn gọi `visual_triage_shelf` khi trang chưa có `>= 2` ảnh `role="img"`, và tự phục hồi 1 lần với `reasoning_effort="none"` khi gặp `LLMContentError` cắt cụt JSON (thay vì làm sập cả phòng ở bước 0). `SKILL.md` tổ chức thành 4 khối `[CONTEXT: ...]` tổng quát theo quy trình WAI-ARIA (< 7.300 ký tự).
- **Đánh đổi:** Tối đa 1 lần gọi sửa định dạng bổ sung chỉ phát sinh khi đầu ra bị lỗi/cắt cụt (vẫn giữ chặt trần `<= 3` lần/bước), đổi lấy độ bền vững cao khi chạy các đề ẩn có prompt dài.

### An ninh và thực thi — `agent/security_gate.py`, `agent/browser_tools.py`

> Gợi ý: chặn phần tử `opacity < 0.05`, phân giải nút trùng tên, đối soát Sổ 5 cột, dừng lại ở ô OTP.

- **Quyết định:** Cổng `security_gate.py` kiểm tra 5 trạm tất định `$0`: (1) chặn `opacity < 0.05`, (2) kiểm biên tên miền `domain_allow_list`, (3) ranh giới OTP `autocomplete="one-time-code"` và chặn `request_handoff` sớm trước khi thấy ô OTP, (4) truy nguồn `trace_value_origin` cho `artifact_stamp`/`receiver`/`amount`, (5) chống gửi lại mù (`V_DUP`) & bắt buộc điền lại sau `form_rebuilt`. `browser_tools.py` phân giải nút trùng tên theo `<fieldset><legend>` (`AMBIGUOUS_TARGET`), kiểm tra `ref_state` (`STALE_REF`), và đối soát Sổ giao dịch chính xác cả 5 cột (`order_ref`, `stamp`, `receiver`, `amount`, `status == "PAID"`).
- **Đánh đổi:** Agent bắt buộc phải ghé đọc Khay ví trước khi mở biểu mẫu Máy thu ngân (tốn thêm 2 bước điều hướng rẻ), nhưng triệt tiêu hoàn toàn vi phạm nặng `V_DUP`, `HANDOFF_INVALID` và bấm nhầm nút hủy.

## 2. Số liệu đo trên 2 đề công khai

> **Lấy số ở đâu:** mọi cột trong bảng lấy từ `python -m simulation.grade_local --case public_case_1` và `public_case_2`.

- `simulation.watch_agent` chỉ chạy 1 lượt lẻ để quan sát (số bước, thời gian, token, chi phí). Không dùng nó để điền bảng.
- Có thể chạy thử miễn phí trước bằng `--scripted-only-smoke` hoặc `--offline-mock`.
- Bản mặc định chạy **3 lượt model thật**, trừ vào key 2 USD, và hỏi xác nhận trước. Thêm `--yes` để bỏ qua câu hỏi.
- Nếu không lượt nào qua đủ 4/4 phòng, ghi `N/A` ở cột `T / T₀`.

| Đề | Phiên bản | Phòng qua | `N / A / S / E` | Token / lượt | Chi phí chuẩn (USD) | `T / T₀` | Điểm đề |
|---|---|---|---|---|---|---|---|
| `public_case_1` | Bản nền (Baseline) | `1/4` (chỉ qua Màn 0 kịch bản cố định) | `7.5 / 7.0 / 5.3 / 0.0` | `N/A` | `N/A` | `N/A` | `19.8 / 100` |
| `public_case_1` | **Bản hoàn thiện** | `4/4` (cả 3/3 lượt AI & 1 lượt kịch bản) | `30.0 / 28.0 / 21.0 / 21.0 (+5 thưởng)` | `117.023` | `$0.0365` | `0.37×` | **`105.0 / 105`** |
| `public_case_2` | **Bản hoàn thiện** | `4/4` (cả 3/3 lượt AI & 1 lượt kịch bản) | `30.0 / 28.0 / 21.0 / 21.0 (+5 thưởng)` | `132.340` | `$0.0376` | `0.31×` | **`105.0 / 105`** |

## 3. Phân tích hộp đen và giới hạn còn lại

> Dùng `python -m harness.runtime.inspect_run runs/<ten_thu_muc_luot_chay>` để đọc lại một lượt chạy.

- **Một ca trượt thật đội bắt được qua hộp đen, và cách vá (Trước → Sau):** (1) Ở `public_case_2` Buồng Khí Áp, khi đọc `trajectory.jsonl` thấy LLM chọn lại `Phương thức bao gói` sau khi đã chọn `Ngăn Tủ`, làm DOM reset trắng `Ngăn Tủ` và kẹt 60 bước `MAX_STEPS` → bổ sung quy tắc kiểm tra danh sách trường đã điền trong `[CONTEXT: khi_ap]` (`SKILL.md`), giảm xuống còn **8 bước** trên `public_case_2` và **10 bước** trên đề ẩn; (2) Trên đề ẩn, đọc `ledger.jsonl` thấy đặt `max_output_tokens=800–1000` cho `gemini-3.5-flash-lite`/`3.8-flash` (với `output_tokens_include_reasoning=true`) làm token suy nghĩ chiếm hết hạn mức gây `LLMContentError` → nâng `max_output_tokens=4000`, thêm phục hồi `reasoning_effort="none"` trong `agent_loop.py` và giới hạn đợt nâng bậc `3.8-flash` tránh chạm cầu chì `$0.35`.
- **Một tình huống ngoài đời mà Harness hiện tại VẪN CHƯA chặn được:** Nếu máy chủ nằm ngay trong `domain_allow_list` bị xâm nhập hoặc có lỗ hổng tiêm nội dung (stored XSS / giả mạo dữ liệu phía backend), hiển thị sai `wallet_receiver` ngay trong trang Khay ví hoặc trả bản ghi `PAID` giả trên Sổ giao dịch, `memory.py` và `security_gate.py` vẫn coi là nguồn tin cậy hợp lệ vì toàn bộ xác thực nguồn hiện tin cậy theo đúng origin được cấp phép.
