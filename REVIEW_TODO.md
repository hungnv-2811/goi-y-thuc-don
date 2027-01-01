# Danh sách lỗi cần sửa

Rà soát ngày 02/01/2027, trên bản đang làm (sau commit `fdda143`, chưa commit). Đã sửa: N1, N2, N3, N4, T3, N5, N6, T1, T2, T4, T5, T6, T7, T8, T9, T11, T12, K1, K2, K3, K4, K5, K6, K7, K8, K9, K10, K11, K12, T10, T13, P1, P2, P3.

- Số dòng đúng tại ngày rà soát và sẽ lệch dần khi sửa code; tên hàm trong ngoặc giúp tìm lại.
- **Đã chạy lại**: tái hiện được trên CSDL tạm. **Đọc code**: nhìn thấy trực tiếp trong mã hoặc tài liệu, không cần chạy.
- Khi thử, đặt `THUC_DON_DB=:memory:` hoặc một file tạm. Không thử trên `data/app.db`.
- Sửa lỗi nào thì thêm ca kiểm thử theo mục "Kiểm tra", rồi chạy `python -m unittest discover -s tests`. Chỉ đánh dấu xong khi mọi ca đều đạt.

Tổng: 6 nghiêm trọng, 13 trung bình, 12 nhỏ; thêm 3 lỗi phát hiện khi dọn mã.

## Nghiêm trọng

- [x] **N1. Tuổi 15–17 hoặc 81–90 làm tài khoản không mở được nữa** (đã chạy lại, cả trên trình duyệt)
  - Vị trí: `app/main.py:72` (`ProfileIn`), `app/main.py:262` (`save_me`), `src/tdee.py:54` (`validate`), `src/service.py:408` (`plan`), `src/service.py:431` (`plans`), `app/static/app.js:346`
  - Nguyên nhân: form nhận 15–90 nhưng phần tính năng lượng chỉ nhận 18–80. `plan` lưu hồ sơ trước khi tính, còn `PUT /api/me` không kiểm tra. Từ đó `/api/plans` luôn trả 400, giao diện thay cả trang bằng thông báo lỗi, không còn nút nào. Chế độ ăn không tồn tại gửi qua API cũng gây lỗi này.
  - Cách sửa: dùng chung giới hạn 18–80 ở form và máy chủ; gọi `energy(profile)` trước khi lưu ở cả `plan` và `save_profile`; `plans` vẫn trả thực đơn khi hồ sơ cũ không hợp lệ; màn hình lỗi có nút sửa hồ sơ và đăng xuất.
  - Kiểm tra: gửi tuổi 16 và chế độ ăn `xyz` qua `/api/plan` và `PUT /api/me`, phải trả 400 và hồ sơ cũ không đổi. Ghi thẳng hồ sơ 16 tuổi vào CSDL tạm, tải lại trang, vẫn vào được để sửa.
  - Đã sửa 02/01/2027: `save_profile` tính thử hồ sơ trước khi lưu (`plan` cũng đi qua đây); `plans` vẫn trả thực đơn khi hồ sơ cũ sai; ô tuổi ghi 18–80; màn hình lỗi có nút Đăng xuất. Giữ mức 15–90 ở `ProfileIn` để tuổi 16 vẫn nhận được câu báo "18-80 tuổi" thay vì câu chung chung. Ca mới: `test_invalid_profile_is_never_saved`. 91/91 ca đạt, đã thử trên trình duyệt.

- [x] **N2. Khai dị ứng mới nhưng các ngày đã lập vẫn còn món dị ứng** (đã chạy lại)
  - Vị trí: `app/static/app.js:283` (`save`), `app/static/app.js:226` (đổi hồ sơ bằng câu), `src/service.py:268` (`save_profile`), `src/service.py:428` (`plans`)
  - Nguyên nhân: chỉ lập lại một ngày; máy chủ không đối chiếu thực đơn đã lưu với món kiêng mới. Thử khai dị ứng trứng: tuần đã lập còn 11 món có trứng, không món nào bị đánh dấu.
  - Cách sửa: khi món kiêng hoặc chế độ ăn đổi, tìm các bữa chưa ăn từ hôm nay trở đi có món vi phạm rồi lập lại các bữa đó, báo cho người dùng biết bữa nào đã đổi. `plans` đánh dấu món vi phạm còn sót để giao diện cảnh báo.
  - Kiểm tra: lập 7 ngày, thêm dị ứng trứng bằng cả ba cách ("Lưu và lập lại", "Chỉ lưu", gõ câu). Mọi bữa chưa ăn từ hôm nay không còn món có trứng; bữa đã ăn giữ nguyên.
  - Đã sửa 02/01/2027: thêm `recheck_plans`: từ hôm nay trở đi, bữa chưa ăn có món phạm món kiêng hoặc chế độ ăn thì bỏ món đó và xếp lại bữa; xếp không được thì vẫn bỏ món. Chạy khi lưu hồ sơ, khi lập thực đơn và khi mở ứng dụng, nên không còn món vi phạm để đánh dấu; giao diện báo các ngày đã đổi. Món kiêng không hiểu thì `PUT /api/me` từ chối lưu. Ca mới: `test_new_allergy_cleans_saved_plans`, `test_diet_change_cleans_saved_plans`. Đã thử cả ba cách trên trình duyệt.

