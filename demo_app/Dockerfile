FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1
WORKDIR /srv/demo
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY main.py .
RUN useradd --uid 10002 demo
USER demo
EXPOSE 8100
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8100"]
