# IE221 · Web API quản lý nhà hàng tiệc cưới

Issue #1 cung cấp JWT, phân quyền tài khoản, ba danh mục công khai và Django Admin với Jazzmin. Môi trường nghiệm thu dùng Python 3.13 và PostgreSQL 18.

## Cài đặt trên Windows

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

Điền khóa vừa sinh vào SECRET_KEY trong .env, đặt giá trị trong dấu nháy đơn. Dùng DEBUG=True và ALLOWED_HOSTS=localhost,127.0.0.1 cho máy phát triển. Với tài khoản quản trị PostgreSQL, tạo role và database riêng. Ví dụ trong psql:

```sql
CREATE ROLE ie221 LOGIN CREATEDB;
\password ie221
CREATE DATABASE wedding_restaurant OWNER ie221;
```

Điền POSTGRES_DB=wedding_restaurant, POSTGRES_USER=ie221, POSTGRES_PASSWORD bằng mật khẩu đã nhập, POSTGRES_HOST=127.0.0.1 và POSTGRES_PORT=5432 (hoặc cổng máy đang dùng). Quyền CREATEDB dùng cho Django test runner trên máy phát triển.

```powershell
python manage.py makemigrations --check --dry-run
python manage.py migrate
python manage.py createsuperuser
python manage.py check
python manage.py test
python manage.py runserver
```

Mở http://127.0.0.1:8000/admin/ để quản trị. Để ẩn một mục khỏi API danh mục, bỏ chọn is_active và lưu.

## Vai trò và hợp đồng API

| role | is_staff | is_superuser | Quyền |
|---|---|---|---|
| CUSTOMER | False | False | Đăng nhập API |
| MANAGER | True | False | Group Manager có add/change/view trên ba model catalog |
| SUPER_ADMIN | True | True | Toàn quyền Admin và API tài khoản |

Đăng ký công khai tạo CUSTOMER. Lưu role qua Admin hoặc API sẽ đồng bộ cờ và nhóm Manager. PATCH tài khoản chỉ nhận role làm giá trị cập nhật. Tám endpoint của issue #1 theo [hợp đồng API](docs/03-api.md): ba POST auth, GET danh sách và PATCH vai trò trong admin/users, ba GET danh mục. Danh mục trả mảng, phương thức ghi trên URL danh sách trả 405. API tài khoản yêu cầu Bearer access token. Các yêu cầu thiếu token hoặc sai vai trò lần lượt trả 401 và 403.
