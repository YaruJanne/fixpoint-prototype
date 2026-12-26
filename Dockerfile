FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FIXPOINT_HOST=0.0.0.0 \
    PORT=8000

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Pre-generate clip bundles, QR SVGs, SHA-256 manifest, and baseline manuals
RUN python media/generate_media.py

EXPOSE 8000

# --demo pre-triggers WS-01 Fault E-217 so evaluators see an active scenario right away
CMD ["python", "run_fixpoint.py", "--demo"]
