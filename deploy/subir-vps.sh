#!/bin/sh
# Atualiza o código, reconstrói e sobe o CNPJ Vigia na VPS. Rode como root de dentro do repositório.
set -e
cd "$(dirname "$0")/.."
git pull --ff-only
docker compose -p cnpjvigia -f deploy/docker-compose.vps.yml up -d --build
cat > /etc/cron.d/cnpjvigia <<'CRON'
# CNPJ Vigia: sanções todo dia, PGFN toda segunda (só baixa se houver trimestre novo)
10 6 * * * root docker exec cnpjvigia sh -c "cd /data && python /app/importar.py sancoes" >> /var/log/cnpjvigia-sancoes.log 2>&1
20 3 * * 1 root docker exec cnpjvigia sh -c "cd /data && python /app/importar.py pgfn" >> /var/log/cnpjvigia-pgfn.log 2>&1
CRON
chmod 644 /etc/cron.d/cnpjvigia
echo "CNPJ Vigia no ar. Carga inicial da PGFN: docker exec cnpjvigia tail -f /data/carga-inicial.log"
