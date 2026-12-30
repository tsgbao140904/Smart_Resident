# HỆ THỐNG THIẾT KẾ SMART RESIDENCE (DESIGN SYSTEM v2.0)
**Áp dụng thống nhất cho Management Web (React + TypeScript + Vite) và Resident Mobile (React Native + Expo)**

---

## 1. Bản sắc & Nguyên tắc Thị giác
- **Tên sản phẩm:** **Smart Residence** — Hệ thống Quản lý Vận hành & Tiếp nhận Phản ánh Chung cư.
- **Định hướng thẩm mỹ:** Tinh gọn kiểu Enterprise SaaS hiện đại (lấy cảm hứng từ cấu trúc thông tin chặt chẽ của Linear, hệ thống token của shadcn/ui, và luồng nghiệp vụ PropTech chuẩn mực), ưu tiên khả năng quét nhanh thông tin sự cố, tránh lạm dụng bóng đổ nặng, gradient lòe loẹt hoặc thẻ lồng nhiều lớp.
- **Tách biệt tuyệt đối với nghiên cứu (Mục 22):** Không hiển thị tên đề tài, checkpoint, threshold, SHA-256 hay kết quả thực nghiệm học máy trên giao diện người dùng.

---

## 2. Design Tokens (Nguồn chân lý duy nhất)

### 2.1. Bảng màu chuẩn (Đạt tương phản WCAG 2.2 AA $\ge 4{,}5:1$)

| Vai trò Token | CSS Variable (Web) | Mobile Token (`theme/tokens.ts`) | Giá trị Hex | Mục đích sử dụng |
| --- | --- | --- | --- | --- |
| **Primary Brand** | `--sr-primary` | `colors.primary` | `#1D4ED8` | Nút hành động chính, mục menu đang chọn, liên kết, focus ring (`6,7:1` trên nền trắng) |
| **Primary Hover** | `--sr-primary-hover` | `colors.primaryDark` | `#1E40AF` | Trạng thái di chuột / nhấn của nút chính |
| **Primary Soft** | `--sr-primary-soft` | `colors.primarySoft` | `#EFF6FF` | Nền badge thông tin, thẻ nổi bật nhẹ |
| **Canvas Background** | `--sr-bg` | `colors.bg` | `#F6F8FB` | Nền tổng thể toàn ứng dụng |
| **Surface** | `--sr-surface` | `colors.surface` | `#FFFFFF` | Nền thẻ, bảng, thanh topbar, modal |
| **Surface Subtle** | `--sr-surface-subtle` | `colors.surfaceSubtle` | `#F8FAFC` | Nền tiêu đề bảng, hàng hover, khối phụ |
| **Border Hairline** | `--sr-border` | `colors.border` | `#E2E8F0` | Viền 1px phân tách thẻ, ô nhập, bảng |
| **Text Primary** | `--sr-text` | `colors.text` | `#0F172A` | Tiêu đề, nội dung chính (`17,4:1` trên trắng) |
| **Text Muted** | `--sr-text-muted` | `colors.textMuted` | `#475569` | Nhãn phụ, mô tả, thời gian (`7,0:1` trên trắng) |
| **Sidebar Dark** | `--sr-sidebar-bg` | — | `#0B1220` | Thanh điều hướng tối chuyên nghiệp trên Web |
| **Success** | `--sr-success` / `--sr-success-soft` | `colors.success` / `successSoft` | `#15803D` / `#DCFCE7` | Hoàn thành, đã xử lý, trạng thái hoạt động |
| **Warning** | `--sr-warning` / `--sr-warning-soft` | `colors.warning` / `warningSoft` | `#B45309` / `#FEF3C7` | Chờ xem xét, ưu tiên cao, cần bổ sung |
| **Danger / Emergency** | `--sr-danger` / `--sr-danger-soft` | `colors.danger` / `dangerSoft` | `#B91C1C` / `#FEE2E2` | Phản ánh khẩn cấp, quá hạn, lỗi xác thực, chặn 403 |
| **Review Accent** | `--sr-purple` / `--sr-purple-soft` | `colors.purple` / `purpleSoft` | `#6D28D9` / `#F3E8FF` | Đang xử lý kỹ thuật, điều phối đa bộ phận |

### 2.2. Typography (Hỗ trợ đầy đủ dấu tiếng Việt)
- **Web Font Stack:** `'Inter', 'Segoe UI', -apple-system, BlinkMacSystemFont, Roboto, sans-serif`.
- **Số liệu & Mã theo dõi:** `font-variant-numeric: tabular-nums` cho tất cả KPI, cột số trong bảng, mã `PA-2026-...`, `WO-2026-...` và mốc giờ.
- **Thang chữ:** Page H1 `22px / 700 / lh 1.3`, Section H2 `16px / 700 / lh 1.4`, Body `14px / 400 / lh 1.55`, Table/Caption `13px`, Micro label `12px / 600`.

### 2.3. Spacing, Radius, Elevation & Breakpoints
- **Hệ lưới khoảng cách (4px scale):** `4, 8, 12, 16, 20, 24, 32 px`.
- **Bo góc:** Input/Button `8px`, Card/Table `12px`, Modal/Drawer `14px`, Badge `999px`.
- **Độ nổi (Elevation):** `shadow-xs` (`0 1px 2px rgba(15,23,42,0.05)`) cho thẻ tĩnh, `shadow-md` (`0 8px 24px rgba(15,23,42,0.10)`) cho modal/drawer.
- **Breakpoints Web:** Mobile `360px`, Tablet `768px`, Compact Laptop `1024px` (chuyển Drawer/Sidebar), Desktop `1280px`, Wide `1440px`, Full HD `1920px`.
- **Reduced Motion:** Tôn trọng `@media (prefers-reduced-motion: reduce)` tắt chuyển động trang trí khi người dùng bật tùy chọn giảm chuyển động.

---

## 3. Thư viện Component Tái sử dụng

| Component | Web (`management-web/src/components/ui/`) | Mobile (`resident-mobile/src/components/ui/`) | Trạng thái hỗ trợ |
| --- | --- | --- | --- |
| **Button** | `Button.tsx` (`primary`, `secondary`, `ghost`, `danger`, `success`, `sm/md`) | `AppButton.tsx` (vùng chạm $\ge 46\text{px}$) | Hover, Focus-visible, Disabled, Loading |
| **Badge** | `Badge.tsx` (`blue`, `green`, `amber`, `red`, `purple`, `gray`) | `StatusBadge.tsx` | Kèm nhãn văn bản rõ (không chỉ dựa màu sắc) |
| **Card & KPI** | `Card.tsx`, `KpiCard.tsx` | `AppCard.tsx` | Header, Action slot, Tabular numbers |
| **PageHeader** | `PageHeader.tsx` | `ScreenHeader.tsx` | H1 duy nhất/trang, phụ đề, nút hành động |
| **States** | `EmptyState.tsx`, `ErrorBanner.tsx`, `Skeleton.tsx` | `EmptyState.tsx`, `ErrorBanner.tsx`, `LoadingState.tsx` | `role="alert"` cho lỗi, nút thử lại |
| **Feedback** | `Toast.tsx` (`aria-live="polite"`) | Alert / Inline status banner | Thông báo thành công / cảnh báo / lỗi |
| **Navigation** | `AppShell.tsx` (Collapsible Sidebar + Drawer + Breadcrumb) | `ResidentTabBar.tsx` (5 tabs chuẩn) | `aria-current="page"`, Skip-link `#main-content` |
