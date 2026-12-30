# Quy định Thời hạn Xử lý (SLA Specification)

## 1. Bảng thời hạn xử lý chính thức theo mức độ ưu tiên

Nguồn xác thực duy nhất tại Backend: `backend/app/services/sla.py` (`SLA_HOURS_BY_PRIORITY`).

| Mức độ ưu tiên | Mã nội bộ | Thời hạn xử lý (SLA) | Ngưỡng cảnh báo "Sắp đến hạn" | Ghi chú vận hành |
|---|---|---:|---:|---|
| **Khẩn cấp** | `emergency` | **2 giờ** | Còn `<= 30 phút` | Hiển thị cảnh báo nổi bật *"Xử lý ngay, không trì hoãn đến hết thời hạn"* |
| **Cao** | `high` | **8 giờ** | Còn `<= 2 giờ` | Sự cố ảnh hưởng trực tiếp sinh hoạt/an toàn thiết bị |
| **Trung bình** | `medium` | **24 giờ** | Còn `<= 4 giờ` | Sự cố thông thường cần xử lý trong ngày |
| **Thấp** | `low` | **48 giờ** | Còn `<= 6 giờ` | Hạng mục bảo trì không gấp |

## 2. Quy tắc tính và hiển thị đồng hồ đếm ngược

- **Mốc bắt đầu (`sla_started_at`):**
  - Đối với phản ánh (`Incident`): thời điểm phản ánh được tiếp nhận và phân loại (`created_at`).
  - Đối với công việc (`WorkOrder`): thời điểm công việc được tạo và phân công (`created_at`), độc lập giữa các công việc khi một phản ánh nhiều sự cố được tách thành nhiều công việc.
- **Công thức:** `due_at = sla_started_at + SLA_HOURS_BY_PRIORITY[priority]`.
- **Hiệu chỉnh lệch đồng hồ thiết bị:** Backend trả về `server_time` (UTC ISO-8601) trong mọi phản hồi API; Frontend tự tính độ lệch `server_time - Date.now()` để tính đếm ngược, không phụ thuộc đơn thuần vào đồng hồ máy người dùng và hiển thị theo múi giờ `Asia/Ho_Chi_Minh` (`dd/MM/yyyy HH:mm`).
- **Tính bất biến của đồng hồ:**
  - **Không reset** khi đăng nhập lại, làm mới trang, chuyển màn hình, đổi nhân viên phụ trách hoặc điều chuyển bộ phận.
  - **Thay đổi mức độ ưu tiên (chỉ Ban quản lý / Quản trị):** tính lại `due_at` từ `sla_started_at` ban đầu (không tính lại từ thời điểm hiện tại) và bắt buộc ghi nhật ký `work_order.sla_priority_updated` lưu cả trạng thái `was_already_overdue` trước đó.
  - **Hoàn thành (`completed` / `resolved`):** dừng đồng hồ vĩnh viễn tại `completed_at`, hiển thị *Hoàn thành đúng hạn* hoặc *Hoàn thành trễ HH giờ MM phút*.
  - **Hủy (`cancelled`):** dừng đếm ngược.

## 3. Các trạng thái SLA và bộ lọc

| Mã `sla_status` | Nhãn tiếng Việt | Bộ lọc API (`GET /api/work-orders?sla_status=...`) |
|---|---|---|
| `not_started` | Chưa bắt đầu tính thời hạn xử lý | `not_started` |
| `on_track` | Còn `HH giờ MM phút` | `on_track` |
| `due_soon` | Sắp đến hạn · Còn `HH giờ MM phút` | `due_soon` |
| `due_now` | Đến hạn xử lý | `due_now` |
| `overdue` | Quá hạn `HH giờ MM phút` | `overdue` |
| `completed_on_time` | Hoàn thành đúng hạn | `completed_on_time` |
| `completed_late` | Hoàn thành trễ `HH giờ MM phút` | `completed_late` |
| `cancelled` | Đã hủy — dừng tính thời hạn | `cancelled` |
