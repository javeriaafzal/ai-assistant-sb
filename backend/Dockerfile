FROM python:3.12-slim
WORKDIR /project/backend
COPY backend/requirements.lock.txt .
RUN pip install --no-cache-dir -r requirements.lock.txt
COPY backend .
COPY seed /project/seed
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
