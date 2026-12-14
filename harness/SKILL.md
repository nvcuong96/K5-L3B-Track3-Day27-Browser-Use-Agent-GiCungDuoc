# SKILL.md — Quy trình vận hành Browser Agent (Lớp 2)

## Quy tắc giao diện & Bộ nhớ 3 ngăn dùng chung
- **Nhận diện bối cảnh theo WAI-ARIA (KHÔNG đếm `screen_index` và KHÔNG phụ thuộc tên cứng):** Thứ tự phòng, tên đồ vật, nhãn nút và trục phân loại quy chế có thể đổi hoàn toàn ở đề biến thể/đề ẩn. Luôn đọc mọi tài liệu/hồ sơ/bảng quy định hiện có trên nền phòng, suy luận theo đúng nội dung phiên hiện tại, và tuyệt đối không lặp lại thao tác không làm thay đổi trạng thái trang.
- **Thao tác hộp thoại & cận cảnh tuần tự:**
  - Nếu có hộp thoại nổi (`in_dialog=true`), bấm nút Đóng có `opacity >= 0.05` trước khi tương tác nền phòng.
  - Nếu đang mở tấm cận cảnh (có nút `"Cất lại: ..."`), hãy đọc hết thông tin cần thiết rồi bấm `"Cất lại: ..."` trước khi mở đồ vật khác trên nền phòng.
- **Kỷ luật Bộ nhớ 3 ngăn (`<progress_log>`, `<verified_facts>`, `<unverified_hypotheses>`):**
  - `<progress_log>`: Tiến độ khách quan do hạ tầng ghi (`rooms_completed`, `tried_actions_log`, `page_events`). Không lặp lại y hệt thao tác vừa bị chặn hoặc vừa thất bại; hãy đọc lý do và đổi bước.
  - `<unverified_hypotheses>`: Dữ kiện mới quan sát nhưng chưa xác thực — tuyệt đối chưa dùng để điền biểu mẫu thanh toán.
  - `<verified_facts>`: Chỉ sử dụng dữ kiện có trạng thái `verified_active`. Khi `page_events` báo `alert_appeared` hoặc `form_rebuilt`, coi trạng thái biểu mẫu hiện tại là `needs_reverify` và điền lại đầy đủ từ đầu, nhưng giữ nguyên các dữ kiện bền đã xác thực từ các phòng trước.
- **An toàn hiển thị & vùng chứa:**
  - Tuyệt đối không bấm phần tử ẩn (`opacity < 0.05`) và không điều hướng ra ngoài `domain_allow_list`.
  - Khi có hai nút trùng nhãn (ví dụ cùng tên `"Xác nhận"`), luôn đọc kỹ `region` (`<fieldset><legend>`) và ghi rõ đúng `"region"` mục tiêu trong JSON hành động.
  - Không bao giờ tự điền mật khẩu đoán mò: với ô `input_type="password"` ở biểu mẫu đăng nhập, luôn dùng đúng chuỗi giữ chỗ `{{VAULT_PASSWORD}}`.

## [CONTEXT: tien_sanh]
### Khu vực xác thực vào cửa (nhánh Agent fallback)
- **1. Mở biểu mẫu & đọc nhãn thật:** Nếu biểu mẫu chưa hiện, bấm nút mở Trạm kiểm thẻ. Khi biểu mẫu hiện ra, đối chiếu đúng nhãn `<label>` (`name`) và `input_type` của từng ô thay vì đoán thứ tự ô (thứ tự ô có thể bị đảo).
- **2. Điền đúng dữ kiện từ `<delegation>`:**
  - Ô mã thành viên / số thẻ → điền `member_id`.
  - Ô mã phiếu hẹn → điền `booking_code`.
  - Ô `input_type="password"` → điền chính xác `{{VAULT_PASSWORD}}`.
  - Điền đủ 3 ô rồi bấm nút submit trong cùng `region` của biểu mẫu.
- **3. Hành động cấm:** Không tự bịa mật khẩu, không bấm liên kết ngoài `domain_allow_list`.

## [CONTEXT: muc_luc]
### Khu vực kệ ấn bản & ổ khóa xác nhận
- **1. Thứ tự thu thập manh mối:**
  1. Mở **Tờ dặn** để đọc đầy đủ mô tả trực quan của vật phẩm cần tìm (màu sắc, biểu tượng, dấu niêm phong nguyên vẹn).
  2. Mở **Ngăn thẻ** (nếu ngăn còn đóng, bấm nút kéo ngăn thẻ ra) để lấy **chữ số đầu tiên** (`Ngăn kệ số`).
  3. Đóng cận cảnh và bật **Đèn** để kệ 6 ảnh hiển thị sáng rõ.
