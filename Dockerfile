<<<<<<< HEAD
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DISPLAY=:99

# System libraries for Tkinter, unixODBC (pyodbc) and the Xvfb virtual display
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3-tk \
    tk-dev \
    unixodbc \
    unixodbc-dev \
    gcc \
    g++ \
    xvfb \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install the Python dependencies from requirements.txt
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the source code, database scripts and unit tests
COPY . .

# Run the automated test suite by default
CMD ["pytest", "-v"]
=======
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DISPLAY=:99

# Cài thư viện hệ thống cho Tkinter, unixODBC (pyodbc) và màn hình ảo Xvfb
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3-tk \
    tk-dev \
    unixodbc \
    unixodbc-dev \
    gcc \
    g++ \
    xvfb \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Cài thư viện Python từ requirements.txt
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy toàn bộ mã nguồn, database và unit test
COPY . .

# Chạy bộ test tự động mặc định
CMD ["pytest", "-v"]
>>>>>>> 1e3c33c091105b2dd737170cd3ab60be9d4db0ed
