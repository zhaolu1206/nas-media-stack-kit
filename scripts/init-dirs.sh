#!/usr/bin/env bash
set -euo pipefail

# 加载 .env（如存在）
if [[ -f ".env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source ".env"
  set +a
fi

CONFIG_ROOT="${CONFIG_ROOT:-./config}"
DATA_ROOT="${DATA_ROOT:-./data}"
PUID="${PUID:-1000}"
PGID="${PGID:-1000}"

echo "初始化目录结构："
echo "  CONFIG_ROOT = ${CONFIG_ROOT}"
echo "  DATA_ROOT   = ${DATA_ROOT}"
echo "  PUID:PGID   = ${PUID}:${PGID}"

mkdir -p \
  "${CONFIG_ROOT}/jellyfin" \
  "${CONFIG_ROOT}/qbittorrent" \
  "${CONFIG_ROOT}/prowlarr" \
  "${CONFIG_ROOT}/radarr" \
  "${CONFIG_ROOT}/sonarr" \
  "${CONFIG_ROOT}/bazarr" \
  "${DATA_ROOT}/torrents/movies" \
  "${DATA_ROOT}/torrents/tv" \
  "${DATA_ROOT}/media/movies" \
  "${DATA_ROOT}/media/tv"

if command -v chown >/dev/null 2>&1; then
  chown -R "${PUID}:${PGID}" "${CONFIG_ROOT}" "${DATA_ROOT}" 2>/dev/null || \
    echo "[提示] 当前用户无 chown 权限，请按需手动执行: sudo chown -R ${PUID}:${PGID} ${CONFIG_ROOT} ${DATA_ROOT}"
fi

# 快速验证 torrents 与 media 是否位于同一文件系统（硬链接前提）
fs_torrents="$(df -P "${DATA_ROOT}/torrents" | awk 'NR==2 {print $1}')"
fs_media="$(df -P "${DATA_ROOT}/media" | awk 'NR==2 {print $1}')"
if [[ "${fs_torrents}" == "${fs_media}" ]]; then
  echo "[OK] torrents 与 media 位于同一文件系统 (${fs_torrents})，支持硬链接零双倍占用。"
else
  echo "[WARN] torrents (${fs_torrents}) 与 media (${fs_media}) 不在同一文件系统，硬链接将退化为复制！"
fi

echo "目录初始化完成。"
