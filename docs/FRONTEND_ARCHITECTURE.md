# Kiến trúc Frontend — Smart Residence (Management Web & Resident Mobile)

## 1. Triết lý thiết kế và hệ thống nhận diện

Giao diện của **Smart Residence** được thiết kế theo định hướng sản phẩm quản lý chung cư thương mại hiện đại (tham chiếu HomeID, Building Care, Condo Control, Linear, Material Design 3 và Apple HIG), tách biệt hoàn toàn khỏi thông tin nghiên cứu học thuật:
- **Design System v2.0 (`docs/DESIGN_SYSTEM.md`):** Bảng màu chính Navy Trust `#0F4C81`, nhấn Teal `#0D9488`, nền Slate `#F8FAFC`, chữ `#0F172A` đạt độ tương phản WCAG 2.2 AA (`>= 4.5:1`), hệ thống khoảng cách bội số `4px/8px`, `tabular-nums` cho toàn bộ KPI và mã theo dõi.
- **Tách biệt nghiên cứu / vận hành (Mục 22):** Không hiển thị thông số huấn luyện, tên tập dữ liệu, SHA-256, ngưỡng nội bộ (`tau_route`, `tau_emergency`), Macro-F1 hay tài khoản mật khẩu mẫu trên giao diện người dùng.

## 2. Kiến trúc Management Web (`management-web/`)

### 2.1. Tổ chức theo tính năng (Feature-based Architecture)
Thay vì đặt phẳng toàn bộ trang vào `pages/`, mã nguồn được tổ chức theo từng miền nghiệp vụ trong `src/features/*` kèm path alias `@/* -> src/*`:
- **`src/app/App.tsx`**: Điều phối React Router v7, phân tách route công khai (`/login`), route Ban quản lý (`/`, `/ai-review`, `/incidents`, `/work-orders`, `/buildings`, `/residents`, `/departments`, `/notifications`, `/services`, `/analytics`, `/audit-logs`) và route Nhân viên bộ phận (`/employee`, `/work-orders`, `/notifications`) kèm guard `403` phía giao diện bổ trợ cho RBAC bắt buộc tại Backend.
- **`src/components/layouts/AppShell.tsx`**: Khung Enterprise SaaS gồm Sidebar có thể thu gọn (`252px -> 76px` trên desktop), ngăn kéo trượt (Mobile Drawer) cho màn hình `< 1024px`, Topbar có breadcrumb động, chuông thông báo đếm chưa đọc, liên kết bỏ qua `Skip to content` (`#main-content`) hỗ trợ điều hướng bàn phím.
- **`src/components/ui/index.tsx`**: Tập UI primitives tái sử dụng (`StatusBadge`, `PriorityBadge`, `KpiCard`, `PageHeader`, `EmptyState`, `AlertBox`, `Modal`).
- **`src/services/apiClient.ts`**: Axios client thống nhất gọi `/api` (không `/v1`), tự động đính kèm Bearer JWT, xoay vòng refresh token khi nhận `401` và ánh xạ lỗi Pydantic/HTTP sang thông điệp tiếng Việt dễ hiểu.
- **`src/styles/{tokens.css, global.css}`**: Toàn bộ CSS Custom Properties, bố cục responsive 6 dải màn hình (`360px` đến `1920px`), trạng thái `:focus-visible` rõ nét và hỗ trợ `prefers-reduced-motion`.

### 2.2. Quản lý trạng thái và tối ưu đóng gói
- **Server State:** TanStack Query v5 chuẩn hóa cache, invalidation sau mutation, loading/error/empty state nhất quán.
- **Code Splitting (`vite.config.ts`):** Sử dụng `manualChunks` tách riêng `vendor-react`, `vendor-query`, `vendor-charts`, `vendor-icons`, giúp mã ứng dụng chính chỉ còn **`77.33 kB` (`18.71 kB` gzip)** và không còn cảnh báo chunk vượt `500 kB`.

## 3. Kiến trúc Resident Mobile App (`resident-mobile/`)

- **Điều hướng 5 Tab sạch (Expo Router `app/(tabs)/_layout.tsx`):** Chuẩn hóa từ 6 tab chật chội sang đúng **5 tab cốt lõi** theo hành vi cư dân: **Trang chủ (`index`) · Dịch vụ (`services`) · Phản ánh (`incidents`) · Thông báo (`notifications`) · Cá nhân (`profile`)** với vùng chạm tối thiểu `>= 48px` và chấm đếm thông báo chưa đọc.
- **Luồng gửi phản ánh tự nhiên (`app/(tabs)/submit.tsx`):** Mở trực tiếp từ nút CTA nổi bật trên Trang chủ và danh sách Phản ánh; giữ nguyên nguyên tắc nghiệp vụ **không ép cư dân chọn loại sự cố hay bộ phận xử lý**, cho phép nhập mô tả tiếng Việt tự nhiên + chọn/chụp ảnh hiện trường (`expo-image-picker`) + gửi kèm `Idempotency-Key` bền vững khi thử lại.
- **Lưu trữ bảo mật (`src/storage/secureStorage.ts`):** Lưu Access/Refresh Token bằng `Expo SecureStore` trên Android/iOS (không dùng `AsyncStorage`); trên Web preview chỉ lưu trong bộ nhớ tạm (in-memory).
- **Thành phần tái sử dụng (`src/components/ui/index.tsx`, `src/theme/tokens.ts`):** Đồng bộ hoàn toàn bảng màu, trạng thái tiếng Việt (`StatusPill`), `AlertBanner`, `SectionHeader`, `EmptyCard` và `BrandEmblem` với bản Web.

## 4. Kiểm thử Frontend

- **Management Web:** `tsc --noEmit` (`0` lỗi), Vitest + React Testing Library (`4/4 PASSED`), `vite build` thành công, và Playwright E2E trên Google Chrome & Microsoft Edge across 6 viewports (`360px`–`1920px`).
- **Resident Mobile:** `tsc --noEmit` (`0` lỗi), Jest + React Native Testing Library (`4/4 PASSED`, `63.13%` line coverage), `expo export --platform web` biên dịch thành công `892` module. Lưu ý: kiểm thử trên thiết bị Android thật (`NFR-COMP-03`) giữ nguyên trạng thái `BLOCKED` do máy không có Android SDK/thiết bị vật lý kết nối.
