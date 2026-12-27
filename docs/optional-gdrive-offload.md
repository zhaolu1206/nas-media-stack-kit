# 可选附录：VPS / 小盘主机 Google Drive 自动搬运（rclone）

> **说明**：Home NAS 本地大硬盘用户**无需**阅读或启用本附录。本文仅面向磁盘空间有限、需要把成片自动搬运到 Google Drive 的云端 VPS 部署场景。

配套模板脚本位于：[`scripts/optional/downloads-to-gdrive.sh`](../scripts/optional/downloads-to-gdrive.sh)。

## 1. 经过实测验证的关键 rclone 参数

- `--min-age 20m`：给 Bazarr 留出充足的扫描与简体中文字幕下载窗口，避免刚入库就被移走。
- `--exclude "*.!qB" --exclude "*.part" --exclude "*.tmp"`：防止搬运未完成文件。
- `--delete-empty-src-dirs`：搬运完成后自动清理空目录。
- `--drive-chunk-size 512M`：大文件分片上传更稳定。
- `--drive-pacer-min-sleep 1s --tpslimit 1 --tpslimit-burst 1 --bwlimit 20M`：温和限速与请求节流，显著降低触发 Google Drive API `429` 限流的概率。

## 2. 可选 Cloudflare WARP SOCKS5 代理模式

当 VPS 直连 Google Drive 出现限速或路由不佳时，可在本机运行 Cloudflare WARP 客户端（默认 SOCKS5 `127.0.0.1:40000`），并在 `.env` 中设置：

```env
USE_WARP=1
WARP_SOCKS5=127.0.0.1:40000
```

脚本每次启动都会执行**真实连通性探测**：

```bash
curl -fsS --max-time 6 --socks5-hostname 127.0.0.1:40000 \
  "https://www.cloudflare.com/cdn-cgi/trace" | grep -q "warp=on"
```

只有确实返回 `warp=on` 才会导出 `ALL_PROXY` / `HTTPS_PROXY` 走代理；否则自动回退为直连模式，避免任务卡死。

## 3. 45 分钟 `429` 冷却保护

脚本在每次 `rclone move` 结束后会检查本轮新增日志；一旦命中 `429` / `rateLimitExceeded` / `userRateLimitExceeded`，立刻写入冷却时间戳文件 `/tmp/rclone-429.cooldown`，后续 45 分钟内的 cron 触发会自动跳过，避免持续撞墙。

## 4. qBittorrent v5.3.1 Cookie 鉴权门控

如果在搬运前需要通过 WebUI API 查询做种/完成状态，请使用标准的 Cookie 登录（**切勿为了省事关闭本地主机鉴权**）：

- 接口：`POST http://127.0.0.1:8085/api/v2/auth/login`
- 注意：qBittorrent v5.3.1 登录成功返回 **HTTP `204`（空响应体）**，而旧版常返回 `200 Ok.`。因此判断脚本必须同时接受 `204` 与 `200`。
- 安全重申：只要你的 qBittorrent 放在反向代理或 Cloudflare Tunnel 后面，就**绝对不要**勾选“对本地主机跳过身份验证”。

## 5. 定时任务配置（建议每 15~20 分钟）

```bash
chmod +x scripts/optional/downloads-to-gdrive.sh
crontab -e
# 添加以下行（脚本内部已自带 flock 防重入锁）：
*/15 * * * * BASE_DIR=/opt/media-stack /opt/media-stack/scripts/optional/downloads-to-gdrive.sh >/dev/null 2>&1
```

首次启用前建议先跑一次演练模式：

```bash
./scripts/optional/downloads-to-gdrive.sh --dry-run
```
