#!/usr/bin/env python3
"""Minimal pure-stdlib Telegram media request bot for Radarr & Sonarr (Home NAS edition).

Features:
- Numeric Telegram user ID whitelist
- Environment variable compatibility shim (supports common alias names)
- Chinese title -> English title auto-matching (native lookup, optional TMDB API,
  and zero-key Wikidata API fallback)
- Movie search & add (Radarr)
- TV show search, automatic season detection, per-season inline buttons (filtering
  Season 0 and marking already-monitored/downloaded seasons with ✓)
- Sonarr v4-safe single-season monitoring:
    * On new add: addOptions.monitor = "firstSeason", searchForMissingEpisodes = false
    * On PUT update: explicitly pop("addOptions") so Sonarr v4 never re-applies it
    * Explicit PUT /api/v3/episode/monitor to guarantee exact episode-level monitoring
    * Explicit POST /api/v3/command SeasonSearch for the chosen season
- /status and /help commands
"""

import json
import logging
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("tg-media-bot")


def env_first(names: tuple[str, ...], default: str = "") -> str:
    """Compatibility shim: return the first non-empty env var among aliases."""
    for name in names:
        val = os.environ.get(name, "").strip()
        if val:
            return val
    return default


def parse_allowed_ids(raw: str) -> set[int]:
    ids: set[int] = set()
    for part in re.split(r"[,\s;]+", raw):
        part = part.strip()
        if part.isdigit():
            ids.add(int(part))
    return ids


TOKEN = env_first(("TG_BOT_TOKEN", "TELEGRAM_BOT_TOKEN"))
ALLOWED_USERS = parse_allowed_ids(
    env_first(("TG_ALLOWED_USER_IDS", "ALLOWED_USER_IDS", "TG_ALLOWED_USERS"))
)

RADARR_URL = env_first(("RADARR_URL",), "http://radarr:7878").rstrip("/")
RADARR_API_KEY = env_first(("RADARR_API_KEY",))
RADARR_ROOT_FOLDER = env_first(("RADARR_ROOT_FOLDER",), "/data/media/movies")
RADARR_QUALITY_PROFILE_ID = int(env_first(("RADARR_QUALITY_PROFILE_ID",), "1") or "1")

SONARR_URL = env_first(("SONARR_URL",), "http://sonarr:8989").rstrip("/")
SONARR_API_KEY = env_first(("SONARR_API_KEY",))
SONARR_ROOT_FOLDER = env_first(("SONARR_ROOT_FOLDER",), "/data/media/tv")
SONARR_QUALITY_PROFILE_ID = int(env_first(("SONARR_QUALITY_PROFILE_ID",), "1") or "1")

# Optional: improves Chinese -> English title matching when provided
TMDB_API_KEY = env_first(("TMDB_API_KEY",))

TG_API = f"https://api.telegram.org/bot{TOKEN}"
SEARCH_CACHE: dict[str, dict] = {}
TV_BUTTONS_PER_ROW = 3
EXTERNAL_UA = "nas-media-stack-kit-bot/1.0 (self-hosted media request helper)"
CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def has_cjk(text: str) -> bool:
    return bool(CJK_RE.search(text))


def cache_set(key: str, value: dict):
    SEARCH_CACHE[key] = value
    if len(SEARCH_CACHE) > 250:
        SEARCH_CACHE.pop(next(iter(SEARCH_CACHE)))


def http_json(
    url: str,
    method: str = "GET",
    headers: dict | None = None,
    payload: dict | list | None = None,
    timeout: int = 35,
):
    data = None
    req_headers = dict(headers or {})
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8")
        return json.loads(raw) if raw else {}


def tg_call(method: str, payload: dict | None = None, timeout: int = 35):
    return http_json(f"{TG_API}/{method}", method="POST", payload=payload or {}, timeout=timeout)