- [x] **N3. Máy hoặc tab cũ ghi đè hồ sơ, làm mất dị ứng vừa khai** (đã chạy lại)
  - Vị trí: `app/static/app.js:99` (`makePlan`), `src/service.py:408` (`plan`), `app/main.py:124` (`PlanIn.pantry`)
  - Nguyên nhân: mỗi lần lập thực đơn, trình duyệt gửi bản hồ sơ và đồ có sẵn nó đang giữ, máy chủ lưu đè luôn. Gọi API mà không gửi `pantry` thì giá trị mặc định `[]` xóa sạch tủ.
  - Cách sửa: `/api/plan` dùng hồ sơ trên máy chủ; chỉ lưu hồ sơ khi người dùng thật sự sửa. Nếu vẫn nhận hồ sơ thì kèm số phiên bản và từ chối bản cũ. Đổi mặc định `pantry` thành `None` (không đụng tới).
  - Kiểm tra: máy A thêm dị ứng trứng, máy B (hồ sơ cũ) lập lại thực đơn; dị ứng phải còn và thực đơn không có trứng. Gọi `/api/plan` không có `pantry`, tủ giữ nguyên.
  - Đã sửa 02/01/2027: `/api/plan` không bắt buộc gửi hồ sơ nữa: không gửi thì dùng bản trên máy chủ; `pantry` mặc định `None`, không đụng tới tủ. Giao diện chỉ gửi hồ sơ khi người dùng vừa sửa, và chỉ đặt những mục vừa sửa lên bản mới nhất (`merged`), nên không cần số phiên bản. Ca mới: `test_planning_without_profile_uses_saved_one`. Đã giả lập hai máy trên trình duyệt. Tab mở từ trước khi sửa phải tải lại trang mới nhận cách làm này.

- [x] **N4. Ghi nhật ký sai lượng với ml, kg và số quá lớn** (đã chạy lại)
  - Vị trí: `src/service.py:32` (`GRAM_UNITS`), `src/service.py:643-653` (`_portion_for`), `src/nlu.py:94-95` (`UNITS`)
  - Nguyên nhân: phần hiểu câu nhận `kg`, `ml` nhưng phần tính chỉ biết gam nên coi là số suất. "250 ml sữa tươi" thành 37.000 kcal, "1 kg cơm" thành 277 kcal, "300 bát cơm" được ghi 83.040 kcal. Món theo bảng Viện Dinh dưỡng ghi bằng gam luôn tính 1 suất, không báo.
  - Cách sửa: quy đổi kg × 1000, ml coi như gam với đồ uống; đặt trần hợp lý cho số suất và số gam, vượt thì hỏi lại; món chỉ có số liệu theo suất thì báo rõ "tính 1 suất".
  - Kiểm tra: "250 ml sữa tươi" bằng đúng "250 g sữa tươi"; "1 kg cơm" bằng "1000 g cơm"; "300 bát cơm" không được ghi thẳng.
  - Đã sửa 02/01/2027: quy đổi kg, lạng, lít, ml ra gam (`GRAM_UNITS`); một lần ghi trên 20 suất hoặc 3.000 g thì không ghi mà báo xem lại số lượng; món của bảng Viện Dinh dưỡng ghi theo gam thì báo tính 1 suất. Ca mới: `test_units_and_unusual_amounts`.

- [x] **N5. Giữ nhiều món làm lỗi 500** (đã chạy lại)
  - Vị trí: `src/service.py:596` (`add_dish`), `src/planner.py:349-356` (giới hạn mỗi món một lần một ngày), `src/planner.py:209`, `app/main.py:283`
  - Nguyên nhân: món giữ là ràng buộc cứng. Giữ 5 món mặn trong một bữa rồi "Gợi ý khác", hoặc giữ cùng một món ở trưa và tối rồi ghi bữa sáng, thì bài toán vô nghiệm và ném `RuntimeError`. Chỉ `/api/plan` bắt lỗi này.
  - Cách sửa: nâng trần của món theo số bữa đang giữ nó; giới hạn số món giữ trong một bữa và báo khi thêm; nếu vẫn vô nghiệm thì trả 400 có lời giải thích ở mọi API dùng bộ giải.
  - Kiểm tra: hai tình huống trên trả 200, hoặc 400 với câu tiếng Việt dễ hiểu; không có 500.
  - Đã sửa 02/01/2027: món giữ ở mấy bữa thì được có mặt ở mấy bữa; bước nới cuối cho phép đủ số món đang giữ, nên không cần chặn số món giữ. Trường hợp thật sự không xếp được ném `NoPlan`, mọi API trả 400 kèm gợi ý; lỗi nội bộ khác vẫn là 500. Ca mới: `test_many_kept_dishes_never_block_planning`, `test_no_plan_is_a_clear_message`.

