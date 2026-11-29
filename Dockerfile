FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /srv/alathub
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN python -m pip install --upgrade pip && python -m pip install -r requirements.txt
COPY . .
RUN useradd --system --uid 10001 --create-home alathub && mkdir -p /srv/alathub/instance/private_uploads && chown -R alathub:alathub /srv/alathub
USER alathub
EXPOSE 8000
CMD ["gunicorn", "wsgi:app", "--workers", "2", "--threads", "4", "--timeout", "120", "--bind", "0.0.0.0:8000"]
