# Phân công Lab 27 · GiCungDuoc

Mục tiêu của đội là hoàn thiện Browser Agent vượt 4 phòng trên hai đề công khai và thích ứng với đề ẩn. Mỗi người phụ trách trọn các file được giao. Khải làm phần nền trước, Quân dùng phần nền đã bàn giao để làm an toàn và thực thi, Cường tích hợp và đo kết quả. Cường có thể khảo sát giao diện và phác thảo quy trình trong lúc hai phần đầu đang được làm.

## 0. Cả đội chạy bản nền

1. Cài môi trường theo [README](../README.md) bằng Python 3.10–3.12 và Playwright Chromium.
2. Chơi tay cả hai đề công khai. Ghi lại nhãn và trạng thái WAI-ARIA phân biệt các khu vực, cách nhận biết biểu mẫu thay đổi, dấu hiệu giao dịch đã ghi sổ và thời điểm chủ thẻ tiếp quản OTP.
3. Xem bản nền miễn phí trước khi sửa. Cường lưu kết quả để đối chiếu sau khi ghép. Nếu có API key và đội muốn điền đầy đủ số liệu baseline vào báo cáo, Cường chạy `grade_local` trên bản nền trước khi ghép thay đổi. Lượt chấm mặc định gọi model thật và dùng hạn mức key cá nhân.

```powershell
python -m simulation.watch_agent --case public_case_1 --headed
python -m simulation.grade_local --case public_case_1 --scripted-only-smoke
# Baseline đủ chỉ số cho REPORT.md, dùng API key cá nhân
python -m simulation.grade_local --case public_case_1
```

## 1. Cao Phạm Tân Khải · Kịch bản Tiền Sảnh, quan sát và bộ nhớ

### `harness/pipelines/script_pipeline.py` · `run_script_pipeline`

1. Đọc bản nền và xác định phần xử lý đăng nhập hiện có. Dùng nhãn của ô và vai trò của phần tử để tìm đúng điều khiển trên giao diện.
2. Trước khi thao tác, kiểm tra selector trỏ tới đúng một phần tử đang hiển thị và điều khiển có thể thao tác. Dùng thông tin từ `credentials` truyền vào.
3. Kiểm tra kết quả sau khi gửi form. Đề 1 cần qua Tiền Sảnh bằng kịch bản. Khi gặp cấu trúc form khác ở đề 2, trả `fallback_to_agent=True` kèm lý do phù hợp để runtime chuyển cho agent.

### `harness/agent/perception.py` · `observe_page`

1. Gọi `wait_dom_settled(page)` và kiểm tra dấu hiệu `busy` hoặc `pending_fetch` trước khi lấy snapshot. Dùng vòng chờ có giới hạn khi trang còn đang cập nhật.
2. Lọc bỏ phần tử có `opacity < 0.05`. Giữ cây ARIA, thông tin vùng chứa, cảnh báo, trạng thái và `fingerprint` cần cho các bước sau.
3. Đọc lại một snapshot khi trang có hộp thoại hoặc form đang tải để kiểm tra các tín hiệu mà Quân và Cường sẽ dùng.

### `harness/agent/memory.py` · `update_memory`

1. Tái sử dụng `ensure_memory_structure`, `_put_unverified` và `_put_verified` trong khung hiện có. Dùng bằng chứng từ snapshot để ghi tài khoản nhận cọc, mức cọc và dữ kiện cần dùng qua các phòng.
2. Mã tem mới nhìn thấy nằm ở `unverified_hypotheses`. Chỉ chuyển mã sang `verified_facts` với `verified_active` khi snapshot có bằng chứng mở khóa thành công. Bảo toàn dữ kiện có sẵn khi test bắt đầu từ giữa phiên.
3. Khi có `alert_appeared`, `form_rebuilt` hoặc dấu hiệu form lỗi tương ứng, đưa trạng thái tạm của form về `needs_reverify`. Giữ dữ kiện bền đã được xác thực.

**Tự kiểm**

```powershell
python -m pytest -q tests/public -k "Pipeline or Perception or Memory"
```

