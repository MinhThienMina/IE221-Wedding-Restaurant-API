# Chức năng mở rộng

Các URL dưới đây đều bắt đầu bằng `/api/v1/`. Gửi JWT access trong header Authorization. Ngày dùng YYYY-MM-DD, tháng dùng YYYY-MM. Số tiền là số nguyên VND.

| Quyền | Method và đường dẫn | Dữ liệu và kết quả |
|---|---|---|
| Đã đăng nhập | GET, PATCH auth/me/ | Xem hồ sơ hoặc sửa first_name, last_name, email, phone. Role và username chỉ đọc. |
| Đã đăng nhập | POST auth/change-password/ | old_password, new_password; thành công 204. |
| Đã đăng nhập | POST auth/logout/ | refresh của chính tài khoản; 204. Refresh bị blacklist, access hiện tại hết hiệu lực theo thời hạn JWT. |
| Super Admin | GET admin/users/ | role và search (username, họ tên hoặc email). |
| Super Admin | PATCH admin/users/{id}/ | role và/hoặc is_active. Bảo vệ Super Admin hoạt động cuối cùng. |
| Công khai | GET halls/{id}/, menu-packages/{id}/, extra-services/{id}/ | Chi tiết bản ghi đang hoạt động; trả 404 nếu đã ẩn. |
| Công khai | GET halls/, menu-packages/, extra-services/ | search theo tên/mã, ordering=name hoặc -name. Sảnh nhận tables. Gói và dịch vụ nhận ordering=price hoặc -price, theo đơn giá cơ bản. |
| Đã đăng nhập | GET pricing/policies/active/ | code, name, config của chính sách hiện hành; 404 khi chưa cấu hình. |
| Đã đăng nhập | POST pricing/promotions/check/ | code, event_date, subtotal, table_count. Trả valid và discount_amount. Đây là phép kiểm tra trước khi đặt. |
| Công khai | POST bookings/recommend/ | event_date, shift, table_count, budget, services (tùy chọn), strategy (BEST_VALUE hoặc LOWEST_COST), limit (1..10). Tự động tổ hợp sảnh trống, gói thực đơn và mã khuyến mãi giảm sâu nhất để trả Top phương án vừa ngân sách (kèm alternative_slots ở ca/ngày lân cận ±3 ngày nếu ngày chọn kín lịch hoặc vượt ngân sách). |
| Customer, Manager | GET bookings/ hoặc manager/bookings/ | status, event_date. Khách chỉ thấy đơn của mình. Có page hoặc page_size thì trả count, next, previous, results (tối đa 100 dòng/trang). |
| Manager | GET manager/calendar/?month=2027-03 | Các tiệc trong tháng trừ đơn đã hủy, sắp theo ngày và ca. |
| Manager | POST manager/bookings/{id}/extend-hold/ | minutes từ 1 đến 1440 mỗi lần. Chỉ gia hạn HOLD còn hiệu lực. |
| Chủ đơn hoặc Manager | POST bookings/{id}/reschedule/ | event_date, shift. Chấp nhận HOLD còn hạn hoặc DEPOSITED. Kiểm tra lịch trước khi cập nhật, trùng trả 400 slot_conflict. |
| Chủ đơn hoặc Manager | GET bookings/{id}/payments/ | payment_type (DEPOSIT, FINAL, REFUND), status (PENDING, SUCCESS, FAILED). |
| Chủ đơn hoặc Manager | GET bookings/{id}/payments/summary/ | collected, refunded, net và remaining. Đơn đã hủy có remaining bằng 0. |
| Manager | GET manager/revenue/?period=month | period=day hoặc month, start/end tùy chọn. Tổng tiền thu và hoàn thành công theo paid_at giờ Việt Nam. net là thu trừ hoàn; kỳ không có giao dịch không xuất hiện. |

Manager trong bảng bao gồm SUPER_ADMIN. Các endpoint thay đổi lịch và báo cáo sử dụng bản ghi do luồng đặt tiệc/thanh toán tạo. Khi tích hợp issue #3, lưu bản sao config chính sách ở pricing_snapshot.policy và bản sao khuyến mãi ở pricing_snapshot.promotion (start_date, end_date, rules). Khi đổi ngày, tính lại phụ thu và điều kiện khuyến mãi theo bản chụp. Đơn đã cọc giữ mức cọc đã chốt. Nếu tổng mới thấp hơn cọc hoặc bản chụp thiếu dữ liệu, API trả 400.

Các test biên kiểm tra giá ngay dưới, đúng và trên ngưỡng số bàn, mức trần giảm và hai đầu khoảng ngày khuyến mãi bằng python manage.py test.
