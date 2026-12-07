# Phần 4 · Quản lý thực đơn, combo tiệc và nhân sự

## a. CSDL và tân từ

[Mã DBML phần thay đổi](01-thay-doi.dbml) ghi các cột cần đổi của bảng cũ dưới dạng chú thích. [Bản DBML đã ghép](01-so-do.dbml) dùng để dán trực tiếp vào dbdiagram.io. Các ràng buộc ghi trong Note cần được triển khai bằng migration hoặc service như chỉ rõ bên dưới.

Thiết kế chờ duyệt giữ PostgreSQL theo tài liệu hiện hành của nhóm. Cấu hình động dùng Django JSONField. Chưa có đề cương gốc để kết luận PostgreSQL hoặc giới hạn 5–10 bảng là yêu cầu bắt buộc của giảng viên. Bản mở rộng gồm 9 bảng ban đầu, thay MenuPackage bằng MenuCombo, thêm 5 bảng được yêu cầu và 1 bảng nối EventComboService, tổng cộng 15 bảng vật lý. CatalogItem là model trừu tượng, không phát sinh bảng.

| Bảng | Tân từ |
|---|---|
| catalog_dish | Mỗi món ăn có một mã duy nhất, tên món, loại món và đơn giá tham khảo. Nhà hàng dùng loại món để lập thực đơn và ngừng cung cấp món bằng trạng thái hoạt động. Giá bán theo bàn lấy từ MenuCombo. |
| catalog_menu_combo | Mỗi combo thực đơn thuộc một mức Cơ bản, Tiêu chuẩn hoặc Cao cấp và có bảng giá theo số bàn. Một combo có thể được bán riêng hoặc dùng trong nhiều combo tiệc. |
| catalog_menu_combo_item | Mỗi dòng xác định một món trong một combo thực đơn và thứ tự phục vụ của món đó. Trong cùng combo, mỗi món và mỗi vị trí chỉ xuất hiện một lần. |
| catalog_event_combo | Mỗi combo tiệc xác định một thực đơn, một sảnh gợi ý nếu có và tỷ lệ giảm combo. Khách chốt sảnh thực tế khi đặt. Các dịch vụ đi kèm được ghi theo từng dòng. |
| catalog_event_combo_service | Mỗi dòng xác định số đơn vị của một dịch vụ đi kèm một combo tiệc, chẳng hạn một gói MC hoặc ba giờ ban nhạc. Một dịch vụ chỉ xuất hiện một lần trong cùng combo. |
| staffing_employee | Mỗi nhân viên có một mã duy nhất, họ tên, chức vụ chuyên môn và trạng thái làm việc. Nhân viên có thể được phân công trước khi được cấp tài khoản. Chức vụ MANAGER trên hồ sơ nhân sự không tự cấp quyền quản trị. |
| staffing_staff_assignment | Mỗi dòng ghi một nhân viên được giao một vai trò thực tế tại một tiệc. Ngày và ca được sao từ đơn để CSDL có thể chặn trùng lịch. Thời điểm giải phóng giữ lại lịch sử khi hủy hoặc thu hồi phân công. |

**Quan hệ dữ liệu các bảng.** Dish và MenuCombo liên kết N–N qua MenuComboItem. MenuCombo liên kết 1–N với EventCombo và Booking. Hall có thể được nhiều EventCombo gợi ý. EventCombo và ExtraService liên kết N–N qua EventComboService. Mỗi Booking thuộc một khách hàng, có đúng một sảnh, một MenuCombo, một PricingPolicy và tối đa một EventCombo, một Promotion. Booking và ExtraService liên kết qua BookingServiceLine; đây là nơi chốt số lượng, tên, đơn vị và giá. Mỗi User và mỗi Employee có tối đa một bản ghi đối ứng. Booking và Employee liên kết N–N qua StaffAssignment. Quan hệ giữa Payment, Booking, người ghi nhận và giao dịch thu gốc được giữ nguyên.

**Quy tắc đặt và tính tiền.** Khi đặt EventCombo, service lấy MenuCombo và các dòng dịch vụ từ combo. Khi tự chọn, event_combo_id để trống. Cả hai cách đều kiểm tra sức chứa và khóa lịch trên sảnh thực đặt. Đề xuất phiên bản đầu: combo dùng đúng danh sách dịch vụ đi kèm. Ví dụ combo giảm 5% được lưu dưới dạng 500 điểm cơ bản; người quản lý chỉ nhập tỷ lệ một lần tại EventCombo.

