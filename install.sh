#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${SCRIPT_DIR}"

info()  { printf "\033[1;34m[INFO]\033[0m %s\n" "$1"; }
ok()    { printf "\033[1;32m[OK]\033[0m %s\n" "$1"; }
warn()  { printf "\033[1;33m[WARN]\033[0m %s\n" "$1"; }
error() { printf "\033[1;31m[ERROR]\033[0m %s\n" "$1" >&2; }

echo "========================================================"
echo "  nas-media-stack-kit 一键交互式安装向导 (Home NAS)"
echo "========================================================"
echo

# 1. 前置依赖检查
if ! command -v docker >/dev/null 2>&1; then
  error "未检测到 docker。请先安装 Docker Engine / Container Manager 后重试："
  error "  Linux: curl -fsSL https://get.docker.com | sh"
  exit 1
fi

COMPOSE_CMD=()
if docker compose version >/dev/null 2>&1; then
  COMPOSE_CMD=(docker compose)
elif command -v docker-compose >/dev/null 2>&1; then
  COMPOSE_CMD=(docker-compose)
else
  error "未检测到 docker compose（v2 插件或 docker-compose v1）。"
  error "请安装 docker-compose-plugin 后重试。"
  exit 1
fi

if ! docker info >/dev/null 2>&1; then
  error "当前用户无法连接 Docker Daemon（权限不足或服务未启动）。"
  error "请尝试使用 sudo 运行本脚本，或执行: sudo usermod -aG docker \$USER 后重新登录。"
  exit 1
fi

ok "依赖检查通过：$(docker --version | head -n1) | ${COMPOSE_CMD[*]}"
echo

# 2. 选择网络模式（单脚本双模式）
echo "请选择你的网络与交互模式："
echo "  [1] 国内直连模式（无翻墙 / 不启用 TG Bot，改用 WebUI + LunaSea 手机 App）"
echo "  [2] 海外 / 翻墙代理模式（启用 TG Bot，支持发片名自动点片与按季选择）"
read -rp "输入编号 [默认 1]: " NET_MODE
NET_MODE="${NET_MODE:-1}"

COMPOSE_PROFILES=""
HTTP_PROXY_VAL=""
HTTPS_PROXY_VAL=""
NO_PROXY_VAL="localhost,127.0.0.1,jellyfin,qbittorrent,prowlarr,radarr,sonarr,bazarr,tg-media-bot"
TG_BOT_TOKEN="<BOT_TOKEN>"
TG_ALLOWED_USER_IDS="<USER_ID>"
TMDB_API_KEY=""
START_BOT=0

if [[ "${NET_MODE}" == "2" ]]; then
  MODE_NAME="海外 / 翻墙代理模式（启用 TG Bot）"
  COMPOSE_PROFILES="tgbot"
  START_BOT=1
  echo
  info "已选择：${MODE_NAME}"
  read -rsp "   Telegram Bot Token (输入不回显，可留空稍后编辑 .env): " INPUT_TOKEN
  echo
  [[ -n "${INPUT_TOKEN}" ]] && TG_BOT_TOKEN="${INPUT_TOKEN}"

  read -rp "   允许使用的 Telegram 数字 ID（多个用逗号分隔）[默认 <USER_ID>]: " INPUT_IDS
  [[ -n "${INPUT_IDS}" ]] && TG_ALLOWED_USER_IDS="${INPUT_IDS}"

  read -rsp "   可选 TMDB API Key (留空则默认走零 Key Wikidata 兜底): " INPUT_TMDB
  echo
  [[ -n "${INPUT_TMDB}" ]] && TMDB_API_KEY="${INPUT_TMDB}"

  read -rp "   可选出站 HTTP/HTTPS 代理地址（如 http://127.0.0.1:7890，直连留空）: " INPUT_PROXY
  if [[ -n "${INPUT_PROXY}" ]]; then
    HTTP_PROXY_VAL="${INPUT_PROXY}"
    HTTPS_PROXY_VAL="${INPUT_PROXY}"
  fi
