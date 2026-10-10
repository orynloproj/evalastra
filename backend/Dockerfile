FROM python:3.12-slim

WORKDIR /app

RUN apt-get update \
  && apt-get install -y --no-install-recommends gcc libpq-dev \
  && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml /app/pyproject.toml
COPY app /app/app
COPY alembic /app/alembic
COPY alembic.ini /app/alembic.ini

RUN pip install --no-cache-dir --upgrade pip \
    --trusted-host pypi.org \
    --trusted-host files.pythonhosted.org \
  && pip install --no-cache-dir \
    --trusted-host pypi.org \
    --trusted-host files.pythonhosted.org \
    .

COPY entrypoint.sh worker-entrypoint.sh /app/
RUN chmod +x /app/entrypoint.sh /app/worker-entrypoint.sh

EXPOSE 8000

CMD ["/app/entrypoint.sh"]
