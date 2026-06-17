import requests
from bs4 import BeautifulSoup
import json
import time
import re

# ================================================================
#  NBA 球員資料爬蟲
#  來源 1: UDN NBA  → 球員名單（姓名、球隊、背號、位置、身高、體重）
#  來源 2: Basketball Reference → 真實數據（年齡、經驗、pts/reb/ast）
# ================================================================

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "zh-TW,zh;q=0.9,en-US;q=0.8",
}

BREF_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.basketball-reference.com/",
}

TEAM_MAPPING = {
    "亞特蘭大老鷹": "ATL", "波士頓塞爾提克": "BOS", "布魯克林籃網": "BKN",
    "夏洛特黃蜂": "CHA", "芝加哥公牛": "CHI", "克里夫蘭騎士": "CLE",
    "達拉斯獨行俠": "DAL", "丹佛金塊": "DEN", "底特律活塞": "DET",
    "金州勇士": "GSW", "休士頓火箭": "HOU", "印第安納溜馬": "IND",
    "洛杉磯快艇": "LAC", "洛杉磯湖人": "LAL", "曼斐斯灰熊": "MEM",
    "邁阿密熱火": "MIA", "密爾瓦基公鹿": "MIL", "明尼蘇達灰狼": "MIN",
    "紐奧良鵜鶘": "NOP", "紐約尼克": "NYK", "奧克拉荷馬雷霆": "OKC",
    "奧蘭多魔術": "ORL", "費城76人": "PHI", "鳳凰城太陽": "PHX",
    "波特蘭拓荒者": "POR", "沙加緬度國王": "SAC", "聖安東尼奧馬刺": "SAS",
    "多倫多暴龍": "TOR", "猶他爵士": "UTA", "華盛頓巫師": "WAS"
}

# ----------------------------------------------------------------
# 步驟 1：從 Basketball Reference 抓取全聯盟真實數據
#   回傳 dict，key = 球員英文全名（小寫），value = 數據 dict
# ----------------------------------------------------------------
def fetch_bref_stats():
    print("⏳ [步驟 1/3] 從 Basketball Reference 抓取真實賽季數據...")
    url = "https://www.basketball-reference.com/leagues/NBA_2025_per_game.html"

    resp = requests.get(url, headers=BREF_HEADERS, timeout=15)
    resp.encoding = "utf-8"
    if resp.status_code != 200:
        print(f"  ⚠️  Basketball Reference 回應 {resp.status_code}，將略過真實數據。")
        return {}

    soup = BeautifulSoup(resp.text, "html.parser")
    table = soup.find("table", {"id": "per_game_stats"})
    if not table:
        print("  ⚠️  找不到數據表格。")
        return {}

    stats_map = {}  # name_lower -> dict
    for row in table.select("tbody tr"):
        # 跳過分隔列
        if "thead" in row.get("class", []):
            continue
        name_td = row.find("td", {"data-stat": "name_display"})
        if not name_td:
            continue

        name = name_td.text.strip()
        # 去除 * 標記（名人堂球員）
        name = name.replace("*", "").strip()
        key = name.lower()

        def g(stat):
            td = row.find("td", {"data-stat": stat})
            return td.text.strip() if td else ""

        # 若同一球員有多隊紀錄，取 "TOT"（合計列）優先
        team = g("team_id")
        if key in stats_map and team != "TOT":
            continue

        try:
            pts  = float(g("pts_per_g")  or 0)
            reb  = float(g("trb_per_g")  or 0)
            ast  = float(g("ast_per_g")  or 0)
            age  = int(g("age")          or 0)
            exp_str = g("experience")
            exp  = int(exp_str) if exp_str.isdigit() else 0
        except ValueError:
            continue

        # 雷達圖 scores（0-100）：得分/進攻/助攻/防守/體能（用 stl+blk 代表防守）
        try:
            stl = float(g("stl_per_g") or 0)
            blk = float(g("blk_per_g") or 0)
            fg3 = float(g("fg3_per_g") or 0)
        except ValueError:
            stl = blk = fg3 = 0.0

        scores = [
            min(100, round(pts  / 35 * 100)),         # 得分
            min(100, round(reb  / 14 * 100)),          # 籃板
            min(100, round(ast  / 10 * 100)),          # 助攻
            min(100, round((stl + blk) / 5 * 100)),   # 防守
            min(100, round(fg3  / 4  * 100)),          # 外線
        ]

        stats_map[key] = {
            "pts": pts, "reb": reb, "ast": ast,
            "age": age, "exp": exp,
            "scores": scores,
        }

    print(f"  ✅ 共抓到 {len(stats_map)} 筆球員數據。")
    time.sleep(3)  # 禮貌性延遲，避免對方伺服器限流
    return stats_map