else
  MODE_NAME="国内直连模式（不启用 TG Bot）"
  COMPOSE_PROFILES=""
  START_BOT=0
  echo
  info "已选择：${MODE_NAME}（tg-media-bot 将通过 Compose profiles 自动跳过）"
  read -rp "   可选：如需为容器配置出站 HTTP(S) 代理请输入地址（如 http://127.0.0.1:7890，留空跳过）: " INPUT_PROXY
  if [[ -n "${INPUT_PROXY}" ]]; then
    HTTP_PROXY_VAL="${INPUT_PROXY}"
    HTTPS_PROXY_VAL="${INPUT_PROXY}"
  fi
  info "提示：如国内拉取 Docker 镜像较慢，可先在 Docker daemon.json 中配置可用镜像加速器。"
fi

# 3. 选择 NAS 平台预设
echo
echo "请选择你的平台预设（仅用于填充推荐默认路径）："
echo "  1) 通用 Linux (Ubuntu / Debian)"
echo "  2) Synology (群晖)"
echo "  3) QNAP (威联通)"
echo "  4) Unraid"
echo "  5) TrueNAS SCALE"
read -rp "输入编号 [默认 1]: " PRESET
PRESET="${PRESET:-1}"

DEF_UID="$(id -u 2>/dev/null || echo 1000)"
DEF_GID="$(id -g 2>/dev/null || echo 1000)"
DEF_TZ="Asia/Shanghai"

case "${PRESET}" in
  2)
    PLATFORM_NAME="Synology"
    DEF_CONFIG="/volume1/docker/media-stack/config"
    DEF_DATA="/volume1/data"
    ;;
  3)
    PLATFORM_NAME="QNAP"
    DEF_CONFIG="/share/Container/media-stack/config"
    DEF_DATA="/share/Multimedia/data"
    ;;
  4)
    PLATFORM_NAME="Unraid"
    DEF_CONFIG="/mnt/user/appdata/media-stack"
    DEF_DATA="/mnt/user/data"
    DEF_UID="99"
    DEF_GID="100"
    ;;
  5)
    PLATFORM_NAME="TrueNAS SCALE"
    DEF_CONFIG="/mnt/pool/apps/media-stack/config"
    DEF_DATA="/mnt/pool/data"
    ;;
  *)
    PLATFORM_NAME="Generic Linux"
    DEF_CONFIG="${SCRIPT_DIR}/config"
    DEF_DATA="${SCRIPT_DIR}/data"
    ;;
esac

echo
info "已选择预设：${PLATFORM_NAME}"
read -rp "1. 数据根目录 DATA_ROOT（单卷硬链接根目录）[默认 ${DEF_DATA}]: " DATA_ROOT
DATA_ROOT="${DATA_ROOT:-${DEF_DATA}}"

read -rp "2. 配置根目录 CONFIG_ROOT [默认 ${DEF_CONFIG}]: " CONFIG_ROOT
CONFIG_ROOT="${CONFIG_ROOT:-${DEF_CONFIG}}"

read -rp "3. 时区 TZ [默认 ${DEF_TZ}]: " TZ_VAL
TZ_VAL="${TZ_VAL:-${DEF_TZ}}"

read -rp "4. 运行用户 PUID [默认 ${DEF_UID}]: " PUID_VAL
PUID_VAL="${PUID_VAL:-${DEF_UID}}"

read -rp "5. 运行用户组 PGID [默认 ${DEF_GID}]: " PGID_VAL
PGID_VAL="${PGID_VAL:-${DEF_GID}}"

# 4. WebUI 绑定与端口
echo
info "安全提示：若后续使用反向代理或 Cloudflare Tunnel，强烈建议保持 127.0.0.1 绑定，且切勿关闭 qBittorrent 鉴权。"
read -rp "6. WebUI 绑定地址 (127.0.0.1 仅本机 / 0.0.0.0 局域网) [默认 127.0.0.1]: " WEBUI_BIND_ADDR
WEBUI_BIND_ADDR="${WEBUI_BIND_ADDR:-127.0.0.1}"

