#!/bin/bash

set -e

cd ~ || ex

sudo apt update
sudo apt remove -y mysql-server mysql-client
sudo apt install -y build-essential pkg-config libcups2-dev redis-server mariadb-client libmariadb-dev libffi-dev libssl-dev libjpeg-dev libcairo2-dev libpango1.0-dev cron wget

# Ubuntu 26.04's mariadb-client (11.8) requires SSL; the mariadb:10.6 service has none.
printf '[client]\nskip-ssl\n' > ~/.my.cnf

pip install frappe-bench
git clone "https://github.com/frappe/frappe" --branch "$FRAPPE_BRANCH" --depth 1
bench init --skip-assets --frappe-path ~/frappe --python "$(which python)" frappe-bench

mkdir ~/frappe-bench/sites/test_site

cp -r "${GITHUB_WORKSPACE}/.github/helpers/site_config_mariadb.json" ~/frappe-bench/sites/test_site/site_config.json

mariadb --host 127.0.0.1 --port 3306 -u root -proot -e "SET GLOBAL character_set_server = 'utf8mb4'"
mariadb --host 127.0.0.1 --port 3306 -u root -proot -e "SET GLOBAL collation_server = 'utf8mb4_unicode_ci'"

mariadb --host 127.0.0.1 --port 3306 -u root -proot -e "CREATE USER 'test_frappe'@'localhost' IDENTIFIED BY 'test_frappe'"
mariadb --host 127.0.0.1 --port 3306 -u root -proot -e "CREATE DATABASE test_frappe"
mariadb --host 127.0.0.1 --port 3306 -u root -proot -e "GRANT ALL PRIVILEGES ON \`test_frappe\`.* TO 'test_frappe'@'localhost'"

mariadb --host 127.0.0.1 --port 3306 -u root -proot -e "FLUSH PRIVILEGES"

install_whktml() {
    wget -O /tmp/wkhtmltox.tar.xz https://github.com/frappe/wkhtmltopdf/raw/master/wkhtmltox-0.12.3_linux-generic-amd64.tar.xz
    tar -xf /tmp/wkhtmltox.tar.xz -C /tmp
    sudo mv /tmp/wkhtmltox/bin/wkhtmltopdf /usr/local/bin/wkhtmltopdf
    sudo chmod o+x /usr/local/bin/wkhtmltopdf
}
install_whktml &

cd ~/frappe-bench || exit

sed -i 's/watch:/# watch:/g' Procfile
sed -i 's/schedule:/# schedule:/g' Procfile
sed -i 's/socketio:/# socketio:/g' Procfile
sed -i 's/redis_socketio:/# redis_socketio:/g' Procfile

# ERPNext links to Payment Gateway, which lives in payments
bench get-app payments --branch "$FRAPPE_BRANCH"
bench get-app erpnext --branch "$FRAPPE_BRANCH"
bench get-app telephony
bench get-app https://github.com/frappe/whatsapp --branch main
# get-app builds helpdesk's Studio portal with frappe's Studio toolchain,
# which --skip-assets left without its node_modules
(cd apps/frappe/studio/frontend && yarn install --frozen-lockfile)
bench get-app helpdesk "${GITHUB_WORKSPACE}"
bench setup requirements --dev


bench start &>> ~/frappe-bench/bench_start.log &
CI=Yes bench build --app frappe &
bench --site test_site reinstall --yes

bench --verbose --site test_site install-app payments
bench --verbose --site test_site install-app erpnext
bench --verbose --site test_site install-app telephony
bench --verbose --site test_site install-app whatsapp
bench --verbose --site test_site install-app helpdesk
