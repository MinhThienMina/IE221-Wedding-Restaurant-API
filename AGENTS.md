# AGENTS.md · Quy tắc lập trình cho đồ án IE221

Đây là đồ án môn **Kỹ thuật Lập trình Python (IE221 – UIT)** do nhóm 2 sinh viên thực hiện. Giảng viên cho phép dùng AI hỗ trợ code, nhưng chấm điểm theo **2 tiêu chí cốt lõi**:
1. Áp dụng rõ ràng các kiến thức đã học trên lớp (Module/Package, Exception & Custom Exception, OOP 4 tính chất, MVC/MVT, Django + PostgreSQL + Admin, REST API + Postman).
2. Mã nguồn **tường minh, dễ đọc, sinh viên hiểu và giải thích được từng dòng** trong buổi demo và vấn đáp.

---

## 1. Nguồn chuẩn cần đọc trước khi code

- Chạm vào bảng, khóa ngoại, kiểu dữ liệu, ràng buộc hoặc migration → đọc `docs/01-schema.dbml`.
- Thiết kế lớp, phương thức, luồng nghiệp vụ hoặc kiến trúc MVT → đọc `docs/02-thiet-ke.md`.
- Viết endpoint, request/response, mã lỗi HTTP hoặc phân quyền → đọc `docs/03-api.md` và `docs/05-api-mo-rong.md` (khi có sau khi merge PR #6).
- Đặt vị trí file, đặt tên module hoặc cấu hình PostgreSQL → đọc `docs/04-cau-truc.md`.

---

## 2. Áp dụng đúng kiến thức môn IE221

### 2.1. Lập trình hướng đối tượng (OOP — Bài 08)
- Đóng gói các thành phần nghiệp vụ cốt lõi thành **`class` đúng tên trên Sơ đồ lớp** (`docs/02-thiet-ke.md`): `PricingEngine`, `AvailabilityEngine`, `BookingService`, `PaymentService`.
- Áp dụng 4 tính chất OOP một cách tự nhiên, đúng chỗ:
  - **Trừu tượng & Kế thừa:** Dùng abstract base class (`CatalogItem` cho các model danh mục; `abc.ABC` + `@abstractmethod` cho chiến lược giảm giá như `PercentDiscount`, `FixedDiscount`).
  - **Đa hình:** Các lớp con ghi đè phương thức tính toán chung (ví dụ `calculate_discount(...)`) để `PricingEngine` gọi thống nhất qua lớp cha.
  - **Đóng gói:** Dùng `@property` cho thuộc tính suy diễn (ví dụ `booking.is_hold_expired`), dùng tiền tố `_` cho hàm/thuộc tính hỗ trợ nội bộ, và dùng `@staticmethod` / `@classmethod` khi phương thức không cần trạng thái instance.
- Khi cần giữ tương thích với hàm cấp module đã có sẵn ở PR trước (như `menu_price`, `promotion_discount`, `reschedule`, `extend_hold`), chuyển logic vào `class` tương ứng và chỉ giữ wrapper ngắn gọi vào class đó.

### 2.2. Ngoại lệ & Custom Exception (Bài 07)
- Định nghĩa các lớp ngoại lệ nghiệp vụ rõ ràng (kế thừa `Exception` hoặc `rest_framework.exceptions.APIException`), ví dụ `SlotConflictError`, `IdempotencyConflictError`, `InvalidPricingConfigError`, `BookingStateError`.
- Xử lý lỗi tường minh bằng `try / except`, trả đúng mã HTTP và cấu trúc JSON theo hợp đồng (`400` cho `slot_conflict` và lỗi dữ liệu, `401` thiếu JWT, `403` sai vai trò, `404` truy cập đơn của khách khác, `409` xung đột `idempotency_key`).

### 2.3. Kiến trúc MVT + Service Layer (Bài 09 & 11)
- Giữ rõ ranh giới trách nhiệm:
  - `models.py`: định nghĩa 9 bảng nghiệp vụ và ràng buộc CSDL (giữ nguyên số lượng 9 bảng nghiệp vụ trong phạm vi 5–10 bảng).
  - `api/serializers.py` & `api/views.py`: kiểm tra quyền, kiểm tra dữ liệu đầu vào/ra, gọi Service Layer và trả `Response`.
  - `services/` & `engine/`: chứa toàn bộ logic nghiệp vụ và tính toán.
  - `admin.py`: đăng ký quản trị trên Django Admin (Jazzmin) cho các thao tác vận hành phù hợp.

---

## 3. Phong cách code dễ hiểu để bảo vệ đồ án

- **Ưu tiên sự tường minh:** Viết hàm/phương thức ngắn gọn, mỗi hàm làm một việc rõ ràng; dùng `if/elif/else`, vòng lặp `for`, tên biến và tên hàm tiếng Anh sát nghĩa nghiệp vụ để dễ đọc từ trên xuống dưới.
- **Khai báo tường minh từng route, view, serializer:** Viết trực tiếp từng `path(...)` và từng lớp view/serializer rõ ràng thay vì sinh động bằng vòng lặp hay kỹ thuật metaprogramming khó giải thích.
- **Tránh over-engineering:** Giữ trong phạm vi một tiến trình Django + PostgreSQL; chỉ dùng các thư viện và mẫu thiết kế thực sự phục vụ yêu cầu đồ án (đã nêu ở `docs/` và GitHub Issues).
- **Chú thích tiếng Việt ngắn gọn:** Viết docstring hoặc comment tiếng Việt 1–2 dòng tại các điểm nghiệp vụ trọng yếu (tính bậc giá, ưu tiên phụ thu lễ/cuối tuần, chống trùng lịch `slot_conflict`, đối soát `idempotency_key`, quy tắc hoàn cọc từ `pricing_snapshot`) để dễ đối chiếu khi trình bày.
- **Ngôn ngữ & tiền tệ:** Toàn bộ dữ liệu mẫu (`seed_data`), nhãn hiển thị và thông báo lỗi dùng **tiếng Việt có dấu**; mọi số tiền là **số nguyên VNĐ** (`int` / `BigInteger`, làm tròn `Decimal` với `ROUND_HALF_UP`).

---

## 4. An toàn dữ liệu, giao dịch & kiểm thử

- Bọc mọi thao tác ghi nhiều bảng hoặc chuyển trạng thái đơn/giao dịch (`create_hold`, `update_hold`, `cancel`, `confirm`, `reschedule`, `record_deposit`, `settle`, `refund`, `activate_policy`) trong `transaction.atomic()` kèm khóa bản ghi (`select_for_update()`) khi cần tránh ghi đè đồng thời.
- Giữ đúng cấu trúc `Booking.pricing_snapshot` (gồm hai khóa `policy` và `promotion`) theo hợp đồng đã chốt ở Issue `#2` để `reschedule()` và `refund()` đọc nhất quán.
- Không xóa cứng dữ liệu nghiệp vụ đã phát sinh lịch sử; dùng `is_active = False` cho danh mục/khuyến mãi/tài khoản và `status = 'CANCELLED'` cho đơn đặt tiệc.
- Kiểm tra trước khi hoàn thành mỗi PR:
  - **PR thay đổi mã Django hoặc migration:** chạy trên PostgreSQL và xác nhận pass 100%:
    - `python manage.py makemigrations --check --dry-run`
    - `python manage.py check`
    - `python manage.py test`
  - **PR chỉ sửa tài liệu (`docs/`, `AGENTS.md`, `README.md`):** kiểm tra cú pháp DBML, khả năng hiển thị sơ đồ Mermaid và sự khớp nhau giữa sơ đồ, schema với hợp đồng API.

---

## 5. Quy trình Git, Issue & Review PR

- Bám sát danh sách GitHub Issues và tách nhánh riêng từ `main` cho từng issue. Sau khi PR `#5` và PR `#6` merge vào `main`, có thể triển khai song song các phần độc lập thay vì chờ tuần tự toàn bộ:
  - **Làm ngay song song:** `#2` (`PricingEngine` và quản trị giá/khuyến mãi) cùng phần độc lập của `#3` (`AvailabilityEngine`, API lịch trống `availability/`, xem chi tiết đơn, xác nhận tiệc `confirm/`).
  - **Chờ tích hợp `PricingEngine` từ `#2`:** phần báo giá (`quote/`), tạo/sửa đơn (`create_hold`/`update_hold`), tính hoàn cọc khi hủy (`cancel/`) ở `#3`, và `PaymentService` (`deposit`/`settle`/`refund`) ở `#4` *(chốt integration test toàn luồng của `#4` sau khi `#3` merge)*.
  - **Chặng cuối:** `#7` (sau khi `#2`, `#3`, `#4` merge vào `main`) → `#8` (sau khi `#7` hoàn thành).
- Khi review PR, mọi lỗi hoặc điểm cần chỉnh sửa đã chỉ ra phải được xử lý dứt điểm trong chính PR đó và đạt toàn bộ kiểm tra tương ứng trước khi approve và merge.
