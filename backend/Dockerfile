FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt requirements-azure.txt ./
ARG INSTALL_AZURE=false
RUN pip install --no-cache-dir -r requirements.txt && if [ "$INSTALL_AZURE" = "true" ]; then pip install --no-cache-dir -r requirements-azure.txt; fi
COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./
RUN useradd --uid 10001 --create-home aea && mkdir -p /app/data && chown -R aea /app
USER aea
EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request;urllib.request.urlopen('http://localhost:8000/health')"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