def send_message(chat_id: int, text: str, reply_markup: dict | None = None):
    payload: dict = {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    try:
        tg_call("sendMessage", payload, timeout=15)
    except Exception as exc:
        log.error("sendMessage failed: %s", exc)


def answer_callback(callback_id: str, text: str = ""):
    try:
        tg_call("answerCallbackQuery", {"callback_query_id": callback_id, "text": text}, timeout=10)
    except Exception as exc:
        log.warning("answerCallbackQuery failed: %s", exc)


def arr_request(
    base_url: str,
    api_key: str,
    method: str,
    path: str,
    params: dict | None = None,
    payload: dict | list | None = None,
):
    if not api_key or api_key.startswith("<"):
        raise RuntimeError("API Key 尚未在 .env 中配置")
    query = f"?{urllib.parse.urlencode(params)}" if params else ""
    return http_json(
        f"{base_url}{path}{query}",
        method=method,
        headers={"X-Api-Key": api_key},
        payload=payload,
        timeout=25,
    )


def arr_get(base_url: str, api_key: str, path: str, params: dict | None = None):
    return arr_request(base_url, api_key, "GET", path, params=params)


def arr_post(base_url: str, api_key: str, path: str, payload: dict | list):
    return arr_request(base_url, api_key, "POST", path, payload=payload)


def arr_put(base_url: str, api_key: str, path: str, payload: dict | list):
    return arr_request(base_url, api_key, "PUT", path, payload=payload)


def is_authorized(user_id: int | None) -> bool:
    if not ALLOWED_USERS:
        return False
    return user_id in ALLOWED_USERS


def check_status() -> str:
    lines = ["<b>媒体服务状态</b>"]
    for name, url, key in [
        ("Radarr (电影)", RADARR_URL, RADARR_API_KEY),
        ("Sonarr (剧集)", SONARR_URL, SONARR_API_KEY),
    ]:
        try:
            sys_status = arr_get(url, key, "/api/v3/system/status")
            queue = arr_get(url, key, "/api/v3/queue", {"pageSize": 5})
            ver = sys_status.get("version", "unknown")
            total = queue.get("totalRecords", 0)
            lines.append(f"• {name}: 在线 (v{ver})，队列任务 {total} 个")
        except Exception as exc:
            lines.append(f"• {name}: 未连接 ({exc})")
    return "\n".join(lines)


def _add_unique(lst: list[str], seen: set[str], value: str):
    cleaned = (value or "").strip()
    if not cleaned:
        return
    key = cleaned.lower()
    if key not in seen:
        seen.add(key)
        lst.append(cleaned)


def resolve_via_tmdb(query: str, kind: str) -> tuple[list[str], list[int]]:
    """Resolve Chinese title via TMDB API (optional, requires TMDB_API_KEY)."""
    if not TMDB_API_KEY or TMDB_API_KEY.startswith("<"):
        return [], []
    endpoint = "movie" if kind == "movie" else "tv"
    titles: list[str] = []
    seen_titles: set[str] = set()
    tmdb_ids: list[int] = []
    try:
        params = urllib.parse.urlencode({
            "api_key": TMDB_API_KEY,
            "query": query,
            "language": "zh-CN",
            "page": 1,
        })
        data = http_json(
            f"https://api.themoviedb.org/3/search/{endpoint}?{params}",
            headers={"User-Agent": EXTERNAL_UA},
            timeout=5,
        )
        for item in (data.get("results") or [])[:3]:
            tid = item.get("id")
            if tid and tid not in tmdb_ids:
                tmdb_ids.append(int(tid))
            orig = item.get("original_title" if kind == "movie" else "original_name") or ""
            orig_lang = item.get("original_language") or ""
            if orig and orig_lang == "en":
                _add_unique(titles, seen_titles, orig)
            elif tid:
                try:
                    en_params = urllib.parse.urlencode({
                        "api_key": TMDB_API_KEY,
                        "language": "en-US",
                    })
                    en_data = http_json(
                        f"https://api.themoviedb.org/3/{endpoint}/{tid}?{en_params}",
                        headers={"User-Agent": EXTERNAL_UA},
                        timeout=5,
                    )
                    en_title = en_data.get("title" if kind == "movie" else "name") or ""
                    _add_unique(titles, seen_titles, en_title)
                except Exception:
                    pass
                _add_unique(titles, seen_titles, orig)
    except Exception as exc:
        log.warning("TMDB lookup failed for '%s': %s", query, exc)
    return titles, tmdb_ids


def resolve_via_wikidata(query: str, kind: str) -> list[str]:
    """Zero-key fallback: resolve Chinese title to English label via Wikidata API."""
    titles: list[str] = []
    seen_titles: set[str] = set()
    try:
        search_params = urllib.parse.urlencode({
            "action": "wbsearchentities",
            "search": query,
            "language": "zh",
            "uselang": "zh",
            "type": "item",
            "limit": 5,
            "format": "json",
        })
        search_data = http_json(
            f"https://www.wikidata.org/w/api.php?{search_params}",
            headers={"User-Agent": EXTERNAL_UA},
            timeout=5,
        )
        entity_ids = [
            item["id"]
            for item in (search_data.get("search") or [])
            if item.get("id")
        ]
        if not entity_ids:
            return []

        get_params = urllib.parse.urlencode({
            "action": "wbgetentities",
            "ids": "|".join(entity_ids),
            "props": "labels|descriptions",
            "languages": "en",
            "format": "json",
        })
        ent_data = http_json(
            f"https://www.wikidata.org/w/api.php?{get_params}",
            headers={"User-Agent": EXTERNAL_UA},
            timeout=5,
        )
        entities = ent_data.get("entities") or {}

        if kind == "movie":
            media_kw = ("film", "movie", "cinema", "animated", "documentary")
        else:
            media_kw = ("television", "tv ", "series", "show", "drama", "anime", "miniseries", "sitcom")

        preferred: list[str] = []
        fallback: list[str] = []
        for eid in entity_ids:
            ent = entities.get(eid) or {}
            en_label = ((ent.get("labels") or {}).get("en") or {}).get("value") or ""
            en_desc = (((ent.get("descriptions") or {}).get("en") or {}).get("value") or "").lower()
            if not en_label:
                continue
            if any(kw in en_desc for kw in media_kw):
                preferred.append(en_label)
            else:
                fallback.append(en_label)

        for label in preferred + fallback:
            _add_unique(titles, seen_titles, label)
            if len(titles) >= 3:
                break
    except Exception as exc:
        log.warning("Wikidata lookup failed for '%s': %s", query, exc)
    return titles


def search_media(kind: str, query: str) -> tuple[list[dict], list[str]]:
    """Search Radarr/Sonarr with native lookup plus CJK -> English auto-matching."""
    is_movie = kind == "movie"
    base_url = RADARR_URL if is_movie else SONARR_URL
    api_key = RADARR_API_KEY if is_movie else SONARR_API_KEY
    lookup_path = "/api/v3/movie/lookup" if is_movie else "/api/v3/series/lookup"
    id_field = "tmdbId" if is_movie else "tvdbId"

    merged: list[dict] = []
    seen_ids: set[int] = set()
    matched_titles: list[str] = []
    seen_matched: set[str] = set()

    def collect(items):
        if not isinstance(items, list):
            return
        for item in items:
            raw_id = item.get(id_field)
            if not raw_id:
                continue
            eid = int(raw_id)
            if eid not in seen_ids:
                seen_ids.add(eid)
                merged.append(item)

    # 1. Native lookup with original query
    try:
        collect(arr_get(base_url, api_key, lookup_path, {"term": query}))
    except Exception as exc:
        if not has_cjk(query):
            raise
        log.warning("Native %s lookup failed for '%s': %s", kind, query, exc)

    # 2. If query contains CJK characters, resolve English/original titles
    if has_cjk(query):
        tmdb_titles, tmdb_ids = resolve_via_tmdb(query, kind)
        for tid in tmdb_ids:
            if is_movie:
                try:
                    collect(arr_get(base_url, api_key, lookup_path, {"term": f"tmdb:{tid}"}))
                except Exception:
                    pass

        wiki_titles = resolve_via_wikidata(query, kind)
        candidate_titles: list[str] = []
        seen_candidates: set[str] = set()
        for t in tmdb_titles + wiki_titles:
            if not has_cjk(t):
                _add_unique(candidate_titles, seen_candidates, t)

        for eng_title in candidate_titles[:3]:
            try:
                res = arr_get(base_url, api_key, lookup_path, {"term": eng_title})
                if isinstance(res, list) and res:
                    _add_unique(matched_titles, seen_matched, eng_title)
                    collect(res)
            except Exception as exc:
                log.warning("Resolved %s lookup failed for '%s': %s", kind, eng_title, exc)

    return merged[:5], matched_titles


def get_existing_series_by_tvdb(tvdb_id: int) -> dict | None:
    """Return the existing Sonarr series dict matching tvdb_id, or None."""
    all_series = arr_get(SONARR_URL, SONARR_API_KEY, "/api/v3/series")
    if isinstance(all_series, list):
        for s in all_series:
            if int(s.get("tvdbId", 0) or 0) == tvdb_id:
                return s
    return None


def lookup_series_by_tvdb(tvdb_id: int) -> dict | None:
    """Reuse cached lookup item or query Sonarr lookup by tvdbId."""
    cached = SEARCH_CACHE.get(f"tv:{tvdb_id}")
    if cached:
        return cached
    results = arr_get(SONARR_URL, SONARR_API_KEY, "/api/v3/series/lookup", {"term": f"tvdb:{tvdb_id}"})
    if isinstance(results, list):
        for item in results:
            if int(item.get("tvdbId", 0) or 0) == tvdb_id:
                cache_set(f"tv:{tvdb_id}", item)
                return item
        if results:
            cache_set(f"tv:{tvdb_id}", results[0])
            return results[0]
    return None


def set_season_episodes_monitored(series_id: int, season_num: int, only_this_season: bool = False):
    """Explicitly monitor episodes via PUT /api/v3/episode/monitor (Sonarr v4 safe)."""
    episodes = arr_get(SONARR_URL, SONARR_API_KEY, "/api/v3/episode", {"seriesId": series_id})
    if not isinstance(episodes, list) or not episodes:
        return
    enable_ids: list[int] = []
    disable_ids: list[int] = []
    for ep in episodes:
        ep_id = ep.get("id")
        if not ep_id:
            continue
        ep_sn = int(ep.get("seasonNumber", -1))
        if ep_sn == season_num:
            enable_ids.append(int(ep_id))
        elif only_this_season:
            disable_ids.append(int(ep_id))
    if disable_ids:
        arr_put(SONARR_URL, SONARR_API_KEY, "/api/v3/episode/monitor", {
            "episodeIds": disable_ids,
            "monitored": False,
        })
    if enable_ids:
        arr_put(SONARR_URL, SONARR_API_KEY, "/api/v3/episode/monitor", {
            "episodeIds": enable_ids,
            "monitored": True,
        })


def send_search_results(chat_id: int, kind: str, query: str):
    try:
        items, matched_titles = search_media(kind, query)
    except Exception as exc:
        send_message(chat_id, f"搜索失败：{exc}")
        return
    if not items:
        hint = ""
        if has_cjk(query) and (not TMDB_API_KEY or TMDB_API_KEY.startswith("<")):
            hint = "\n提示：可尝试输入英文片名，或在 <code>.env</code> 中配置可选的 <code>TMDB_API_KEY</code> 以提升中文匹配率。"
        send_message(
            chat_id,
            f"没有找到与 <b>{query}</b> 匹配的{'电影' if kind == 'movie' else '剧集'}。{hint}",
        )
        return

    buttons = []
    lines = []
    if has_cjk(query) and matched_titles:
        lines.append(f"中文「<b>{query}</b>」→ 英文「<b>{matched_titles[0]}</b>」")
        if len(matched_titles) > 1:
            extra = "、".join(matched_titles[1:])
            lines.append(f"（同时尝试：{extra}）")
        lines.append("")
    lines.append(f"<b>{'电影' if kind == 'movie' else '剧集'}搜索结果：</b>")

    for idx, item in enumerate(items, start=1):
        title = item.get("title", "Unknown")
        year = item.get("year", "")
        ext_id = item.get("tmdbId") if kind == "movie" else item.get("tvdbId")
        if not ext_id:
            continue
        label = f"{idx}. {title} ({year})" if year else f"{idx}. {title}"
        lines.append(label)
        cache_set(f"{kind}:{ext_id}", item)

        if kind == "movie":
            cb_data = f"add:movie:{ext_id}"
            btn_text = f"添加 {label}"[:40]
        else:
            cb_data = f"ts:{ext_id}"
            btn_text = f"选季 {label}"[:40]
        buttons.append([{"text": btn_text, "callback_data": cb_data}])

    if not buttons:
        send_message(chat_id, "搜索结果缺少有效 ID，请换个关键词重试。")
        return

    send_message(chat_id, "\n".join(lines), {"inline_keyboard": buttons})


def send_season_picker(chat_id: int, tvdb_id: int):
    try:
        lookup_item = lookup_series_by_tvdb(tvdb_id)
        if not lookup_item:
            send_message(chat_id, "未找到该剧集的季数信息，请重新搜索。")
            return
        existing = get_existing_series_by_tvdb(tvdb_id)
    except Exception as exc:
        send_message(chat_id, f"获取剧集季数失败：{exc}")
        return

    title = (existing or lookup_item).get("title", "Unknown")
    year = (existing or lookup_item).get("year", "")
    heading = f"{title} ({year})" if year else title

    existing_status: dict[int, dict] = {}
    if existing:
        for s in existing.get("seasons", []):
            sn = int(s.get("seasonNumber", -1))
            if sn > 0:
                stats = s.get("statistics") or {}
                existing_status[sn] = {
                    "monitored": bool(s.get("monitored", False)),
                    "file_count": int(stats.get("episodeFileCount", 0) or 0),
                }

    # Filter out Season 0 (Specials) and sort ascending
    season_nums: set[int] = set()
    for s in lookup_item.get("seasons", []):
        sn = int(s.get("seasonNumber", 0) or 0)
        if sn > 0:
            season_nums.add(sn)
    for sn in existing_status:
        season_nums.add(sn)

    sorted_seasons = sorted(season_nums)
    if not sorted_seasons:
        send_message(chat_id, f"<b>{heading}</b> 暂无可选的常规季（仅 Specials 或信息缺失）。")
        return

    rows: list[list[dict]] = []
    row: list[dict] = []
    for sn in sorted_seasons:
        st = existing_status.get(sn)
        mark = " ✓" if st and (st["monitored"] or st["file_count"] > 0) else ""
        row.append({
            "text": f"第 {sn} 季{mark}",
            "callback_data": f"tss:{tvdb_id}:{sn}",
        })
        if len(row) == TV_BUTTONS_PER_ROW:
            rows.append(row)
            row = []
    if row:
        rows.append(row)

    status_note = "\n（带 ✓ 表示已在 Sonarr 中监控或已有文件，点击可继续补充或重新搜索该季）" if existing else ""
    send_message(
        chat_id,
        f"请选择要下载的季：<b>{heading}</b>{status_note}",
        {"inline_keyboard": rows},
    )


def add_or_search_season(chat_id: int, tvdb_id: int, season_num: int):
    try:
        existing = get_existing_series_by_tvdb(tvdb_id)
    except Exception as exc:
        send_message(chat_id, f"检查 Sonarr 现有剧集失败：{exc}")
        return

    if not existing:
        try:
            lookup_item = lookup_series_by_tvdb(tvdb_id)
            if not lookup_item:
                send_message(chat_id, "未找到该剧集信息，请重新搜索。")
                return
            title = lookup_item.get("title", "Unknown")

            seasons_payload = []
            found_target = False
            for s in lookup_item.get("seasons", []):
                sn = int(s.get("seasonNumber", 0) or 0)
                if sn == season_num:
                    found_target = True
                seasons_payload.append({
                    "seasonNumber": sn,
                    "monitored": (sn == season_num),
                })
            if not found_target:
                seasons_payload.append({"seasonNumber": season_num, "monitored": True})

            # Sonarr v4 safe addOptions: use "firstSeason" with searchForMissingEpisodes=False
            payload = {
                "title": title,
                "tvdbId": tvdb_id,
                "titleSlug": lookup_item.get("titleSlug", str(tvdb_id)),
                "year": lookup_item.get("year", 0),
                "qualityProfileId": SONARR_QUALITY_PROFILE_ID,
                "rootFolderPath": SONARR_ROOT_FOLDER,
                "monitored": True,
                "seasonFolder": True,
                "seasons": seasons_payload,
                "addOptions": {
                    "monitor": "firstSeason",
                    "searchForMissingEpisodes": False,
                },
            }
            created = arr_post(SONARR_URL, SONARR_API_KEY, "/api/v3/series", payload)
            series_id = int(created["id"])

            # Always pop("addOptions") before PUT so Sonarr v4 won't override season flags
            updated = dict(created)
            updated.pop("addOptions", None)
            updated["monitored"] = True
            for s in updated.get("seasons", []):
                s["monitored"] = (int(s.get("seasonNumber", -1)) == season_num)
            arr_put(SONARR_URL, SONARR_API_KEY, f"/api/v3/series/{series_id}", updated)

            # Enforce exact episode-level monitoring in Sonarr v4
            try:
                set_season_episodes_monitored(series_id, season_num, only_this_season=True)
            except Exception as ep_exc:
                log.warning("episode/monitor update warning for series=%s: %s", series_id, ep_exc)

            arr_post(SONARR_URL, SONARR_API_KEY, "/api/v3/command", {
                "name": "SeasonSearch",
                "seriesId": series_id,
                "seasonNumber": season_num,
            })
            send_message(
                chat_id,
                f"已添加到 Sonarr 并触发搜索：<b>{title} 第 {season_num} 季</b>\n（其他季未开启监控）",
            )
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="ignore")[:300]
            send_message(chat_id, f"添加剧集失败 (HTTP {exc.code})：{body}")
        except Exception as exc:
            send_message(chat_id, f"添加剧集失败：{exc}")
        return

    # Series already exists in Sonarr: enable target season WITHOUT unmonitoring others
    try:
        series_id = int(existing["id"])
        title = existing.get("title", "Unknown")
        updated = dict(existing)
        updated.pop("addOptions", None)
        updated["monitored"] = True

        seasons = updated.get("seasons", [])
        found_target = False
        for s in seasons:
            if int(s.get("seasonNumber", -1)) == season_num:
                s["monitored"] = True
                found_target = True
                break
        if not found_target:
            seasons.append({"seasonNumber": season_num, "monitored": True})
        updated["seasons"] = seasons

        arr_put(SONARR_URL, SONARR_API_KEY, f"/api/v3/series/{series_id}", updated)

        try:
            set_season_episodes_monitored(series_id, season_num, only_this_season=False)
        except Exception as ep_exc:
            log.warning("episode/monitor update warning for series=%s: %s", series_id, ep_exc)

        arr_post(SONARR_URL, SONARR_API_KEY, "/api/v3/command", {
            "name": "SeasonSearch",
            "seriesId": series_id,
            "seasonNumber": season_num,
        })
        send_message(
            chat_id,
            f"已开启监控并触发搜索：<b>{title} 第 {season_num} 季</b>\n（原有已监控季保持不变）",
        )
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")[:300]
        send_message(chat_id, f"更新剧集季监控失败 (HTTP {exc.code})：{body}")
    except Exception as exc:
        send_message(chat_id, f"更新剧集季监控失败：{exc}")