read -rp "   Jellyfin 端口 [默认 8096]: " JELLYFIN_PORT; JELLYFIN_PORT="${JELLYFIN_PORT:-8096}"
read -rp "   qBittorrent WebUI 端口 [默认 8085]: " QB_WEBUI_PORT; QB_WEBUI_PORT="${QB_WEBUI_PORT:-8085}"
read -rp "   qBittorrent BT 监听端口 [默认 6881]: " QB_BT_PORT; QB_BT_PORT="${QB_BT_PORT:-6881}"
read -rp "   Prowlarr 端口 [默认 9696]: " PROWLARR_PORT; PROWLARR_PORT="${PROWLARR_PORT:-9696}"
read -rp "   Radarr 端口 [默认 7878]: " RADARR_PORT; RADARR_PORT="${RADARR_PORT:-7878}"
read -rp "   Sonarr 端口 [默认 8989]: " SONARR_PORT; SONARR_PORT="${SONARR_PORT:-8989}"
read -rp "   Bazarr 端口 [默认 6767]: " BAZARR_PORT; BAZARR_PORT="${BAZARR_PORT:-6767}"

# 5. 可选 Google Drive 附录提示
echo
read -rp "7. 安装完成后是否显示可选的 Google Drive (rclone) 搬运说明? [y/N]: " SHOW_GDRIVE_NOTE
SHOW_GDRIVE_NOTE="${SHOW_GDRIVE_NOTE:-N}"

# 6. 写入 .env（如有旧文件先备份）
if [[ -f ".env" ]]; then
  BAK_ENV=".env.bak.$(date +%Y%m%d%H%M%S)"
  cp ".env" "${BAK_ENV}"
  warn "检测到已有 .env，已自动备份为 ${BAK_ENV}"
fi

cat > .env <<EOF
# 由 install.sh 生成（切勿提交到 Git 仓库）
CONFIG_ROOT=${CONFIG_ROOT}
DATA_ROOT=${DATA_ROOT}

PUID=${PUID_VAL}
PGID=${PGID_VAL}
TZ=${TZ_VAL}

# 网络模式（留空=国内直连；tgbot=海外/代理启用 TG Bot）
COMPOSE_PROFILES=${COMPOSE_PROFILES}
HTTP_PROXY=${HTTP_PROXY_VAL}
HTTPS_PROXY=${HTTPS_PROXY_VAL}
NO_PROXY=${NO_PROXY_VAL}

WEBUI_BIND_ADDR=${WEBUI_BIND_ADDR}
JELLYFIN_PORT=${JELLYFIN_PORT}
QB_WEBUI_PORT=${QB_WEBUI_PORT}
QB_BT_PORT=${QB_BT_PORT}
PROWLARR_PORT=${PROWLARR_PORT}
RADARR_PORT=${RADARR_PORT}
SONARR_PORT=${SONARR_PORT}
BAZARR_PORT=${BAZARR_PORT}

TG_BOT_TOKEN=${TG_BOT_TOKEN}
TG_ALLOWED_USER_IDS=${TG_ALLOWED_USER_IDS}

RADARR_URL=http://radarr:7878
RADARR_API_KEY=<RADARR_API_KEY>
RADARR_ROOT_FOLDER=/data/media/movies
RADARR_QUALITY_PROFILE_ID=1

SONARR_URL=http://sonarr:8989
SONARR_API_KEY=<SONARR_API_KEY>
SONARR_ROOT_FOLDER=/data/media/tv
SONARR_QUALITY_PROFILE_ID=1

TMDB_API_KEY=${TMDB_API_KEY}

# 仅供 scripts/optional/downloads-to-gdrive.sh 使用（核心 NAS 无需配置）
RCLONE_REMOTE=gdrive:Media
RCLONE_MIN_AGE=20m
USE_WARP=0
WARP_SOCKS5=127.0.0.1:40000
QB_USER=admin
QB_PASS=<QB_PASSWORD>
EOF
chmod 600 .env
ok "已生成 .env（权限 600，当前模式：${MODE_NAME}）。"

# 7. 创建目录并校验硬链接前提
chmod +x scripts/init-dirs.sh scripts/healthcheck.sh scripts/optional/downloads-to-gdrive.sh tg-bot/bot.py
./scripts/init-dirs.sh

