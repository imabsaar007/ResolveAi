FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.txt constraints.txt .
RUN pip install --no-cache-dir -r requirements.txt -c constraints.txt && useradd --create-home --uid 10001 resolveai
COPY app app
COPY alembic.ini .
COPY migrations migrations
COPY entrypoint.sh .
RUN chmod +x entrypoint.sh && chown -R resolveai:resolveai /app
USER resolveai
EXPOSE 8000
ENTRYPOINT ["./entrypoint.sh"]