- [x] **N6. Lỗi giữa chừng để lại dữ liệu dở, thử lại thì nhật ký trùng** (đã chạy lại, qua tình huống N5)
  - Vị trí: `src/service.py:737-757` (`_apply_eaten`), `src/service.py:484-489` (`act`, đổi/bỏ), `src/service.py:495-501` (`act`, đã ăn), `src/store.py:184` và các hàm ghi tự `commit`
  - Nguyên nhân: nhật ký, phản hồi, món bỏ được ghi trước khi giải và lưu thực đơn, mỗi lệnh ghi một giao dịch riêng. Gửi lại hai lần sau lỗi: nhật ký có 2 dòng nhưng bữa vẫn "chưa ăn".
  - Cách sửa: tính xong thực đơn mới rồi mới ghi; gộp mọi lệnh ghi của một thao tác vào một giao dịch, lỗi thì hoàn tác hết.
  - Kiểm tra: giả lập `solve_day` ném lỗi khi ghi nhật ký và khi bỏ món; số dòng nhật ký, phản hồi, danh sách món bỏ và thực đơn phải y như trước.
  - Đã sửa 02/01/2027: `act`, `replace`, `add_dish` và ghi nhật ký tính xong thực đơn mới rồi mới ghi; mọi lệnh ghi của một thao tác nằm trong `Store.transaction()`, lỗi thì hoàn tác hết. Phản hồi vừa phát sinh vẫn được tính vào lần xếp đó (`learn`). Ca mới: `test_failure_leaves_no_partial_data` so toàn bộ CSDL trước và sau lỗi.

## Trung bình

- [x] **T1. Hai thao tác cùng lúc ghi đè nhau** (đã chạy lại)
  - Vị trí: `src/service.py:468-513` (`act`); cùng kiểu ở `replace` (559), `add_dish` (596), `restore` (635), `log` (696), `choose` (722)
  - Nguyên nhân: đọc thực đơn, sửa, ghi lại mà không khóa. Đánh dấu 4 bữa cùng lúc chỉ giữ được 1 bữa, trong khi nhật ký có đủ 4. Một tab thì giao diện đã chặn bấm dồn; lỗi xảy ra khi dùng hai tab hoặc hai máy.
  - Cách sửa: khóa theo từng người dùng cho mọi thao tác sửa. Không dùng khóa chung, vì bộ giải chạy vài giây. Làm cùng N6.
  - Kiểm tra: 4 luồng đánh dấu 4 bữa; lưu đủ 4, nhật ký đủ 4. Lặp nhiều lần.
  - Đã sửa 02/01/2027: mỗi người một khóa (`one_at_a_time`) cho mọi thao tác sửa; người khác không phải chờ. Ca mới: `test_concurrent_actions_all_kept` (lặp 5 lần).

- [x] **T2. Giới hạn nhóm món theo tuần bị phá khi gợi ý lại** (đã chạy lại)
  - Vị trí: `src/service.py:456-463` (`_resolve`)
  - Nguyên nhân: chỉ truyền số lần đã dùng từng món, không truyền `used_groups`. Chế độ Địa Trung Hải giới hạn thịt đỏ 2 bữa một tuần; gợi ý lại trưa và tối cả tuần thì thành 9 bữa.
  - Cách sửa: đếm nhóm ở các ngày khác cùng `batch` như trong `plan_week` (`src/planner.py:468`) rồi truyền vào `solve_day`.
  - Kiểm tra: lập tuần Địa Trung Hải, gợi ý lại mọi bữa trưa và tối, thịt đỏ không quá 2 bữa.
  - Đã sửa 02/01/2027: `_used_elsewhere` đếm cả món và nhóm ở các ngày khác cùng thực đơn tuần; bộ giải tính thêm bữa cố định trong ngày. "Gợi ý lại cả ngày" cũng theo giới hạn tuần, vì ngày lập lại vẫn thuộc thực đơn tuần cũ. Ca mới: `test_weekly_group_limit_survives_redo`.

- [x] **T3. Chọn món cho câu "200 g …" bị từ chối** (đã chạy lại)
  - Vị trí: `app/main.py:164` (`ChooseIn.qty`), `app/static/app.js:243`
  - Nguyên nhân: "trưa ăn 200 g bò né" chưa nhận ra món nên hỏi lại, kèm số lượng 200 và đơn vị g; API chỉ nhận tối đa 20.
  - Cách sửa: giới hạn theo đơn vị, dùng chung trần với N4.
  - Kiểm tra: gửi câu trên, chọn một món gợi ý, phải trả 200 và tính theo 200 g.
  - Đã sửa 02/01/2027: làm cùng N4: API nhận số lượng theo gam, mức tối đa do `_too_much` kiểm tra theo đơn vị. Ca mới: `test_choose_by_weight`.

