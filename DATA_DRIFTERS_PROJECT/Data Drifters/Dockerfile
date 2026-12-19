FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/opt/huggingface

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl libcairo2 libpango-1.0-0 libpangoft2-1.0-0 \
    libgdk-pixbuf-2.0-0 libffi-dev shared-mime-info \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt requirements-semantic.txt ./
ARG INSTALL_SEMANTIC=true
RUN pip install --upgrade pip && pip install -r requirements.txt \
    && if [ "$INSTALL_SEMANTIC" = "true" ]; then pip install -r requirements-semantic.txt; fi

COPY . .
RUN mkdir -p /app/data/uploads /app/data/cache /app/data/archive /opt/huggingface \
    && useradd --create-home --uid 10001 lawlens \
    && chown -R lawlens:lawlens /app /opt/huggingface
USER lawlens

EXPOSE 5001
CMD ["gunicorn", "--bind", "0.0.0.0:5001", "--workers", "1", "--threads", "8", "--timeout", "300", "app:app"]
