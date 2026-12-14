#!/bin/sh
# Primeira subida: carrega sanções na hora e a PGFN em segundo plano (10 a 20 min).
cd /app
if [ ! -f /data/alerta.db ]; then
  python -c "import importar; importar.conectar('/data/alerta.db').close()"
  (cd /data && python /app/importar.py sancoes && python /app/importar.py pgfn) > /data/carga-inicial.log 2>&1 &
fi
exec uvicorn app:app --host 0.0.0.0 --port 8000 --workers 2 --proxy-headers --forwarded-allow-ips='*'
