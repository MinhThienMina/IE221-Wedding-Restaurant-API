# Bước 2 · Thiết kế hệ thống

Một tiến trình Django phục vụ cả Web API và trang quản trị theo kiến trúc **MVT (Model – View – Template) kết hợp Service Layer**. Năm module (`users`, `catalog`, `pricing`, `bookings`, `payments`) dùng chung CSDL PostgreSQL. DRF kiểm tra JWT và quyền truy cập, serializer kiểm tra kiểu dữ liệu. Service điều phối nghiệp vụ và giao dịch trong transaction. Django Admin (Jazzmin) dùng phiên đăng nhập Django: thao tác CRUD danh mục cơ bản đi qua Model/ORM + validator, còn các nghiệp vụ đặt tiệc, hủy và thu tiền gọi cùng Service Layer.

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
    Service --> ORM["Model Layer · Django ORM (users / catalog / pricing / bookings / payments)"]
    ORM --> DB[("PostgreSQL · 9 bảng nghiệp vụ")]
```

## 2. Sơ đồ phân rã chức năng (28 chức năng)

```mermaid
flowchart LR
    Sys["Hệ thống quản lý nhà hàng tiệc cưới"] --> M1["1. Tài khoản & Phân quyền (6)"]
    Sys --> M2["2. Danh mục nhà hàng (4)"]
    Sys --> M3["3. Chính sách giá & Khuyến mãi (4)"]
    Sys --> M4["4. Đặt tiệc & Lịch sảnh (9)"]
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

    M5 --> F51["Ghi nhận thu cọc (DEPOSIT)"]
    M5 --> F52["Ghi nhận tất toán (FINAL)"]
    M5 --> F53["Ghi nhận hoàn tiền (REFUND)"]
    M5 --> F54["Xem lịch sử & tóm tắt thanh toán"]
    M5 --> F55["Thống kê doanh thu ngày / tháng"]
```

**Phân quyền theo 4 vai trò:**
- **Khách vãng lai (Guest):** Đăng ký, đăng nhập, xem danh mục (sảnh, thực đơn, dịch vụ) và kiểm tra lịch trống.
- **Khách hàng (`CUSTOMER`):** Quản lý hồ sơ/mật khẩu/đăng xuất, xem chính sách giá & kiểm tra mã khuyến mãi, báo giá, tạo/xem/sửa/xóa đơn `HOLD`, đổi lịch, hủy đơn và xem thanh toán của chính mình.
- **Quản lý (`MANAGER`):** Quản trị danh mục qua Django Admin, xem toàn bộ đơn & lịch tháng, gia hạn giữ chỗ, xác nhận tiệc, đổi lịch, hủy đơn, ghi nhận thu cọc / tất toán / hoàn tiền và xem báo cáo doanh thu.
- **Quản trị cấp cao (`SUPER_ADMIN`):** Toàn bộ quyền `MANAGER`, cộng thêm quản lý tài khoản & phân vai trò, quản trị & kích hoạt chính sách giá và mã khuyến mãi.

## 3. Sơ đồ lớp (Class Diagram)

```mermaid
classDiagram
    class User {
      +int id
      +str username
      +str email
      +str phone
      +str role
      +bool is_active
      +bool is_staff
      +bool is_superuser
      +save()
    }

    class CatalogItem {
      <<abstract>>
      +int id
      +str code
      +str name
      +str description
      +bool is_active
    }

    class Hall {
      +int min_tables
      +int max_tables
    }

    class MenuPackage {
      +list dishes
      +dict price_config
      +clean()
    }

    class ExtraService {
      +str unit
      +dict price_config
      +clean()
    }

    class PricingPolicy {
      +int id
      +str code
      +str name
      +dict config
      +bool is_active
      +clean()
    }

    class Promotion {
      +int id
      +str code
      +str name
      +date start_date
      +date end_date
      +dict rules
      +bool is_active
      +clean()
    }

    class Booking {
      +int id
      +str code
      +date event_date
      +str shift
      +int table_count
      +str status
      +datetime hold_expires_at
      +int total_amount
      +int deposit_required
      +dict pricing_snapshot
    }

    class BookingServiceLine {
      +int id
      +int quantity
      +str service_name_snapshot
      +str service_unit_snapshot
      +int unit_price
      +int line_total
    }

    class Payment {
      +int id
      +str payment_type
      +str method
      +str status
      +int amount
      +str idempotency_key
      +datetime paid_at
    }

    class AvailabilityEngine {
      +expire_holds()
      +check_slot()
      +list_availability()
    }

    class PricingEngine {
      +menu_price()
      +promotion_discount()
      +calculate()
      +calculate_refundable_amount()
    }

    class BookingService {
      +quote()
      +create_hold()
      +update_hold()
      +delete_hold()
      +confirm()
      +cancel()
      +reschedule()
      +extend_hold()
    }

    class PaymentService {
      +record_deposit()
      +settle()
      +refund()
    }

    CatalogItem <|-- Hall
    CatalogItem <|-- MenuPackage
    CatalogItem <|-- ExtraService

    User "1" <-- "0..*" Booking : khách đặt
    Hall "1" <-- "0..*" Booking
    MenuPackage "1" <-- "0..*" Booking
    PricingPolicy "1" <-- "0..*" Booking
    Promotion "0..1" <-- "0..*" Booking
    Booking "1" <-- "0..*" BookingServiceLine
    ExtraService "1" <-- "0..*" BookingServiceLine
    Booking "1" <-- "0..*" Payment
    User "1" <-- "0..*" Payment : ghi nhận
    Payment "0..1" <-- "0..*" Payment : giao dịch gốc

    BookingService ..> Booking
    BookingService ..> BookingServiceLine
    BookingService ..> AvailabilityEngine
    BookingService ..> PricingEngine
    PaymentService ..> Payment
    PaymentService ..> Booking
    PaymentService ..> PricingEngine
```

> **Quy ước cài đặt OOP (Issues #2–#4):** Các lớp nghiệp vụ `PricingEngine`, `AvailabilityEngine`, `BookingService` và `PaymentService` được tổ chức thành `class` đúng tên trong mã nguồn Python để khớp trực tiếp giữa sơ đồ lớp và code thực tế.

## 4. Luồng nghiệp vụ chính

**Luồng đặt tiệc.** `BookingService` đọc danh mục và chính sách giá đang áp dụng, gọi `AvailabilityEngine` giải phóng giữ chỗ hết hạn và kiểm tra sức chứa, lịch trống. `PricingEngine` nhận dữ liệu đã đọc, tính các thành phần tiền, tiền cọc và tạo `pricing_snapshot`. Service ghi `Booking` cùng `BookingServiceLine` trong một transaction. Partial unique index ở Bước 1 bảo vệ lượt đặt đồng thời; xung đột lịch trả HTTP `400` với mã `slot_conflict`.

**Luồng thu và hoàn tiền.** `PaymentService` kiểm tra quyền, trạng thái đơn, số tiền và khóa chống ghi trùng (`idempotency_key`), sau đó lưu `Payment` và cập nhật trạng thái `Booking` trong cùng transaction. Khi hủy đơn, hệ thống gọi `PricingEngine.calculate_refundable_amount()` đọc quy tắc hoàn cọc từ `pricing_snapshot`; chỉ ghi nhận đã hoàn sau khi giao dịch `REFUND` thành công.