def add_movie(chat_id: int, tmdb_id: str):
    item = SEARCH_CACHE.get(f"movie:{tmdb_id}")
    if not item:
        send_message(chat_id, "该条目缓存已过期，请重新搜索。")
        return

    title = item.get("title", "Unknown")
    try:
        payload = {
            "title": title,
            "tmdbId": item["tmdbId"],
            "titleSlug": item.get("titleSlug", str(item["tmdbId"])),
            "year": item.get("year", 0),
            "qualityProfileId": RADARR_QUALITY_PROFILE_ID,
            "rootFolderPath": RADARR_ROOT_FOLDER,
            "monitored": True,
            "addOptions": {"searchForMovie": True},
        }
        arr_post(RADARR_URL, RADARR_API_KEY, "/api/v3/movie", payload)
        send_message(chat_id, f"已添加到 Radarr 并开始搜索资源：<b>{title}</b>")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")[:300]
        if "already been added" in body.lower():
            send_message(chat_id, f"<b>{title}</b> 已经在媒体库里了。")
        else:
            send_message(chat_id, f"添加失败 (HTTP {exc.code})：{body}")
    except Exception as exc:
        send_message(chat_id, f"添加失败：{exc}")


def handle_message(msg: dict):
    user = msg.get("from") or {}
    user_id = user.get("id")
    chat_id = (msg.get("chat") or {}).get("id")
    if not chat_id:
        return
    if not is_authorized(user_id):
        log.warning("Ignored unauthorized message from user_id=%s", user_id)
        return

    text = (msg.get("text") or "").strip()
    if not text:
        return

    if text in ("/start", "/help"):
        send_message(
            chat_id,
            "<b>私有影院点片助手</b>\n\n"
            "• 直接发送中英文片名：选择搜电影或搜剧集\n"
            "• <code>/movie 片名</code>：直接搜电影\n"
            "• <code>/tv 剧名</code>：搜剧集并按季点选下载\n"
            "• <code>/status</code>：查看 Radarr / Sonarr 状态与队列",
        )
        return

    if text == "/status":
        send_message(chat_id, check_status())
        return

    if text.startswith("/movie "):
        send_search_results(chat_id, "movie", text[7:].strip())
        return

    if text.startswith("/tv "):
        send_search_results(chat_id, "tv", text[4:].strip())
        return

    query_id = str(int(time.time() * 1000))[-8:]
    cache_set(f"q:{query_id}", {"query": text})
    keyboard = {
        "inline_keyboard": [
            [
                {"text": "搜电影", "callback_data": f"s:movie:{query_id}"},
                {"text": "搜剧集", "callback_data": f"s:tv:{query_id}"},
            ]
        ]
    }
    send_message(chat_id, f"你想查找 <b>{text}</b> 的哪种类型？", keyboard)


