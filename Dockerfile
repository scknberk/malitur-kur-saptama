FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates tzdata \
    && rm -rf /var/lib/apt/lists/*

ENV TZ=Europe/Istanbul
ENV KUR_SAPTAMA_WEB=1
ENV PYTHONUNBUFFERED=1
ENV PORT=8765

COPY requirements-web.txt .
RUN pip install --no-cache-dir -r requirements-web.txt

COPY main.py ./
COPY kur_saptama ./kur_saptama

EXPOSE 8765

CMD ["python", "main.py", "--web", "--host", "0.0.0.0", "--no-browser"]
