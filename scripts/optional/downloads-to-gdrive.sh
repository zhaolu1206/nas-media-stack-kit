#!/usr/bin/env bash
set -euo pipefail

# ==============================================================================
# 可选脚本：仅用于云端 VPS / 小盘主机将下载好的媒体搬运到 Google Drive
# Home NAS 本地大硬盘用户无需启用此脚本！
#
# 特性：
#   - flock 防重入锁
#   - --min-age 20m 给 Bazarr 留出充分的简体中文字幕下载窗口
#   - 针对 Google Drive 优化的分片与限流参数
#   - 可选 Cloudflare WARP SOCKS5 代理（127.0.0.1:40000）+ 真实 warp=on 探测与自动回退
#   - 45 分钟 HTTP 429 冷却保护
#   - qBittorrent v5.3.1 Cookie 鉴权检测示例（登录成功返回 HTTP 204 空响应体）
# ==============================================================================

BASE_DIR="${BASE_DIR:-/opt/media-stack}"
[[ -f "${BASE_DIR}/.env" ]] && { set -a; source "${BASE_DIR}/.env"; set +a; }

DATA_ROOT="${DATA_ROOT:-${BASE_DIR}/data}"
RCLONE_REMOTE="${RCLONE_REMOTE:-gdrive:Media}"
MIN_AGE="${RCLONE_MIN_AGE:-20m}"
USE_WARP="${USE_WARP:-0}"
WARP_SOCKS5="${WARP_SOCKS5:-127.0.0.1:40000}"

LOCK_FILE="/tmp/downloads-to-gdrive.lock"
COOLDOWN_FILE="/tmp/rclone-429.cooldown"
COOLDOWN_SECS=$((45 * 60))
LOG_FILE="${BASE_DIR}/logs/rclone-upload.log"
mkdir -p "$(dirname "${LOG_FILE}")"

log() {
  echo "[$(date -Iseconds)] $*" | tee -a "${LOG_FILE}"
}

# 1. flock 防重入
exec 9>"${LOCK_FILE}"
if ! flock -n 9; then
  log "已有上传任务在运行，跳过。"
  exit 0
fi

# 2. 429 冷却窗口检查（45 分钟）
if [[ -f "${COOLDOWN_FILE}" ]]; then
  until_ts="$(cat "${COOLDOWN_FILE}" 2>/dev/null || echo 0)"
  now_ts="$(date +%s)"
  if [[ "${now_ts}" -lt "${until_ts}" ]]; then
    log "处于 429 冷却期内（至 $(date -d "@${until_ts}" -Iseconds 2>/dev/null || echo "${until_ts}")），跳过本次上传。"
    exit 0
  fi
  rm -f "${COOLDOWN_FILE}"
fi

# 3. 可选 Cloudflare WARP SOCKS5 代理探测与自动回退
if [[ "${USE_WARP}" == "1" ]]; then
  if curl -fsS --max-time 6 --socks5-hostname "${WARP_SOCKS5}" "https://www.cloudflare.com/cdn-cgi/trace" 2>/dev/null | grep -q "warp=on"; then
    export ALL_PROXY="socks5h://${WARP_SOCKS5}"
    export HTTPS_PROXY="socks5h://${WARP_SOCKS5}"
    log "WARP 健康检查通过 (warp=on)，经由 ${WARP_SOCKS5} 上传。"
  else
    unset ALL_PROXY HTTPS_PROXY || true
    log "WARN: WARP 不可用或未返回 warp=on，自动回退为直连模式。"
  fi
fi

# 4. 可选：qBittorrent v5.3.1 Cookie 鉴权连通性检查（需要 QB_USER / QB_PASS）
check_qb_cookie_auth() {
  local qb_url="http://${WEBUI_BIND_ADDR:-127.0.0.1}:${QB_WEBUI_PORT:-8085}"
  local cookie_jar
  cookie_jar="$(mktemp)"
  local code
  code="$(curl -s -o /dev/null -w "%{http_code}" -c "${cookie_jar}" \
    --data-urlencode "username=${QB_USER:-admin}" \
    --data-urlencode "password=${QB_PASS:-}" \
    "${qb_url}/api/v2/auth/login" || echo "000")"
  rm -f "${cookie_jar}"
  # qBittorrent v5.3.1 登录成功返回 HTTP 204（空响应体）
  if [[ "${code}" == "204" || "${code}" == "200" ]]; then
    log "qBittorrent API Cookie 鉴权通过 (HTTP ${code})。"
  else
    log "WARN: qBittorrent API 登录返回 HTTP ${code}（请检查凭据与 WebUI\\ServerDomains）。"
  fi
}

if [[ -n "${QB_PASS:-}" && "${QB_PASS}" != "<QB_PASSWORD>" ]]; then
  check_qb_cookie_auth
fi

# 5. rclone 搬运参数（排除未完成文件，保护 Google Drive API 配额）
COMMON_FLAGS=(
  "--min-age" "${MIN_AGE}"
  "--exclude" "*.!qB"
  "--exclude" "*.part"
  "--exclude" "*.tmp"
  "--delete-empty-src-dirs"
  "--drive-chunk-size" "512M"
  "--drive-pacer-min-sleep" "1s"
  "--tpslimit" "1"
  "--tpslimit-burst" "1"
  "--bwlimit" "20M"
  "--transfers" "1"
  "--checkers" "2"
  "--log-file" "${LOG_FILE}"
  "--log-level" "INFO"
)

EXTRA_ARGS=()
if [[ "${1:-}" == "--dry-run" ]]; then
  EXTRA_ARGS+=("--dry-run" "-v")
fi

run_move() {
  local src="$1"
  local dst="$2"
  [[ -d "${src}" ]] || return 0
  log "开始搬运: ${src} -> ${dst}"
  local start_lines
  start_lines="$(wc -l < "${LOG_FILE}" 2>/dev/null || echo 0)"
  if ! rclone move "${src}" "${dst}" "${COMMON_FLAGS[@]}" "${EXTRA_ARGS[@]}"; then
    log "WARN: rclone move 返回非零退出码。"
  fi
  if tail -n +"$((start_lines + 1))" "${LOG_FILE}" 2>/dev/null | grep -qiE "429|rateLimitExceeded|userRateLimitExceeded"; then
    local next_ts="$(( $(date +%s) + COOLDOWN_SECS ))"
    echo "${next_ts}" > "${COOLDOWN_FILE}"
    log "检测到 Google Drive 429 限流，已进入 45 分钟冷却保护。"
  fi
}

run_move "${DATA_ROOT}/media/movies" "${RCLONE_REMOTE}/Movies"
run_move "${DATA_ROOT}/media/tv" "${RCLONE_REMOTE}/TV"
log "上传任务结束。"
