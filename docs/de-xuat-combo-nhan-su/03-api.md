# Bước 3 · Hợp đồng API cho thực đơn, combo tiệc và phân công

35 endpoint lõi cho đồ án 3 người, 8 tuần. Mỗi dòng là một cặp method–đường dẫn. Đây là hợp đồng thiết kế cho phiên bản tiếp theo. Tiền tố chung `/api/v1/`; các số ID trong URL là ví dụ. API riêng nhận `Authorization: Bearer <access>`. GET dùng query string ngay trong URL. Tiền là số nguyên VND. Response mẫu ghi các trường chính.

## Request mẫu dùng trong bảng

Q là đặt theo EventCombo. T là tự chọn thực đơn và dịch vụ. C là thông tin liên hệ, ghép vào cùng JSON object khi tạo hoặc thay thế đơn. Ví dụ ca tối phụ thu 5%, cọc 30%, mã TIEC01 giảm cố định 1 triệu đồng. Q dùng combo giảm 5% trên tiền thực đơn và dịch vụ; T không dùng khuyến mãi.

- **Q** = `{"event_combo_id":7,"hall_id":1,"event_date":"2027-03-10","shift":"DINNER","table_count":20,"promotion_code":"TIEC01"}`
- **T** = `{"menu_combo_id":3,"hall_id":1,"event_date":"2027-03-10","shift":"DINNER","table_count":20,"services":[{"service_id":5,"quantity":2}]}`
- **C** = `{"contact_name":"Nguyễn Lan","contact_phone":"0901234567"}`
- **P1** = `{"amount":18840000,"method":"BANK_TRANSFER","idempotency_key":"6ca2db7a-7b58-4fe8-abee-e1379492e8c0"}`
- **P2** = `{"amount":43960000,"method":"BANK_TRANSFER","idempotency_key":"6ca2db7a-7b58-4fe8-abee-e1379492e8c1"}`
- **P3** = `{"amount":18840000,"method":"BANK_TRANSFER","idempotency_key":"6ca2db7a-7b58-4fe8-abee-e1379492e8c2","original_payment_id":31}`

## Auth · 3 endpoint

Đăng ký và đăng nhập công khai. Làm mới token yêu cầu refresh token còn hiệu lực.

| STT | Method | URL sau tiền tố | Request body | Response mẫu |
|---:|---|---|---|---|
| 1 | POST | `auth/register/` | `{"username":"lan","password":"MatKhauDemo!2027","email":"lan@example.org","phone":"0901234567"}` | 201 `{"id":2,"role":"CUSTOMER"}` |
| 2 | POST | `auth/token/` | `{"username":"lan","password":"MatKhauDemo!2027"}` | 200 `{"access":"<access>","refresh":"<refresh>"}` |
| 3 | POST | `auth/token/refresh/` | `{"refresh":"<refresh>"}` | 200 `{"access":"<access mới>"}` |

## Public · 6 endpoint

Guest và mọi vai trò. Danh mục chỉ trả mục đang kinh doanh.

| STT | Method | URL sau tiền tố | Request body | Response mẫu |
|---:|---|---|---|---|
| 4 | GET | `halls/?tables=20` | — | 200 `[{"id":1,"name":"Sảnh Sen","min_tables":10,"max_tables":40}]` |
| 5 | GET | `dishes/?category=MAIN` | — | 200 `[{"id":8,"name":"Gà hấp lá chanh","category":"MAIN","reference_price":250000}]` |
| 6 | GET | `menu-combos/?tier=STANDARD` | — | 200 `[{"id":3,"name":"Tiêu chuẩn","tier":"STANDARD","items":[{"dish_id":8,"position":1}],"price_config":{"base_price_per_table":3000000,"tiers":[]}}]` |
| 7 | GET | `extra-services/` | — | 200 `[{"id":5,"name":"Ban nhạc","unit":"HOUR","price_config":{"unit_price":2000000}}]` |
| 8 | GET | `event-combos/` | — | 200 `[{"id":7,"name":"Tiệc Sen","menu_combo_id":3,"suggested_hall_id":1,"services":[{"service_id":5,"quantity":2}],"discount_bps":500}]` |
| 9 | GET | `availability/?event_date=2027-03-10&shift=DINNER` | — | 200 `[{"hall_id":1,"available":true}]` |

## Customer · 8 endpoint

JWT CUSTOMER. Truy vấn đơn theo customer=request.user. Các ví dụ minh họa những trạng thái độc lập.

