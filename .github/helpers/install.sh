#!/bin/bash

set -eo pipefail

export PATH="$HOME/pilot/bin:$HOME/.local/bin:$PATH"
export UV_PYTHON="${UV_PYTHON:-3.14}"
printf '%s\n' "$HOME/pilot/bin" "$HOME/.local/bin" >> "$GITHUB_PATH"

curl -fsSL https://raw.githubusercontent.com/frappe/pilot/develop/install.sh | sh -s -- --ci

pilot new frappe-bench --frappe-branch "${FRAPPE_BRANCH:-develop}"
pilot -b frappe-bench set-bench-config python "3.14"
pilot -b frappe-bench set-bench-config admin_allow_site_to_pilot_communication false
pilot -b frappe-bench set-bench-config watch_apps_js false
pilot -b frappe-bench set-bench-config mariadb_existing true
pilot -b frappe-bench set-bench-config mariadb_host 127.0.0.1
pilot -b frappe-bench set-bench-config mariadb_port 3306
pilot -b frappe-bench set-bench-config mariadb_admin_user root
pilot -b frappe-bench set-bench-config mariadb_password root
pilot -b frappe-bench init --skip-frontend

# Ubuntu 26.04's mariadb-client (11.8) requires SSL; container MariaDB has none.
printf '[client]\nskip-ssl\n' > ~/.my.cnf
mariadb --host 127.0.0.1 --port 3306 -u root -proot -e "SET GLOBAL character_set_server = 'utf8mb4'; SET GLOBAL collation_server = 'utf8mb4_unicode_ci'; SET GLOBAL innodb_snapshot_isolation = OFF; SET GLOBAL innodb_flush_log_at_trx_commit = 0; SET GLOBAL sync_binlog = 0; SET GLOBAL innodb_buffer_pool_size = 536870912; SET GLOBAL table_open_cache = 4000; SET GLOBAL innodb_adaptive_hash_index = OFF; SET GLOBAL innodb_stats_on_metadata = OFF"

cd "$HOME/pilot/benches/frappe-bench" || exit 1

uv pip install --python env/bin/python -e "apps/frappe[test]"
pilot get-app https://github.com/frappe/erpnext --branch "${FRAPPE_BRANCH:-develop}" --skip-assets
pilot get-app https://github.com/frappe/telephony --skip-assets
pilot get-app https://github.com/frappe/whatsapp --branch develop --skip-assets
pilot get-app "$GITHUB_WORKSPACE" --branch "$GITHUB_SHA" --skip-assets

pilot -b frappe-bench start > "$RUNNER_TEMP/pilot.log" 2>&1 &
curl --fail --silent --show-error --retry 30 --retry-connrefused --retry-delay 1 \
  http://127.0.0.1:7000/api/v1/health

pilot new-site test_site --admin-password admin --apps frappe erpnext telephony whatsapp helpdesk --skip-assets
yarn --cwd apps/helpdesk install && yarn --cwd apps/helpdesk build
test -f sites/assets/assets.json || { mkdir -p sites/assets && echo '{}' > sites/assets/assets.json; }

jq '. + {root_login: "root", root_password: "root"}' \
  sites/common_site_config.json > "$RUNNER_TEMP/common_site_config.json"
mv "$RUNNER_TEMP/common_site_config.json" sites/common_site_config.json

jq '. + {allow_tests: true, host_name: "http://test_site:8000", throttle_user_limit: 100, auto_email_id: "test@example.com", mail_server: "smtp.example.com", mail_login: "test@example.com", mail_password: "test"}' \
  sites/test_site/site_config.json > "$RUNNER_TEMP/site_config.json"
mv "$RUNNER_TEMP/site_config.json" sites/test_site/site_config.json
