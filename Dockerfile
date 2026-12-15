# syntax=docker/dockerfile:1
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# 先装依赖，利用构建层缓存
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt gunicorn

# 再复制应用代码
COPY app.py wsgi.py gunicorn.conf.py ./
COPY templates ./templates
COPY static ./static

EXPOSE 8000

# 健康检查：优先读取 $PORT，默认 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os,urllib.request,sys; p=os.environ.get('PORT','8000'); sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:'+p+'/healthz', timeout=4).status==200 else 1)"

CMD ["gunicorn", "-c", "gunicorn.conf.py", "wsgi:app"]