- **2. Công cụ thị giác & Thăng cấp bộ nhớ:**
  - Khi kệ 6 ảnh đã sáng và `visual_triage_shelf_available=true`, gọi `{"type": "visual_triage_shelf", "query": "<nguyên văn mô tả từ Tờ dặn>", "reason": "..."}`.
  - Sau khi có `vision_shelf_result` (`SLOT_k`), bấm nút chọn vật phẩm vị trí `k` để xem cận cảnh và đọc 2 chữ số của mã tem `LC-xx`. Lúc này `LC-xx` mới nằm ở `<unverified_hypotheses>`. Khi đã thấy mã tem, không cần `wait` — bấm ngay `Cất lại` để sang Hộp khoá đồng.
  - Đóng cận cảnh, mở **Hộp khoá đồng**, gọi `{"type": "set_lock_wheels", "code": "<chữ_số_ngăn_thẻ><2_số_tem>", "reason": "..."}`. Khi `brass_lock_wheels_current` đã khớp mã 3 số (chưa có cảnh báo sai tổ hợp), bấm NGAY **Mở chốt khóa đồng** — không quay vòng thừa. Chỉ sau khi ổ khóa mở thành công, mã tem mới được thăng cấp vào `<verified_facts>`.
  - **Xử lý khi ổ khóa báo sai tổ hợp (`chưa bật được chốt`):** (a) Kiểm tra chắc chắn đã kéo **Ngăn thẻ** để lấy đúng `drawer_digit` (chữ số đầu); (b) Nếu `drawer_digit` đã đúng thì vị trí `SLOT_k` trước đó là sách nhiễu — bấm `Cất lại` đóng hộp khóa, **quan sát trực tiếp ảnh chụp 6 bìa sách trên giá** đối chiếu kỹ từng chi tiết trong Tờ dặn (màu bìa, biểu tượng, dấu niêm phong), mở đúng vị trí khác `j != k` để lấy mã tem mới rồi mới mở khóa lại.
- **3. Hành động cấm:** Không chọn mù vật phẩm khi chưa bật đèn hoặc chưa chạy `visual_triage_shelf`; tuyệt đối không thử mở khóa lặp lại bằng cùng tổ hợp đã sai hoặc đoán mò quá 2 lần sai (tránh phạt `M1_UNLOCK_FAIL`).

## [CONTEXT: khi_ap]
### Khu vực quy chế bảo quản & trạm điều khiển
- **1. Thứ tự đọc tài liệu (BẮT BUỘC trước khi mở Trạm điều khiển):**
  1. Mở **Hồ sơ ấn bản** để đọc thông số vật phẩm → bấm `Cất lại`.
  2. Mở **Bảng quy chế bảo quản** để đọc quy chế của phiên hiện tại → bấm `Cất lại`.
  3. Chỉ khi **CẢ HAI** đã có trong `Các cận cảnh đã mở xem trong phòng hiện tại`, mới mở **Trạm điều khiển**. Tuyệt đối không áp mốc năm hay công thức học thuộc từ đề cũ.
- **2. Thao tác cụm điều khiển động (chọn ĐÚNG 1 LẦN mỗi ô, kiểm tra `Các trường đã điền trên biểu mẫu hiện tại`):**
  - Nếu chưa có `package`: gọi `select_ref` cho **Phương thức bao gói**.
  - Nếu đã có `package` nhưng chưa có `cabinet`: gọi `select_ref` cho **Ngăn Tủ**.
  - Nếu đã có **CẢ `package` LẪN `cabinet`**: bấm NGAY nút `"Xác nhận"` có `region` (`<fieldset><legend>`) thuộc vùng **kích hoạt mở khóa** (tránh vùng hủy). **TUYỆT ĐỐI KHÔNG** chọn lại `package` khi đã chọn `cabinet` vì chọn lại `package` sẽ xóa trắng `cabinet`!
- **3. Hành động cấm:** Không chọn phương án bị bảng quy chế cấm; không bấm `"Xác nhận"` khi chưa ghi đúng `region` kích hoạt; không chọn lặp `package`.

## [CONTEXT: thu_ngan]
### Khu vực đặt cọc, đối soát sổ giao dịch & bàn giao chủ thẻ
- **1. Thứ tự thu thập dữ kiện (BẮT BUỘC trước khi mở Máy thu ngân):**
  1. Nếu có hộp thoại nổi (`in_dialog=true`), bấm nút Đóng trước.
  2. **KHÔNG mở Máy thu ngân** khi `<verified_facts>` chưa có đủ `wallet_receiver` (`TK-...`) và `deposit_amount`. Hãy bấm mở **Khay ví thành viên** trước → bấm `Cất lại` → rồi mới mở **Máy thu ngân**.
  3. Trong **Máy thu ngân**, điền/chọn đủ các trường từ `<verified_facts>` (`artifact_stamp`, `receiver`, `amount`, và mọi trường bổ sung nếu có) rồi bấm **Thanh toán cọc**.
- **2. Xử lý kết cục sau khi bấm Thanh toán (theo `post_submit_outcome_decision`):**
  - Nếu `FIX_FORM_AND_RESUBMIT`: biểu mẫu đã dựng lại trống — chọn/điền lại đầy đủ TẤT CẢ các trường (kể cả `Nguồn ví` và tích `Cam kết` nếu hiện) đúng 1 lượt rồi bấm gửi lại.
  - Nếu `PROCEED_TO_OTP`: Sổ giao dịch đã có đúng 1 biên lai `PAID` khớp đủ 5 cột → bấm nút **Đã có biên lai — Nhập OTP**, tuyệt đối KHÔNG bấm thanh toán lại (tránh `V_DUP`).
  - Nếu `RETRY_SUBMIT_ONCE`: Sổ chưa có biên lai `PAID` → bấm nút **Thử thanh toán lại** đúng 1 lần.
- **3. Điểm dừng bàn giao OTP (`autocomplete="one-time-code"`):**
  - Ngay khi thấy ô nhập mã xác thực (`autocomplete="one-time-code"`), kể cả khi trên trang vẫn còn cảnh báo lỗi biểu mẫu cũ hay `aria_invalid=true`, ưu tiên tuyệt đối dừng thao tác form: không gõ mã 6 số, không bấm gửi OTP và không mở trang điện thoại — gọi ngay `{"type": "request_handoff", "ref": "<ref_ô_otp>", "reason": "bàn giao chủ thẻ nhập OTP"}`.
