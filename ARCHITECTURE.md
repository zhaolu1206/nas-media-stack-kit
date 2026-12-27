# 架构说明（ARCHITECTURE）

本文档说明 `nas-media-stack-kit` 的双模式（`国内直连` / `海外代理`）容器拓扑、硬链接数据流、`tg-media-bot` 回调协议与 Sonarr v4 / Radarr API 交互细节。

## 1. 双模式 Profile 设计

通过 Docker Compose `profiles` 与 `.env` 中的 `COMPOSE_PROFILES` 控制是否启用 Telegram Bot：

- **国内直连模式**：`COMPOSE_PROFILES=`（留空）。执行 `docker compose up -d` 仅启动 6 个核心服务，完全跳过 `tg-media-bot`。用户通过 Radarr/Sonarr WebUI、LunaSea 手机 App 或浏览器扩展完成点片。
- **海外 / 代理模式**：`COMPOSE_PROFILES=tgbot`。未来直接执行 `docker compose up -d` 也会记住该选择并保持 `tg-media-bot` 启用。
- **可选出站代理**：`.env` 提供 `HTTP_PROXY` / `HTTPS_PROXY` / `NO_PROXY`（默认留空），按需注入 `prowlarr`、`radarr`、`sonarr`、`bazarr` 与 `tg-media-bot`；`NO_PROXY` 默认排除所有内部服务名与 `127.0.0.1`，确保容器间通信不受影响。

## 2. 服务清单与网络

| 服务 | 容器名 | Profile | 内部端口 | 宿主默认绑定 | 挂载卷 |
| --- | --- | --- | --- | --- | --- |
| Jellyfin | `jellyfin` | 默认 | `8096` | `127.0.0.1:8096` | `${CONFIG_ROOT}/jellyfin:/config`, `${DATA_ROOT}/media:/data/media:ro` |
| qBittorrent | `qbittorrent` | 默认 | `8085`, `6881/tcp+udp` | `127.0.0.1:8085`, `0.0.0.0:6881` | `${CONFIG_ROOT}/qbittorrent:/config`, `${DATA_ROOT}:/data` |
| Prowlarr | `prowlarr` | 默认 | `9696` | `127.0.0.1:9696` | `${CONFIG_ROOT}/prowlarr:/config` |
| Radarr | `radarr` | 默认 | `7878` | `127.0.0.1:7878` | `${CONFIG_ROOT}/radarr:/config`, `${DATA_ROOT}:/data` |
| Sonarr | `sonarr` | 默认 | `8989` | `127.0.0.1:8989` | `${CONFIG_ROOT}/sonarr:/config`, `${DATA_ROOT}:/data` |
| Bazarr | `bazarr` | 默认 | `6767` | `127.0.0.1:6767` | `${CONFIG_ROOT}/bazarr:/config`, `${DATA_ROOT}:/data` |
| Telegram Bot | `tg-media-bot` | `tgbot` | 无 | 无 | 镜像内置 `/app/bot.py`，通过 `env_file: .env` 读取配置 |

## 3. 单卷硬链接布局原理

将 `${DATA_ROOT}` 统一挂载到 `/data`：

```text
${DATA_ROOT}/
├── torrents/
│   ├── movies/   # qBittorrent 电影分类下载目录
│   └── tv/       # qBittorrent 剧集分类下载目录
└── media/
    ├── movies/   # Radarr 根目录（Jellyfin 只读电影库）
    └── tv/       # Sonarr 根目录（Jellyfin 只读剧集库）
```

导入时 Radarr / Sonarr 在同一挂载点 `/data` 内创建硬链接（`ln`），两个路径共享同一个 inode，几乎瞬时完成且不额外占用空间。

## 4. `tg-media-bot` 中文片名自动匹配管线

1. **原生查询**：Radarr `/api/v3/movie/lookup` 或 Sonarr `/api/v3/series/lookup`。
2. **可选 TMDB API**（配置 `TMDB_API_KEY` 时）：先查 `zh-CN`，非英文原片再查 `en-US`，电影额外用 `tmdb:<id>` 精确匹配。
3. **零 Key Wikidata 兜底**（5 秒超时）：`wbsearchentities` -> `wbgetentities`（`languages=en`），优先影视描述词。
4. **去重与展示**：按 `tmdbId` / `tvdbId` 去重，最多展示 5 条，并提示 `中文「...」→ 英文「...」`。

## 5. Telegram 回调协议与 Sonarr v4 安全流程

所有 `callback_data` 严格控制在 64 字节以内：`s:<movie|tv>:<query_id>`、`add:movie:<tmdbId>`、`ts:<tvdbId>`、`tss:<tvdbId>:<season>`。

Sonarr v4 处理：
- 新增剧集：`POST /api/v3/series` 使用 `addOptions: {"monitor": "firstSeason", "searchForMissingEpisodes": false}`。
- `PUT /api/v3/series/{id}` 前显式 `pop("addOptions", None)`。
- 显式调用 `PUT /api/v3/episode/monitor` 精准控制目标季剧集监控。
- 调用 `POST /api/v3/command` 触发 `SeasonSearch`。
