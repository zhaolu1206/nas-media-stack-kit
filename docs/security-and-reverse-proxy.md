# 反向代理与安全清单

## 1. 核心原则：管理端口默认不直接暴露公网

`docker-compose.yml` 默认将所有 WebUI 绑定到 `WEBUI_BIND_ADDR=127.0.0.1`（仅本机可达），对外只开放 qBittorrent 的 BT 监听端口 `6881`（TCP/UDP）。

- **纯局域网使用**：可在 `.env` 中将 `WEBUI_BIND_ADDR` 改为 `0.0.0.0`，但请确保路由器防火墙**没有**映射 `8085 / 9696 / 7878 / 8989 / 6767` 到公网。
- **公网远程访问**：推荐使用 **Cloudflare Tunnel**（或 WireGuard / Tailscale 内网穿透）将子域名（如 `tv.example.com`、`qb.example.com`、`ra.example.com`、`so.example.com`、`bz.example.com`、`pr.example.com`）转发至本机对应端口，并为管理类后台叠加 Zero Trust Access 登录保护。

## 2. qBittorrent 致命安全陷阱（必读）

> **绝对不要在反向代理 / Cloudflare Tunnel 后面开启 `Bypass authentication for clients on localhost`！**

原因很简单：反向代理（`cloudflared`、Nginx、Caddy）转发到 `http://127.0.0.1:8085` 时，在 qBittorrent 眼里源 IP 就是 `127.0.0.1`。一旦开启本地免密，任何能访问该隧道域名的人都可以直接免密控制你的下载器。

## 3. qBittorrent 5.x `ServerDomains` 设置

如果通过 `qb.example.com` 访问出现 `Unauthorized`：
1. **先停止容器**：`docker compose stop qbittorrent`（qBittorrent 5.x 退出时会用内存配置覆盖磁盘文件，运行时直接改会被打回原形）。
2. 编辑 `${CONFIG_ROOT}/qbittorrent/qBittorrent/qBittorrent.conf`，在 `[Preferences]` 下设置：
   ```ini
   WebUI\ServerDomains=qb.example.com
   ```
   （如有多域名，用英文逗号分隔；仅排障期可临时设为 `*`，确认连通后立刻收紧为具体域名。）
3. 重新启动：`docker compose start qbittorrent`。

## 4. `.env` 与 Token  hygiene

- 设置权限：`chmod 600 .env`。
- 如怀疑 Telegram Bot Token 泄露，立刻在 `@BotFather` 执行 `/revoke` 作废旧 Token，更新 `.env` 并执行 `docker compose up -d --force-recreate tg-media-bot`。
- 公开分享配置或截图前，请遮蔽真实 IP、个人域名、API Key 与数字 `<USER_ID>`。