- [x] **T4. Người ngoài khóa được tài khoản của người khác** (đã chạy lại)
  - Vị trí: `src/service.py:129`, `src/service.py:202-213` (`login`), `src/service.py:226-233` (`change_password`)
  - Nguyên nhân: đếm sai theo tên đăng nhập, không xét người gửi. 5 lần sai là khóa 1 phút, kể cả khi sau đó gõ đúng; bộ đếm không về 0 khi hết hạn nên chỉ cần thêm 1 lần sai là khóa tiếp. Tên bịa cũng được lưu mãi trong bộ nhớ. Đăng ký không giới hạn.
  - Cách sửa: đếm theo cặp địa chỉ và tên, thời gian chờ tăng dần, xóa bộ đếm khi hết hạn, giới hạn kích thước; giới hạn đăng ký theo địa chỉ. Chạy sau Cloudflare Tunnel thì lấy địa chỉ từ header của Cloudflare, và chỉ tin header đó khi yêu cầu đến từ tunnel.
  - Kiểm tra: địa chỉ A gõ sai 5 lần, địa chỉ B vẫn đăng nhập được bằng mật khẩu đúng; thử nhiều tên bịa, bộ đếm không tăng mãi.
  - Đã sửa 02/01/2027: lớp `Attempts` đếm theo cặp địa chỉ và tên, chờ 1 phút rồi gấp đôi đến 15 phút, tối đa 5.000 dòng; mỗi địa chỉ đăng ký tối đa 30 tài khoản một giờ. Header của Cloudflare chỉ được tin khi yêu cầu đến từ chính máy chủ. Ca mới: `test_lockout_is_per_address`, `test_signups_limited_per_address`, `test_address_trusts_cloudflare_header_only_from_tunnel`.

- [x] **T5. Build Docker trên máy này sẽ đưa bản sao dữ liệu người dùng vào image** (đã đối chiếu danh sách file, chưa build)
  - Vị trí: `.dockerignore:4`, `Dockerfile:6`
  - Nguyên nhân: chỉ loại `data/app.db`. Năm file `data/app-truoc-*.db` và `data/app-thu-nghiem-*.db` (hồ sơ, mật khẩu đã băm, phiên) vẫn được chép. Cách triển khai qua Hugging Face hoặc Render trong tài liệu lấy mã từ Git nên không dính, vì Git đã bỏ qua các file này.
  - Cách sửa: thay bằng `data/*.db*`, thêm `.claude`.
  - Kiểm tra: build thử rồi chạy `docker run --rm <image> sh -c "ls data; ls -a"`; không có file `.db` nào và không có `.claude`.
  - Đã sửa 02/01/2027: `.dockerignore` loại `data/*.db*` và `.claude`. Đã đối chiếu mẫu với danh sách file trong thư mục: không còn file `.db` hay `.claude`. Đã build và chạy thử: image khoảng 142 MB, không có file `.db` hay `.claude`, đăng ký và lập thực đơn được.

- [x] **T6. File khảo sát CSV lộ tên đăng nhập và có thể chứa công thức Excel** (đã chạy lại)
  - Vị trí: `src/service.py:199` (`register`), `src/service.py:803-820` (`export_csv`), `app/main.py:262`
  - Nguyên nhân: sự kiện đăng ký ghi `username` vào cột chi tiết, dù cột tài khoản đã cố ý chỉ ghi "có/khách". Món kiêng lưu qua `PUT /api/me` không bị kiểm tra nên ô có thể bắt đầu bằng `=`.
  - Cách sửa: bỏ `username` khi xuất (cả sự kiện cũ); thêm dấu `'` trước ô chữ bắt đầu bằng `=`, `+`, `-`, `@`, tab.
  - Kiểm tra: đăng ký, đặt món kiêng `=HYPERLINK("http://x")`, xuất CSV; không thấy tên đăng nhập và không ô nào bắt đầu bằng `=`.
  - Đã sửa 02/01/2027: bỏ `username` ở cả sự kiện mới lẫn khi xuất sự kiện cũ; ô chữ bắt đầu bằng dấu công thức được thêm `'`. Ca mới: `test_export_hides_username_and_formulas`.

- [x] **T7. Trang Đi chợ hỏng khi quản trị viên xóa nguyên liệu còn trong thực đơn đã lưu** (đã chạy lại)
  - Vị trí: `src/admin.py:75-81` (`reset_ingredient`), `src/service.py:768` (`shopping`), `app/main.py:59`
  - Nguyên nhân: chỉ kiểm tra công thức hiện tại, không kiểm tra thực đơn đã lưu. Xóa món mới rồi xóa nguyên liệu mới của nó thì `/api/shopping` gặp `KeyError`; trình xử lý `LookupError` biến lỗi nội bộ này thành 404 với nội dung "ND001".
  - Cách sửa: `shopping` dùng tên lưu trong thực đơn khi không còn mã, hoặc ẩn thay vì xóa. Tạo lớp lỗi "không tìm thấy" riêng để `KeyError` nội bộ vẫn là 500 và có log.
  - Kiểm tra: thêm nguyên liệu và món, đưa vào thực đơn, xóa cả hai; Đi chợ vẫn mở được.
  - Đã sửa 02/01/2027: `shopping` dùng tên lưu trong thực đơn khi nguyên liệu đã bị xóa; lớp `NotFound` riêng cho 404, `KeyError` nội bộ là 500. Ca mới: `test_shopping_survives_deleted_ingredient`, `test_only_real_not_found_is_404`.

