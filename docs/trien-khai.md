# Triển khai ứng dụng

Ứng dụng là một tiến trình FastAPI phục vụ cả API lẫn giao diện, chạy trên CPU, cần khoảng 300 MB RAM.
Repo có sẵn `Dockerfile` (cổng mặc định 7860, đổi bằng biến môi trường `PORT`).

## Hugging Face Spaces (miễn phí)

1. Tạo Space mới, chọn **SDK: Docker**, để công khai nếu cần link demo.
2. Đẩy mã nguồn lên repo của Space (hoặc liên kết với repo GitHub). Ở đầu file `README.md` của Space thêm:

   ```yaml
   ---
   title: Goi y thuc don
   sdk: docker
   app_port: 7860
   ---
   ```

3. Space tự build từ `Dockerfile`. Lần khởi động đầu, mô hình CRF tự huấn luyện (khoảng 10 giây).

Lưu ý: ổ đĩa của Space miễn phí không bền; `data/app.db` (hồ sơ, sở thích, nhật ký) mất khi Space khởi động lại.
Muốn giữ dữ liệu thì bật Persistent Storage và đặt biến môi trường `THUC_DON_DB=/data/app.db` (Settings → Variables).
Thư mục trong biến này phải có sẵn; không đặt biến thì ứng dụng vẫn ghi vào `data/app.db` và mất dữ liệu như trên.

## Render

1. New → Web Service → kết nối repo GitHub, chọn **Docker**.
2. Render tự đặt biến `PORT`; Dockerfile đã đọc biến này.
3. Muốn giữ dữ liệu thì gắn Disk, ví dụ ở `/data`, rồi đặt `THUC_DON_DB=/data/app.db`.
4. Gói miễn phí ngủ sau 15 phút không dùng; lần mở đầu sau đó mất khoảng 30–60 giây.

## Địa chỉ người dùng sau proxy

Ứng dụng tạm khóa đăng nhập theo địa chỉ khi gõ sai mật khẩu nhiều lần. Sau proxy của Hugging Face hoặc Render, địa chỉ thật
nằm trong header `X-Forwarded-For`; biến `THUC_DON_PROXY_HOPS` cho biết có bao nhiêu proxy đứng trước ứng dụng (Dockerfile
đặt sẵn 1; 0 là không đọc header này, dùng khi mở cổng thẳng ra ngoài).

Nên thử một lần sau khi triển khai: ở máy A gõ sai mật khẩu của một tài khoản thử 5 lần, rồi đăng nhập đúng tài khoản đó ở
máy B dùng mạng khác (ví dụ 4G). Máy B cũng bị chặn thì số proxy nhiều hơn: tăng biến này lên 1 rồi thử lại.

## Chạy trên máy cá nhân

```bash
pip install -r requirements.txt
uvicorn app.main:app --port 8000
```

Mở http://localhost:8000. Muốn cho người khác dùng thử (khảo sát người dùng), để nguyên lệnh trên và mở thêm Cloudflare
Tunnel ở cửa sổ khác, rồi gửi địa chỉ `https://….trycloudflare.com` mà lệnh in ra:

```bash
cloudflared tunnel --url http://localhost:8000
```

Không nên chạy với `--host 0.0.0.0` rồi gửi địa chỉ IP: kết nối HTTP không mã hóa, người cùng mạng có thể đọc được mật khẩu.
