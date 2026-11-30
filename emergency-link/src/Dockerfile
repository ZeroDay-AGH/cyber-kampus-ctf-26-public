FROM python:3.12-slim

WORKDIR /app

# PyYAML builds the static site, Flask serves it and the API.
COPY requirements.txt requirements-app.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-app.txt

COPY --chmod=a+rX . .
RUN python build.py \
    && useradd --system --uid 10001 --no-create-home crewmate

USER crewmate
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8000 DB_PATH=/tmp/app.db
EXPOSE 8000
CMD ["python", "app.py"]