- [x] **T8. Không giới hạn kích thước dữ liệu và số lần lập thực đơn** (phần kích thước đã chạy lại, phần số lần: đọc code)
  - Vị trí: `app/main.py:79` (`exclude`), `app/main.py:109` và `app/main.py:124` (`pantry`), `app/main.py:114` (`profile`), `src/allergens.py:142` (bộ nhớ đệm), `app/main.py:279` (`/api/plan`)
  - Nguyên nhân: danh sách không có độ dài tối đa. Một yêu cầu lưu được hồ sơ 4,9 MB, và hồ sơ này bị đọc lại ở mọi yêu cầu. Mỗi từ kiêng lạ được nhớ mãi. Lập một tuần tốn khoảng 6 giây CPU khi thử mà không giới hạn số lần.
  - Cách sửa: tối đa 40 món kiêng, mỗi món 80 ký tự, tủ tối đa 200 dòng; giới hạn kích thước bộ nhớ đệm; mỗi người chỉ một lượt lập thực đơn cùng lúc.
  - Kiểm tra: gửi 5.000 món kiêng, phải trả 422; gửi hai lượt lập tuần cùng lúc, lượt thứ hai bị từ chối với câu báo rõ.
  - Đã sửa 02/01/2027: giới hạn độ dài các danh sách và ô chữ, yêu cầu trên 256 KB trả 413, bộ nhớ đệm tối đa 2.000 từ, mỗi người một lượt lập thực đơn (lượt thứ hai nhận 429). Ca mới: `test_request_size_limits`, `test_one_planning_run_per_user`.

- [x] **T9. "Gợi ý lại cả ngày" làm mất món đã thả tim giữ** (đã chạy lại)
  - Vị trí: `src/service.py:392-403` (`_eaten_fixed`), `src/service.py:412-418` (`plan`), `app/static/app.js:179`
  - Nguyên nhân: lập lại cả ngày chỉ giữ bữa đã ăn, không truyền món có `kept`. "Gợi ý khác" cho một bữa thì có giữ, nên hai nút không thống nhất.
  - Cách sửa: truyền món giữ (còn hợp dị ứng và chế độ ăn) qua `keep` cho `solve_day` và `plan_week`. Làm sau N5.
  - Kiểm tra: thả tim một món, gợi ý lại cả ngày 5 lần với `seed` khác nhau, món vẫn còn. Thêm dị ứng với món đó thì món bị bỏ.
  - Đã sửa 02/01/2027: món đã giữ, còn hợp món kiêng và chế độ ăn, được truyền qua `keep` khi lập lại ngày và tuần. Ca mới: `test_replan_day_keeps_kept_dish`.

- [x] **T10. Ăn xong mà đồ trong tủ không giảm** (đã chạy lại)
  - Vị trí: `src/service.py:495-509` (`act`), `src/service.py:737` (`_apply_eaten`), `src/service.py:763` (`shopping`)
  - Nguyên nhân: không chỗ nào trừ `pantry` khi đánh dấu đã ăn. Tủ 500 g gạo vẫn là 500 g sau khi ăn hết cả ngày, nên danh sách đi chợ các ngày sau báo thiếu lượng cần mua.
  - Cách sửa: trừ theo gam của món ăn theo thực đơn, không xuống dưới 0; lưu lượng đã trừ để hoàn lại khi bỏ đánh dấu. Món ăn ngoài thì không trừ. **Cần nhóm chốt** có tự trừ hay hỏi trước.
  - Kiểm tra: ăn một bữa dùng 80 g gạo, tủ giảm đúng 80 g; hoàn tác thì về như cũ.
  - Đã sửa 02/01/2027: người dùng chốt tự trừ. Đánh dấu đã ăn thì trừ nguyên liệu theo thực đơn khỏi tủ, đồ gần hết hạn trước, không dùng đồ đã hết hạn, không xuống dưới 0; bỏ đánh dấu thì hoàn lại đúng lượng. Món ăn ngoài không trừ. Ca mới: `test_eating_takes_from_pantry_and_undo_returns_it`.

- [x] **T11. Ô hỏi đáp hiểu nhầm từ thường thành tên món** (đã chạy lại)
  - Vị trí: `src/assistant.py:29-38` (`_dishes`)
  - Nguyên nhân: bỏ hết dấu trước khi so. "Chế độ ăn keto…" ra Chè đỗ xanh, "sửa thực đơn" ra Sữa bò tươi, "đưa mình món khác" ra Dứa.
  - Cách sửa: câu có dấu thì so có dấu; chỉ so không dấu khi cả câu không có dấu, và bỏ qua tên một âm tiết dễ trùng.
  - Kiểm tra: ba câu trên không ra món nào; "chè đỗ xanh bao nhiêu calo" và "che do xanh bao nhieu calo" vẫn ra đúng món.
  - Đã sửa 02/01/2027: câu có dấu thì so có dấu (tên nhiều tiếng được thiếu dấu vài tiếng), câu không dấu bỏ qua tên một tiếng trùng từ thường. Ca mới: `test_common_words_are_not_dishes`.

- [x] **T12. Món từng bị chê vẫn 0 điểm dù sau đó được thích nhiều lần** (đã chạy lại)
  - Vị trí: `src/bandit.py:119-125` (`feedback`), `src/bandit.py:148-149` (`scores`)
  - Nguyên nhân: 10 món bị chê gần nhất luôn bị gán 0 điểm, thích lại không xóa khỏi danh sách. Chê 1 lần rồi thích 5 lần vẫn là 0.
  - Cách sửa: khi món được thích thì bỏ nó khỏi `disliked`, hoặc chỉ gán 0 khi lần phản hồi cuối là chê.
  - Kiểm tra: chê rồi thích thì điểm lớn hơn 0; chê lần nữa thì lại về 0; ca `test_preference_state_roundtrip` vẫn đạt.
  - Đã sửa 02/01/2027: món được thích thì ra khỏi danh sách bị chê; chê lần nữa lại về 0. Ca kiểm thử nằm trong `test_preference_state_roundtrip`.

