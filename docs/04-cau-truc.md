# Bước 4 · Cấu trúc dự án dự kiến

```text
IE221-Wedding-Restaurant-API/
├── manage.py
├── requirements.txt
├── config/
│   ├── settings.py
│   ├── urls.py
│   ├── wsgi.py
│   └── asgi.py
├── apps/
│   ├── users/
│   │   ├── permissions.py
│   │   └── services/accounts.py
│   ├── catalog/
│   │   └── services/catalog.py
│   ├── pricing/
│   │   ├── engine/pricing.py
│   │   └── services/policies.py
│   ├── bookings/
│   │   ├── engine/availability.py
│   │   ├── services/booking.py
│   │   └── management/commands/seed_data.py
│   └── payments/
│       └── services/payment.py
├── tests/
│   ├── unit/
│   └── integration/
├── postman/
└── docs/
```

**File chung trong mỗi module.** `apps.py` đăng ký ứng dụng. `models.py` khai báo bảng và ràng buộc theo DBML. `migrations/` lưu thay đổi CSDL. `admin.py` cấu hình giao diện Jazzmin và hành động quản trị. Trong `api/`, `serializers.py` định nghĩa dữ liệu vào/ra, `views.py` kiểm tra quyền và gọi service, `urls.py` ánh xạ đường dẫn. Các thư mục Python dùng `__init__.py`.

| File hoặc thư mục | Trách nhiệm |
|---|---|
| manage.py, requirements.txt | Điểm chạy lệnh Django và bộ thư viện cần cài |
| config/settings.py | PostgreSQL, user model, DRF, JWT, Jazzmin, múi giờ Việt Nam |
| config/urls.py | Ghép URL các module dưới /api/v1/ và trang quản trị /admin/ |
| config/wsgi.py, asgi.py | Điểm khởi chạy ứng dụng trên máy chủ |
| users/permissions.py, services/accounts.py | Quyền theo vai trò, đăng ký và đồng bộ cờ Django Admin |
| catalog/services/catalog.py | Truy vấn danh mục hoạt động, kiểm tra sức chứa và dữ liệu bảng giá |
| pricing/engine/pricing.py | Chọn bậc giá, tính phụ thu, khuyến mãi, cọc và mức hoàn từ snapshot |
| pricing/services/policies.py | Chọn chính sách, kích hoạt phiên bản và kiểm tra cấu hình JSON |
| bookings/engine/availability.py | Kiểm tra lịch theo sảnh, ngày và ca |
| bookings/services/booking.py | Báo giá, giữ chỗ, hết hạn, xác nhận và hủy |
| payments/services/payment.py | Ghi nhận cọc, đợt cuối và hoàn tiền trong transaction |
| bookings/management/commands/seed_data.py | Tạo dữ liệu demo nhất quán giữa năm module |
| tests/unit, tests/integration | Kiểm thử engine độc lập và luồng API qua PostgreSQL |
| postman/, docs/ | Collection, environment mẫu và tài liệu thiết kế |

**Bắt đầu Bước 5.** MinhThiên phụ trách khung Django, users, catalog, bookings và engine lịch. Vinh phụ trách pricing, engine giá, payments. Hai bên dùng chung hợp đồng API ở Bước 3. Vinh có thể viết engine giá thuần Python ngay trong khi MinhThiên chuẩn bị migrations. Mỗi issue dùng một nhánh riêng, mở PR về main và nhờ người còn lại review.

Dùng backend Django `django.db.backends.postgresql` và driver `psycopg`. Đọc thông tin kết nối từ POSTGRES_DB, POSTGRES_USER, POSTGRES_PASSWORD, POSTGRES_HOST và POSTGRES_PORT (mặc định 5432). Chạy migrations và kiểm thử tích hợp trên PostgreSQL.
