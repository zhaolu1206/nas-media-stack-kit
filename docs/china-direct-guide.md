# 国内直连模式使用指南（无需 Telegram）

如果你在 `install.sh` 中选择了 **`[1] 国内直连模式`**，`tg-media-bot` 会通过 Docker Compose `profiles: ["tgbot"]` 自动跳过，只启动 6 个核心本地服务。以下是不依赖 Telegram 的日常点片与自动化方案。

## 1. 手机端：LunaSea（推荐）

**LunaSea** 是一款开源、跨平台（iOS / Android）的移动端管理客户端，原生支持直连 Radarr、Sonarr、qBittorrent 等服务，体验接近原生 App。

接入步骤：
1. 在局域网（或通过你的 Tailscale / WireGuard 内网穿透）打开 LunaSea。
2. 分别添加模块：
   - **Radarr**：地址 `http://<你的NAS局域网IP>:7878`，填入 Radarr API Key。
   - **Sonarr**：地址 `http://<你的NAS局域网IP>:8989`，填入 Sonarr API Key。
   - **qBittorrent**：地址 `http://<你的NAS局域网IP>:8085`（若默认仅绑定 `127.0.0.1`，可在 `.env` 中将 `WEBUI_BIND_ADDR` 设为 `0.0.0.0` 或经反向代理访问）。
3. 之后直接在手机 LunaSea 中搜索影片/剧集、选择单季监控并查看下载进度。

## 2. 桌面端：Radarr / Sonarr WebUI + 浏览器扩展

- **WebUI 搜索**：直接打开 Radarr（`:7878`）或 Sonarr（`:8989`），点击 `Add New` 输入片名即可添加并触发搜索。
- **浏览器扩展**：在 Chrome / Edge / Firefox 上安装支持 Radarr / Sonarr 的扩展（如 `Arr` 系列快捷搜索扩展），在浏览豆瓣、IMDb 或 TMDB 页面时可一键发送到你的 NAS。

## 3. Prowlarr 索引器与 RSS 自动化

- 在 Prowlarr 中优先配置当前网络环境可稳定连通的索引器（或你的私有 PT 站）。
- 同步给 Radarr / Sonarr 后，只要 RSS Sync 保持开启，追更剧集的新一集一经发布就会自动抓取、下载、硬链接入库，并由 Bazarr 自动补充简体中文字幕。
- 如部分公开站点需要代理才能稳定访问，只需在 `.env` 中按需填写 `HTTP_PROXY` / `HTTPS_PROXY` 并重启容器即可（`NO_PROXY` 已默认包含所有内部服务名，不会影响容器间通信）。

## 4. Docker 镜像拉取与后续切换

- 如果拉取镜像较慢，可在 Docker 的 `daemon.json` 中配置你所在网络可用的镜像加速器后重新运行 `docker compose up -d`。
- 如果日后具备稳定代理或海外环境，只需在 `.env` 中将 `COMPOSE_PROFILES=tgbot`，填入 `TG_BOT_TOKEN` 与 `TG_ALLOWED_USER_IDS`，再执行：
  ```bash
  docker compose --profile tgbot up -d --build
  ```
  即可无缝启用 Telegram 点片机器人。
