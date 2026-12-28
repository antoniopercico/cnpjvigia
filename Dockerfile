FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py portal.py importar.py entrypoint.sh ./
COPY site ./site
COPY templates ./templates
COPY conteudo ./conteudo
ENV ALERTA_DB=/data/alerta.db ALERTA_SITE=/app/site/index.html
VOLUME /data
EXPOSE 8000
CMD ["sh", "entrypoint.sh"]
