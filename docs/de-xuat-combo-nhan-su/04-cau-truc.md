# Bước 4 · Cấu trúc dự án và trách nhiệm từng file

Đây là cấu trúc đích để triển khai [35 endpoint lõi](03-api.md) theo [thiết kế lớp và dữ liệu](02-thiet-ke.md). Sáu ứng dụng chạy trong cùng tiến trình Django, dùng chung PostgreSQL. Trong cây dưới đây, mỗi dòng bên dưới một module là file nghiệp vụ tiêu biểu. Các file chung được mô tả ở bảng tiếp theo.

```text
IE221-Wedding-Restaurant-API/
├── manage.py
├── requirements.txt
├── .env.example
├── config/
│   ├── settings.py
│   ├── urls.py
│   ├── asgi.py
│   └── wsgi.py
├── apps/
│   ├── users/
│   │   ├── permissions.py
│   │   ├── api/profile.py
│   │   └── services/accounts.py
│   ├── catalog/
│   │   └── services/catalog.py
│   ├── pricing/
│   │   ├── engine/pricing.py
│   │   ├── engine/rules.py
│   │   ├── services/policies.py
│   │   ├── services/validators.py
│   │   └── exceptions.py
│   ├── bookings/
│   │   ├── engine/availability.py
│   │   ├── services/booking.py
│   │   ├── services/schedule.py
│   │   └── management/commands/seed_data.py
│   ├── staffing/
│   │   ├── engine/rules.py
│   │   └── services/staffing.py
│   └── payments/
│       └── services/payment.py
├── tests/integration/
├── postman/
└── docs/
```

## Khung chung của mỗi ứng dụng

| File trong apps/{module}/ | Trách nhiệm |
|---|---|
| apps.py, __init__.py | Khai báo AppConfig và package Python. |
| models.py | Khai báo model, hành vi của từng thực thể, khóa ngoại, index và ràng buộc. |
| migrations/ | Lưu lịch sử thay đổi schema và chuyển dữ liệu. Đổi MenuPackage thành MenuCombo phải bảo toàn ID, khóa ngoại và giá đã chốt. |
| api/serializers.py | Kiểm tra kiểu và cấu trúc request, định dạng response. Ví dụ: chỉ nhận một trong hai cách chọn EventCombo hoặc tự chọn MenuCombo. |
| api/views.py, api/urls.py | Khai báo từng route, kiểm tra quyền, giới hạn queryset theo người dùng và gọi service. |
| admin.py | Đăng ký model trong Jazzmin. Thao tác có ảnh hưởng đến nhiều bản ghi như phân công, hủy hoặc đổi lịch dùng cùng service với API. |
| tests.py | Test hành vi riêng của module. Các ca cần nhiều module và nhiều kết nối CSDL nằm trong tests/integration/. |

## Sở hữu dữ liệu và logic nghiệp vụ

| Module và file chính | Trách nhiệm |
|---|---|
| users/models.py, permissions.py, services/accounts.py, api/profile.py | User, JWT, hồ sơ, vai trò và khóa tài khoản. STAFF có is_staff=False. API lịch riêng tra Employee theo request.user. Chuyển vai trò phải kiểm tra cả quyền trên các API cũ. |
| catalog/models.py, services/catalog.py | CatalogItem trừu tượng và bảy bảng Hall, Dish, MenuCombo, MenuComboItem, ExtraService, EventCombo, EventComboService. Kiểm tra bảng giá, thứ tự món, số lượng dịch vụ và trạng thái cung cấp. Hall.is_valid_table_count() kiểm tra sức chứa sảnh thực đặt. |
| pricing/models.py, services/policies.py, services/validators.py | PricingPolicy và Promotion. Chọn chính sách hiện hành, kiểm tra cấu hình JSON, kích hoạt phiên bản và bảo đảm chỉ một phiên bản hoạt động. |
| pricing/engine/pricing.py, engine/rules.py, exceptions.py | PricingEngine nhận context và danh sách PricingRule. Năm rule phụ thu/giảm giá tính kết quả nguyên VND. Giữ điểm gọi hiện có của engine khi tích hợp phần pricing đang phát triển. |
| bookings/models.py, engine/availability.py | Booking và BookingServiceLine. Booking.can_cancel() và is_hold_expired() đóng gói điều kiện trạng thái. AvailabilityEngine giải phóng giữ chỗ quá hạn, kiểm tra lịch sảnh. |
| bookings/services/booking.py, services/schedule.py | BookingService điều phối báo giá, giữ chỗ, sửa, hủy, đổi lịch. Lưu giá và snapshot cùng các dòng dịch vụ trong transaction; khi đổi lịch gọi StaffingService đồng bộ phân công. schedule.py giữ điểm gọi hiện có cho reschedule và extend_hold. |
| staffing/models.py, engine/rules.py, services/staffing.py | Employee, StaffAssignment và Employee.is_available(). StaffingService phân công, thu hồi, đổi ca, chạy WaiterRatioRule và MinimumChefRule. Lịch trùng gây lỗi; thiếu số người trả cảnh báo theo vai trò. |
| payments/models.py, services/payment.py | Payment và PaymentService. Ghi thu/hoàn, kiểm tra idempotency_key và original_payment_id, đối soát quyền hoàn theo snapshot. Chỉ giao dịch thành công tham gia tính số thu ròng. |

## Cấu hình, dữ liệu demo và kiểm thử

- manage.py chạy lệnh Django. config/settings.py đọc biến môi trường, cấu hình PostgreSQL, JWT, Jazzmin và múi giờ Việt Nam. config/urls.py ghép các route dưới /api/v1/ và trang /admin/. asgi.py và wsgi.py cung cấp điểm khởi chạy máy chủ.
- requirements.txt ghim phiên bản thư viện; .env.example mô tả các biến kết nối và khóa ứng dụng để từng thành viên cấu hình máy riêng.
- seed_data.py dự kiến tạo dữ liệu theo thứ tự: tài khoản và nhân viên → sảnh, món, dịch vụ → 3 MenuCombo và 3 EventCombo → chính sách giá → tiệc, phân công và thanh toán. Dùng mã nghiệp vụ ổn định để chạy lại lệnh không nhân đôi bản ghi.
- tests/integration/ kiểm tra hai khách cùng đặt một ca, hai quản lý cùng phân một nhân viên, rollback cả đơn và phân công khi đổi lịch thất bại và ghi nhận thanh toán lặp. postman/ chứa collection cùng environment mẫu cho kịch bản API theo vai trò.

Khi triển khai đổi lịch, luồng xử lý là API → BookingService → AvailabilityEngine và StaffingService. Service khóa Hall, Booking rồi Employee theo thứ tự ID và cập nhật tất cả trong một transaction. Cách này giữ cho lịch của nhân viên và lịch sảnh nhất quán khi có yêu cầu đồng thời.
