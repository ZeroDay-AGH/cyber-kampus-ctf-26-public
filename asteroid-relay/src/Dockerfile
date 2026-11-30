FROM python:3.13-slim

WORKDIR /app
COPY --chmod=a+rX app.py flag.txt ./

RUN useradd --system --uid 10001 --no-create-home challenge
USER challenge

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8080
EXPOSE 8080
CMD ["python3", "-u", "app.py"]
