# Bước 2 · Thiết kế hệ thống

Một tiến trình Django phục vụ cả API và trang quản trị. Năm module cùng dùng PostgreSQL. DRF kiểm tra JWT và quyền truy cập, serializer kiểm tra kiểu dữ liệu. Service điều phối nghiệp vụ và giao dịch. Admin dùng phiên đăng nhập Django và gọi cùng service cho các thao tác đặt tiệc, hủy và thu tiền.

```mermaid
flowchart TD
    Client[Khách hàng / Postman] --> API[DRF · JWT · permission · serializer]
    Staff[Nhân viên] --> Admin[Django Admin + Jazzmin]
    API --> Service[Service Layer]
    Admin --> Service
    Service --> Calendar[Engine kiểm tra lịch]
    Service --> Price[Engine tính giá]
    Service --> ORM[Django ORM · users / catalog / pricing / bookings / payments]
    ORM --> DB[(PostgreSQL)]
```

```mermaid
flowchart LR
    System[Quản lý nhà hàng tiệc cưới] --> Guest[Khách vãng lai]
    System --> Customer[Khách hàng]
    System --> Manager[Quản lý]
    System --> Root[Super Admin]
    Guest --> Browse[Xem sảnh, thực đơn, dịch vụ và lịch trống]
    Customer --> Order[Báo giá, giữ chỗ, xem và hủy đơn của mình]
    Customer --> Receipt[Xem giao dịch của mình]
    Manager --> Catalog[Quản lý danh mục qua Admin]
    Manager --> Operations[Xem lịch, xác nhận tiệc, thu và hoàn tiền]
    Root --> Accounts[Quản lý tài khoản và phân vai]
    Root --> Rules[Cấu hình giá, khuyến mãi và toàn bộ nghiệp vụ quản lý]
```

```mermaid
classDiagram
    User "1" <-- "*" Booking : khách đặt
    Hall "1" <-- "*" Booking
    MenuPackage "1" <-- "*" Booking
    PricingPolicy "1" <-- "*" Booking
    Promotion "0..1" <-- "*" Booking
    Booking "1" <-- "*" BookingServiceLine
    ExtraService "1" <-- "*" BookingServiceLine
    Booking "1" <-- "*" Payment
    User "1" <-- "*" Payment : ghi nhận
    Payment "0..1" <-- "*" Payment : giao dịch gốc
    BookingService ..> Booking
    BookingService ..> AvailabilityEngine
    BookingService ..> PricingEngine
    PaymentService ..> Payment
    PaymentService ..> Booking
    class BookingService {
      +quote()
      +create_hold()
      +confirm()
      +cancel()
    }
    class AvailabilityEngine {
      +check_slot()
    }
    class PricingEngine {
      +calculate()
    }
    class PaymentService {
      +record_deposit()
      +settle()
      +refund()
    }
```

**Luồng đặt tiệc.** Service đọc danh mục và chính sách đang áp dụng, xử lý giữ chỗ hết hạn, kiểm tra sức chứa và lịch. Engine giá nhận dữ liệu đã đọc, trả các thành phần tiền, tiền cọc và bản chụp cấu hình. Service ghi đơn cùng chi tiết dịch vụ trong một transaction. Unique index có điều kiện ở Bước 1 bảo vệ lượt đặt đồng thời. Xung đột lịch trả HTTP 400 với mã `slot_conflict`.

**Luồng thu tiền.** Service kiểm tra quyền, trạng thái đơn, số tiền và khóa chống ghi trùng. Lưu giao dịch và đổi trạng thái đơn trong cùng transaction. Khi hủy, xác định quyền hoàn từ bản chụp chính sách. Chỉ ghi nhận đã hoàn sau khi giao dịch hoàn thành công.
