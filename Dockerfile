FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY core/ ./core/
COPY storage/ ./storage/
COPY frontend/ ./frontend/
RUN useradd --create-home parcel && mkdir /data && chown parcel /data
USER parcel
CMD ["python","-m","uvicorn","core.main:app","--host","0.0.0.0","--port","8006","--no-access-log"]