# 8. 校验 docker-compose.yml
info "校验 docker-compose.yml 配置..."
"${COMPOSE_CMD[@]}" config -q
ok "Compose 配置校验通过。"

# 9. 可选立即启动
echo
read -rp "是否立即启动服务? [Y/n]: " DO_UP
DO_UP="${DO_UP:-Y}"
if [[ "${DO_UP}" =~ ^[Yy]$ ]]; then
  if [[ "${START_BOT}" -eq 1 && "${TG_BOT_TOKEN}" != "<BOT_TOKEN>" ]]; then
    "${COMPOSE_CMD[@]}" --profile tgbot up -d --build
  elif [[ "${START_BOT}" -eq 1 ]]; then
    warn "你选择了海外/代理模式，但尚未填入真实 Telegram Bot Token；先启动 6 个核心服务，填好后执行 ${COMPOSE_CMD[*]} --profile tgbot up -d --build 即可。"
    "${COMPOSE_CMD[@]}" up -d jellyfin qbittorrent prowlarr radarr sonarr bazarr
  else
    "${COMPOSE_CMD[@]}" up -d
  fi
  info "等待 5 秒后执行健康检查..."
  sleep 5
  ./scripts/healthcheck.sh || true
fi

# 10. 输出访问清单与模式化后续步骤
DISPLAY_HOST="${WEBUI_BIND_ADDR}"
[[ "${DISPLAY_HOST}" == "0.0.0.0" ]] && DISPLAY_HOST="<你的NAS局域网IP>"

echo
echo "========================================================"
echo "  安装完成！（${MODE_NAME}）"
echo "========================================================"
printf "  %-14s http://%s:%s\n" "Jellyfin"    "${DISPLAY_HOST}" "${JELLYFIN_PORT}"
printf "  %-14s http://%s:%s\n" "qBittorrent" "${DISPLAY_HOST}" "${QB_WEBUI_PORT}"
printf "  %-14s http://%s:%s\n" "Prowlarr"    "${DISPLAY_HOST}" "${PROWLARR_PORT}"
printf "  %-14s http://%s:%s\n" "Radarr"      "${DISPLAY_HOST}" "${RADARR_PORT}"
printf "  %-14s http://%s:%s\n" "Sonarr"      "${DISPLAY_HOST}" "${SONARR_PORT}"
printf "  %-14s http://%s:%s\n" "Bazarr"      "${DISPLAY_HOST}" "${BAZARR_PORT}"
echo
echo "下一步建议："
echo "  1. 查看 qBittorrent 初始密码: docker logs qbittorrent | grep -i password"
echo "  2. 按 docs/wiring-guide.md 完成 Prowlarr / Radarr / Sonarr / Bazarr（简中字幕）联动。"

if [[ "${START_BOT}" -eq 1 ]]; then
  echo "  3. 将 Radarr / Sonarr 的 API Key 填入 .env，再执行："
  echo "     ${COMPOSE_CMD[*]} --profile tgbot up -d --build tg-media-bot"
else
  echo "  3. 国内直连无 TG Bot 点片方式（详见 docs/china-direct-guide.md）："
  echo "     • 网页端：直接打开 Radarr / Sonarr WebUI -> Add New 搜索并监控单季/影片；"
  echo "     • 手机端：安装 LunaSea（iOS / Android）接入 Radarr、Sonarr、qBittorrent；"
  echo "     • 浏览器：搭配 *arr 浏览器扩展在豆瓣/IMDb/TMDB 页面一键推送。"
fi
echo "  4. 若走反向代理或 Cloudflare Tunnel，切勿关闭 qBittorrent WebUI 鉴权！"

if [[ "${SHOW_GDRIVE_NOTE}" =~ ^[Yy]$ ]]; then
  echo
  echo "可选 Google Drive (rclone) 搬运附录："
  echo "  • 完整文档: docs/optional-gdrive-offload.md"
  echo "  • 模板脚本: scripts/optional/downloads-to-gdrive.sh"
  echo "  • 首次使用前建议执行 --dry-run 验证，并注意 20m 缓冲窗口与 429 冷却保护。"
fi
echo "========================================================"
