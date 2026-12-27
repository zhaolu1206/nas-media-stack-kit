FROM python:3.12-slim

WORKDIR /app

COPY bot.py /app/bot.py

# 纯标准库实现，无需 pip 安装任何第三方依赖
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# 以非 root 用户运行提升安全性
RUN useradd --create-home --uid 10001 botuser && chown -R botuser:botuser /app
USER botuser

CMD ["python3", "-u", "/app/bot.py"]
