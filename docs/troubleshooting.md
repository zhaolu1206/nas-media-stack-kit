# 常见踩坑与排查 FAQ

### 1. 如何验证 Radarr / Sonarr 是否真的用了硬链接？
在宿主机上对比下载目录与媒体库目录中同一视频文件的 inode 和硬链接计数（第 2 列应为 `2`，且第 1 列 inode 编号完全相同）：

```bash
ls -li /path/to/data/torrents/movies/xxx/movie.mkv /path/to/data/media/movies/xxx/movie.mkv
```

若 inode 不同，说明 `torrents` 与 `media` 不在同一文件系统，或容器没有统一挂载 `${DATA_ROOT}:/data`。也可直接运行 `./scripts/healthcheck.sh` 自动检测。

### 2. qBittorrent 5.x 改完 `ServerDomains` 重启后还是 `Unauthorized`？
qBittorrent 5.x 在容器退出瞬间会把内存配置写回磁盘覆盖 `qBittorrent.conf`。请务必**先 `docker compose stop qbittorrent`**，再改配置，最后 `docker compose start qbittorrent`。

### 3. Sonarr v4 点选某一季后，全季都被监控或目标季未监控？
新版 `tg-media-bot/bot.py` 已内置针对 Sonarr v4 的三重保险：
- 新增剧集时使用 `addOptions: {"monitor": "firstSeason", "searchForMissingEpisodes": false}`；
- 执行 `PUT /api/v3/series/{id}` 前显式 `pop("addOptions", None)`；
- 额外调用 `PUT /api/v3/episode/monitor` 精准设置目标季的 `episodeIds` 后再触发 `SeasonSearch`。

如果仍异常，请查看机器人日志：`docker logs --tail=100 tg-media-bot`。

### 4. 中文片名搜索不到结果？
机器人先尝试原生查询，再走可选的 `TMDB_API_KEY`，最后自动走零 Key 的 Wikidata API。部分译名差异较大的冷门片或刚开播的新剧可能尚未被 Wikidata 收录中文标签，此时可：
- 在 `.env` 中填入免费的 `TMDB_API_KEY`；
- 或直接发送英文原名。

### 5. iOS Safari 打开 Jellyfin 或管理后台按钮变成空白方框？
手机端 Safari 开启严格的内容拦截或无痕模式时，偶发图标字体加载失败。关闭对应站点的拦截规则并刷新缓存，或通过「添加到主屏幕」以独立 Web App 方式打开即可恢复。

### 6. 云端 / 某些网络环境下 Prowlarr 添加索引器报错？
部分公开索引器启用了 Cloudflare 验证盾，对机房 IP 拦截较严。实测 `LimeTorrents`、`Nyaa.si`、`YTS` 对常见网络环境更友好，建议优先启用它们。
