# Telegram Bot 与可选 TMDB API 配置

## 1. 创建 Telegram Bot 并获取 `<BOT_TOKEN>`

1. 在 Telegram 中找到官方机器人 `@BotFather`。
2. 发送 `/newbot`，按提示输入显示名称与以 `bot` 结尾的用户名。
3. 复制生成的 Token（格式类似 `123456:ABC-DEF...`），填入 `.env` 的 `TG_BOT_TOKEN`。

## 2. 获取你的数字 `<USER_ID>`

1. 在 Telegram 搜索 `@userinfobot` 或 `@getidsbot` 并发送任意消息。
2. 复制返回的一串纯数字 `Id`，填入 `.env` 的 `TG_ALLOWED_USER_IDS`。
3. 如需给家人使用，多个数字 ID 用英文逗号分隔即可（例如 `id1,id2`）。
4. 未在白名单内的任何消息与按钮点击都会被 `tg-media-bot` 直接忽略。

## 3. （可选）申请 TMDB API Key 提升中文匹配率

即使不填 `TMDB_API_KEY`，机器人也会自动使用 **Wikidata 零 Key 接口**将中文片名转换为英文名后再查 Radarr / Sonarr。

如果你希望冷门片、新片与多义译名（例如《流人》《外放特务组》）匹配更准确，可以免费申请一个 TMDB API Key：
1. 注册并登录 `themoviedb.org`。
2. 进入 `Settings -> API`，申请 Developer Key（v3 API Key）。
3. 填入 `.env` 的 `TMDB_API_KEY`，然后重启容器：
   ```bash
   docker compose up -d --force-recreate tg-media-bot
   ```

## 4. 常用指令与交互流程

- 直接发送中文或英文片名：弹出「搜电影 / 搜剧集」选择按钮。
- `/movie 片名`：直接搜电影，点击结果即可添加到 Radarr 并开始搜索。
- `/tv 剧名`：搜剧集，先选剧再进入按季选择器（自动过滤 Season 0，已监控/已有文件的季标记 `✓`），点选「第 N 季」仅开启并搜索该季。
- `/status`：查看 Radarr / Sonarr 当前版本与队列任务数。
- `/help`：显示使用帮助。
