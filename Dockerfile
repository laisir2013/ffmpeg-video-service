FROM python:3.11-slim

# 安裝 FFmpeg
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# 設置工作目錄
WORKDIR /app

# 複製依賴文件
COPY requirements.txt .

# 安裝 Python 依賴
RUN pip install --no-cache-dir -r requirements.txt

# 複製應用代碼
COPY app.py .

# 設置環境變數
ENV PORT=8080

# 暴露端口
EXPOSE 8080

# 啟動應用
CMD ["python", "app.py"]
