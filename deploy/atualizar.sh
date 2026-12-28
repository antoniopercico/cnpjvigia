#!/bin/sh
# Roda a cada 10 min pelo cron. Se a branch main tiver novidade, publica e confere o site.
# Se o site não responder depois da troca, volta para a imagem anterior.
cd "$(dirname "$0")/.." || exit 1
exec 9>/var/lock/cnpjvigia-atualizar.lock
flock -n 9 || exit 0
git fetch -q origin main || exit 1
[ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] && exit 0

echo "$(date '+%F %T') publicando $(git rev-parse --short origin/main)"
docker tag cnpjvigia:latest cnpjvigia:anterior
sh deploy/subir-vps.sh 2>&1 | sed 's/token=.*/token=oculto/' | tail -8

responde() {
  for _ in 1 2 3 4 5 6 7 8 9 10; do
    sleep 3
    docker exec cnpjvigia python -c "import urllib.request as u;[u.urlopen('http://127.0.0.1:8000'+p,timeout=5) for p in ('/','/noticias')]" 2>/dev/null && return 0
  done
  return 1
}
if responde; then
  echo "$(date '+%F %T') ok"
else
  echo "$(date '+%F %T') FALHOU: voltando para a versão anterior"
  docker tag cnpjvigia:anterior cnpjvigia:latest
  docker compose -p cnpjvigia -f deploy/docker-compose.vps.yml up -d --no-build --force-recreate
  responde && echo "$(date '+%F %T') versão anterior no ar"
fi
