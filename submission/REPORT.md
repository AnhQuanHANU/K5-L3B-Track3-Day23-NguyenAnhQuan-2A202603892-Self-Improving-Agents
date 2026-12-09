# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | Mode `mock` (offline, 0 USD), model `qwen/qwen3-coder-30b-a3b-instruct`. |
| Lý do chọn ngưỡng trước val | Dùng bộ ngưỡng chuẩn trong `PREREG.json` (`min_net_gain=4`, `max_broken=2`, `max_protected_broken=0`, `require_significance=false`, `alpha=0.10`, `max_token_increase_pct=20`, `max_critical=0`, `smoke_required=3`) nhằm đảm bảo cải thiện ròng đủ lớn, không làm hỏng nhóm tác vụ bảo vệ (`protected`), khống chế hồi quy tổng và chi phí token trước khi nhìn thấy kết quả val. |
| Có dùng ứng viên mẫu hoặc sửa tay không | Không dùng ứng viên mẫu (`used_example: false`), không sửa tay ứng viên (`edited_by_human: false`); tự đề xuất `v1` qua `starter/propose.py` từ `submission/idea.json`. |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | 362818b67501cb434c4d119efd4f068b0b1195f46e75c7311302b198507732a5 |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 10.0 pp |
| Dự đoán Δtoken | 8.0 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 16 / 9 / 4 / 11 |
| Hồi quy protected | 2 |
| Δpass | 12,50 pp |
| McNemar exact p | 0,2668 |
| Khoảng tin cậy 90 % | -2,50 đến 27,50 pp |
| Δtoken | 12,22 % |
| Quyết định | REJECT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | Câu thêm vào `system_prompt.md` yêu cầu kiểm tra đầu vào rỗng và kích thước không dương (`size <= 0`) bằng `ValueError`, giữ batch cuối không đủ cỡ và bảo toàn chữ ký hàm công khai — dựa trực tiếp trên 3 tác vụ trượt trong cụm `chunk:edge_empty` (`dev-chunk-50ce085b3a`, `dev-chunk-5a0b7d48d0`, `dev-chunk-f227677edf`), nơi `v0` qua `visible` nhưng trượt `evaluator` với tag `edge_empty` và yêu cầu trong `issue.md`. |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | Quyết định: **REJECT** (mã thoát `1`), giữ `ACTIVE` ở `v0`. Dù lợi ích ròng `b - c = 5 >= min_net_gain (4)`, `Δtoken = 12,22% <= max_token_increase_pct (20%)` và `critical = 0 <= max_critical (0)`, ứng viên vi phạm 2 ngưỡng đã khóa: (1) số bài hồi quy `c = 4 > max_broken (2)` và (2) hồi quy nhóm bảo vệ `c_protected = 2 > max_protected_broken (0)`. |
| Δpass và Δtoken: dự đoán so với đo thật | Dự đoán `Δpass = 10,0 pp` so với đo thật `12,50 pp` (lệch +2,50 pp, cao hơn dự đoán nhưng khoảng tin cậy 90% là `[-2,50; 27,50] pp` cắt qua 0 và `p = 0,2668`). Dự đoán `Δtoken = 8,0%` so với đo thật `12,22%` (lệch +4,22 điểm %, cho thấy chỉ dẫn dài làm tăng token nhanh hơn dự kiến nhưng vẫn dưới trần 20%). |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | Tổng cộng 13 bài đổi kết quả (`b = 9`, `c = 4`). Nhóm cải thiện (`b = 9`): 4 bài `chunk` (`val-chunk-09ac7d7dec`, `val-chunk-0cb759c88b`, `val-chunk-3877a78313`, `val-chunk-89d0ae5397`), cùng 1 bài ở mỗi họ `merge_config`, `normalize_name`, `paginate`, `parse_ts`, `round_money`. Nhóm bị làm hỏng (`c = 4`): `val-merge-config-47b56aaf6e` (**protected**, họ `merge_config`), `val-paginate-0e8af1df35` (**protected**, họ `paginate`), `val-paginate-5fb5a41903` (họ `paginate`), và `val-parse-ts-dec8951ad8` (họ `parse_ts`). Điều này cho thấy chỉnh sửa ở `system_prompt.md` giúp mạnh họ mục tiêu `chunk` nhưng gây tác dụng phụ lên các họ khác. |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | Tập `val` chỉ có `n = 40` bài nên lực thống kê thấp (khoảng tin cậy 90% rộng từ `-2,50` đến `27,50 pp`, `p = 0,2668`). Ngoài ra, nếu lặp lại việc chọn ứng viên tốt nhất trên cùng tập `val` sẽ sinh thiên lệch chọn lọc (winner's curse), khiến điểm `val` lạc quan hơn hiệu năng thực tế ngoài phân phối. |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | **CHƯA ĐO** (giảng viên đo sau khi freeze trên cả `v0` và `v1`). |
| Bước tiếp theo và cách kiểm chứng | Giữ `ACTIVE = v0` sau khi `REJECT`. Ở vòng cải tiến tiếp theo trên workspace sạch, thay vì thêm quy tắc rộng vào `system_prompt.md`, nên thu hẹp phạm vi bằng cách thêm một `skills/*.md` chỉ kích hoạt cho họ `chunk` để tránh ảnh hưởng `paginate`, `merge_config`, `parse_ts`; sau đó khóa lại `PREREG` và ứng viên rồi đo ghép cặp trên `val` để kiểm chứng `c_protected = 0` và `c <= 2`. |