def handle_callback(cb: dict):
    cb_id = cb.get("id", "")
    user_id = (cb.get("from") or {}).get("id")
    msg = cb.get("message") or {}
    chat_id = (msg.get("chat") or {}).get("id")
    data = cb.get("data") or ""

    if not is_authorized(user_id):
        answer_callback(cb_id, "无权限")
        log.warning("Ignored unauthorized callback from user_id=%s", user_id)
        return

    answer_callback(cb_id)
    if not chat_id:
        return

    parts = data.split(":")
    if len(parts) == 3 and parts[0] == "s":
        kind, query_id = parts[1], parts[2]
        cached = SEARCH_CACHE.get(f"q:{query_id}")
        if not cached:
            send_message(chat_id, "搜索请求已过期，请重新发送片名。")
            return
        send_search_results(chat_id, kind, cached["query"])
    elif len(parts) == 3 and parts[0] == "add" and parts[1] == "movie":
        add_movie(chat_id, parts[2])
    elif len(parts) == 2 and parts[0] == "ts" and parts[1].isdigit():
        send_season_picker(chat_id, int(parts[1]))
    elif len(parts) == 3 and parts[0] == "tss" and parts[1].isdigit() and parts[2].isdigit():
        add_or_search_season(chat_id, int(parts[1]), int(parts[2]))


def main():
    if not TOKEN or TOKEN.startswith("<"):
        log.error("TG_BOT_TOKEN 未配置，退出。")
        sys.exit(1)
    if not ALLOWED_USERS:
        log.warning("TG_ALLOWED_USER_IDS 为空，所有请求都将被拒绝。")

    tmdb_state = "enabled" if (TMDB_API_KEY and not TMDB_API_KEY.startswith("<")) else "disabled (Wikidata fallback active)"
    log.info("tg-media-bot started (whitelisted users: %d, TMDB: %s)", len(ALLOWED_USERS), tmdb_state)
    offset = 0
    while True:
        try:
            resp = tg_call("getUpdates", {"offset": offset, "timeout": 25}, timeout=35)
            for update in resp.get("result", []):
                offset = update["update_id"] + 1
                if "message" in update:
                    handle_message(update["message"])
                elif "callback_query" in update:
                    handle_callback(update["callback_query"])
        except Exception as exc:
            log.warning("Polling error: %s", exc)
            time.sleep(3)


if __name__ == "__main__":
    main()
