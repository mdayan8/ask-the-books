# For Hugging Face Spaces (Docker SDK) and any container host. The app is a single
# Python process that serves the UI and the JSON API on one port.
FROM python:3.11-slim

RUN useradd -m -u 1000 user
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# everything else: src, web, tests, README, and data/karbon.xlsx when present
COPY . .

# build the warehouse at image build time so the first request is fast.
# the workbook is the company's own export: put it at data/karbon.xlsx first
RUN python src/etl.py

USER user
EXPOSE 7860
CMD ["python", "src/server.py", "--host", "0.0.0.0", "--port", "7860"]
