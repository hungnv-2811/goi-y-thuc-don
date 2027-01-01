# Triển khai lên Hugging Face Spaces (SDK Docker, cổng 7860) hoặc Render
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# Mô hình CRF (M1) tự huấn luyện từ data/nlp khi khởi động lần đầu (khoảng 10 giây)
ENV PORT=7860
# Ứng dụng đứng sau 1 proxy của nơi triển khai; chạy thẳng ra ngoài không qua proxy thì đặt 0 (xem docs/trien-khai.md)
ENV THUC_DON_PROXY_HOPS=1
EXPOSE 7860
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
