#!/usr/bin/env bash
set -euo pipefail

if [[ -f ".env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source ".env"
  set +a
fi

DATA_ROOT="${DATA_ROOT:-./data}"
BIND="${WEBUI_BIND_ADDR:-127.0.0.1}"
[[ "${BIND}" == "0.0.0.0" ]] && BIND="127.0.0.1"

echo "=== 1. 容器状态 ==="
docker compose ps || true

echo
echo "=== 2. 磁盘空间 ==="
df -h "${DATA_ROOT}" 2>/dev/null || df -h .

echo
echo "=== 3. 硬链接能力验证 ==="
test_src="${DATA_ROOT}/torrents/.hl_test_$$"
test_dst="${DATA_ROOT}/media/.hl_test_$$"
if mkdir -p "${DATA_ROOT}/torrents" "${DATA_ROOT}/media" && touch "${test_src}" && ln "${test_src}" "${test_dst}" 2>/dev/null; then
  inode_src="$(stat -c %i "${test_src}" 2>/dev/null || stat -f %i "${test_src}")"
  inode_dst="$(stat -c %i "${test_dst}" 2>/dev/null || stat -f %i "${test_dst}")"
  rm -f "${test_src}" "${test_dst}"
  if [[ "${inode_src}" == "${inode_dst}" ]]; then
    echo "[OK] 硬链接测试通过 (inode=${inode_src})"
  else
    echo "[WARN] inode 不一致"
  fi
else
  rm -f "${test_src}" "${test_dst}" 2>/dev/null || true
  echo "[WARN] 无法创建硬链接，请确认 torrents 与 media 处于同一文件系统与挂载卷。"
fi

echo
echo "=== 4. 本机端口可达性 ==="
check_http() {
  local name="$1"
  local url="$2"
  local code
  code="$(curl -s -o /dev/null -w "%{http_code}" --max-time 3 "${url}" || echo "000")"
  printf "  %-14s %s -> HTTP %s\n" "${name}" "${url}" "${code}"
}

check_http "Jellyfin"    "http://${BIND}:${JELLYFIN_PORT:-8096}/System/Info/Public"
check_http "qBittorrent" "http://${BIND}:${QB_WEBUI_PORT:-8085}"
check_http "Prowlarr"    "http://${BIND}:${PROWLARR_PORT:-9696}"
check_http "Radarr"      "http://${BIND}:${RADARR_PORT:-7878}"
check_http "Sonarr"      "http://${BIND}:${SONARR_PORT:-8989}"
check_http "Bazarr"      "http://${BIND}:${BAZARR_PORT:-6767}"