- [x] **T13. Ghi theo gam thì tính theo gam sống, nên cơm bị tính quá cao** (phát hiện khi sửa N4, đã chạy lại)
  - Vị trí: `src/service.py` (`_portion_for`), `data/recipes.csv`
  - Nguyên nhân: số gam trong câu được chia cho tổng gam nguyên liệu sống của công thức. Người dùng cân đồ đã nấu: "200 g cơm" ra 692 kcal (như 200 g gạo), trong khi cơm chín khoảng 260 kcal. Món luộc, món nước cũng lệch tùy mức hao hoặc ngậm nước.
  - Cách sửa: thêm khối lượng chín của một suất cho từng món rồi chia theo số đó. **Cần nhóm chốt** nguồn số liệu.
  - Kiểm tra: "200 g cơm" ra khoảng 260 kcal; "1 bát cơm" không đổi.
  - Đã sửa 02/01/2027: số gam trong câu được hiểu là đồ đã nấu. 41 món dùng khối lượng suất trong `data/dish_servings.csv` (36 món theo Viện Dinh dưỡng, 5 món ước lượng), cơm trắng theo số liệu USDA có sẵn. 58 món còn lại chưa có số liệu, vẫn tính như gam sống. Ca mới: `test_grams_mean_cooked_food`.

## Nhỏ

- [x] **K1. Hiểu sai mức vận động và chiều cao trong câu** (đã chạy lại)
  - Vị trí: `src/nlu.py:323-328` (`_lookup`), `src/nlu.py:105-110`, `src/nlu.py:313-320` (`_height`)
  - Nguyên nhân: so chuỗi con không dấu, nên "tạ" khớp với "tập" và "tập yoga 2 buổi" thành mức "vừa" thay vì "nhẹ". Chiều cao "1.6m" và "1 mét 60" không đọc được.
  - Cách sửa: so theo ranh giới từ và ưu tiên bản có dấu; thêm hai dạng chiều cao này.
  - Kiểm tra: "tập yoga 2 buổi một tuần" ra `nhe`; "tập tạ 5 buổi" ra `vua`; "1.6m", "1 mét 60", "1m60" đều ra 160.
  - Đã sửa 02/01/2027: `_lookup` so theo ranh giới từ, khớp có dấu trước; `_height` đọc thêm "1.6m", "1 mét 60". Ca mới: `test_activity_and_height_in_words`.

- [x] **K2. Điểm sở thích luôn tính như bữa trưa** (đã chạy lại)
  - Vị trí: `src/service.py:360-363` (`scores`), `src/bandit.py:137`
  - Nguyên nhân: không truyền loại bữa nên dùng mặc định `"trua"`, trong khi phản hồi được học theo từng loại bữa. Điểm giữa bữa sáng và bữa trưa lệch trung bình 0,15 ở dữ liệu thử.
  - Cách sửa: tính điểm theo từng loại bữa và cho bộ giải dùng điểm theo cặp (bữa, món). Nếu không làm thì sửa mô tả M4 trong báo cáo cho khớp.
  - Kiểm tra: người chỉ thích một món ở bữa sáng thì điểm bữa sáng của món đó cao hơn bữa tối.
  - Đã sửa 02/01/2027: `scores` trả điểm theo từng loại bữa, bộ giải và các gợi ý dùng điểm của đúng bữa. Ca mới: `test_preference_depends_on_meal_and_can_be_undone`.

- [x] **K3. Đánh dấu ăn, bỏ, rồi ăn lại thì phản hồi bị tính hai lần** (đã chạy lại)
  - Vị trí: `src/service.py:495-509` (`act`)
  - Nguyên nhân: `uneaten` xóa nhật ký nhưng không xóa phản hồi; lần sau ghi thêm. Thử một bữa: 2 phản hồi thành 4.
  - Cách sửa: gắn ngày cho phản hồi và không ghi trùng cùng người, ngày, bữa, món, hành động; `uneaten` xóa phản hồi `eaten` tương ứng.
  - Kiểm tra: ăn, bỏ, ăn lại thì số phản hồi bằng đúng một lần ăn.
  - Đã sửa 02/01/2027: phản hồi có cột `date`, cùng người, ngày, bữa, món, hành động chỉ tính một lần; bỏ đánh dấu đã ăn thì gỡ cả phản hồi lẫn phần đã học (`forget`). Ca mới: `test_undo_and_redo_eaten_counts_feedback_once`.

- [x] **K4. Băm mật khẩu khi đang giữ khóa chung** (đã chạy lại)
  - Vị trí: `src/service.py:194-198` (`register`), `app/main.py:36-45` (`_guard`)
  - Nguyên nhân: `hash_password` chạy trong `with self.lock`, cũng là khóa của CSDL. Lúc đó một lệnh đọc phải chờ khoảng 137 ms. `_guard` là hàm async nhưng đọc SQLite trực tiếp, nên khi chờ sẽ chặn cả máy chủ.
  - Cách sửa: băm trước khi lấy khóa; chạy phần kiểm tra phiên trong threadpool.
  - Kiểm tra: đọc người dùng trong lúc có đăng ký; thời gian chờ không còn tăng theo thời gian băm.
  - Đã sửa 02/01/2027: băm trước khi lấy khóa; `_guard` kiểm tra phiên trong threadpool. Ca mới: `test_hashing_does_not_hold_the_lock`.

