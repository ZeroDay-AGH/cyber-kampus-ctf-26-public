FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py flag.txt ./
COPY templates templates
COPY challenges challenges
ENV NUM_QUESTIONS=7 TIME_LIMIT=3
RUN useradd -r app && chown -R root:root /app && chmod -R a+rX,go-w /app
USER app
EXPOSE 5000
# 1 worker: rounds are kept in process memory
CMD ["gunicorn", "-w", "1", "--threads", "64", "-b", "0.0.0.0:5000", "app:app"]
