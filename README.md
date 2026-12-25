# IE221 · Web API quản lý nhà hàng tiệc cưới

Hệ thống Web API quản lý nhà hàng tiệc cưới cho đồ án môn **Kỹ thuật Lập trình Python (IE221 – UIT)**, xây dựng bằng **Django 5.2**, **Django REST Framework**, **SimpleJWT**, **PostgreSQL**, **Django Admin (Jazzmin)** và tài liệu API tự động **Swagger/OpenAPI (`drf-spectacular`)**.

## 1. Cài đặt môi trường & PostgreSQL

Môi trường kiểm thử chuẩn dùng **Python 3.13** và **PostgreSQL**.

### Windows (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

Điền khóa vừa sinh vào `SECRET_KEY` trong `.env` (đặt trong dấu nháy đơn), bật `DEBUG=True` và `ALLOWED_HOSTS=localhost,127.0.0.1` trên máy phát triển.

Tạo role và database PostgreSQL riêng trong `psql`:

```sql
CREATE ROLE ie221 LOGIN CREATEDB;
\password ie221
CREATE DATABASE wedding_restaurant OWNER ie221;
```

Cấu hình thông số kết nối trong `.env`:

```env
POSTGRES_DB=wedding_restaurant
POSTGRES_USER=ie221
POSTGRES_PASSWORD=<mat_khau_cua_ban>
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=5432
```

## 2. Khởi tạo CSDL, dữ liệu mẫu (`seed_data`) và chạy server

```bash
python manage.py makemigrations --check --dry-run
python manage.py migrate
python manage.py seed_data
python manage.py check
python manage.py test
python manage.py runserver
```

Lệnh `python manage.py seed_data` chạy **idempotent** (có thể chạy lặp lại nhiều lần mà không gây lỗi trùng khóa hay nhân bản dữ liệu). Toàn bộ dữ liệu mẫu dùng **100% tiếng Việt có dấu** và **đơn vị tiền tệ VNĐ**:

- **4 tài khoản mẫu** đủ 3 vai trò (`SUPER_ADMIN`, `MANAGER`, `CUSTOMER`).
- **6 sảnh tiệc** (`Sảnh Hoa Sen`, `Sảnh Ngọc Lan`, `Sảnh Ánh Dương`, `Sảnh Bạch Dương`, `Sảnh Hoàng Gia`, `Sảnh Phượng Hoàng`) với sức chứa từ 10 đến 80 bàn.
- **5 gói thực đơn** (3.500.000 – 7.500.000 VNĐ/bàn) đầy đủ khai vị, món chính, tráng miệng kèm bậc giảm giá theo số bàn.
- **8 dịch vụ cộng thêm** đủ 3 đơn vị `PACKAGE`, `HOUR`, `UNIT`.
- **2 chính sách giá**: `POL-2026-STD` (đang kích hoạt: phụ thu cuối tuần 10%, ngày lễ 20%, ca tối 5%, cọc 30%, hạn giữ chỗ 24h, bảng quy tắc hoàn cọc) và `POL-2026-PEAK` (dự phòng để demo kích hoạt `activate`).
- **3 mã khuyến mãi**: `UUDAI10` (`PERCENT` có trần giảm 15.000.000 VNĐ), `GIAM5TR` (`FIXED` 5.000.000 VNĐ) và `TET2025` (đã hết hạn để kiểm thử biên).
- **5 đơn đặt tiệc & giao dịch mẫu** đủ 5 trạng thái (`HOLD`, `DEPOSITED`, `CONFIRMED`, `COMPLETED`, `CANCELLED`) để demo ngay `manager/calendar/` và `manager/revenue/`.

## 3. Tài khoản demo & Phân quyền

