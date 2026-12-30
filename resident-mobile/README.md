# Smart Residence — Resident Mobile App (React Native + Expo)

Ứng dụng di động dành cho cư dân chung cư Smart Residence, xây dựng với Expo Router, TypeScript, TanStack Query và Expo SecureStore.

## Cấu trúc thư mục

```text
resident-mobile/
├── app/                      # Expo Router screens
│   ├── _layout.tsx           # Root Stack + QueryClient + AuthProvider
│   ├── index.tsx             # Splash screen khôi phục phiên an toàn
│   ├── login.tsx             # Đăng nhập cư dân + khôi phục tài khoản
│   ├── (tabs)/               # 5 Bottom Tabs chính: Trang chủ · Dịch vụ · Phản ánh · Thông báo · Cá nhân
│   │   ├── _layout.tsx       # Custom 5-tab bar (touch target >= 48px, unread badge)
│   │   ├── index.tsx         # Trang chủ cư dân + CTA gửi phản ánh nhanh
│   │   ├── services.tsx      # Dịch vụ cư dân & Danh bạ bộ phận
│   │   ├── incidents.tsx     # Danh sách phản ánh & lọc trạng thái
│   │   ├── notifications.tsx # Thông báo từ Ban quản lý
│   │   ├── profile.tsx       # Hồ sơ cư dân, hộ gia đình, đổi mật khẩu, đăng xuất
│   │   └── submit.tsx        # Màn hình gửi phản ánh tiếng Việt tự nhiên + ảnh hiện trường
│   └── incident/[id].tsx     # Chi tiết phản ánh, timeline, trao đổi, bổ sung, đánh giá
├── src/
│   ├── components/ui/        # StatusPill, AlertBanner, SectionHeader, EmptyCard, BrandEmblem
│   ├── providers/            # AuthProvider (JWT + SecureStore + Push Token)
│   ├── services/             # apiClient.ts (baseURL: /api, refresh rotation)
│   ├── storage/              # secureStorage.ts (Expo SecureStore native / memory web)
│   ├── theme/                # tokens.ts (Smart Residence Design System v2.0)
│   └── types/                # models.ts
├── __tests__/                # Jest + React Native Testing Library
└── maestro/                  # Kịch bản kiểm thử Android/iOS E2E (Maestro)
```

## Chạy và kiểm thử

```powershell
# Cài đặt phụ thuộc
npm install

# Cấu hình biến môi trường (dùng URL /api không /v1)
Copy-Item .env.example .env

# Chạy Expo Development Server
npm run start

# Chạy trên Web Preview (chỉ dùng kiểm tra giao diện nhanh, không thay thế thiết bị Android thật)
npm run web

# Kiểm tra TypeScript & Unit/Component Tests
npm run typecheck
npm test
```

> Lưu ý: Tài khoản cư dân được cấp từ Ban quản lý tòa nhà; không hiển thị thông tin đăng nhập mẫu trên giao diện. Xem hướng dẫn chạy trên thiết bị Android thật tại `../docs/ANDROID_NATIVE_TEST_GUIDE.md`.
