# Playwright image: Chromium + matching deps preinstalled for playwright 1.48.
FROM mcr.microsoft.com/playwright/python:v1.48.0-jammy

WORKDIR /app

# Chromium and the web server must write only to /tmp (root fs is read-only).
ENV HOME=/tmp \
    XDG_CACHE_HOME=/tmp \
    PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chmod=a+rX app.py bot.py font.py flag.txt ./
COPY --chmod=a+rX static ./static

USER pwuser
EXPOSE 5000
CMD ["waitress-serve", "--host=0.0.0.0", "--port=5000", "--threads=8", "app:app"]
