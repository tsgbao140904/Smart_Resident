# HƯỚNG DẪN KIỂM THỬ ỨNG DỤNG DI ĐỘNG TRÊN ĐIỆN THOẠI ANDROID THẬT & MAESTRO
**Smart Residence — Ứng dụng Di động Cư dân (React Native + Expo SDK 52)**

> **Trạng thái hiện tại của `NFR-COMP-03`:** `BLOCKED` (môi trường máy Windows hiện tại không cài đặt Android SDK/`adb`, không có điện thoại Android kết nối USB và không có macOS/Xcode). Tài liệu này cung cấp quy trình từng bước để người thực hiện hoàn tất kiểm thử native thực tế trên điện thoại Android thật (ưu tiên vì không tốn RAM chạy Android Emulator).

---

## Phương án 1 (Nhanh nhất — 5 phút, KHÔNG cần cài Android Studio): Chạy qua Expo Go trên điện thoại Android thật

### Bước 1. Chuẩn bị mạng & điện thoại
1. Kết nối máy tính Windows và điện thoại Android vào **cùng một mạng Wi-Fi**.
2. Cài đặt ứng dụng **Expo Go** (tương thích Expo SDK 52) trên điện thoại Android từ Google Play.
3. Lấy địa chỉ IP LAN của máy tính Windows:
   ```powershell
   ipconfig
   # Ghi nhận địa chỉ IPv4 Address của Wi-Fi (ví dụ: 192.168.1.25)
   ```

### Bước 2. Cấu hình URL Backend LAN cho Mobile App
Tạo hoặc cập nhật tệp `05_he_thong_phan_mem/resident-mobile/.env`:
```env
EXPO_PUBLIC_API_BASE_URL=http://192.168.1.25:8000/api
```
*(Thay `192.168.1.25` bằng IPv4 thực tế của máy tính; mở cổng `8000` trên Windows Defender Firewall cho mạng Private nếu cần).*

### Bước 3. Khởi động Backend & Expo Metro
Mở 2 cửa sổ PowerShell:
```powershell
# Cửa sổ 1: Khởi động Backend FastAPI lắng nghe toàn mạng LAN (0.0.0.0)
Set-Location "D:\Đồ án tốt nghiệp\File Tài liệu triển khai\05_he_thong_phan_mem\backend"
& "..\..\04_mo_hinh_hoc_sau\.venv_cuda\Scripts\uvicorn.exe" app.main:app --host 0.0.0.0 --port 8000

# Cửa sổ 2: Khởi động Expo Metro cho điện thoại Android
Set-Location "D:\Đồ án tốt nghiệp\File Tài liệu triển khai\05_he_thong_phan_mem\resident-mobile"
npx expo start --lan -c
```

### Bước 4. Quét QR & thực hiện danh mục kiểm thử bắt buộc trên điện thoại thật
Mở **Expo Go** → quét mã QR hiện trong PowerShell và xác minh tuần tự 12 hạng mục:
- [ ] Khởi động ứng dụng & màn hình Đăng nhập không vỡ bố cục.
- [ ] Đăng nhập bằng tài khoản cư dân (`resident_a1` / mật khẩu trong hướng dẫn cài đặt); đóng hẳn app và mở lại để xác nhận phiên lưu trong **Android Keystore (`expo-secure-store`)**.
- [ ] Trang chủ hiển thị đúng thông tin căn hộ, số phản ánh đang mở, thông báo mới.
- [ ] Hồ sơ cư dân hiển thị thông tin cá nhân, căn hộ, thành viên hộ gia đình và gửi yêu cầu cập nhật hồ sơ thành công.
- [ ] Gửi phản ánh tiếng Việt tự nhiên (không ép chọn loại sự cố / bộ phận), **chụp/chọn ảnh thật qua `expo-image-picker`**, xem trước ảnh, gửi thành công và nhận mã theo dõi `PA-...`.
- [ ] Gửi phản ánh đa sự cố (ví dụ rò rỉ nước + kẹt thang máy) → kiểm tra trạng thái "Ban quản lý đang xem xét".
- [ ] Kiểm tra hiển thị phản ánh vừa gửi ngay lập tức trên Web Ban quản lý (`http://localhost:5173`).
- [ ] Theo dõi phản ánh: lọc theo trạng thái, xem chi tiết, timeline, trao đổi bình luận.
- [ ] Bổ sung thông tin khi Ban quản lý yêu cầu, gửi yêu cầu kiểm tra lại (`reopen`) và đánh giá sao khi hoàn tất.
- [ ] Tắt Wi-Fi tạm thời để xác minh thông báo lỗi mất kết nối giữ nguyên nội dung đang nhập và thử gửi lại thành công khi có mạng (không sinh trùng phản ánh nhờ `Idempotency-Key`).
- [ ] Nhận thông báo in-app & đánh dấu đã đọc.
- [ ] Đăng xuất sạch phiên, chụp ảnh màn hình điện thoại lưu vào `05_he_thong_phan_mem/docs/screenshots/android_native/`.

---

## Phương án 2 (Tự động hóa E2E & xuất APK thử nghiệm): Cài Android Platform Tools + USB Debugging + Maestro

### Bước 1. Bật USB Debugging trên điện thoại Android
1. Vào **Cài đặt → Giới thiệu điện thoại** → chạm 7 lần vào **Số bản dựng (Build Number)** để bật *Tùy chọn nhà phát triển*.
2. Vào **Tùy chọn nhà phát triển → bật Gỡ lỗi USB (USB Debugging)**.
3. Cắm cáp USB vào máy tính Windows và chọn **Luôn cho phép từ máy tính này** khi điện thoại hỏi khóa RSA.

### Bước 2. Cài đặt Android SDK Platform Tools (`adb`) & kiểm tra thiết bị
1. Tải Android Command Line Tools / Platform Tools chính thức từ https://developer.android.com/studio#command-line-tools-only và giải nén vào `%LOCALAPPDATA%\Android\Sdk`.
2. Khai báo biến môi trường `ANDROID_HOME=%LOCALAPPDATA%\Android\Sdk` và thêm `%ANDROID_HOME%\platform-tools` vào `PATH`.
3. Xác minh kết nối thiết bị:
   ```powershell
   adb devices
   # Kỳ vọng hiển thị: <serial>    device
   adb reverse tcp:8000 tcp:8000
   ```

### Bước 3. Chạy Android Development Build / APK & kịch bản Maestro E2E
```powershell
# Chạy build trực tiếp lên thiết bị Android (yêu cầu JDK 17 + Android SDK Build-Tools)
Set-Location "D:\Đồ án tốt nghiệp\File Tài liệu triển khai\05_he_thong_phan_mem\resident-mobile"
npx expo run:android

# Hoặc build APK thử nghiệm bằng EAS Build (tài khoản Expo)
npx eas-cli build --platform android --profile preview

# Chạy kịch bản E2E tự động Maestro có sẵn
maestro test maestro/resident_e2e_flow.yaml
```

### Bước 4. Điều kiện chuyển trạng thái `NFR-COMP-03` & `NFR-SEC-02` sang `PASS`
Chỉ cập nhật `NFR-COMP-03` từ `BLOCKED` → `PASS` khi đã hoàn tất thực thi trên điện thoại/emulator Android thật, lưu log chạy (`adb` / Maestro) và ảnh chụp màn hình thiết bị thật tại `05_he_thong_phan_mem/docs/screenshots/android_native/`.
