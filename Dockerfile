# Folosește o imagine de bază cu Python și PHP pre-instalate
FROM python:3.11-slim

# Instalare PHP și extensii necesare într-un singur layer
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    php \
    php-curl \
    php-json \
    && rm -rf /var/lib/apt/lists/* \
    && apt-get clean

# Setează directorul de lucru
WORKDIR /app

# Copiază requirements.txt mai întâi (pentru cache Docker)
COPY requirements.txt .

# Instalare dependințe Python
RUN pip install --no-cache-dir -r requirements.txt

# Copiază restul fișierelor
COPY . .

# Verifică că toate fișierele necesare există
RUN ls -la && \
    php --version && \
    python --version

# Pornește aplicația
CMD ["python", "main.py"]