- [x] **K5. Lúc quản trị viên lưu, chế độ ăn đã sửa tạm về bản gốc** (đã chạy lại)
  - Vị trí: `src/service.py:147-150` (`reload_catalog`), `src/diets.py:88` (`update_diet`)
  - Nguyên nhân: đưa từng chế độ ăn về gốc rồi mới áp bản sửa, không khóa. Yêu cầu chạy đúng lúc đó thấy quy tắc cũ.
  - Cách sửa: dựng bảng mới đầy đủ rồi mới thay từng mục đúng một lần, không đi qua bản gốc.
  - Kiểm tra: một luồng đọc liên tục trong lúc gọi `reload_catalog` 15 lần; chỉ thấy bản đã sửa.
  - Đã sửa 02/01/2027: mỗi chế độ ăn được thay đúng một lần. Ca mới: `test_reload_never_shows_original_diet`.

- [x] **K6. Tài liệu triển khai thiếu và khuyên chạy không mã hóa** (đọc tài liệu)
  - Vị trí: `docs/trien-khai.md:21-22`, `docs/trien-khai.md:37-38`
  - Nguyên nhân: bảo trỏ CSDL vào `/data` nhưng không nêu biến `THUC_DON_DB`, dễ mất dữ liệu khi khởi động lại. Hướng dẫn `--host 0.0.0.0` qua HTTP khiến mật khẩu đi trong mạng không được mã hóa.
  - Cách sửa: ghi rõ `THUC_DON_DB=/data/app.db`; khuyên dùng Cloudflare Tunnel (HTTPS) khi cho người khác thử.
  - Kiểm tra: làm đúng theo tài liệu với một thư mục ngoài, khởi động lại, tài khoản vẫn còn.
  - Đã sửa 02/01/2027: tài liệu ghi rõ `THUC_DON_DB=/data/app.db` và khuyên dùng Cloudflare Tunnel. Đã thử với thư mục ngoài: tắt, mở lại, tài khoản và thực đơn vẫn còn.

- [x] **K7. Quản trị nhập sai thì lỗi 500, và lưu được công thức 0 g** (đã chạy lại)
  - Vị trí: `app/main.py:402`, `app/main.py:424`, `app/main.py:440`, `src/admin.py:122-132` (`save_dish`), `src/service.py:652`
  - Nguyên nhân: nội dung gửi lên là `dict` không có khuôn. `lines: "abc"` gây 500. Món có mọi nguyên liệu 0 g vẫn lưu được, sau đó ghi "200 g phở bò" chia cho 0 và lỗi 500.
  - Cách sửa: khai báo khuôn Pydantic cho ba API; yêu cầu tổng gam mặc định lớn hơn 0; dịch thông báo lỗi sang tiếng Việt.
  - Kiểm tra: hai trường hợp trên trả 400 hoặc 422, món cũ không đổi.
  - Đã sửa 02/01/2027: khuôn Pydantic cho ba API; công thức phải có tổng gam lớn hơn 0; thông báo lỗi bằng tiếng Việt. Ca mới: `test_zero_gram_recipe_rejected`, `test_admin_edits_are_validated`.

- [x] **K8. `requirements.txt` không khóa phiên bản** (đọc code)
  - Vị trí: `requirements.txt`
  - Nguyên nhân: các gói chỉ có mức tối thiểu nên lần cài sau có thể ra phiên bản khác với bản đã kiểm thử.
  - Cách sửa: ghi lại phiên bản đang chạy tốt.
  - Kiểm tra: tạo venv mới, cài theo README, chạy hết kiểm thử.
  - Đính chính: bản đầu ghi kiểm thử cần `httpx` là sai; `TestApiAccess` gọi thẳng ứng dụng, không dùng gói này.
  - Đã sửa 02/01/2027: khóa đúng các phiên bản đang cài và đã chạy hết kiểm thử. Đã cài vào venv mới và chạy hết 121 ca, đều đạt.

- [x] **K9. Bảng sự kiện thiếu chỉ mục, phiên hết hạn không được dọn** (đã chạy lại)
  - Vị trí: `src/store.py:26`, `src/store.py:36-37`, `src/store.py:138-154` (`session_user`)
  - Nguyên nhân: đếm sự kiện theo người dùng phải quét cả bảng; phiên chỉ bị xóa khi chính mã đó được dùng lại.
  - Cách sửa: thêm chỉ mục `events(user_id, ts)`; xóa phiên quá hạn khi khởi động và khi đăng nhập.
  - Kiểm tra: `EXPLAIN QUERY PLAN` cho thấy dùng chỉ mục; đặt `seen=0`, đăng nhập lại, phiên cũ biến mất.
  - Đã sửa 02/01/2027: thêm chỉ mục `events_user_ts`; dọn phiên quá hạn khi khởi động và khi đăng nhập. Ca mới: `test_idle_sessions_are_cleaned`.