| Username | Mật khẩu | Vai trò (`role`) | `is_staff` | `is_superuser` | Quyền chính |
|---|---|---|---|---|---|
| `admin` | `TiecCuoi@2026` | `SUPER_ADMIN` | `True` | `True` | Toàn quyền Django Admin, quản lý tài khoản, chính sách giá & khuyến mãi |
| `quanly` | `TiecCuoi@2026` | `MANAGER` | `True` | `False` | Quản trị danh mục, xem lịch tháng, xác nhận/hủy đơn, thu cọc, tất toán, hoàn tiền, xem doanh thu |
| `khach1` | `TiecCuoi@2026` | `CUSTOMER` | `False` | `False` | Xem danh mục, báo giá, tạo/sửa/hủy/đổi lịch đơn đặt tiệc của chính mình |
| `khach2` | `TiecCuoi@2026` | `CUSTOMER` | `False` | `False` | Tài khoản khách hàng thứ 2 để kiểm thử cô lập dữ liệu giữa các khách hàng (`404`) |

## 4. Đường dẫn tài liệu API & Quản trị

Sau khi chạy `python manage.py runserver`:

- **Swagger UI (tài liệu API tương tác):** http://127.0.0.1:8000/api/docs/
- **OpenAPI 3.0 Schema (YAML/JSON):** http://127.0.0.1:8000/api/schema/
- **Django Admin (Jazzmin):** http://127.0.0.1:8000/admin/

Kiểm tra tính hợp lệ của OpenAPI schema không cảnh báo:

```bash
python manage.py spectacular --validate --fail-on-warn --file /dev/null
```

## 5. Bộ kiểm thử Postman E2E

Bộ kiểm thử nằm trong thư mục `postman/`:

- Collection: [`postman/IE221_Wedding_Restaurant.postman_collection.json`](postman/IE221_Wedding_Restaurant.postman_collection.json)
- Environment: [`postman/local.postman_environment.json`](postman/local.postman_environment.json)

### Cách chạy trên Postman

1. Chạy `python manage.py migrate && python manage.py seed_data && python manage.py runserver`.
2. Mở Postman → **Import** cả 2 file trong `postman/`.
3. Chọn Environment **IE221 Local (`127.0.0.1:8000`)**.
4. Nhấn **Run Collection** để chạy tuần tự toàn bộ 5 thư mục theo kịch bản demo 8 phút:
   1. **Auth & Phân quyền**: Đăng ký, đăng nhập 3 vai trò, kiểm tra `401` thiếu token, `403` sai vai trò, phân quyền tài khoản.
   2. **Danh mục & Lịch trống (Public)**: Lọc sảnh theo số bàn, sắp xếp thực đơn theo giá, xem dịch vụ, kiểm tra `availability/` và gợi ý gói tiệc `recommend/`.
   3. **Luồng đặt tiệc chuẩn (Happy Path)**: Kiểm tra mã khuyến mãi → Báo giá `quote` → Tạo giữ chỗ `HOLD` → Sửa đơn `PUT` → Thu cọc `deposit` (`DEPOSITED`) → Xác nhận `confirm` (`CONFIRMED`) → Tất toán `settle` (`COMPLETED`).
   4. **Luồng điểm nhấn kỹ thuật**: Chống trùng lịch `400 slot_conflict`, chống thu trùng `idempotency_key` (`200` replay & `409 Conflict`), hủy đơn tính `refundable_amount` từ `pricing_snapshot` → hoàn tiền `refund` & chặn hoàn vượt mức, đổi lịch `reschedule`, lịch tháng `manager/calendar/` và báo cáo doanh thu `manager/revenue/`.
   5. **Quản trị Super Admin**: Tạo, cập nhật (`PUT`), xóa mềm (`DELETE`) khuyến mãi và kích hoạt chính sách giá (`activate`).

## 6. Tài liệu thiết kế

- Lược đồ CSDL: [`docs/01-schema.dbml`](docs/01-schema.dbml)
- Thiết kế kiến trúc & sơ đồ lớp: [`docs/02-thiet-ke.md`](docs/02-thiet-ke.md)
- Hợp đồng API lõi: [`docs/03-api.md`](docs/03-api.md)
- Cấu trúc dự án: [`docs/04-cau-truc.md`](docs/04-cau-truc.md)
- Hợp đồng API mở rộng: [`docs/05-api-mo-rong.md`](docs/05-api-mo-rong.md)
