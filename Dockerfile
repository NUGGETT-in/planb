FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
COPY rates.yaml .
RUN python -m pip install --no-cache-dir --upgrade pip==26.2.1 \
    && python -m pip install --no-cache-dir -r requirements.txt \
    && useradd --uid 10001 --create-home planb
COPY app/ app/
COPY templates/ templates/
COPY extension/ extension/
COPY rulepacks/ rulepacks/
COPY rulesets/ rulesets/
COPY scripts/ scripts/
COPY supabase/migrations/ supabase/migrations/
RUN mkdir -p /var/lib/planb && chown -R planb:planb /var/lib/planb
USER planb
ENV PLANB_STORAGE_DIR=/var/lib/planb
EXPOSE 8321
HEALTHCHECK --interval=30s --timeout=20s --start-period=30s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8321/readyz', timeout=18)"
CMD ["python", "-m", "uvicorn", "app.server:app", "--host", "0.0.0.0", "--port", "8321", "--proxy-headers", "--forwarded-allow-ips", "*", "--no-access-log"]
