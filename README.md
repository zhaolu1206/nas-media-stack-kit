# nas-media-stack-kit

**NAS 自带影院管“怎么播”，这套管“片子怎么自动来”。**

一套面向**家庭 NAS 与本地大硬盘 Linux 主机**（Synology 群晖、QNAP 威联通、Unraid、TrueNAS、Ubuntu/Debian）的全自动私有影院开源部署套件：点一次片名，剩下的找资源、下载、改名归类、补简体中文字幕、进媒体库，全部自动完成；追剧只订一次，新集出来自己下好、自己配好字幕，打开 Jellyfin 就能看。

适合谁：
- **追剧党**：Sonarr 订整季或单季，新集自动拉取，不用每周手动找更新。
- **字幕党**：Bazarr 自动从 `assrt` / 内嵌 / `opensubtitlescom` / `subdl` 四个来源补简体中文，下载完字幕就位。
- **大片库**：单卷硬链接布局，保种和播放共用同一份文件，零双倍占用；自动改名归类，Jellyfin 刮削不翻车。

不适合谁：只看本地存货、偶尔手动下几部的人，用 NAS 自带影院系统就够了，不必装这套。

内置**单脚本双模式交互向导（`install.sh`）**：
- **`[1] 国内直连模式`**：不启用 Telegram Bot（通过 Docker Compose `profiles: ["tgbot"]` 自动跳过），用 Radarr/Sonarr WebUI、**LunaSea** 手机 App 与浏览器扩展直接点片追剧。
- **`[2] 海外 / 翻墙代理模式`**：启用 `tg-media-bot`（自动写入 `COMPOSE_PROFILES=tgbot`），支持在 Telegram 发中文/英文片名、按季点选下载，并可按需注入 `HTTP_PROXY`/`HTTPS_PROXY`。

核心栈：`Jellyfin + qBittorrent + Prowlarr + Radarr + Sonarr + Bazarr`（+ 可选 `tg-media-bot`）

---

## 快速开始（一键交互安装）

```bash
git clone https://github.com/zhaolu1206/nas-media-stack-kit.git
cd nas-media-stack-kit
chmod +x install.sh
bash install.sh
```

`install.sh` 会自动检查 Docker / Compose 与权限，引导选择**网络模式**（国内直连 / 海外代理）和**平台预设**（通用 Linux / Synology / QNAP / Unraid / TrueNAS），填写路径、时区、`PUID`/`PGID`、端口与可选 Telegram / 代理配置，生成 `chmod 600` 的 `.env`，校验硬链接与 Compose 文件，并可选一键拉起全部服务与健康检查。

---

## 为什么这套方案比 NAS 自带下载工具更顺手？

| 维度 | NAS 自带下载 + 手动整理 | nas-media-stack-kit |
| --- | --- | --- |
| 点片方式 | 自己找磁力、复制链接 | 国内直连用 LunaSea/WebUI；海外模式 Telegram 发中/英文片名 |
| 追剧体验 | 每周手动找更新集 | Sonarr 自动监控单季或整季，新集自动拉取 |
| 磁盘占用 | 下载与媒体库复制两份 | 单卷硬链接布局，保种与播放零双倍占用 |
| 中文字幕 | 看片时临时找字幕 | Bazarr 自动从 `assrt` / 内嵌 / `opensubtitlescom` / `subdl` 拉取 |
| 权限与安全 | 常见全盘暴露 | 默认锁定 `127.0.0.1` + TG 数字 ID 白名单 |

---

## 架构总览（单卷硬链接）

```text
[国内直连] LunaSea App / 浏览器扩展 / WebUI ─────────┐
[海外代理] Telegram App ──► tg-media-bot (tgbot) ────┤
                                                     ▼
                                     Radarr (:7878) & Sonarr (:8989)
                                                     │
                                                     ├──► Prowlarr (:9696) [索引器聚合]
                                                     ▼
                                         qBittorrent (:8085 / BT :6881)
                                                     │  写入 /data/torrents/{movies,tv}
                                                     ▼  (同一挂载卷 /data -> 原子移动 / 硬链接，零复制)
                                          /data/media/{movies,tv}
                                              ├──► Bazarr (:6767) [简体中文字幕自动补齐]
                                              └──► Jellyfin (:8096) [只读挂载 /data/media:ro]
```

> **关于云盘/VPS 搬运**：核心套件完全面向**本地硬盘 NAS**，不包含任何 Google Drive 依赖。如果你使用的是小盘云端 VPS，请单独查看附录 [`docs/optional-gdrive-offload.md`](docs/optional-gdrive-offload.md)。

---

## 各大 NAS 平台路径建议

| 平台 | `CONFIG_ROOT` 示例 | `DATA_ROOT` 示例 |
| --- | --- | --- |
| **Synology (群晖)** | `/volume1/docker/media-stack/config` | `/volume1/data` |
| **QNAP (威联通)** | `/share/Container/media-stack/config` | `/share/Multimedia/data` |
| **Unraid** | `/mnt/user/appdata/media-stack` | `/mnt/user/data` |
| **TrueNAS SCALE** | `/mnt/pool/apps/media-stack/config` | `/mnt/pool/data` |
| **通用 Linux** | `/opt/media-stack/config` | `/mnt/media/data` |

> **关键原则**：`torrents` 和 `media` 必须位于**同一个共享文件夹 / 数据集 / 文件系统**内（统一挂进容器的 `/data`），才能触发硬链接。

---

## 文档导航

- 国内直连模式指南（LunaSea / WebUI / 浏览器扩展）：[`docs/china-direct-guide.md`](docs/china-direct-guide.md)
- 架构与 API 协议：[`ARCHITECTURE.md`](ARCHITECTURE.md)
- 二次开发与扩展：[`DEVELOPMENT.md`](DEVELOPMENT.md)
- 联动配置指南（Prowlarr / Radarr / Sonarr / Bazarr）：[`docs/wiring-guide.md`](docs/wiring-guide.md)
- Telegram Bot 与可选 TMDB 配置：[`docs/telegram-and-tmdb.md`](docs/telegram-and-tmdb.md)
- 反向代理与安全清单：[`docs/security-and-reverse-proxy.md`](docs/security-and-reverse-proxy.md)
- 常见踩坑与排查 FAQ：[`docs/troubleshooting.md`](docs/troubleshooting.md)
- 可选附录：VPS / Google Drive 自动搬运与 WARP 代理：[`docs/optional-gdrive-offload.md`](docs/optional-gdrive-offload.md)

---

## 安全提醒

- **切勿关闭 qBittorrent WebUI 鉴权**：如果通过反向代理或 Cloudflare Tunnel 访问，千万不要勾选“对本地主机跳过身份验证”。
- **保护 `.env` 与 `config/`**：切勿将 `.env`、`config.xml`、`qBittorrent.conf`、真实 IP/域名、API Key 或 Telegram 数字 ID 提交到 Git 仓库。

## License

[MIT](LICENSE)
