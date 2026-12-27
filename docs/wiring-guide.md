# 联动配置指南（Prowlarr / Radarr / Sonarr / Bazarr / qBittorrent）

启动 `docker compose up -d --build` 后，按以下顺序完成一次性对接。

## 1. qBittorrent 初始化

1. 查看初始临时密码：
   ```bash
   docker logs qbittorrent | grep -i password
   ```
2. 登录 `http://127.0.0.1:8085`，立刻修改默认密码。
3. **Downloads 设置**：
   - Default Save Path：`/data/torrents`
   - 勾选 Keep incomplete torrents in 可选，或保持默认即可。
4. 创建两个分类（Categories）：
   - `movies` -> Save Path: `/data/torrents/movies`
   - `tv` -> Save Path: `/data/torrents/tv`
5. **安全提醒**：若使用反向代理或 Cloudflare Tunnel，**绝对不要勾选** `Bypass authentication for clients on localhost`。

## 2. Radarr（电影）与 Sonarr（剧集）

1. **添加 Root Folder**：
   - Radarr：`/data/media/movies`
   - Sonarr：`/data/media/tv`
2. **添加 Download Client（qBittorrent）**：
   - Host：`qbittorrent`（bridge 网络服务名）
   - Port：`8085`
   - Username / Password：你在 qBittorrent 设置的凭据
   - Category：Radarr 填 `movies`，Sonarr 填 `tv`
   - 因为两者都挂载了相同的 `${DATA_ROOT}:/data`，**无需**额外配置 Remote Path Mappings！
3. **开启硬链接**：
   - `Settings -> Media Management -> Importing -> Use Hardlinks instead of Copy`（默认开启，请确认未关闭）。
4. 复制 `Settings -> General -> API Key` 填入 `.env` 的 `RADARR_API_KEY` 与 `SONARR_API_KEY`。

## 3. Prowlarr（索引器聚合）

1. 添加公开索引器（对云端/常见网络环境相对友好的选项包括 `LimeTorrents`、`Nyaa.si`、`YTS`；私有 PT 站亦可直接添加）。
2. 进入 `Settings -> Apps`，分别添加：
   - **Radarr**：Prowlarr Server `http://prowlarr:9696`，Radarr Server `http://radarr:7878`，填入 Radarr API Key。
   - **Sonarr**：Prowlarr Server `http://prowlarr:9696`，Sonarr Server `http://sonarr:8989`，填入 Sonarr API Key。
3. 保存后点击 `Sync App Indexers`，索引器会自动同步到 Radarr 与 Sonarr。

## 4. Bazarr（简体中文字幕）

1. **对接 Radarr / Sonarr**：
   - Radarr：`radarr:7878` + API Key
   - Sonarr：`sonarr:8989` + API Key
2. **配置简体中文语言档案**：
   - `Settings -> Languages -> Languages Profiles -> Add New Profile`
   - 添加 `Chinese Simplified`，设为 Radarr 与 Sonarr 的默认 Profile。
3. **推荐字幕提供商（按实测可用性）**：
   - `embeddedsubtitles`（优先提取 MKV/MP4 内嵌中字，最快最准）
   - `assrt`（射手网伪，老牌高质量中文字幕源，需免费注册获取 token）
   - `opensubtitlescom`（片库最全，需免费注册账号）
   - `subdl`（海外新片/美剧补齐率高，可选填免费 API Key）

## 5. Jellyfin 媒体库

1. 创建电影库，路径选择 `/data/media/movies`。
2. 创建剧集库，路径选择 `/data/media/tv`。
3. 如你的 NAS 支持 Intel QuickSync / VAAPI，可按需在 `docker-compose.yml` 中为 Jellyfin 透传 `/dev/dri` 开启硬件转码。
