FROM python:3.13-slim
WORKDIR /app
COPY server.py index.html style.css app.js ./
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TRACKER_DB=/data/tracker.sqlite3
EXPOSE 8080
CMD ["python", "server.py"]
