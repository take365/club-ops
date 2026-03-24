FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY src /app/src
COPY docker/demo-entrypoint.sh /app/docker/demo-entrypoint.sh

RUN cp /app/src/db.sqlite3 /app/src/db.seed.sqlite3 \
    && chmod +x /app/docker/demo-entrypoint.sh

EXPOSE 8000

ENTRYPOINT ["/app/docker/demo-entrypoint.sh"]
CMD ["python", "src/manage.py", "runserver", "0.0.0.0:8000"]
