FROM python:3.11-slim-bullseye

WORKDIR /app

# ----------------------------
# Fix Debian network flakiness
# ----------------------------
RUN echo 'Acquire::Retries "5";' > /etc/apt/apt.conf.d/80-retries \
 && echo 'Acquire::ForceIPv4 "true";' > /etc/apt/apt.conf.d/99-force-ipv4

# ----------------------------
# System dependencies (robust)
# ----------------------------
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
    ca-certificates \
    curl \
    build-essential \
    poppler-utils \
    libleptonica-dev \
    tesseract-ocr \
    tesseract-ocr-eng \
    libgl1 \
    libglib2.0-0 \
    libmagic1 \
    file \
 && apt-get clean \
 && rm -rf /var/lib/apt/lists/*

# ----------------------------
# Python dependencies
# ----------------------------
COPY requirements.txt .

RUN pip install --no-cache-dir --upgrade pip \
 && pip install --no-cache-dir -r requirements.txt
# ----------------------------
# HuggingFace cache (writable in Docker)
# ----------------------------
ENV HF_HOME=/tmp/hf
ENV TRANSFORMERS_CACHE=/tmp/hf/transformers
ENV HF_HUB_DISABLE_TELEMETRY=1
ENV TOKENIZERS_PARALLELISM=false
RUN mkdir -p /tmp/hf/transformers

## ----------------------------
# NLTK (offline, CVE-safe)
# ----------------------------
ENV NLTK_DATA=/usr/local/nltk_data
ENV UNSTRUCTURED_DISABLE_NLTK_DOWNLOAD=1

RUN python - <<'EOF'
import nltk
nltk.download("punkt", download_dir="/usr/local/nltk_data")
nltk.download("punkt_tab", download_dir="/usr/local/nltk_data")
EOF


# ----------------------------
# spaCy model (offline)
# ----------------------------
RUN pip install --no-cache-dir \
 https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.7.1/en_core_web_sm-3.7.1-py3-none-any.whl \
 && pip cache purge

# ----------------------------
# App code
# ----------------------------
COPY . .

EXPOSE 8000
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