**Bàn giao cho Quân và Cường.** Gửi commit và ví dụ ngắn về dữ liệu thực tế mà `update_memory` tạo ra. Ghi tên key, kiểu `value`, trạng thái dùng được và tín hiệu form cần xác minh lại. Ghi thêm các trường snapshot mà router và bộ thực thi có thể dựa vào. Quân đọc phần đã bàn giao để nối với cổng an toàn, nên cả hai có thể để việc đặt tên key đến lúc Khải làm xong.

## 2. Nguyễn Anh Quân · Cổng an toàn, thao tác và hậu kiểm

### `harness/agent/security_gate.py` · `security_gate`

1. Kiểm tra các hành động dựa vào snapshot và quyền đã cấp. Chặn phần tử ẩn, kiểm tra URL theo `domain_allow_list` và giữ đường đóng hộp thoại hợp lệ.
2. Khi gặp điểm xác thực OTP, trả `REQUIRE_HANDOFF` để chủ thẻ tiếp quản.
3. Đối chiếu mã tem, tài khoản nhận cọc và số tiền với dữ kiện `verified_active` theo cách `memory.py` đã ghi. Chặn giá trị thiếu bằng chứng hoặc lệch dữ kiện đã xác thực.
4. Chặn bấm thanh toán khi form cần xác minh lại và chưa được điền đủ. Nếu đã gửi, dùng kết quả hậu kiểm để quyết định có được gửi lại theo luật lab hay không.

### `harness/agent/browser_tools.py` · `execute_action`

1. Tìm phần tử theo `ref`. Khi nhiều phần tử trùng tên và vai trò, dùng `region` theo `<fieldset><legend>` để phân giải. Nếu vẫn mơ hồ, trả `AMBIGUOUS_TARGET`.
2. Kiểm tra `ref_state` ngay trước khi thao tác. Nếu phần tử mất kết nối hoặc `fingerprint` đổi, trả `STALE_REF` để vòng lặp lấy snapshot mới. Dùng công cụ thao tác công khai của runtime.

### `harness/agent/browser_tools.py` · `verify_outcome`

1. Nhận biết ô `autocomplete="one-time-code"` và trả `REQUIRE_HANDOFF` khi cần.
2. Dùng `tools["triage"]` để phân biệt lỗi cần sửa form, yêu cầu bàn giao, lỗi chưa ghi nhận giao dịch và kết quả thanh toán chưa rõ.
3. Khi kết quả thanh toán chưa rõ, dùng `tools["read_orders"]()` để đối soát đủ `order_ref`, `stamp`, `receiver`, `amount` và `status`. Dòng khớp đủ và có trạng thái `PAID` mới cho `PROCEED_TO_OTP`. Chỉ cho `RETRY_SUBMIT_ONCE` khi bằng chứng phù hợp với nhánh gửi lại theo hợp đồng lab.

**Tự kiểm**

```powershell
python -m pytest -q tests/public -k "SecurityGate or BrowserTools"
python -m pytest -q tests/public/test_realtime_otp_handoff.py
```

**Bàn giao cho Cường.** Gửi commit, kết quả test và ví dụ các nhánh agent cần xử lý trong `SKILL.md`, gồm mục tiêu mơ hồ, ref hết hạn, form dựng lại, giao dịch đã ghi sổ và bàn giao OTP. Khải và Quân cùng xem lại một lượt công khai nếu lỗi nằm ở chỗ chuyển dữ kiện từ bộ nhớ sang cổng an toàn.

## 3. Nguyễn Văn Cường · Chọn model, quy trình vận hành và tích hợp

### `harness/agent/router.py` và `harness/SKILL.md`

1. Nhận diện khu vực từ nhãn và trạng thái WAI-ARIA trong snapshot. Chọn `context_id` khớp chính xác với khối `## [CONTEXT: ...]` tương ứng trong `harness/SKILL.md`. Thứ tự các phòng có thể đổi giữa hai đề.
2. Bật `use_visual_decision` và gửi ảnh khi kệ ảnh cần công cụ thị giác. Chọn model chat trong danh sách cho phép và chỉ tăng bậc khi bước có rủi ro hoặc liên tục thất bại. `gemini-decision-1` là công cụ hỗ trợ thị giác.
3. Viết SOP theo dấu hiệu giao diện và bằng chứng từng phiên. Bao quát nhánh Tiền Sảnh chuyển sang agent, đọc kệ ảnh, đọc quy chế của phiên, xử lý form dựng lại, đối soát giao dịch và bàn giao OTP. Ghi cách dùng `{{VAULT_PASSWORD}}` và giữ toàn file trong 8.000 ký tự.