| STT | Method | URL sau tiền tố | Request body | Response mẫu |
|---:|---|---|---|---|
| 10 | POST | `bookings/quote/` | Q | 200 `{"menu_subtotal":60000000,"service_subtotal":4000000,"surcharge_amount":3000000,"combo_discount_amount":3200000,"discount_amount":1000000,"total_amount":62800000,"deposit_required":18840000}` |
| 11 | POST | `bookings/` | Q+C | 201 `{"id":10,"status":"HOLD","menu_combo_id":3,"event_combo_id":7,"total_amount":62800000,"hold_expires_at":"2027-02-02T10:00:00+07:00"}` |
| 12 | GET | `bookings/?status=HOLD` | — | 200 `[{"id":10,"status":"HOLD","event_date":"2027-03-10"}]` |
| 13 | GET | `bookings/10/` | — | 200 `{"id":10,"hall_id":1,"event_combo_id":7,"menu_combo_id":3,"status":"HOLD","total_amount":62800000}` |
| 14 | PUT | `bookings/10/` | T+C | 200 `{"id":10,"event_combo_id":null,"menu_combo_id":3,"status":"HOLD","total_amount":67000000}` |
| 15 | POST | `bookings/10/reschedule/` | `{"event_date":"2027-03-11","shift":"LUNCH"}` | 200 `{"id":10,"event_date":"2027-03-11","shift":"LUNCH","status":"HOLD"}` |
| 16 | POST | `bookings/10/cancel/` | `{"reason":"Đổi kế hoạch"}` | 200 `{"status":"CANCELLED","refundable_amount":0}` |
| 17 | GET | `bookings/10/payments/?payment_type=DEPOSIT` | — | 200 `[{"id":31,"payment_type":"DEPOSIT","amount":18840000,"status":"SUCCESS"}]` |

## Staff · 1 endpoint

JWT STAFF. Tra Employee đang hoạt động theo user_id=request.user.id; chỉ trả lịch chưa giải phóng của chính nhân viên. Tài khoản chưa liên kết nhân viên nhận 403.

| STT | Method | URL sau tiền tố | Request body | Response mẫu |
|---:|---|---|---|---|
| 18 | GET | `staff/me/assignments/?month=2027-03` | — | 200 `[{"assignment_id":51,"booking_code":"TIEC-010","hall_name":"Sảnh Sen","event_date":"2027-03-10","shift":"DINNER","event_role":"WAITER"}]` |

## Manager · 12 endpoint

JWT MANAGER hoặc SUPER_ADMIN. Chức vụ Employee.position độc lập với quyền tài khoản.

| STT | Method | URL sau tiền tố | Request body | Response mẫu |
|---:|---|---|---|---|
| 19 | GET | `manager/bookings/?event_date=2027-03-10` | — | 200 `[{"id":10,"hall_id":1,"shift":"DINNER","status":"DEPOSITED"}]` |
| 20 | POST | `manager/bookings/10/confirm/` | `{}` | 200 `{"status":"CONFIRMED"}` |
| 21 | POST | `manager/bookings/10/deposit/` | P1 | 201 `{"id":31,"payment_type":"DEPOSIT","status":"SUCCESS","booking_status":"DEPOSITED"}` |
| 22 | POST | `manager/bookings/10/settle/` | P2 | 201 `{"id":32,"payment_type":"FINAL","booking_status":"COMPLETED"}` |
| 23 | POST | `manager/bookings/10/cancel/` | `{"reason":"Khách yêu cầu"}` | 200 `{"status":"CANCELLED","refundable_amount":18840000}` |
| 24 | POST | `manager/bookings/10/refund/` | P3 | 201 `{"id":33,"payment_type":"REFUND","original_payment_id":31,"status":"SUCCESS"}` |
| 25 | GET | `manager/employees/?position=WAITER` | — | 200 `[{"id":12,"full_name":"Nguyễn An","position":"WAITER","is_active":true}]` |
| 26 | POST | `manager/employees/` | `{"code":"NV012","full_name":"Nguyễn An","position":"WAITER","user_id":21}` | 201 `{"id":12,"code":"NV012","user_id":21}` |
| 27 | GET | `manager/bookings/10/assignments/` | — | 200 `[{"id":51,"employee_id":12,"event_role":"WAITER","shift":"DINNER"}]` |
| 28 | POST | `manager/bookings/10/assignments/` | `{"employee_id":12,"event_role":"WAITER"}` | 201 `{"id":51,"employee_id":12,"event_role":"WAITER","warnings":[{"role":"WAITER","missing":6},{"role":"CHEF","missing":2}]}` |
| 29 | DELETE | `manager/bookings/10/assignments/51/` | — | 204 (body rỗng) |
| 30 | GET | `manager/bookings/10/staffing/` | — | 200 `{"table_count":20,"roles":[{"role":"WAITER","required":7,"assigned":1,"missing":6},{"role":"CHEF","required":2,"assigned":0,"missing":2}]}` |

## Super Admin · 5 endpoint

JWT SUPER_ADMIN. Tài khoản được cấp STAFF qua thao tác quản trị; Manager liên kết hồ sơ Employee với tài khoản này.

