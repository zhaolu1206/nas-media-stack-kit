# 开发与扩展指南（DEVELOPMENT）

## 1. 脚本结构与分工

- `install.sh`：单脚本双模式交互式一键安装向导。先引导选择 `[1] 国内直连模式`（跳过 `tg-media-bot`）或 `[2] 海外/代理模式`（写入 `COMPOSE_PROFILES=tgbot` 启用机器人），再选择 NAS 平台预设，生成 `chmod 600` 的 `.env`，校验 Compose 配置、目录硬链接与健康检查。
- `scripts/init-dirs.sh`：独立可复用的目录初始化脚本，创建 `torrents/{movies,tv}` 与 `media/{movies,tv}` 并检查是否处于同一文件系统。
- `scripts/healthcheck.sh`：检查容器运行状态、磁盘空间、硬链接 inode 一致性与各服务本机 HTTP 可达性。
- `scripts/optional/downloads-to-gdrive.sh`：可选云端 VPS 搬运脚本，与核心 NAS 流程完全解耦。

## 2. 本地语法与安全检查

```bash
python3 -m py_compile tg-bot/bot.py
bash -n install.sh scripts/init-dirs.sh scripts/healthcheck.sh scripts/optional/downloads-to-gdrive.sh
docker compose config -q
docker compose --profile tgbot config -q
```

## 3. 环境变量兼容层

`tg-bot/bot.py` 内置了 `env_first()` 兼容函数，方便无缝替换旧版部署的 `.env`：

| 用途 | 支持的变量名（按优先级） | 默认值 |
| --- | --- | --- |
| Bot Token | `TG_BOT_TOKEN`, `TELEGRAM_BOT_TOKEN` | 必填 |
| 用户白名单 | `TG_ALLOWED_USER_IDS`, `ALLOWED_USER_IDS`, `TG_ALLOWED_USERS` | 必填（空则拒绝所有请求） |
| Radarr 地址 | `RADARR_URL` | `http://radarr:7878` |
| Sonarr 地址 | `SONARR_URL` | `http://sonarr:8989` |
| 电影根目录 | `RADARR_ROOT_FOLDER` | `/data/media/movies` |
| 剧集根目录 | `SONARR_ROOT_FOLDER` | `/data/media/tv` |
| 可选 TMDB | `TMDB_API_KEY` | 空（自动走 Wikidata 兜底） |
| 模式开关 | `COMPOSE_PROFILES` | 空（国内直连）/ `tgbot`（启用 TG Bot） |
| 可选代理 | `HTTP_PROXY`, `HTTPS_PROXY`, `NO_PROXY` | 空（直连） |

## 4. 切换网络模式

只需修改 `.env` 中的 `COMPOSE_PROFILES` 并重新执行 `docker compose up -d`：
- 关闭 TG Bot：清空 `COMPOSE_PROFILES=` 后执行 `docker compose rm -sf tg-media-bot && docker compose up -d`。
- 开启 TG Bot：设为 `COMPOSE_PROFILES=tgbot` 并填好 Token/白名单后执行 `docker compose --profile tgbot up -d --build`。

## 5. 发布前秘密扫描建议

```bash
grep -rnE "([0-9]{1,3}\.){3}[0-9]{1,3}|[0-9]{8,10}:[A-Za-z0-9_-]{35}|api_key=[A-Za-z0-9]{16,}" \
  --exclude-dir=.git --exclude=.env .
```
