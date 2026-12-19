# Bước 2 · Thiết kế hệ thống

Một tiến trình Django phục vụ cả Web API và trang quản trị theo kiến trúc **MVT (Model – View – Template) kết hợp Service Layer**. Năm module (`users`, `catalog`, `pricing`, `bookings`, `payments`) dùng chung CSDL PostgreSQL. DRF kiểm tra JWT và quyền truy cập, serializer kiểm tra kiểu dữ liệu. Service điều phối nghiệp vụ và giao dịch trong transaction. Django Admin (Jazzmin) dùng phiên đăng nhập Django: thao tác CRUD danh mục cơ bản đi qua Model/ORM + validator, còn các nghiệp vụ đặt tiệc, hủy và thu tiền gọi cùng Service Layer.

Tài liệu mô tả thiết kế tích hợp. Phần tính giá và gợi ý theo ngân sách nằm trong [PR #10](https://github.com/MinhThienMina/IE221-Wedding-Restaurant-API/pull/10) và [PR #12](https://github.com/MinhThienMina/IE221-Wedding-Restaurant-API/pull/12).

## 1. Kiến trúc hệ thống (MVT + Service Layer)

```mermaid
flowchart TD
    Client["Khách hàng / Postman / Swagger"] --> API["View Layer · DRF Views · JWT · Permission · Serializer"]
    AdminUser["Quản lý / Super Admin"] --> Admin["Template & Admin · Django Admin + Jazzmin"]
    API --> Service["Business Logic · Service Layer"]
    Admin --> Service
    Admin -.->|"CRUD danh mục cơ bản"| ORM
    Service --> Calendar["AvailabilityEngine · Kiểm tra lịch"]
    Service --> Price["PricingEngine · Tính giá & hoàn cọc"]
    Service --> Recommend["RecommendationService · Đọc lịch và danh mục để gợi ý"]
    Recommend --> Rank["RecommendationEngine · Xếp hạng theo ngân sách"]
    Rank --> Price
    Recommend --> ORM
    Service --> ORM["Model Layer · Django ORM (users / catalog / pricing / bookings / payments)"]
    ORM --> DB[("PostgreSQL · 9 bảng nghiệp vụ")]
```

## 2. Sơ đồ phân rã chức năng (29 chức năng)

```mermaid
flowchart LR
    Sys["Hệ thống quản lý nhà hàng tiệc cưới"] --> M1["1. Tài khoản & Phân quyền (6)"]
    Sys --> M2["2. Danh mục nhà hàng (4)"]
    Sys --> M3["3. Chính sách giá & Khuyến mãi (4)"]
    Sys --> M4["4. Đặt tiệc & Lịch sảnh (10)"]
    Sys --> M5["5. Thanh toán & Doanh thu (5)"]

    M1 --> F11["Đăng ký tài khoản"]
    M1 --> F12["Đăng nhập / Refresh / Đăng xuất (JWT)"]
    M1 --> F13["Xem & cập nhật hồ sơ cá nhân"]
    M1 --> F14["Đổi mật khẩu"]
    M1 --> F15["Xem & lọc danh sách tài khoản"]
    M1 --> F16["Phân vai trò & khóa/mở tài khoản"]

    M2 --> F21["Xem & lọc sảnh theo sức chứa"]
    M2 --> F22["Xem & sắp xếp gói thực đơn"]
    M2 --> F23["Xem & sắp xếp dịch vụ cộng thêm"]
    M2 --> F24["Quản trị danh mục qua Django Admin"]

    M3 --> F31["Xem chính sách giá hiện hành"]
    M3 --> F32["Kiểm tra mã khuyến mãi"]
    M3 --> F33["Tạo, sửa & kích hoạt chính sách giá"]
    M3 --> F34["Tạo, sửa & ngừng mã khuyến mãi"]

    M4 --> F41["Kiểm tra lịch trống theo ngày và ca"]
    M4 --> F42["Báo giá đặt tiệc tự động"]
    M4 --> F43["Tạo đơn giữ chỗ (HOLD)"]
    M4 --> F44["Xem danh sách & chi tiết đơn"]
    M4 --> F45["Sửa & xóa đơn khi còn HOLD"]
    M4 --> F46["Đổi lịch tiệc (reschedule)"]
    M4 --> F47["Hủy đơn đặt tiệc"]
    M4 --> F48["Xác nhận tiệc & gia hạn giữ chỗ"]
    M4 --> F49["Xem lịch tiệc theo tháng"]
    M4 --> F410["Gợi ý gói tiệc theo ngân sách"]

    M5 --> F51["Ghi nhận thu cọc (DEPOSIT)"]
    M5 --> F52["Ghi nhận tất toán (FINAL)"]
    M5 --> F53["Ghi nhận hoàn tiền (REFUND)"]
    M5 --> F54["Xem lịch sử & tóm tắt thanh toán"]
    M5 --> F55["Thống kê doanh thu ngày / tháng"]
```

**Phân quyền theo 4 vai trò:**
- **Khách vãng lai (Guest):** Đăng ký, đăng nhập, xem danh mục (sảnh, thực đơn, dịch vụ), kiểm tra lịch trống và nhận gợi ý gói tiệc theo ngân sách.
- **Khách hàng (`CUSTOMER`):** Quản lý hồ sơ/mật khẩu/đăng xuất, xem chính sách giá & kiểm tra mã khuyến mãi, báo giá, tạo/xem/sửa/xóa đơn `HOLD`, đổi lịch, hủy đơn và xem thanh toán của chính mình.
- **Quản lý (`MANAGER`):** Quản trị danh mục qua Django Admin, xem toàn bộ đơn & lịch tháng, gia hạn giữ chỗ, xác nhận tiệc, đổi lịch, hủy đơn, ghi nhận thu cọc / tất toán / hoàn tiền và xem báo cáo doanh thu.
- **Quản trị cấp cao (`SUPER_ADMIN`):** Toàn bộ quyền `MANAGER`, cộng thêm quản lý tài khoản & phân vai trò, quản trị & kích hoạt chính sách giá và mã khuyến mãi.

## 3. Sơ đồ lớp chức năng

![Sơ đồ lớp chức năng theo Hình 4](images/so-do-lop.png)

Luồng gợi ý theo ngân sách đi qua `RecommendationService → RecommendationEngine → PricingEngine`. Trong đó:
- **Nhóm chiến lược xếp hạng:** `RecommendationEngine` sử dụng lớp trừu tượng `RecommendationScorer` với hai lớp triển khai `BestValueScorer` (`BEST_VALUE`) và `LowestCostScorer` (`LOWEST_COST`) qua `sort_key()`.
- **Nhóm chiến lược giảm giá:** `PricingEngine` sử dụng lớp trừu tượng `DiscountStrategy` với hai lớp triển khai `PercentDiscount` và `FixedDiscount` (áp dụng đa hình qua `calculate_discount()`); `calculate()` tính toàn bộ chi phí, tiền cọc và sinh `pricing_snapshot`, còn `calculate_refundable_amount()` đọc `refund_rules` từ `pricing_snapshot` để tính tiền hoàn cọc.
- Quan hệ hợp thành một–nhiều giữa `WeddingRestaurant` và `Hall` thuộc mức thiết kế đề xuất.

## 4. Luồng nghiệp vụ chính

**Luồng gợi ý theo ngân sách (thiết kế).** `POST /api/v1/bookings/recommend/` công khai. `RecommendationService` đọc lịch và danh mục, bỏ qua đơn đã hủy hoặc giữ chỗ đã hết hạn. `RecommendationEngine` gọi `PricingEngine.calculate()` và chọn mã giảm tốt nhất trong các phương án có tiền cọc hợp lệ, sau đó xếp hạng theo `BEST_VALUE` hoặc `LOWEST_COST`. Khi ca yêu cầu không có phương án vừa ngân sách, service tìm ca khác trong cùng ngày và các ngày lân cận trong phạm vi ±3 ngày. Luồng này chỉ đọc dữ liệu.

**Luồng đặt tiệc (thiết kế).** `BookingService` đọc danh mục và chính sách giá đang áp dụng, gọi `AvailabilityEngine` giải phóng giữ chỗ hết hạn và kiểm tra sức chứa, lịch trống. `PricingEngine` nhận dữ liệu đã đọc, tính các thành phần tiền, tiền cọc và tạo `pricing_snapshot`. Service ghi `Booking` cùng `BookingServiceLine` trong một transaction. Partial unique index ở Bước 1 bảo vệ lượt đặt đồng thời; xung đột lịch trả HTTP `400` với mã `slot_conflict`.

**Luồng thu và hoàn tiền (thiết kế).** `PaymentService` kiểm tra quyền, trạng thái đơn, số tiền và khóa chống ghi trùng (`idempotency_key`), sau đó lưu `Payment` và cập nhật trạng thái `Booking` trong cùng transaction. Khi hủy đơn, hệ thống gọi `PricingEngine.calculate_refundable_amount()` đọc quy tắc hoàn cọc từ `pricing_snapshot`; chỉ ghi nhận đã hoàn sau khi giao dịch `REFUND` thành công.

## 5. Sơ đồ cơ sở dữ liệu (ERD)

![Sơ đồ cơ sở dữ liệu nhà hàng tiệc cưới](images/erd.png)

[Schema PostgreSQL](01-schema.dbml) mô tả 9 bảng nghiệp vụ hiện có. Ô `wedding_restaurant` là phần đề xuất riêng trong hình, đứng độc lập với `catalog_hall` (không thêm khóa ngoại hay migration).