| STT | Method | URL sau tiền tố | Request body | Response mẫu |
|---:|---|---|---|---|
| 31 | GET | `admin/users/?role=STAFF` | — | 200 `[{"id":21,"username":"nguyenan","role":"STAFF"}]` |
| 32 | PATCH | `admin/users/21/` | `{"role":"STAFF"}` | 200 `{"id":21,"role":"STAFF","is_staff":false,"is_active":true}` |
| 33 | GET | `admin/pricing-policies/` | — | 200 `[{"id":1,"code":"CS01","is_active":true}]` |
| 34 | POST | `admin/pricing-policies/2/activate/` | `{}` | 200 `{"id":2,"is_active":true}` |
| 35 | GET | `admin/promotions/` | — | 200 `[{"code":"TIEC01","is_active":true}]` |

## Quy tắc và lỗi cần kiểm thử

- Báo giá không ghi dữ liệu. Khi tạo đơn, server tự đọc giá, dịch vụ đi kèm và khuyến mãi rồi lưu snapshot. Nếu gửi đồng thời event_combo_id và menu_combo_id hoặc services, trả 400 `ambiguous_combo_selection`. Với EventCombo, hall_id là sảnh thực tế đã chọn, có thể khác sảnh gợi ý.
- PUT thay thế cấu hình đơn HOLD còn hạn; giữ nguyên sảnh, ngày và ca. Muốn đổi lịch dùng reschedule. Khi reschedule, cập nhật cả lịch nhân viên trong cùng transaction. Nếu sảnh đã có tiệc, trả 400 `{"code":"slot_conflict","detail":"Sảnh đã có tiệc trong ca này."}`. Nếu có nhân viên bận, trả 400 `{"code":"staff_shift_conflict","detail":"Nhân viên đã được phân công trong ca này."}` và giữ lịch cũ.
- STAFF dùng xác thực để đăng nhập và chỉ có quyền nghiệp vụ đọc lịch riêng. API không nhận employee_id để chọn người khác trên staff/me. Không trả giá tiệc, giao dịch hay số điện thoại khách. Thiếu JWT trả 401, sai vai trò trả 403, khách xem đơn của người khác trả 404. Khi thêm STAFF phải chuyển các API chỉ dành cho chủ đơn/quản lý sang danh sách vai trò cho phép rõ ràng; không coi mọi tài khoản ngoài CUSTOMER là quản lý.
- API phân công tự lấy sảnh, ngày và ca từ Booking. Một nhân viên có thể đảm nhiệm một vai trò trong mỗi tiệc. Phân công trùng ca trả 400 staff_shift_conflict. Thiếu người vẫn trả 201 kèm warnings. Nếu phân lại đúng người đã được giải phóng cho cùng đơn, tái kích hoạt dòng hiện có sau khi kiểm tra trùng ca. DELETE ghi released_at. Hủy hoặc hết hạn đơn giải phóng toàn bộ phân công đang hiệu lực.
- Đặt cọc và tất toán phải khớp số tiền phải thu. Mỗi thao tác mới dùng một idempotency_key riêng; gửi lại cùng nội dung trả 200 và giao dịch đã ghi, cùng khóa khác nội dung trả 409. REFUND tham chiếu giao dịch thu thành công của cùng đơn và bị giới hạn theo quyền hoàn cọc đã chốt.

## Tương thích và phạm vi đếm

- Tên chuẩn mới là menu-combos/ và menu_combo_id. Khi triển khai, giữ menu-packages/ (danh sách và chi tiết) làm bí danh trong thời gian chuyển đổi; chuẩn hóa menu_package_id trước khi xử lý request cũ, trả 400 nếu hai mã thực đơn mâu thuẫn. Response của URL cũ giữ định dạng cũ, ánh xạ danh sách dishes từ MenuComboItem theo position.
- 35 là số endpoint lõi trong bảng, không phải tổng mọi route sau khi triển khai. Tiếp tục hỗ trợ các API mở rộng đã nêu ở [hợp đồng trước](../05-api-mo-rong.md), gồm hồ sơ, đổi mật khẩu, đăng xuất, chi tiết danh mục, lịch tháng, gia hạn, báo cáo và tóm tắt thanh toán. Áp dụng giới hạn quyền STAFF nói trên cho toàn bộ nhóm nghiệp vụ. DELETE bookings/{id}/ dành cho chủ đơn HOLD còn hạn tiếp tục hủy mềm và trả 204 theo phạm vi đặt tiệc đã thống nhất.
- Manager biên tập danh mục và thành phần combo, sửa hoặc ngừng nhân viên qua Django Admin. Super Admin quản lý quyền tài khoản, biên tập chính sách và khuyến mãi. JWT và quyền truy cập Django Admin được kiểm tra độc lập.