1. Chốt đơn giá bàn theo bậc. Gọi M là tiền thực đơn, S là tiền dịch vụ. Mọi số tiền là số nguyên VND.
2. Tính phụ thu ca trên M. Phụ thu ngày lễ được ưu tiên hơn cuối tuần; hai rule ngày loại trừ nhau. Các tỷ lệ lấy từ bản chụp PricingPolicy.config.
3. Đề xuất giảm combo trên M + S, trước phụ thu. Khuyến mãi xét trên số còn lại sau giảm combo và cộng phụ thu. Mỗi khoản giảm có mức trần bằng cơ sở tính tương ứng. Kết quả từng rule làm tròn tới đồng bằng ROUND_HALF_UP. Ví dụ M = 60 triệu, S = 4 triệu, phụ thu = 3 triệu, combo 5% và khuyến mãi cố định 1 triệu: tổng = 62,8 triệu đồng.
4. Ghi tổng = M + S + phụ thu − combo_discount_amount − discount_amount. pricing_snapshot lưu phiên bản cấu hình, tên sảnh, món và thứ tự, bậc giá, nhân tố phụ thu, combo, tỷ lệ giảm, khuyến mãi, từng khoản tiền và quy tắc hoàn cọc. Giữ các khóa policy và promotion cho luồng đổi lịch/hoàn cọc. Giữ mọi cột *_snapshot, Payment.idempotency_key, original_payment_id và chỉ mục duy nhất có điều kiện chống trùng sảnh. Giá hoặc món cập nhật sau ngày đặt không làm đổi lịch sử.

**Phân công và vòng đời đơn.** Manager phân công nhân viên đang hoạt động. STAFF chỉ đọc lịch của Employee liên kết với request.user. Chỉ đếm phân công chưa giải phóng theo event_role. Số phục vụ cần = ceil(số bàn / 3); số đầu bếp cần = 2. Tiệc 10 bàn có 3 phục vụ và 1 đầu bếp trả cảnh báo thiếu 1 phục vụ, 1 đầu bếp; quản lý vẫn lưu được phân công từng phần. Vi phạm trùng ca là lỗi chặn ghi.

Mọi thao tác ghi lịch nhân sự đi qua service trong transaction. Khóa đơn, xử lý nhân viên theo cùng thứ tự ID, đồng bộ ngày/ca từ Booking và dựa vào partial unique index để chống hai yêu cầu đồng thời. Đổi lịch phải đổi cả các phân công còn hiệu lực; nếu nhân viên đã bận ở ca mới thì rollback cả đơn và lịch nhân viên. Hủy đơn hoặc hết hạn giữ chỗ giải phóng phân công trong cùng transaction. Khi check sảnh và nhân sự đồng thời, thứ tự khóa là Hall → Booking → Employee. AvailabilityEngine và Employee.is_available dùng cùng định nghĩa lịch hiệu lực; xử lý HOLD hết hạn trước khi tái sử dụng ca.

**Chuyển dữ liệu.** Khi triển khai, đổi tên model/bảng MenuPackage và FK trên Booking bằng migration giữ nguyên ID. Tách dishes JSON thành Dish và MenuComboItem theo thứ tự cũ, đối soát các món trùng tên trước khi gộp. Bổ sung event_combo_id = NULL và combo_discount_amount = 0 cho đơn cũ. Giữ nguyên giá và snapshot lịch sử; kiểm tra số đơn, tổng tiền và FK trước khi bỏ trường dishes cũ.

## b. Sơ đồ phân rã chức năng theo tác nhân

```mermaid
flowchart LR
    W[Quản lý nhà hàng tiệc cưới] --> G[Guest]
    W --> C[CUSTOMER]
    W --> T[STAFF]
    W --> M[MANAGER]
    W --> A[SUPER_ADMIN]
    G --> Browse[Xem sảnh, món, thực đơn, combo tiệc và lịch trống]
    G --> Auth[Đăng ký và đăng nhập]
    C --> Profile[Hồ sơ cá nhân và xác thực]
    C --> Reserve[Báo giá, chọn combo tiệc hoặc tự chọn, giữ chỗ]
    C --> Own[Xem, đổi lịch, hủy và theo dõi thanh toán đơn của mình]
    T --> Mine[Xem lịch phân công của chính mình]
    M --> Catalog[Thực đơn và Combo]
    Catalog --> D[Quản lý món, thành phần và giá theo bàn]
    Catalog --> E[Quản lý combo tiệc, sảnh gợi ý, dịch vụ và mức giảm]
    M --> Staff[Nhân sự và Phân công]
    Staff --> Emp[Quản lý nhân viên và chức vụ]
    Staff --> Assign[Phân ca, kiểm tra trùng, cảnh báo thiếu người]
    M --> Ops[Quản lý sảnh, lịch tiệc, đặt cọc, tất toán, hoàn tiền và báo cáo]
    A --> M
    A --> Policy[Quản lý tài khoản, quyền, chính sách giá và khuyến mãi]
```

STAFF dùng JWT để xem lịch riêng. Quyền STAFF không cấp quyền Django Admin. Super Admin kế thừa các chức năng quản lý của Manager.

## c. Sơ đồ lớp

