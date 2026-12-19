# Dallas Contract Map fulfillment service (fulfillment/server.py). Python stdlib + Chromium for PDF rendering.
FROM mcr.microsoft.com/playwright/python:v1.49.0-noble
WORKDIR /app
COPY scripts/ scripts/
COPY examples/contract-map-sample/ examples/contract-map-sample/
COPY fulfillment/ fulfillment/
ENV PYTHONUNBUFFERED=1 DATA_DIR=/data SETTINGS_FILE=/app/fulfillment/service-settings.md MODE=test SEND_ENABLED=false PORT=8080
EXPOSE 8080
CMD ["python3", "fulfillment/server.py"]
