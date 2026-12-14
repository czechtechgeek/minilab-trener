# Build context is this addon/ directory, not the repo root.
# Sources arrive via packaging/sync_addon.sh - never COPY ../app.
FROM python:3.12-alpine

WORKDIR /app

COPY src/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY src/ /app/
COPY run.sh /run.sh
RUN chmod a+x /run.sh

EXPOSE 8100
CMD [ "/run.sh" ]
