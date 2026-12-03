"""
羽林决低价活动看板 - 服务端应用
每次有人打开页面时，由服务端现场抓取最新活动数据。
纯标准库实现，无需第三方依赖。
"""
import json
import os
import re
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = "https://www.yulinjue.com"
ROOT = os.path.dirname(os.path.abspath(__file__))
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

# 全局缓存与抓取状态
CACHE = {
    "data": None,          # 当前数据
    "fetching": False,     # 是否正在抓取
    "last_fetch": None,    # 上次抓取完成时间
    "error": None,
}
LOCK = threading.Lock()


# ---------------- 抓取逻辑 ----------------

def http_get(url, timeout=15, retries=2):
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "ignore")
        except Exception:
            if i == retries - 1:
                return None
            time.sleep(0.6 * (i + 1))


def strip_tags(s):
    return re.sub(r"<[^>]+>", " ", s or "")


def clean(s):
    return re.sub(r"\s+", " ", strip_tags(s)).strip()


def guest_prices(text):
    return [float(x) for x in re.findall(r"游客\s*([0-9]+\.[0-9]+)", text) if float(x) > 0]


def parse_list(html):
    out = []
    for chunk in re.findall(r'<li class="activity_line">(.*?)</li>', html, re.S):
        m = re.search(r'href="/activitys/(\d+)\.html"', chunk)
        if not m:
            continue
        aid = m.group(1)
        t = re.search(r"<h2 class=\"text\">(.*?)</h2>", chunk, re.S)
        time_m = re.search(r'<p class="line_time">(.*?)</p>', chunk, re.S)
        spans = re.findall(r"活动地点：\s*<span>(.*?)</span>", chunk, re.S)
        orgs = re.findall(r"组织机构：\s*<span>(.*?)</span>", chunk, re.S)
        fees = re.findall(r"活动费用：(.*?)</p>", chunk, re.S)
        nums = re.search(r'<p class="number">\s*<font>(\d+)</font>\s*/\s*<font>(\d+)</font>', chunk, re.S)
        state = re.search(r'<p class="state\d+"[^>]*>\s*<font>(.*?)</font>', chunk, re.S)
        if not (t and time_m and spans and orgs and fees and nums):
            continue
        fonts = re.findall(r"<font>(.*?)</font>", time_m.group(1), re.S)
        fonts = [clean(f) for f in fonts]
        if len(fonts) < 3:
            continue
        fee_text = clean(fees[0])
        prices = guest_prices(fee_text)
        out.append({
            "id": aid,
            "url": BASE + "/activitys/%s.html" % aid,
            "title": clean(t.group(1)),
            "date": fonts[0],
            "start": fonts[1],
            "end": fonts[2],
            "location": clean(spans[0]),
            "organizer": clean(orgs[0]),
            "fee_text": fee_text,
            "guest_price": min(prices) if prices else None,
            "all_guest_prices": prices,
            "signed": int(nums.group(1)),
            "capacity": int(nums.group(2)),
            "status": clean(state.group(1)) if state else "",
            "list_aa": "AA" in fee_text.upper(),
        })
    return out


def judge_aa(html, list_aa):
    text = clean(html)
    i = text.find("费用及说明")
    j = text.find("活动报名情况")
    block = text[i:j] if (i >= 0 and j > i) else text[:800]
    if "AA付款" in block:
        return "AA付款"
    if re.search(r"(球费.{0,8}AA|AA.{0,8}球费|球费.{0,6}均摊|球费.{0,4}平摊|AA制)", text):
        return "球费AA"
    return "AA付款" if list_aa else "否"


def is_test(a):
    if a["guest_price"] is not None and a["guest_price"] < 5:
        return True
    return bool(re.search(r"测试|test", a["title"], re.I))


