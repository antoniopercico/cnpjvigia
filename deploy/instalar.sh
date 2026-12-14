#!/usr/bin/env bash
# Instala o CNPJ Vigia numa VPS Ubuntu/Debian. Rode como root, de dentro da pasta do projeto.
set -euo pipefail
apt-get update -y && apt-get install -y python3-venv debian-keyring debian-archive-keyring apt-transport-https curl
id alerta >/dev/null 2>&1 || useradd -r -m -d /opt/alerta-cnpj alerta
mkdir -p /opt/alerta-cnpj/logs && cp -r app.py importar.py requirements.txt site /opt/alerta-cnpj/
python3 -m venv /opt/alerta-cnpj/venv && /opt/alerta-cnpj/venv/bin/pip install -q -r /opt/alerta-cnpj/requirements.txt
chown -R alerta:alerta /opt/alerta-cnpj
cd /opt/alerta-cnpj
sudo -u alerta venv/bin/python importar.py sancoes
sudo -u alerta venv/bin/python importar.py pgfn          # primeira carga: 10 a 20 minutos
cp "$OLDPWD/deploy/alerta-cnpj.service" /etc/systemd/system/ && systemctl daemon-reload && systemctl enable --now alerta-cnpj
crontab -u alerta "$OLDPWD/deploy/crontab"
# HTTPS com Caddy
if ! command -v caddy >/dev/null; then
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' > /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -y && apt-get install -y caddy
fi
cp "$OLDPWD/deploy/Caddyfile" /etc/caddy/Caddyfile && systemctl reload caddy
echo "Pronto. Teste: curl -s https://SEU_DOMINIO/api/consulta/19131243000197 | head -c 300"