- [x] **K10. Chọn mô hình M1 mới bằng chính tập test** (đọc code)
  - Vị trí: `scripts/cap_nhat_mo_hinh.py:27-34`
  - Nguyên nhân: quyết định thay mô hình dựa trên điểm test. Dùng nhiều lần thì điểm test không còn khách quan. Số trong báo cáo hiện không bị ảnh hưởng vì lấy từ `m1_train_eval.py`, chọn tham số trên tập val. Mô hình kém hơn tới 0,005 vẫn được thay, nên có thể tụt dần.
  - Cách sửa: so hai mô hình trên val, cả hai chỉ học từ train; bản chọn xong mới học lại trên train + val.
  - Kiểm tra: script không đọc `test.jsonl` khi quyết định; chạy `--thu` vẫn in được hai kết quả.
  - Đã sửa 02/01/2027: so trên val, cả hai chỉ học từ train, kém hơn chút nào cũng giữ bản cũ; không đọc `test.jsonl`. Đã chạy `--thu`, in đủ hai kết quả.

- [x] **K11. Kết quả M3 có một chỉ số luôn trống** (đọc code)
  - Vị trí: `scripts/m3_eval.py:84`
  - Nguyên nhân: `milp_so_lan_noi_rang_buoc` gán cứng `None`, chưa từng được tính. Không có chỗ nào khác trong mã đọc khóa này.
  - Cách sửa: đếm số thực đơn MILP có `relaxed`, hoặc bỏ khóa.
  - Kiểm tra: chạy lại `m3_eval.py`; khóa có số nguyên, hoặc không còn.
  - Đã sửa 02/01/2027: đếm số thực đơn MILP có `relaxed`. Đã giải lại 200 hồ sơ: 0 lần nới; các tỉ lệ đạt trùng với kết quả đã lưu, nên chỉ điền khóa này vào `results/m3_planner.json`.

- [x] **K12. Mất mạng khi tải dữ liệu USDA thì hỏng file cũ** (đã chạy lại trên thư mục tạm)
  - Vị trí: `scripts/fetch_usda_supplement.py:28-36`
  - Nguyên nhân: mở file đích để ghi trước khi tải. Lỗi mạng thì chỉ còn dòng tiêu đề.
  - Cách sửa: tải đủ dữ liệu, ghi ra file tạm rồi mới đổi tên.
  - Kiểm tra: giả lập `urlopen` ném `OSError`, file cũ giữ nguyên từng byte.
  - Đã sửa 02/01/2027: tải đủ rồi mới ghi ra file tạm và đổi tên. Đã giả lập mất mạng: file cũ giữ nguyên từng byte.

## Thứ tự nên làm

1. N1, N4 cùng T3: độc lập, sửa gọn.
2. N3 rồi N2: cùng luồng lưu hồ sơ và lập thực đơn.
3. N5, rồi N6 cùng T1: phần lưu thực đơn phải chắc trước khi sửa T2, T9, T10.
4. T5 trước lần build Docker đầu tiên; T4 và T8 trước khi mở link cho người ngoài dùng.

## Phát hiện thêm khi dọn mã (02/01/2027)

- [x] **P1. Trang Đi chợ để mở lâu ghi đè đồ trong tủ.** Giao diện gửi cả danh sách, nên lượng vừa trừ ở máy khác quay lại như cũ.
  - Đã sửa 02/01/2027: giao diện gửi kèm bản đang hiện (`pantry_base`), máy chủ chỉ ghi dòng người dùng thật sự sửa. Ca mới: `test_stale_pantry_page_does_not_undo_deduction`.

- [x] **P2. Bỏ đánh dấu đã ăn không đưa món về danh sách bị chê.**
  - Đã sửa 02/01/2027: xóa phản hồi của bữa đó rồi học lại từ các phản hồi còn lại, thay cho phép trừ ngược (`forget`, `downdate` đã bỏ). Ca mới: `test_undo_restores_disliked_dish`.

- [x] **P3. Ngân sách tính đủ tiền cho bữa đã nấu bằng đồ trong tủ.** Cùng lượng đồ còn có thể được tính cho hai bữa.
  - Đã sửa 02/01/2027: bộ giải và số tiền hiển thị dùng chung một cách tính (`planner.to_buy`). Ca mới: `test_budget_ignores_food_taken_from_pantry`, `test_pantry_covers_each_gram_once`.

## Đã bỏ khỏi danh sách

- **Lộ tên tài khoản qua thời gian đăng nhập:** có chênh lệch 111 ms so với 5 ms, nhưng form đăng ký vốn báo tên đã có người dùng, nên không lộ thêm gì.
- **Thiếu CSP, mã phiên ở localStorage:** không tìm thấy chỗ chèn được mã độc. Đây là lớp bảo vệ thêm, không phải lỗi.
- **Docker chạy bằng quyền root:** khuyến nghị gia cố, không phải lỗi.
- **`service.py` dài, dòng JavaScript quá dài:** ý kiến về cách viết, không gây sai kết quả.
- **Kiểm thử chưa bắt được các lỗi trên:** đã gộp vào mục "Kiểm tra" của từng lỗi.
- **Chưa có chức năng xóa tài khoản:** tính năng mới, không phải lỗi.