def fetch_all():
    """抓取最近5天、每天价格最低且尚未开始的50场活动"""
    today = date.today()
    days = [(today + timedelta(days=d)).isoformat() for d in range(5)]

    # 并发抓取列表页
    tasks = []
    for day in days:
        for page in range(32):
            tasks.append((day, page, "%s/activitys_110000/%d/?date=%s" % (BASE, page, day)))

    by_day = {d: [] for d in days}
    with ThreadPoolExecutor(max_workers=16) as ex:
        futures = {ex.submit(http_get, url): (day, page) for day, page, url in tasks}
        for fut in as_completed(futures):
            day, _ = futures[fut]
            html = fut.result()
            if html:
                by_day[day].extend(parse_list(html))

    # 去重（分页边界可能重复）
    selected = []
    for day in days:
        seen = {}
        for a in by_day[day]:
            seen[a["id"]] = a
        valid = [a for a in seen.values()
                 if a["guest_price"] is not None
                 and not is_test(a)
                 and a["status"] not in ("活动中", "活动结束")]
        valid.sort(key=lambda a: (a["guest_price"], a["start"]))
        top = valid[:50]
        for rank, a in enumerate(top, 1):
            a["rank"] = rank
        selected.extend(top)

    # 并发抓详情判断 AA
    def enrich(a):
        html = http_get(a["url"], timeout=12, retries=1)
        a["aa_type"] = judge_aa(html, a["list_aa"]) if html else ("AA付款" if a["list_aa"] else "否")
        return a

    with ThreadPoolExecutor(max_workers=16) as ex:
        list(ex.map(enrich, selected))

    return {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "source": BASE,
        "days": days,
        "activities": selected,
    }


def do_fetch():
    """后台抓取，更新缓存"""
    with LOCK:
        if CACHE["fetching"]:
            return
        CACHE["fetching"] = True
        CACHE["error"] = None
    try:
        data = fetch_all()
        with LOCK:
            CACHE["data"] = data
            CACHE["last_fetch"] = data["generated_at"]
    except Exception as e:
        with LOCK:
            CACHE["error"] = str(e)
    finally:
        with LOCK:
            CACHE["fetching"] = False


def start_fetch():
    """触发一次抓取（若正在进行则复用）"""
    with LOCK:
        if CACHE["fetching"]:
            return "running"
    t = threading.Thread(target=do_fetch, daemon=True)
    t.start()
    return "started"


# ---------------- HTTP 服务 ----------------

class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body, ctype):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]

        if path in ("/", "/index.html"):
            try:
                with open(os.path.join(ROOT, "index.html"), "rb") as f:
                    self._send(200, f.read(), "text/html; charset=utf-8")
            except Exception as e:
                self._send(500, "index.html not found: %s" % e, "text/plain; charset=utf-8")
            return

        if path == "/api/refresh":
            status = start_fetch()
            self._send(200, json.dumps({"status": status}, ensure_ascii=False), "application/json; charset=utf-8")
            return

        if path == "/api/status":
            with LOCK:
                payload = {
                    "fetching": CACHE["fetching"],
                    "last_fetch": CACHE["last_fetch"],
                    "error": CACHE["error"],
                    "has_data": CACHE["data"] is not None,
                }
            self._send(200, json.dumps(payload, ensure_ascii=False), "application/json; charset=utf-8")
            return

        if path == "/api/data":
            with LOCK:
                data = CACHE["data"]
            self._send(200, json.dumps(data if data else {"activities": [], "days": [], "generated_at": ""},
                                       ensure_ascii=False), "application/json; charset=utf-8")
            return

        if path == "/data/activities.js":
            try:
                with open(os.path.join(ROOT, "data", "activities.js"), "rb") as f:
                    self._send(200, f.read(), "application/javascript; charset=utf-8")
            except Exception:
                self._send(404, "", "text/plain")
            return

        if path in ("/data/activities.json", "/data/venue_geo.json"):
            try:
                with open(os.path.join(ROOT, "data", os.path.basename(path)), "rb") as f:
                    self._send(200, f.read(), "application/json; charset=utf-8")
            except Exception:
                self._send(404, "", "text/plain")
            return

        self._send(404, "Not Found", "text/plain; charset=utf-8")


def main():
    port = int(os.environ.get("PORT", "3000"))
    # 服务启动即抓取一次，避免首屏空白
    threading.Thread(target=do_fetch, daemon=True).start()
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print("Server running on port %d" % port, flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
