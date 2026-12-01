# Bước 3 · 24 endpoint

Các API bổ sung và tham số lọc được mô tả tại [Chức năng mở rộng](05-api-mo-rong.md).

Tiền tố /api/v1/. Mỗi nhóm ghi quyền áp dụng cho toàn bộ các dòng. API riêng dùng Authorization: Bearer <access>. Ví dụ độc lập, response chỉ hiển thị trường chính. GET không gửi body.

Các ký hiệu trong cột request biểu diễn JSON sau, dấu cộng ghép các trường cùng cấp.

- Q = `{"hall_id":1,"event_date":"2027-03-10","shift":"LUNCH","table_count":20,"menu_package_id":1,"services":[{"service_id":1,"quantity":1}]}`. Thêm promotion_code nếu có.
- C = `{"contact_name":"Lan","contact_phone":"0901234567"}`.
- P = `{"amount":18600000,"method":"CASH","idempotency_key":"6ca2db7a-7b58-4fe8-abee-e1379492e8cc"}`. Mỗi nghiệp vụ mới dùng UUID mới, gửi lại cùng yêu cầu giữ nguyên khóa.

| Quyền | Method và URL sau tiền tố | Request | HTTP và response mẫu |
|---|---|---|---|
| Auth, công khai | POST auth/register/ | `{"username":"lan","password":"LanDemo!2027","email":"lan@example.org","phone":"0901234567"}` | 201 `{"id":2,"role":"CUSTOMER"}` |
| Auth, công khai | POST auth/token/ | `{"username":"lan","password":"LanDemo!2027"}` | 200 `{"access":"<jwt>","refresh":"<jwt>"}` |
| Auth, có refresh token | POST auth/token/refresh/ | `{"refresh":"<jwt>"}` | 200 `{"access":"<jwt>"}` |
| Public | GET halls/ | — | 200 `[{"id":1,"name":"Sảnh Sen","max_tables":50}]` |
| Public | GET menu-packages/ | — | 200 `[{"id":1,"name":"Gói Sen","price_config":{"base_price_per_table":3000000,"tiers":[]}}]` |
| Public | GET extra-services/ | — | 200 `[{"id":1,"name":"MC","unit":"PACKAGE","price_config":{"unit_price":2000000}}]` |
| Public | GET availability/?event_date=2027-03-10&shift=LUNCH | — | 200 `[{"hall_id":1,"available":true}]` |
| Customer | POST bookings/quote/ | Q | 200 `{"total_amount":62000000,"deposit_required":18600000}` |
| Customer | POST bookings/ | Q + C | 201 `{"id":10,"status":"HOLD","total_amount":62000000}` |
| Customer | GET bookings/ | — | 200 `[{"id":10,"status":"HOLD"}]` |
| Customer | GET bookings/10/ | — | 200 `{"id":10,"status":"HOLD","hall_id":1,"deposit_required":18600000}` |
| Customer | POST bookings/10/cancel/ | `{"reason":"Đổi kế hoạch"}` | 200 `{"status":"CANCELLED","refundable_amount":0}` |
| Customer | GET bookings/10/payments/ | — | 200 `[{"id":31,"payment_type":"DEPOSIT","amount":18600000}]` |
| Manager | GET manager/bookings/?event_date=2027-03-10 | — | 200 `[{"id":10,"status":"DEPOSITED"}]` |
| Manager | POST manager/bookings/10/confirm/ | `{}` | 200 `{"status":"CONFIRMED"}` |
| Manager | POST manager/bookings/10/deposit/ | P | 201 `{"id":31,"status":"SUCCESS","payment_type":"DEPOSIT"}` |
| Manager | POST manager/bookings/10/settle/ | P với amount=43400000 | 201 `{"payment_type":"FINAL","booking_status":"COMPLETED"}` |
| Manager | POST manager/bookings/10/cancel/ | `{"reason":"Khách yêu cầu"}` | 200 `{"status":"CANCELLED","refundable_amount":18600000}` |
| Manager | POST manager/bookings/10/refund/ | P + `{"original_payment_id":31}` | 201 `{"payment_type":"REFUND","status":"SUCCESS"}` |
| Super Admin | GET admin/users/ | — | 200 `[{"id":2,"username":"lan","role":"CUSTOMER"}]` |
| Super Admin | PATCH admin/users/3/ | `{"role":"MANAGER"}` | 200 `{"id":3,"role":"MANAGER","is_staff":true}` |
| Super Admin | GET admin/pricing-policies/ | — | 200 `[{"id":1,"is_active":true}]` |
| Super Admin | POST admin/pricing-policies/2/activate/ | `{}` | 200 `{"id":2,"is_active":true}` |
| Super Admin | GET admin/promotions/ | — | 200 `[{"code":"TIEC05","is_active":true}]` |

Customer chỉ xem và thao tác trên đơn của mình. Super Admin có toàn bộ quyền Manager. Quản lý dùng Django Admin để thêm, sửa và ngừng cung cấp sảnh, gói thực đơn, dịch vụ. Super Admin dùng Admin để biên tập chính sách và khuyến mãi.

Trùng lịch trả 400 `{"code":"slot_conflict","detail":"Sảnh đã có tiệc trong ca này."}`. Thiếu JWT trả 401, sai vai trò trả 403, truy cập đơn khách khác trả 404. Ghi nhận lại cùng giao dịch trả kết quả đã lưu. Cùng khóa nhưng khác nội dung trả 409.
