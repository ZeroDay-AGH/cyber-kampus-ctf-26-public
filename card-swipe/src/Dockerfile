FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py flag.txt ./
COPY static ./static
RUN useradd -r ctf
USER ctf
EXPOSE 5000
CMD ["gunicorn", "--preload", "-w", "4", "--threads", "8", "-b", "0.0.0.0:5000", "app:app"]
