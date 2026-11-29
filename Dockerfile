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