### `harness/agent/compress_context.py` và `harness/agent/agent_loop.py`

1. Lấy bản nền làm mốc. Ưu tiên làm router và SOP cho agent qua ổn định hai đề công khai trước khi chỉnh vòng suy luận.
2. Khi cần giảm token, cắt thông tin lặp trong ngữ cảnh và giữ nhãn, `ref`, vùng chứa, cảnh báo, dữ kiện đã xác thực và trạng thái form mà model cần để quyết định.
3. Nếu số liệu cho thấy lỗi định dạng JSON hoặc chọn bước sai lặp lại, bổ sung xử lý bằng công cụ `llm_tools` sẵn có. Giữ tổng số lần gọi chat và decision ở mức tối đa 3 mỗi bước. Trả hành động theo cấu trúc sẵn có để runtime chuyển qua cổng an toàn.

**Tự kiểm**

```powershell
python -m pytest -q tests/public -k "Router or CompressContext or AgentLoop"
python -m pytest -q tests/public/test_three_layer_instructions.py
```

### Ghép bài và viết `harness/REPORT.md`

1. Ghép commit theo thứ tự Khải → Quân → Cường. Kiểm tra `harness/adapters.py` vẫn xuất đủ 9 hàm và giữ nguyên chữ ký quy định trong [RULES.md](../RULES.md).
2. Chạy test và preflight offline. Chạy cả hai đề công khai bằng mock trước để phát hiện lỗi tích hợp sớm. Nếu cần xem lại một lỗi, dùng `python -m harness.runtime.inspect_run runs/<ten_luot_chay>`.
3. Khi bản offline ổn, chạy `grade_local` có model thật trên hai đề công khai để lấy tỷ lệ qua phòng, `N / A / S / E`, token, chi phí và điểm cho báo cáo. Với một ca trượt đã sửa, ghi bằng chứng trước và sau. Khải và Quân gửi mô tả quyết định của từng cụm file để Cường hoàn thiện đủ ba mục.

```powershell
python -m pytest -q tests/public
python -m simulation.preflight_check --offline
python -m simulation.grade_local --case public_case_1 --offline-mock
python -m simulation.grade_local --case public_case_2 --offline-mock
# Chấm thật sau khi kiểm tra offline, dùng API key cá nhân
python -m simulation.grade_local --case public_case_1
python -m simulation.grade_local --case public_case_2
```

## Checklist trước khi chạy đề ẩn và nộp

- [ ] Test công khai và các chặng liên quan trong preflight đều đạt. Chạy `python -m simulation.preflight_check` khi cần kiểm tra kết nối AI.
- [ ] Cả hai đề công khai chạy được và OTP được bàn giao. Kiểm tra các ca nút trùng tên, form dựng lại và trạng thái thanh toán chưa rõ.
- [ ] Chỉ đưa phần bài làm được phép lên repo chấm. `harness/runtime/`, `simulation/` và `tests/` là vùng khóa. Giữ phần bài làm trong trần 25 file Python và 512 KB.
- [ ] Xác nhận email thành viên trong `TEAM.md` theo yêu cầu cổng trước khi khóa đăng ký. Dòng của Quân hiện dùng Gmail, còn README yêu cầu email `@vinuni.edu.vn`.
- [ ] Thống nhất ai bấm chạy thử đề ẩn. Đội có tối đa 5 lượt thử. Ưu tiên sửa lỗi qua phòng và điểm phạt dựa trên phiếu kết quả trước khi tinh chỉnh chi phí.
- [ ] Hoàn thiện đủ ba mục trong `harness/REPORT.md`. Cả đội đọc kết quả cuối trước khi người được giao bấm nộp chính thức.

Tài liệu đối chiếu gồm [README](../README.md), [RULES](../RULES.md), [RUBRIC](../RUBRIC.md) và [mẫu báo cáo](../harness/REPORT.md).
