# Self-service registration panel (/register). Build context: src/ (needs scripts/ and flag.txt).
FROM python:3.15.2-alpine3.24
RUN adduser -D -H -u 10001 crewreg
WORKDIR /app
COPY --chmod=a+rX scripts/skeldctl.py /app/scripts/skeldctl.py
COPY --chmod=a+rX scripts/avatars /app/scripts/avatars
COPY --chmod=a+r flag.txt /app/flag.txt
COPY --chmod=a+r crewreg/app.py /app/app.py
USER crewreg
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
EXPOSE 8080
CMD ["python3", "/app/app.py"]