# ----------------------------------------------------------------
# 步驟 2：從 UDN 抓取球員名單
# ----------------------------------------------------------------
def fetch_udn_roster():
    print("⏳ [步驟 2/3] 從 UDN NBA 抓取球員名單...")
    url = "https://tw-nba.udn.com/nba/playerlist"
    resp = requests.get(url, headers=HEADERS, timeout=15)
    resp.encoding = "utf-8"

    soup = BeautifulSoup(resp.text, "html.parser")
    table_body = soup.select_one("table.stable tbody")
    if not table_body:
        print("  ❌ 找不到球員名單表格，請確認網頁結構。")
        return []

    rows = table_body.find_all("tr")
    print(f"  ✅ 找到 {len(rows)} 筆資料。")
    return rows


# ----------------------------------------------------------------
# 步驟 3：合併資料，輸出 playersData.js
# ----------------------------------------------------------------
def build_player_obj(idx, cols, stats_map):
    # --- 姓名 ---
    a_tag = cols[0].find("a")
    name = a_tag.text.strip() if a_tag else cols[0].text.strip()
    if ". " in name:
        name = name.split(". ", 1)[1]

    # --- 球隊 ---
    team_tw = cols[1].text.strip()
    team_id = TEAM_MAPPING.get(team_tw, "FA")

    # --- 基本欄位 ---
    number_str = cols[2].text.strip()
    position   = cols[3].text.strip() or "G"
    height     = cols[4].text.strip()
    weight_str = cols[5].text.strip()

    # --- 對應 Basketball Reference 數據 ---
    key = name.lower()
    bref = stats_map.get(key, {})

    pts = bref.get("pts", 0.0)
    reb = bref.get("reb", 0.0)
    ast = bref.get("ast", 0.0)
    age = bref.get("age", 0)
    exp = bref.get("exp", 0)
    scores = bref.get("scores", [50, 50, 50, 50, 50])

    # 根據得分簡單判斷角色
    if pts >= 18:
        role = "先發"
    elif pts >= 10:
        role = "輪替陣容"
    else:
        role = "板凳"

    return team_id, {
        "id": f"{team_id.lower()}_{idx}",
        "name": name,
        "pos": position,
        "num": int(number_str) if number_str.isdigit() else 0,
        "role": role,
        "stats": {"pts": pts, "reb": reb, "ast": ast},
        "physical": {
            "h": height,
            "w": int(weight_str) if weight_str.isdigit() else 0,
            "age": age,
            "exp": exp,
        },
        "scores": scores,
    }


def scrape():
    # 1. 取得真實數據
    stats_map = fetch_bref_stats()

    # 2. 取得 UDN 名單
    rows = fetch_udn_roster()
    if not rows:
        return

    # 3. 合併
    print("⏳ [步驟 3/3] 合併資料並輸出...")
    all_teams = {abbr: [] for abbr in TEAM_MAPPING.values()}
    matched = 0

    for idx, row in enumerate(rows):
        cols = row.find_all("td")
        if len(cols) < 6:
            continue
        try:
            team_id, player_obj = build_player_obj(idx, cols, stats_map)
            if team_id in all_teams:
                all_teams[team_id].append(player_obj)
                if player_obj["stats"]["pts"] > 0:
                    matched += 1
        except Exception as e:
            print(f"  ⚠️  第 {idx} 列解析失敗：{e}")

    # 移除空球隊
    all_teams = {k: v for k, v in all_teams.items() if v}

    # 輸出 JS
    js_content  = "// 自動生成的全聯盟球員資料庫（數據來源：Basketball Reference）\n\n"
    js_content += f"const playerData = {json.dumps(all_teams, ensure_ascii=False, indent=4)};\n\n"
    js_content += "const allPlayers = [];\n"
    js_content += "Object.values(playerData).forEach(team => allPlayers.push(...team));\n"

    with open("playersData.js", "w", encoding="utf-8") as f:
        f.write(js_content)

    total = sum(len(v) for v in all_teams.values())
    print(f"\n🎉 完成！共 {len(all_teams)} 支球隊、{total} 名球員。")
    print(f"   其中 {matched} 名球員成功對應到 Basketball Reference 真實數據。")
    print(f"   資料已寫入 playersData.js，重整網頁即可生效。")


if __name__ == "__main__":
    scrape()
