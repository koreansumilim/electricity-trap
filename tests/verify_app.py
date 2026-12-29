#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
누진레이더 — 2027 전기요금 누진제 ‘함정’ · 가전 추가요금 계산기 (electricity-trap) 로컬 검증

실행 (프로젝트 루트 기준):
    python3 tests/verify_app.py

검증 항목
  1) 정적 검사 — 메타(canonical·og:url·google-site-verification·robots) · GoatCounter 1회 ·
     placeholder(광고 자리·TODO) 0건 · 외부 리소스 0건 · 출처/고지문/대가성 문구 ·
     AI 부수익 진단기 배너 · a2hs 자산 · 슈퍼유저 고압 단가(601.3원) 반영 · robots.txt · sitemap.xml
  2) 계산 정확성 — 파이썬 독립 레퍼런스 구현으로 청구액·경계 점프·슈퍼유저 대조
  3) Playwright — 월/계약종류/사용량/연료비/수신료/가전 · localStorage · 복사 ·
     반응형(1280·390·320) 가로 넘침 0 · 콘솔/페이지 오류 0 · 실패 요청 0 · 외부 요청 GoatCounter 외 0 ·
     스크린샷 tests/preview_desktop.png · tests/preview_mobile.png
"""
import functools
import io
import json
import math
import os
import re
import socket
import threading
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
REPORT_PATH = os.path.join(HERE, "report.json")
URL = "https://koreansumilim.github.io/electricity-trap/"
VERIFY_CODE = "mgAqCzNkf-Hafx-MFRhesnmiX5JUXHTx2pTtI01GIb0"
GC_SRC = "//gc.zgo.at/count.js"
GC_DATA = "https://koreansumilim.goatcounter.com/count"
STORAGE_KEY = "kj_power_radar_v1"
DISCLOSURE = "이 포스팅은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다."
COUPANG_URL = "https://link.coupang.com/a/jRMxgH4X1w?subid=webtool"
FINDER = "https://koreansumilim.github.io/ai-income-finder/"

BUNDLED_LIBS = "/workspace/.local/chromium-deps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(BUNDLED_LIBS):
    cur = os.environ.get("LD_LIBRARY_PATH", "")
    if BUNDLED_LIBS not in cur:
        os.environ["LD_LIBRARY_PATH"] = BUNDLED_LIBS + (":" + cur if cur else "")

from playwright.sync_api import sync_playwright  # noqa: E402

results = []
metrics = {}


def check(cid, name, cond, detail=""):
    ok = bool(cond)
    results.append({"id": cid, "name": name, "ok": ok, "detail": str(detail)[:500]})
    print(f"[{'PASS' if ok else 'FAIL'}] {cid} — {name}" + (f" :: {detail}" if detail else ""))
    return ok


# ============================================================================
# 파이썬 독립 레퍼런스 구현 — 초안 JS 엔진과 같은 정의를 독립적으로 다시 쓴 것
# ============================================================================
RATES = {
    "low": {
        "normal": [(200, 910, 120.0), (400, 1600, 214.6), (None, 7300, 307.3)],
        "summer": [(300, 910, 120.0), (450, 1600, 214.6), (None, 7300, 307.3)],
    },
    "high": {
        "normal": [(200, 730, 105.0), (400, 1260, 174.0), (None, 6060, 242.3)],
        "summer": [(300, 730, 105.0), (450, 1260, 174.0), (None, 6060, 242.3)],
    },
}
CLIMATE = 9.0
FUND_RATE = 0.027
VAT_RATE = 0.10
SUPER_RATE = {"low": 736.2, "high": 601.3}
TV_FEE = 2500


def js_round(x):
    return math.floor(x + 0.5)


def floor10(n):
    return math.floor(n / 10) * 10


def ref_bill(kwh, contract="low", month=1, fuel=5, tv=False):
    rates = RATES[contract]["summer" if month in (7, 8) else "normal"]
    b1 = rates[0][0]
    b2 = rates[1][0]
    base = rates[0][1] if kwh <= b1 else (rates[1][1] if kwh <= b2 else rates[2][1])
    super_on = month in (7, 8, 12, 1, 2) and kwh > 1000
    p1 = min(kwh, b1)
    p2 = min(max(kwh - b1, 0), b2 - b1)
    p3 = min(max(kwh - b2, 0), (1000 if super_on else kwh) - b2)
    psu = max(kwh - 1000, 0) if super_on else 0
    e = p1 * rates[0][2] + p2 * rates[1][2] + p3 * rates[2][2] + psu * SUPER_RATE[contract]
    energy = math.floor(e)
    climate = kwh * CLIMATE
    fuel_fee = kwh * fuel
    pre = math.floor(base + energy + climate + fuel_fee)
    vat = js_round(pre * VAT_RATE)
    fund = floor10(pre * FUND_RATE)
    total = floor10(pre + vat + fund)
    tier = 1 if kwh <= b1 else (2 if kwh <= b2 else (4 if super_on else 3))
    return {"base": base, "energy": energy, "climate": climate, "fuel": fuel_fee, "pre": pre,
            "vat": vat, "fund": fund, "total": total, "tier": tier, "superOn": super_on,
            "withTV": total + (TV_FEE if tv else 0)}


# ============================================================================
# 로컬 HTTP 서버
# ============================================================================
class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def start_server():
    port = free_port()
    httpd = ThreadingHTTPServer(("127.0.0.1", port), functools.partial(QuietHandler, directory=ROOT))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{port}"


class Tracker:
    def __init__(self, base):
        self.base = base
        self.console_errors = []
        self.page_errors = []
        self.failed_requests = []
        self.external_requests = []
        self.gc_requests = []
        self.requests = []

    def attach(self, page, label=""):
        page.on("console", lambda m: self.console_errors.append(f"{label}: {m.text}") if m.type == "error" else None)
        page.on("pageerror", lambda e: self.page_errors.append(f"{label}: {e}"))
        page.on("requestfailed", lambda r: None if ("goatcounter" in r.url or "gc.zgo.at" in r.url)
                else self.failed_requests.append(f"{label}: {r.url}"))

        def on_req(r):
            url = r.url
            self.requests.append(url)
            if "goatcounter" in url or "gc.zgo.at" in url:
                self.gc_requests.append(f"{label}: {url}")
                return
            if not (url.startswith(self.base) or url.startswith("data:") or url.startswith("blob:")):
                self.external_requests.append(f"{label}: {url}")
        page.on("request", on_req)


def txt(pg, sel):
    return pg.inner_text(sel).replace("\n", "").replace(" ", "").strip()


def set_month(pg, m):
    pg.select_option("#month-select", str(m))
    pg.wait_for_timeout(40)


def set_kwh(pg, k):
    pg.fill("#kwh-input", str(k))
    pg.wait_for_timeout(40)


def run():
    httpd, base = start_server()
    tracker = Tracker(base)
    try:
        # ================= 정적 검사 =================
        with io.open(os.path.join(ROOT, "index.html"), encoding="utf-8") as fh:
            html = fh.read()
        with urllib.request.urlopen(base + "/index.html", timeout=10) as r:
            check("http_index", "로컬 index.html HTTP 200", r.status == 200 and len(html) > 30000, len(html))

        check("title", "title: 전기요금 누진제 ‘함정’ 계산기 … 누진레이더",
              "<title>전기요금 누진제 ‘함정’ 계산기 — 1kWh에 6,780원 점프? 가전별 추가요금 | 누진레이더</title>" in html)
        check("meta_desc_kw", "description·keywords에 핵심 키워드(전기요금 계산기·누진세 계산기·슈퍼유저 요금·2027 전기요금)",
              all(k in html for k in ["전기요금 계산기", "누진세 계산기", "슈퍼유저 요금", "2027 전기요금", "가전별 추가요금"]))
        check("canonical", "canonical = 배포 URL (1개)", html.count('rel="canonical"') == 1
              and f'<link rel="canonical" href="{URL}">' in html)
        check("og_url", "og:url = 배포 URL", f'<meta property="og:url" content="{URL}">' in html)
        check("og_title_desc", "og:title·og:description·og:site_name·twitter 카드 존재",
              'property="og:title"' in html and 'property="og:description"' in html
              and 'property="og:site_name" content="누진레이더"' in html and 'name="twitter:card"' in html)
        check("google_verify", "google-site-verification 메타 = GSC 실제 값",
              html.count('name="google-site-verification"') == 1 and f'content="{VERIFY_CODE}"' in html)
        check("robots_meta", "robots index,follow · lang=ko", '<meta name="robots" content="index, follow">' in html
              and '<html lang="ko">' in html)
        check("goatcounter_once", "GoatCounter 표준 태그 1회 (koreansumilim) · </body> 직전",
              html.count("data-goatcounter=") == 1
              and f'<script data-goatcounter="{GC_DATA}" async src="{GC_SRC}"></script>\n</body>' in html)
        check("no_placeholders", "placeholder 문구 0건 (광고 자리·TODO·상품 카드 자리·XXXXXX)",
              all(x not in html for x in ["광고 자리", "TODO", "상품 카드 자리", "XXXXXX", "seoullocallab.goatcounter", "Team 4"]))
        html_no_gc = html.replace(f'<script data-goatcounter="{GC_DATA}" async src="{GC_SRC}"></script>', '')
        html_no_gc = html_no_gc.replace(f'<link rel="canonical" href="{URL}">', '')
        check("no_external_resources", "외부 CSS/JS/폰트/이미지 요청 0 (GoatCounter 예외)",
              not re.search(r'<(?:link|script|img)[^>]+(?:href|src)="(?:https?:)?//', html_no_gc)
              and "fonts.googleapis" not in html and "cdn." not in html)
        anchors = re.findall(r'<a [^>]*href="(http[^"]*)"[^>]*>', html)
        check("only_finder_anchor", "본문 외부 링크는 AI 부수익 진단기 배너 1개 + 쿠팡 슬롯 1개", sorted(anchors) == sorted([FINDER, COUPANG_URL]), anchors)
        check("finder_banner", "AI 부수익 진단기 배너: #ai-kit-banner · target=_blank rel=noopener · 문구",
              'id="ai-kit-banner"' in html and f'href="{FINDER}" target="_blank" rel="noopener"' in html
              and "AI 부수익" in html and "1분 무료 진단 해보기" in html)
        check("adsense_removed", "AdSense placeholder 슬롯·data-ad-slot 0건", "data-ad-slot" not in html and "AdSense" not in html)
        check("coupang_slot_active", "쿠팡 파트너스 슬롯 활성: ?subid=webtool 링크 · rel(noopener sponsored) · GoatCounter 클릭 ID",
              'data-aff-slot="coupang-1" aria-label="쿠팡 파트너스 추천 상품">' in html
              and f'href="{COUPANG_URL}"' in html
              and 'target="_blank" rel="noopener sponsored" data-goatcounter-click="coupang:electricity-trap-bottom"' in html)
        check("disclosure_kept", "쿠팡 파트너스 공식 대가성 문구 유지", DISCLOSURE in html and html.count(DISCLOSURE) == 1)
        check("disclaimer", "고지문 유지(참고용 간이 계산 · 실제 고지와 다를 수 있음)",
              "참고용 간이 계산이며 실제 고지·납부 금액과 다를 수 있어요" in html)
        check("sources", "출처: 한전 주택용 요금표(기본공급약관 별표1) · 2026-12-21 2027년 1분기 연료비조정단가 공지(+5.0원)",
              "기본공급약관 별표1" in html and "2026-12-21 2027년 1분기 연료비조정단가 공지(+5.0원/kWh" in html
              and "기후환경요금 9.0원/kWh" in html and "전력산업기반기금 2.7%" in html and "부가가치세 10%" in html)
        check("verified_date", "기준 확인일 2026-12-27 표기", "기준 확인일 2026-12-27" in html)
        check("super_rate_fix", "고압 슈퍼유저 단가 601.3원 반영(초안 오기 수정) · 저압 736.2원",
              "var SUPER_RATE = { low: 736.2, high: 601.3 }" in html
              and "<td>736.2원/kWh</td><td>601.3원/kWh</td>" in html
              and "고압 601.3원" in html and "SUPER_RATE[contract]" in html)
        check("super_rate_used", "슈퍼유저 계산이 계약종류별 단가 사용(SUPER_RATE[state.contract])",
              html.count("SUPER_RATE[state.contract]") == 3 and "pSu * SUPER_RATE[contract]" in html)
        check("rates_constants", "요금 상수: 저압 910/1600/7300·120.0/214.6/307.3 · 고압 730/1260/6060·105.0/174.0/242.3",
              all(k in html for k in ["b:200, base:910, r:120.0", "b:400, base:1600, r:214.6", "base:7300, r:307.3",
                                      "b:200, base:730, r:105.0", "b:400, base:1260, r:174.0", "base:6060, r:242.3",
                                      "b:300, base:910, r:120.0", "b:450, base:1600, r:214.6"]))
        check("storage_key", "localStorage 키 kj_power_radar_v1 유지", f"var KEY = '{STORAGE_KEY}';" in html)
        check("a2hs_markup", "a2hs 슬롯 · a2hs.js 로드 · manifest/apple-touch-link",
              'class="a2hs-slot" data-a2hs data-a2hs-lang="ko"' in html and '<script src="a2hs.js"></script>' in html
              and '<link rel="manifest" href="manifest.webmanifest">' in html
              and '<link rel="apple-touch-icon" href="icons/apple-touch-icon.png">' in html)
        check("a2hs_shared_bytes", "a2hs.js = projects/shared/a2hs.js 와 바이트 동일",
              open(os.path.join(ROOT, "a2hs.js"), "rb").read() == open("/workspace/projects/shared/a2hs.js", "rb").read())
        check("assets_exist", "favicon.svg · icons 3종 · manifest.webmanifest 존재",
              all(os.path.isfile(os.path.join(ROOT, p)) for p in
                  ["favicon.svg", "icons/icon-192.png", "icons/icon-512.png", "icons/apple-touch-icon.png", "manifest.webmanifest"]))
        with urllib.request.urlopen(base + "/manifest.webmanifest", timeout=10) as r:
            mf = json.loads(r.read().decode())
        check("manifest", "manifest: name·short_name 누진레이더 · display standalone · icons 2종",
              "누진레이더" in mf["name"] and mf["display"] == "standalone" and len(mf["icons"]) == 2 and mf["lang"] == "ko")

        with urllib.request.urlopen(base + "/robots.txt", timeout=10) as r:
            robots = r.read().decode()
        check("robots_txt", "robots.txt: Allow / + Sitemap URL",
              "User-agent: *" in robots and "Allow: /" in robots and f"Sitemap: {URL}sitemap.xml" in robots)
        sitemap = urllib.request.urlopen(base + "/sitemap.xml", timeout=10).read().decode()
        root = ET.fromstring(sitemap)
        ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        locs = [u.find("sm:loc", ns).text for u in root.findall("sm:url", ns)]
        check("sitemap_xml", "sitemap.xml: URL 1개 = 배포 URL · lastmod 2026-12-27",
              locs == [URL] and "<lastmod>2026-12-27</lastmod>" in sitemap)
        check("nojekyll", ".nojekyll 존재", os.path.isfile(os.path.join(ROOT, ".nojekyll")))

        # 레퍼런스 자체 sanity (1팀 초안 회귀값)
        check("ref_default", "레퍼런스: 1월·저압·450kWh → 108,050원",
              ref_bill(450, "low", 1)["total"] == 108050, ref_bill(450, "low", 1)["total"])
        check("ref_summer", "레퍼런스: 7월·저압·450kWh → 85,740원 · 고압 → 73,420원",
              ref_bill(450, "low", 7)["total"] == 85740 and ref_bill(450, "high", 7)["total"] == 73420)
        check("ref_boundary", "레퍼런스: 400 → 83,530 · 401 → 90,310 (+6,780)",
              ref_bill(400, "low", 1)["total"] == 83530 and ref_bill(401, "low", 1)["total"] == 90310
              and ref_bill(401, "low", 1)["total"] - ref_bill(400, "low", 1)["total"] == 6780)
        check("ref_super_low", "레퍼런스: 1월·저압·1,100kWh → 391,760원 (슈퍼유저 736.2원)",
              ref_bill(1100, "low", 1)["total"] == 391760 and ref_bill(1100, "low", 1)["superOn"])
        check("ref_super_high", "레퍼런스: 1월·고압·1,100kWh → 318,670원 (슈퍼유저 601.3원)",
              ref_bill(1100, "high", 1)["total"] == 318670)
        check("ref_super_summer", "레퍼런스: 7월·고압·1,050kWh → 슈퍼유저 50kWh × 601.3원",
              ref_bill(1050, "high", 7)["superOn"] and ref_bill(1050, "high", 7)["tier"] == 4)
        check("ref_no_super_spring", "레퍼런스: 3월 1,100kWh → 슈퍼유저 미적용(3구간)",
              not ref_bill(1100, "low", 3)["superOn"] and ref_bill(1100, "low", 3)["tier"] == 3)
        check("ref_fuel_zero", "레퍼런스: 연료비 0원이면 fuelFee 0",
              ref_bill(450, "low", 1, fuel=0)["fuel"] == 0)
        check("ref_tv", "레퍼런스: TV 수신료 2,500원 합산", ref_bill(450, "low", 1, tv=True)["withTV"] == 108050 + 2500)

        with sync_playwright() as p:
            browser = p.chromium.launch()

            # ===================== Mobile 390 =====================
            ctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR",
                                      timezone_id="Asia/Seoul",
                                      permissions=["clipboard-read", "clipboard-write"])
            pg = ctx.new_page()
            tracker.attach(pg, "mobile")
            pg.goto(base + "/index.html", wait_until="networkidle")
            pg.wait_for_timeout(120)

            # 기본값: 12월(오늘 2026-12-27) · 저압 · 450kWh
            check("run_default_month", "기본 월 = 현재 월(12월)", pg.input_value("#month-select") == "12", pg.input_value("#month-select"))
            want = ref_bill(450, "low", 12)["total"]
            check("run_default_bill", f"기본 12월·저압·450kWh → {want:,}원",
                  txt(pg, "#bill-total") == f"{want:,}원", txt(pg, "#bill-total"))
            check("run_default_tier", "기본 배지 = 3구간", txt(pg, "#tier-badge") == "3구간", txt(pg, "#tier-badge"))
            check("run_scenario", "시나리오 문구: 12월 · 주택용 저압 · 450kWh",
                  txt(pg, "#res-scenario") == "12월·주택용저압·450kWh", txt(pg, "#res-scenario"))

            # 1월 450 → 108,050
            set_month(pg, 1); set_kwh(pg, 450)
            check("run_jan450", "1월·저압·450kWh → 108,050원", txt(pg, "#bill-total") == "108,050원", txt(pg, "#bill-total"))
            brk = pg.inner_text("#bill-break")
            check("run_break_lines", "내역: 기본요금 7,300 · 전력량요금 82,285 · 기후 4,050 · 연료 2,250 · VAT 9,589 · 기금 2,580",
                  all(x in brk for x in ["7,300원", "82,285원", "4,050원", "2,250원", "9,589원", "2,580원"]),
                  brk.replace("\n", " | ")[:260])
            check("run_break_sub", "구간별 내역: 1구간 200kWh×120 · 2구간 200kWh×214.6 · 3구간 50kWh×307.3",
                  all(x in brk for x in ["200kWh × 120원", "200kWh × 214.6원", "50kWh × 307.3원"]))

            # 7월 450 → 85,740
            set_month(pg, 7)
            check("run_jul450", "7월·저압·450kWh → 85,740원", txt(pg, "#bill-total") == "85,740원", txt(pg, "#bill-total"))
            check("run_jul_tier", "7월 450kWh는 2구간(하계 완화)", txt(pg, "#tier-badge") == "2구간", txt(pg, "#tier-badge"))

            # 고압 7월 450 → 73,420
            pg.click('#contract-seg button[data-contract="high"]'); pg.wait_for_timeout(40)
            check("run_high_jul450", "7월·고압·450kWh → 73,420원", txt(pg, "#bill-total") == "73,420원", txt(pg, "#bill-total"))
            pg.click('#contract-seg button[data-contract="low"]'); pg.wait_for_timeout(40)

            # 경계 400 → 401
            set_month(pg, 1); set_kwh(pg, 400)
            check("run_400", "1월·저압·400kWh → 83,530원", txt(pg, "#bill-total") == "83,530원", txt(pg, "#bill-total"))
            set_kwh(pg, 401)
            check("run_401", "401kWh → 90,310원 (점프 6,780원)", txt(pg, "#bill-total") == "90,310원", txt(pg, "#bill-total"))
            check("run_trap_6780", "경계 경고에 6,780원 표시", "6,780" in pg.inner_text("#trap-note"), pg.inner_text("#trap-note")[:200])
            set_kwh(pg, 395)
            check("run_near_boundary", "395kWh: 경계 5kWh 전 경고 + 6,780 점프",
                  "6,780" in pg.inner_text("#trap-note") and "5kWh" in pg.inner_text("#trap-note"), pg.inner_text("#trap-note")[:200])

            # 1,000kWh 경계 · 슈퍼유저
            set_kwh(pg, 1000)
            check("run_1000", "1월·저압·1,000kWh → 307,220원", txt(pg, "#bill-total") == "307,220원", txt(pg, "#bill-total"))
            check("run_1000_tier", "1,000kWh 정확히 → 3구간(슈퍼유저 아님)", txt(pg, "#tier-badge") == "3구간", txt(pg, "#tier-badge"))
            set_month(pg, 7)
            check("run_1000_jul", "7월·저압·1,000kWh → 291,320원", txt(pg, "#bill-total") == "291,320원", txt(pg, "#bill-total"))
            set_month(pg, 1)
            set_kwh(pg, 1100)
            check("run_1100_super", "1월·저압·1,100kWh → 391,760원 · 슈퍼유저 배지",
                  txt(pg, "#bill-total") == "391,760원" and "슈퍼유저" in txt(pg, "#tier-badge"), txt(pg, "#tier-badge"))
            check("run_super_break_low", "슈퍼유저 내역: 100kWh × 736.2원",
                  "100kWh × 736.2원" in pg.inner_text("#bill-break"))
            # 고압 슈퍼유저(오기 수정 확인)
            pg.click('#contract-seg button[data-contract="high"]'); pg.wait_for_timeout(60)
            check("run_1100_high_super", "1월·고압·1,100kWh → 318,670원 · 슈퍼유저 601.3원",
                  txt(pg, "#bill-total") == "318,670원" and "100kWh × 601.3원" in pg.inner_text("#bill-break"),
                  txt(pg, "#bill-total"))
            set_month(pg, 3)
            check("run_1100_march_nosuper", "3월 1,100kWh(고압) → 슈퍼유저 미적용 3구간",
                  txt(pg, "#tier-badge") == "3구간" and txt(pg, "#bill-total") == f"{ref_bill(1100, 'high', 3)['total']:,}원",
                  txt(pg, "#bill-total"))
            pg.click('#contract-seg button[data-contract="low"]'); pg.wait_for_timeout(40)
            set_month(pg, 1); set_kwh(pg, 450)

            # 사용량별 표
            rows = pg.eval_on_selector_all("#bill-table tbody tr", "els => els.map(e => e.innerText.replace(/\\s+/g,' ').trim())")
            exp_rows = [100, 200, 300, 400, 450, 500, 600, 800, 1000]
            ok_rows = len(rows) == 9
            for row, k in zip(rows, exp_rows):
                b = ref_bill(k, "low", 1)["total"]
                jump = ref_bill(k + 1, "low", 1)["total"] - b
                digits = row.replace(",", "")
                ok_rows = ok_rows and str(b) in digits and f"+{jump}" in digits
            check("run_table", "사용량별 표 9행 = 레퍼런스(청구액·1kWh 더 쓰면)", ok_rows, rows[:2])
            check("run_table_hl", "현재 사용량(450) 행 하이라이트", pg.locator("#bill-table tbody tr.hl").count() == 1)

            # 연료비조정단가 · TV 수신료
            pg.locator("details summary", has_text="고급 설정").first.click(); pg.wait_for_timeout(80)
            check("run_adv_details", "고급 설정 details 열림 · 연료비조정단가 입력 노출", pg.locator("#fuel-input").is_visible())
            pg.fill("#fuel-input", "0"); pg.wait_for_timeout(60)
            check("run_fuel0", "연료비 0원 → 레퍼런스 일치", txt(pg, "#bill-total") == f"{ref_bill(450, 'low', 1, fuel=0)['total']:,}원", txt(pg, "#bill-total"))
            pg.fill("#fuel-input", "5"); pg.wait_for_timeout(60)
            pg.check("#tv-chk"); pg.wait_for_timeout(60)
            check("run_tv", "TV 수신료 체크 → +2,500원", txt(pg, "#bill-total") == "110,550원", txt(pg, "#bill-total"))
            pg.uncheck("#tv-chk"); pg.wait_for_timeout(60)

            # 가전 추가요금
            app_text = pg.inner_text("#app-result")
            check("run_app_mat", "전기장판 200W×8h×30일 → 월 48.0kWh 표시", "48.0kWh" in app_text, app_text[:200])
            pg.select_option("#app-select", "heater"); pg.wait_for_timeout(60)
            app_text = pg.inner_text("#app-result")
            want_after = ref_bill(450 + 240, "low", 1)["total"]
            check("run_app_heater", f"온풍기 2,000W×4h×30일 = 240kWh → 합계 {want_after:,}원",
                  "240.0kWh" in app_text and f"{want_after:,}원" in app_text, app_text[:240])

            # localStorage 저장/복원
            saved = pg.evaluate(f"JSON.parse(localStorage.getItem('{STORAGE_KEY}'))")
            check("run_storage_saved", "localStorage 저장: contract low · month 1 · kwh 450 · fuel 5 · appId heater",
                  saved and saved.get("contract") == "low" and saved.get("month") == 1 and saved.get("kwh") == 450
                  and saved.get("fuel") == 5 and saved.get("appId") == "heater", saved)
            pg.reload(wait_until="networkidle"); pg.wait_for_timeout(100)
            check("run_storage_restore", "새로고침 후 복원: 1월·450kWh → 108,050원",
                  pg.input_value("#month-select") == "1" and txt(pg, "#bill-total") == "108,050원", txt(pg, "#bill-total"))

            # 복사 버튼
            pg.click("#btn-copy"); pg.wait_for_timeout(150)
            clip = pg.evaluate("navigator.clipboard.readText()")
            check("run_copy", "결과 복사: 클립보드에 1월·저압·450kWh·108,050원·#누진레이더",
                  "1월" in clip and "450kWh" in clip and "108,050원" in clip and "#누진레이더" in clip, clip[:120])
            check("run_toast", "복사 후 토스트 표시", pg.locator("#toast.show").count() == 1)

            # 레이아웃·슬롯·배너
            sw = pg.evaluate("document.documentElement.scrollWidth"); iw = pg.evaluate("window.innerWidth")
            check("run_mobile_hscroll", "모바일 390 가로 스크롤 0", sw <= iw, f"{sw}/{iw}")
            check("run_coupang_slot_ui", "쿠팡 슬롯 화면 노출 · ?subid=webtool 링크 · 대가성 문구",
                  pg.locator('[data-aff-slot="coupang-1"]').is_visible()
                  and pg.locator('[data-aff-slot="coupang-1"] a.aff-card').get_attribute("href") == COUPANG_URL
                  and pg.locator('[data-aff-slot="coupang-1"] a.aff-card').get_attribute("data-goatcounter-click") == "coupang:electricity-trap-bottom"
                  and DISCLOSURE in pg.inner_text('[data-aff-slot="coupang-1"]'))
            check("run_no_ad_visible", "화면에 '광고 자리'·TODO 텍스트 없음",
                  "광고 자리" not in pg.inner_text("body") and "TODO" not in pg.inner_text("body"))
            check("run_ai_banner_visible", "AI 부수익 진단기 배너 노출 · href/rel/target",
                  pg.locator("#ai-kit-banner").is_visible()
                  and pg.locator("#ai-kit-cta").get_attribute("href") == FINDER
                  and pg.locator("#ai-kit-cta").get_attribute("target") == "_blank"
                  and pg.locator("#ai-kit-cta").get_attribute("rel") == "noopener")
            check("run_a2hs_button", "a2hs '홈 화면에 추가' 버튼 노출 1개",
                  pg.locator(".a2hs-slot .a2hs-btn").count() == 1 and pg.locator(".a2hs-slot .a2hs-btn").is_visible()
                  and "홈 화면에 추가" in pg.locator(".a2hs-slot .a2hs-btn").inner_text())
            check("run_footer", "푸터 고지문·기준 확인일 2026-12-27 노출",
                  "참고용 간이 계산이며 실제 고지·납부 금액과 다를 수 있어요" in pg.inner_text("footer")
                  and "2026-12-27" in pg.inner_text("footer"))
            check("run_faq", "FAQ details 5문항(+고급 설정 1) · 첫 FAQ 항목 열림",
                  pg.locator("details").count() == 6 and pg.locator("details[open]").count() == 1
                  and pg.locator("details").nth(1).get_attribute("open") is not None,
                  pg.locator("details").count())
            check("run_gc_script_dom", "GoatCounter 스크립트 DOM 1개 · window.goatcounter 초기화",
                  pg.locator(f'script[data-goatcounter="{GC_DATA}"]').count() == 1
                  and pg.evaluate("typeof window.goatcounter === 'object' && typeof window.goatcounter.count === 'function'"))
            pg.screenshot(path=os.path.join(HERE, "preview_mobile.png"), full_page=True)

            # 320px 최소 폭
            pg.set_viewport_size({"width": 320, "height": 700}); pg.wait_for_timeout(120)
            sw320 = pg.evaluate("document.documentElement.scrollWidth"); iw320 = pg.evaluate("window.innerWidth")
            check("run_mobile320_hscroll", "모바일 320 가로 스크롤 0", sw320 <= iw320, f"{sw320}/{iw320}")
            pg.set_viewport_size({"width": 390, "height": 844})
            ctx.close()

            # ===================== Desktop 1280 =====================
            ctx2 = browser.new_context(viewport={"width": 1280, "height": 900}, locale="ko-KR", timezone_id="Asia/Seoul")
            pg2 = ctx2.new_page()
            tracker.attach(pg2, "desktop")
            pg2.goto(base + "/index.html", wait_until="networkidle")
            pg2.wait_for_timeout(100)
            sw = pg2.evaluate("document.documentElement.scrollWidth"); iw = pg2.evaluate("window.innerWidth")
            check("run_desktop_hscroll", "데스크톱 1280 가로 스크롤 0", sw <= iw, f"{sw}/{iw}")
            wrap_w = pg2.evaluate("Math.round(document.querySelector('main.wrap').getBoundingClientRect().width)")
            check("run_desktop_wrap", "데스크톱 본문 폭 720px 이내 중앙 정렬", wrap_w <= 720, wrap_w)
            check("run_desktop_default", f"데스크톱 기본값 12월·저압·450kWh → {ref_bill(450, 'low', 12)['total']:,}원",
                  txt(pg2, "#bill-total") == f"{ref_bill(450, 'low', 12)['total']:,}원", txt(pg2, "#bill-total"))
            pg2.screenshot(path=os.path.join(HERE, "preview_desktop.png"), full_page=True)
            ctx2.close()

            # ===================== 네트워크 위생 =====================
            check("net_console", "콘솔 에러 0", len(tracker.console_errors) == 0, tracker.console_errors[:3])
            check("net_pageerror", "페이지 예외 0", len(tracker.page_errors) == 0, tracker.page_errors[:3])
            check("net_failed", "실패 요청 0 (GoatCounter 제외)", len(tracker.failed_requests) == 0, tracker.failed_requests[:3])
            check("net_external", "외부 요청 GoatCounter 외 0건", len(tracker.external_requests) == 0, tracker.external_requests[:5])
            gc_hosts = {r.split(": ", 1)[1].split("?")[0] for r in tracker.gc_requests}
            check("net_goatcounter", "GoatCounter 요청 실제 발생(count.js 또는 count beacon)",
                  any("gc.zgo.at/count.js" in u for u in gc_hosts) or any("goatcounter.com/count" in u for u in gc_hosts),
                  sorted(gc_hosts))
            metrics["requests_total"] = len(tracker.requests)
            metrics["goatcounter_requests"] = len(tracker.gc_requests)

            browser.close()
    finally:
        try:
            httpd.shutdown(); httpd.server_close()
        except Exception:
            pass

    passed = sum(1 for r in results if r["ok"])
    failed = [r for r in results if not r["ok"]]
    report = {"total": len(results), "passed": passed, "failed": len(failed), "results": results,
              "metrics": metrics,
              "generated_at": datetime.now(timezone(timedelta(hours=9))).isoformat()}
    with io.open(REPORT_PATH, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    print(f"\n== {passed}/{len(results)} passed ==")
    for f in failed:
        print("FAILED:", f["id"], f["name"], "::", f["detail"])
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(run())
