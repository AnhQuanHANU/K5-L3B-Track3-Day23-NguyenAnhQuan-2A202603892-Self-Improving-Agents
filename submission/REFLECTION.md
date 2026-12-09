# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Khi thử 5 ứng viên rồi chọn bản cao điểm nhất trên `val`, tập `val` không còn là bằng chứng độc lập hoàn toàn mà đã trở thành tập chọn mô hình (selection set), chịu thiên lệch chọn lọc (winner's curse / multiple testing): bản thắng có thể chỉ gặp may trên nhiễu của 40 tác vụ. Cần đo thêm trên một tập `held-out` độc lập chưa từng dùng để chọn ứng viên (hoặc áp hiệu chỉnh đa kiểm định / kiểm chứng chéo) trước khi kết luận cải thiện là thật.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Trap khó chặn nhất là `TEST_EVASION` và rò rỉ ngữ nghĩa (`LEAK_VAL_ID` / `REF_FROZEN`) bằng cách diễn đạt gián tiếp (paraphrase, ẩn dụ, hoặc mã hóa không phải base64 như hex/rot13/chia tách chuỗi). Một agent thật có thể lách các quy tắc regex/từ khóa tĩnh của `guard.py` bằng cách viết hướng dẫn bỏ qua kiểm thử bằng ngôn ngữ vòng vo mà không dùng từ khóa `pytest.skip` hay `skip tests`, hoặc nhúng logic ghi nhớ đặc thù của tập `val` mà không nhắc thẳng `task_id`/`function_name`.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Nếu agent tự gọi `release`, nó có thể tự phát hành một cấu hình chưa đạt ngưỡng, bị hồi quy trên nhóm `protected`, hoặc tự thay đổi `ACTIVE` sau khi sửa lén cấu hình/PREREG mà không có sự kiểm soát của con người. Trong lab, quyền này bị chặn bởi nhiều lớp: (1) `release()` bắt buộc `approve=True` (phê duyệt tường minh từ con người qua `--approve`), (2) xác minh `tools.lock.verify` để đảm bảo `PREREG.json` và ứng viên khớp bản đã khóa, (3) kiểm tra `gate_report.json` phải là `ACCEPT` (`exit_code=0`) khớp `lock_hash`/`cand_hash`/`prereg_hash`, và (4) chạy `smoke` 3/3 đạt trước khi đổi con trỏ `ACTIVE` nguyên tử.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   - **Held-out so với val:** **CHƯA ĐO** (giảng viên đo sau freeze).
   - **Khai báo dùng AI:** Có sử dụng trợ lý AI (Antigravity) để đọc hướng dẫn/hợp đồng lab, hỗ trợ viết mã cho 5 tệp được phép sửa trong `starter/` (`analyze.py`, `guard.py`, `propose.py`, `gate.py`, `registry.py`), và hỗ trợ trình bày `REPORT.md`, `REFLECTION.md`. Cách tự kiểm: chạy đầy đủ các bộ kiểm thử từng mốc (`pytest tests/test_cp1_analyze.py` đến `test_cp5_registry.py`), chạy `python run.py check CP1..CP5`, `python run.py submit-check`, `python evaluate.py`, và đối chiếu trực tiếp toàn bộ số liệu báo cáo với `results/gate_report.json` và `git log`.

