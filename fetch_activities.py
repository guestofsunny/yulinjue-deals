"""
羽林决活动抓取脚本
- 抓取最近5天全部活动
- 每天按“游客价(非会员价)”升序取前50场
- 过滤测试数据
- 抓取详情判断 AA 费用类型
- 输出 data/activities.json
"""
import json
import os
import re
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta

import requests
from bs4 import BeautifulSoup

BASE = "https://www.yulinjue.com"
ROOT = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(ROOT, "data")
os.makedirs(DATA_DIR, exist_ok=True)

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
})


def fetch(url, retries=3):
    for i in range(retries):
        try:
            r = SESSION.get(url, timeout=20)
            r.raise_for_status()
            r.encoding = "utf-8"
            return r.text
        except Exception:
            if i == retries - 1:
                return None
            time.sleep(1 + i)


def guest_prices(text):
    """从费用文本提取游客价(非会员价)列表"""
    return [float(x) for x in re.findall(r"游客\s*([0-9]+\.[0-9]+)", text)
            if float(x) > 0]


def parse_list(html):
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for li in soup.select("li.activity_line"):
        a = li.find("a", href=re.compile(r"/activitys/\d+\.html"))
        if not a:
            continue
        title_el = li.select_one("h2.text")
        time_fonts = li.select("p.line_time font")
        loc_ps = li.select("p.line_location")
        num_fonts = li.select("p.number font")
        state_el = li.select_one('p[class^="state"]')
        if not (title_el and len(time_fonts) >= 3 and len(loc_ps) >= 3 and len(num_fonts) >= 2):
            continue
        fee_text = loc_ps[2].get_text(" ", strip=True)
        prices = guest_prices(fee_text)
        out.append({
            "id": re.search(r"/activitys/(\d+)\.html", a["href"]).group(1),
            "url": BASE + a["href"],
            "title": title_el.get_text(strip=True),
            "date": time_fonts[0].get_text(strip=True),
            "start": time_fonts[1].get_text(strip=True),
            "end": time_fonts[2].get_text(strip=True),
            "location": (loc_ps[0].select_one("span").get_text(strip=True)
                         if loc_ps[0].select_one("span") else ""),
            "organizer": (loc_ps[1].select_one("span").get_text(strip=True)
                          if loc_ps[1].select_one("span") else ""),
            "fee_text": fee_text,
            "guest_price": min(prices) if prices else None,
            "all_guest_prices": prices,
            "signed": int(num_fonts[0].get_text(strip=True)),
            "capacity": int(num_fonts[1].get_text(strip=True)),
            "status": state_el.get_text(strip=True) if state_el else "",
            "list_aa": "AA" in fee_text.upper(),
        })
    return out


def parse_detail_aa(html):
    """从详情页判断AA类型: 'AA付款'(全场AA) / '球费AA'(部分AA) / '否'"""
    soup = BeautifulSoup(html, "html.parser")
    text = soup.get_text(" ", strip=True)
    # 费用区块: 判断全场AA付款
    i = text.find("费用及说明")
    j = text.find("活动报名情况")
    fee_block = text[i:j] if i >= 0 and j > i else text[:800]
    if "AA付款" in fee_block:
        return "AA付款"
    # 全文搜索球费AA (活动描述中常见)
    if re.search(r"(球费.{0,8}AA|AA.{0,8}球费|球费.{0,6}均摊|球费.{0,4}平摊|AA制)", text):
        return "球费AA"
    return "否"


def is_test_data(a):
    """过滤测试数据/异常低价"""
    if a["guest_price"] is not None and a["guest_price"] < 5:
        return True
    if re.search(r"测试|test|TEST", a["title"], re.I):
        return True
    return False


def is_started(a):
    """过滤已开始/已结束的活动: 只保留尚未开始的"""
    return a.get("status") in ("活动中", "活动结束")


def main():
    today = date.today()
    days = [(today + timedelta(days=d)).isoformat() for d in range(5)]
    print("目标日期:", days)

    # 1) 抓取全部活动
    by_day = defaultdict(list)
    for day in days:
        page = 0
        while page < 40:
            html = fetch(f"{BASE}/activitys_110000/{page}/?date={day}")
            if not html:
                break
            acts = parse_list(html)
            if not acts:
                break
            by_day[day].extend(acts)
            page += 1
            time.sleep(0.05)
        print(f"  {day}: 抓取 {len(by_day[day])} 场 ({page}页)")

    # 2) 每天筛选: 过滤测试 + 有游客价 + 按价升序取前50
    selected = []
    for day in days:
        valid = [a for a in by_day[day]
                 if a["guest_price"] is not None
                 and not is_test_data(a)
                 and not is_started(a)]
        valid.sort(key=lambda a: (a["guest_price"], a["start"]))
        top = valid[:50]
        for rank, a in enumerate(top, 1):
            a["rank"] = rank
        selected.extend(top)
        print(f"  {day}: 入选 {len(top)} 场, 价格区间 "
              f"¥{top[0]['guest_price']:.1f} ~ ¥{top[-1]['guest_price']:.1f}")

    # 3) 抓详情页判断AA费用
    def enrich(a):
        html = fetch(a["url"], retries=2)
        if html:
            a["aa_type"] = parse_detail_aa(html)
        else:
            a["aa_type"] = "AA付款" if a["list_aa"] else "否"
        return a

    with ThreadPoolExecutor(max_workers=10) as ex:
        futs = {ex.submit(enrich, a): a for a in selected}
        for i, fut in enumerate(as_completed(futs), 1):
            fut.result()
            if i % 20 == 0:
                print(f"  详情抓取进度 {i}/{len(selected)}")

    # 4) 输出
    result = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "source": BASE,
        "days": days,
        "activities": selected,
    }
    out_path = os.path.join(DATA_DIR, "activities.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f"\n已写入 {out_path} ({len(selected)} 场)")

    # 同时生成 JS 数据文件, 供本地 HTML 直接加载(避免 file:// 跨域)
    js_path = os.path.join(DATA_DIR, "activities.js")
    with open(js_path, "w", encoding="utf-8") as f:
        f.write("window.ACTIVITY_DATA = ")
        json.dump(result, f, ensure_ascii=False)
        f.write(";\n")
    print(f"已写入 {js_path}")

    locs = sorted({a["location"] for a in selected if a["location"]})
    with open(os.path.join(DATA_DIR, "venues.json"), "w", encoding="utf-8") as f:
        json.dump(locs, f, ensure_ascii=False, indent=2)
    print(f"涉及球馆 {len(locs)} 个:")
    for loc in locs:
        print("  -", loc)

    # 球馆坐标持久库: 已存在的坐标保留, 只报告新增未记录的球馆
    geo_path = os.path.join(DATA_DIR, "venue_geo.json")
    try:
        with open(geo_path, encoding="utf-8") as f:
            geo = json.load(f)
    except Exception:
        geo = {}
    new_venues = [loc for loc in locs if loc not in geo]
    if new_venues:
        print(f"提示: {len(new_venues)} 个球馆尚无坐标记录（将在网页端地理编码后回填）:")
        for loc in new_venues:
            print("  +", loc)


if __name__ == "__main__":
    main()