```mermaid
classDiagram
    class CatalogItem {
      <<abstract>>
      +code
      +name
      +is_active
    }
    CatalogItem <|-- Hall
    CatalogItem <|-- Dish
    CatalogItem <|-- MenuCombo
    CatalogItem <|-- ExtraService
    CatalogItem <|-- EventCombo
    class Hall {
      +is_valid_table_count(count) bool
    }
    MenuCombo "1" -- "*" MenuComboItem
    Dish "1" -- "*" MenuComboItem
    MenuCombo "1" -- "*" EventCombo
    Hall "0..1" -- "*" EventCombo : gợi ý
    EventCombo "1" -- "*" EventComboService
    ExtraService "1" -- "*" EventComboService
    User "1" -- "*" Booking : khách đặt
    Hall "1" -- "*" Booking : sảnh thực đặt
    MenuCombo "1" -- "*" Booking
    EventCombo "0..1" -- "*" Booking
    PricingPolicy "1" -- "*" Booking
    Promotion "0..1" -- "*" Booking
    Booking "1" -- "*" BookingServiceLine
    ExtraService "1" -- "*" BookingServiceLine
    Booking "1" -- "*" Payment
    User "1" -- "*" Payment : ghi nhận
    Payment "0..1" -- "*" Payment : giao dịch gốc
    User "0..1" -- "0..1" Employee
    Employee "1" -- "*" StaffAssignment
    Booking "1" -- "*" StaffAssignment
    class Booking {
      +can_cancel(actor) bool
      +is_hold_expired() bool
    }
    class Employee {
      +is_available(date, shift) bool
    }
    class PricingRule {
      <<abstract>>
      +apply(context) int
    }
    PricingRule <|-- ShiftSurchargeRule
    PricingRule <|-- WeekendSurchargeRule
    PricingRule <|-- HolidaySurchargeRule
    PricingRule <|-- ComboDiscountRule
    PricingRule <|-- PromotionRule
    PricingEngine o-- PricingRule
    class PricingEngine {
      +calculate(context)
      +calculate_refundable_amount()
    }
    class StaffingRule {
      <<abstract>>
      +evaluate(booking) StaffingResult
    }
    StaffingRule <|-- WaiterRatioRule
    StaffingRule <|-- MinimumChefRule
    StaffingService o-- StaffingRule
    StaffingService ..> StaffAssignment
    class StaffingService {
      +assign()
      +evaluate(booking)
      +reschedule()
      +release()
    }
    BookingService ..> StaffingService
    BookingService ..> AvailabilityEngine
    BookingService ..> PricingEngine
    BookingService ..> Booking
    PaymentService ..> Booking
    PaymentService ..> Payment
    PaymentService ..> PricingEngine
```

CatalogItem dùng Meta.abstract = True. PricingRule và StaffingRule là lớp trừu tượng Python. PricingEngine nhận danh sách rule theo thứ tự từ nơi cấu hình, duyệt danh sách và cộng kết quả apply vào context. Phụ thu trả số dương, giảm giá trả số âm; mỗi kết quả có nhãn để ghi snapshot. JSON của PricingPolicy chọn các rule đã đăng ký và tham số của chúng, không thực thi mã từ JSON. ComboDiscountRule lấy tỷ lệ của combo đã chọn; chính sách cấu hình cơ sở tính và thứ tự áp dụng. Thêm rule bằng cách đăng ký lớp mới, giữ nguyên vòng lặp của engine. StaffingService tương tự, thu kết quả gồm vai trò, số cần, số đã phân và số thiếu. Các phương thức trên Booking, Hall và Employee đóng gói điều kiện nghiệp vụ để API và Admin dùng chung.

## d. Kiến trúc tổng thể

```mermaid
flowchart TD
    Client[Client và Postman] --> API[DRF Views, JWT, Permissions, Serializers]
    Operator[Quản lý và Super Admin] --> Admin[Django Admin và Jazzmin]
    API --> BS[BookingService]
    API --> SS[StaffingService]
    API --> PS[PaymentService]
    API --> Cat[Users và Catalog services]
    Admin --> BS
    Admin --> SS
    Admin --> PS
    Admin --> Cat
    BS --> AE[AvailabilityEngine]
    BS --> PE[PricingEngine]
    PS --> PE
    BS --> SS
    PE --> PR[PricingRule: phụ thu ca, cuối tuần, lễ, giảm combo, khuyến mãi]
    SS --> SR[StaffingRule: WaiterRatioRule, MinimumChefRule]
    Cat --> ORM[Django ORM]
    BS --> ORM
    SS --> ORM
    PS --> ORM
    AE --> ORM
    ORM --> DB[(PostgreSQL)]
```

Một tiến trình Django phục vụ cả API và Admin. Module staffing sở hữu Employee, StaffAssignment và các rule nhân sự. Module catalog sở hữu các tầng thực đơn. Module pricing nhận context do service xây dựng từ ORM, chạy rule bằng dữ liệu đã đọc và trả kết quả để BookingService ghi đơn. PaymentService ghi thu/hoàn và cập nhật trạng thái trong transaction.
