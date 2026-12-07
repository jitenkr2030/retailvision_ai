# RetailVision AI — Dockerfile (cloud platform)
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DJANGO_SETTINGS_MODULE=config.settings

# System dependencies for OpenCV + psycopg2
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    libpq-dev \
    gcc \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt gunicorn whitenoise

COPY . .

RUN python manage.py collectstatic --noinput 2>/dev/null || true

EXPOSE 3000

# Default command — override with docker-compose for migrations / seed
CMD ["gunicorn", "--bind", "0.0.0.0:3000", "--workers", "3", "config.wsgi:application"]
