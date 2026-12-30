# Chuẩn Thuật ngữ Tiếng Việt (Vietnamese Terminology Guide)

Tài liệu thống nhất tên gọi giữa Website Quản lý/Nhân viên, Ứng dụng Cư dân, Tài liệu hướng dẫn sử dụng và Báo cáo khóa luận. Các mã định danh kỹ thuật (`enum`, tên cột CSDL, khóa JSON API) được giữ nguyên bằng tiếng Anh và ánh xạ sang tiếng Việt tại tầng giao diện (`management-web/src/utils/labels.ts`).

## 1. Tên chức năng chính

| Đường dẫn / Mã nội bộ | Tên hiển thị tiếng Việt chính thức |
|---|---|
| `/` | Tổng quan |
| `/ai-review` | Phản ánh chờ xem xét |
| `/incidents` | Quản lý phản ánh |
| `/work-orders` | Quản lý công việc |
| `/buildings` | Quản lý tòa nhà và căn hộ |
| `/residents` | Quản lý cư dân |
| `/departments` | Quản lý bộ phận và nhân viên |
| `/services` | Dịch vụ cư dân |
| `/notifications` | Thông báo |
| `/analytics` | Thống kê |
| `/audit-logs` | Lịch sử hoạt động |

## 2. Ánh xạ mã kỹ thuật sang ngôn ngữ nghiệp vụ

| Nhóm | Mã nội bộ | Hiển thị tiếng Việt |
|---|---|---|
| Loại sự cố | `electricity` / `water` / `elevator` / `sanitation` | Điện / Nước / Thang máy / Vệ sinh |
| Mức độ ưu tiên | `emergency` / `high` / `medium` / `low` | Khẩn cấp / Cao / Trung bình / Thấp |
| Số lượng sự cố | `single` / `multiple` / `insufficient` / `none` | Một sự cố / Nhiều sự cố độc lập / Thiếu thông tin / Không có sự cố / Ngoài phạm vi |
| Bộ phận | `electrical` / `plumbing` / `elevator_vendor` / `janitorial` / `site_operations` / `safety_response` | Kỹ thuật Điện / Cấp thoát nước / Bảo trì Thang máy / Vệ sinh Môi trường / Vận hành Tòa nhà / An ninh & PCCC |
| Chế độ điều phối | `auto_route` / `manual_bql` | Tự động phân công / Ban quản lý xem xét |
| Trạng thái xử lý | `received`, `pending_manager_review`, `assigned`, `accepted`, `in_progress`, `transfer_requested`, `resolved`/`completed`, `closed`, `cancelled` | Đã tiếp nhận, Chờ xem xét, Đã phân công, Nhân viên đã tiếp nhận, Đang xử lý, Yêu cầu điều chuyển, Đã hoàn thành, Đã đóng, Đã hủy |

## 3. Quy ước định dạng thời gian & ngôn ngữ

- Locale chuẩn: `vi-VN`, múi giờ hiển thị `Asia/Ho_Chi_Minh`, định dạng `dd/MM/yyyy HH:mm` (24 giờ).
- Không hiển thị trên màn hình nghiệp vụ phổ thông các thuật ngữ ML nội bộ (`Multi-label`, `Multiplicity`, `Classification Head`, `OOD`, `ECE`, `Macro-F1`, `tau_route`, `Logit`, tên checkpoint/dataset nghiên cứu).
