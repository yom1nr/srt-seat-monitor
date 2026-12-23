"""Read-only monitor of the public SRT D-Ticket selection screens.
No login, booking, seat selection, Waiting List enrolment or CAPTCHA solving.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import re
import sys
import time
import urllib.request
import urllib.error
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HOME = "https://dticket.railway.co.th/DTicketPublicWeb/home/Home"
BANGKOK = ZoneInfo("Asia/Bangkok")
STATE_PATH = Path(".monitor-state/state.json")
THAI_MONTHS = ["มกราคม","กุมภาพันธ์","มีนาคม","เมษายน","พฤษภาคม","มิถุนายน","กรกฎาคม","สิงหาคม","กันยายน","ตุลาคม","พฤศจิกายน","ธันวาคม"]
RESTRICTED = ("ผู้พิการ", "สตรีและเด็ก", "เฉพาะสตรี", "เฉพาะผู้หญิง")


@dataclass(frozen=True)
class Watch:
    origins: tuple[str, ...]
    destination: str
    travel_date: date
    passengers: int
    classes: tuple[int, ...]
    trains: tuple[str, ...]


def parse_config(raw: str) -> Watch:
    d = json.loads(raw)
    origins = d["origins"]
    dest = d["destination"]
    travel = date.fromisoformat(d["date"])
    passengers = d.get("passengers", 2)
    classes = d.get("classes", [1,2])
    trains = d.get("trains", [])
    if not isinstance(origins, list) or not 1 <= len(origins) <= 2 or any(not isinstance(s,str) or not s.strip() or len(s)>100 for s in origins):
        raise ValueError("origins")
    if not isinstance(dest,str) or not dest.strip() or len(dest)>100 or dest in origins:
        raise ValueError("destination")
    if type(passengers) is not int or not 1 <= passengers <= 4:
        raise ValueError("passengers")
    if not isinstance(classes,list) or not classes or any(type(c) is not int or c not in (1,2,3) for c in classes):
        raise ValueError("classes")
    if not isinstance(trains,list) or any(not str(t).isdigit() for t in trains):
        raise ValueError("trains")
    return Watch(tuple(dict.fromkeys(s.strip() for s in origins)),dest.strip(),travel,passengers,tuple(sorted(set(classes))),tuple(str(t) for t in trains))


def sha(data) -> str:
    payload = json.dumps(data,ensure_ascii=False,sort_keys=True).encode()
    # Key public cache identifiers with the secret webhook; never persist the secret.
    key = os.getenv("DISCORD_WEBHOOK_URL","").encode()
    return hmac.new(key,payload,hashlib.sha256).hexdigest()


def route_key(w: Watch, origin: str) -> str:
    return sha([origin,w.destination,w.travel_date.isoformat(),w.passengers,w.classes,w.trains])


def read_state() -> dict:
    if not STATE_PATH.exists():
        return {}
    try:
        value = json.loads(STATE_PATH.read_text())
        if isinstance(value,dict):
            return {k: v for k,v in value.items() if isinstance(k,str) and isinstance(v,list) and all(isinstance(x,str) for x in v)}
    except (OSError, ValueError):
        pass
    return {}


def save_state(state: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True,exist_ok=True)
    temp = STATE_PATH.with_suffix(".tmp")
    temp.write_text(json.dumps(state,sort_keys=True))
    temp.replace(STATE_PATH)


def eligible_coach(title: str, active: bool, classes: tuple[int,...]) -> bool:
    """Only trust an enabled bookable class, never merely a 'เลือก' button."""
    m = re.search(r"ชั้น\s*([123])\b", title)
    return bool(active and m and int(m.group(1)) in classes and not any(x in title for x in RESTRICTED))


def new_matches(current: list[dict], previous: list[str]) -> list[dict]:
    known = set(previous)
    return [r for r in current if r["id"] not in known]


def discord_send(webhook: str, content: str) -> None:
    # Restrict destination and do not expose secret URL in errors/logs.
    if not re.fullmatch(r"https://discord(?:app)?\.com/api/webhooks/\d+/[A-Za-z0-9_-]+",webhook):
        raise ValueError("Webhook format invalid")
    payload = json.dumps({"content":content,"allowed_mentions":{"parse":[]}},ensure_ascii=False).encode()
    request = urllib.request.Request(webhook, data=payload, headers={"Content-Type":"application/json","User-Agent":"Personal-SRT-Seat-Monitor/1.0"},method="POST")
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            if not 200 <= response.status < 300:
                raise RuntimeError("Discord delivery failed")
    except (urllib.error.URLError, TimeoutError):
        raise RuntimeError("Discord delivery failed; check the webhook privately") from None


def notify_text(w: Watch, origin: str, found: list[dict]) -> str:
    lines = ["🚆 **SRT Seat Monitor — พบตู้ที่เปิดให้เลือก**",
        f"เส้นทาง: {origin} → {w.destination}",
        f"เดินทาง: {w.travel_date.day} {THAI_MONTHS[w.travel_date.month-1]} {w.travel_date.year+543} | {w.passengers} คน"]
    for r in found[:12]:
        lines.append(f"• ขบวน {r['train']} ({r['dep']} → {r['arr']}) — {r['title']}")
    if len(found)>12:
        lines.append(f"และอีก {len(found)-12} รายการ")
    lines += ["D-Ticket เปิดให้เลือกตู้สำหรับจำนวนผู้โดยสารที่ค้นหา ไม่ได้ยืนยันจำนวนที่ว่างหรือที่นั่งติดกัน; สถานะอาจเปลี่ยนได้", "จองด้วยตัวเอง: https://dticket.railway.co.th"]
    return "\n".join(lines)[:1950]


def select_station(page, field: str, station: str) -> None:
    page.locator(f"#select2-province_{field}_all-container").click()
    page.locator(".select2-search__field:visible").fill(station)
    page.get_by_role("option",name=station,exact=True).click(timeout=10000)


def choose_date(page, travel: date) -> None:
    page.locator("#date_start_all").click()
    expected = f"{THAI_MONTHS[travel.month-1]} {travel.year+543}"
    picker = page.locator(".datepicker:visible")
    # Bootstrap datepicker on observed D-Ticket directly exposes current Thai month/year.
    for _ in range(8):
        head = picker.locator("th.datepicker-switch:visible, th.switch:visible")
        heading = head.first.inner_text(timeout=10000).strip()
        if heading == expected:
            break
        picker.locator("th.next:visible").first.click(timeout=5000)
    else:
        raise RuntimeError("Date outside calendar range")
    day = picker.locator("td.day:not(.old):not(.new):not(.disabled)").get_by_text(str(travel.day),exact=True)
    day.click(timeout=5000)
    expected_field = f"{travel.day:02d}/{travel.month:02d}/{travel.year+543}"
    if page.locator("#date_start_all").input_value() != expected_field:
        raise RuntimeError("Calendar selected wrong date")


def scan_route(context, w: Watch, origin: str) -> list[dict]:
    # A fresh page for each search, within one ordinary browser context so
    # public assets and the cookie preference can be reused between routes.
    page = context.new_page()
    page.set_default_timeout(15000)
    stage = "open-home"
    resource_failures = {}
    js_errors = []

    def request_failed(request):
        kind = request.resource_type
        resource_failures[kind] = resource_failures.get(kind, 0) + 1

    page.on("requestfailed", request_failed)
    page.on("pageerror", lambda _error: js_errors.append(True))

    try:
        print("DEBUG: Opening D-Ticket", flush=True)
        response = page.goto(HOME, wait_until="commit", timeout=60000)
        print("DEBUG: HTTP", response.status if response else "No response", flush=True)
        print("DEBUG: D-Ticket response received", flush=True)
        if response is None or response.status >= 400:
            raise RuntimeError("D-Ticket unavailable")
        stage = "wait-for-search-form"
        print("DEBUG: Waiting for search form", flush=True)
        try:
            page.locator("#select2-province_start_all-container").wait_for(
                state="visible",
                timeout=75000,
            )
        except Exception:
            # Diagnostics ONLY before any personal itinerary has been entered.
            # Never dump source HTML, cookies, request URLs or credentials.
            try:
                info = page.evaluate("""() => ({
                    title: document.title,
                    readyState: document.readyState,
                    nativeSelect: document.querySelectorAll("#province_start_all").length,
                    select2: document.querySelectorAll("#select2-province_start_all-container").length,
                    bookingPanel: document.querySelectorAll("#all-line").length,
                    jqueryLoaded: typeof window.jQuery === "function",
                    select2Loaded: typeof window.jQuery?.fn?.select2 === "function",
                    bodyPreview: (document.body?.innerText || "").replace(/\\s+/g, " ").slice(0, 300)
                })""")
                print("DEBUG: Home diagnostics:", json.dumps(info,ensure_ascii=False),flush=True)
            except Exception as diag_error:
                print("DEBUG: Home diagnostics unavailable:", type(diag_error).__name__,flush=True)
            print("DEBUG: Resource failures:", json.dumps(resource_failures,sort_keys=True),flush=True)
            print("DEBUG: Page JavaScript errors:", len(js_errors),flush=True)
            raise

        print("DEBUG: Search form ready", flush=True)
        stage = "cookie-banner"
        decline = page.get_by_role("button", name="Decline", exact=True)
        try:
            decline.click(timeout=2500)
        except Exception:
            pass
        stage = "select-origin"
        select_station(page,"start",origin)
        print("DEBUG: Origin selected", flush=True)

        stage = "select-destination"
        select_station(page,"end",w.destination)
        print("DEBUG: Destination selected", flush=True)

        stage = "select-date"
        choose_date(page,w.travel_date)
        print("DEBUG: Date selected", flush=True)
        stage = "select-passengers"
        page.locator("#seat_all").select_option(str(w.passengers))
        print("DEBUG: Passenger count selected", flush=True)
        stage = "search-trains"
        page.get_by_role("button",name="ค้นหา",exact=True).click()
        print("DEBUG: Search submitted", flush=True)
        cards = page.locator("#departureTripsList .booking-box:visible")
        cards.first.wait_for(state="visible",timeout=30000)
        trips = cards.evaluate_all("""els => els.map(card => {
            const h = [...card.querySelectorAll("h1")].map(e => e.innerText.trim());
            return {train: h[2], dep: h[0], arr: h[1], active: !!card.querySelector("button.js-choose-trip")};
        })""")
        if not trips or any(not t.get("train") or not str(t["train"]).isdigit() for t in trips):
            raise RuntimeError("Unrecognized trip list")
        print(f"DEBUG: Train cards loaded: {len(trips)}", flush=True)
        matches = []
        for trip in trips:
            number = trip["train"]
            if (w.trains and number not in w.trains) or not trip["active"]:
                continue
            # Separate reads, no concurrent requests and no calls to hidden endpoints.
            stage = "read-coach-options"
            card = cards.filter(has=page.get_by_role("heading",name=number,exact=True))
            card.locator("button.js-choose-trip").click()
            coach_titles = page.locator(".type-choose-class:visible")
            coach_titles.first.wait_for(state="visible",timeout=30000)
            data = coach_titles.evaluate_all("""els => els.map(el => {
                const row = el.closest(".row.no-gutters.align-items-center");
                const button = row?.querySelector("button[data-coach-index]");
                return {title: el.querySelector("h1")?.innerText.trim(),
                        active: !!button && button.classList.contains("js-choose-train-coach")
                        && !button.disabled && button.getAttribute("aria-disabled") !== "true"
                        && button.getBoundingClientRect().width > 0};
            })""")
            if not data or any(not row.get("title") for row in data):
                raise RuntimeError("Unrecognized coach list")
            for row in data:
                if eligible_coach(row["title"],row["active"],w.classes):
                    matches.append({**trip,"title":row["title"],"id":sha([number,row["title"]])})
            # Stop at public coach list. Never click any coach, Waiting List, or seat.
            stage = "return-to-trains"
            page.get_by_role("link",name="ย้อนกลับ",exact=True).click()
            cards.first.wait_for(state="visible")
            coach_titles.first.wait_for(state="hidden",timeout=10000)
            time.sleep(1.5)
        return list({r["id"]:r for r in matches}.values())
    except Exception as error:
        # Report only the safe stage, error type, and standard browser error code.
        print(f"DEBUG: Failure stage: {stage}; type: {type(error).__name__}", flush=True)
        net_error = re.search(r"net::ERR_[A-Z0-9_]+", str(error))
        if net_error:
            print("DEBUG: Browser network error:", net_error.group(0), flush=True)
        raise
    finally:
        page.close()


def main() -> int:
    arg = argparse.ArgumentParser()
    arg.add_argument("--mode", choices=("monitor","dry-run","test-webhook"),default="monitor")
    mode = arg.parse_args().mode
    webhook = os.getenv("DISCORD_WEBHOOK_URL","")
    if mode == "test-webhook":
        try:
            discord_send(webhook,"✅ **SRT Seat Monitor** — ทดสอบการแจ้งเตือนสำเร็จ (ข้อความทดสอบ ไม่ใช่ที่นั่งจริง)")
            print("Test message delivered.")
            return 0
        except Exception:
            print("Test could not be delivered. Check secret/webhook.",file=sys.stderr)
            return 1
    try:
        w = parse_config(os.environ["WATCH_CONFIG"])
    except Exception:
        print("Missing/invalid WATCH_CONFIG secret. See README.",file=sys.stderr)
        return 2
    today = datetime.now(BANGKOK).date()
    if w.travel_date < today:
        print("Travel date passed. No requests sent.")
        return 0
    if (w.travel_date-today).days > 180:
        print("Travel date outside public calendar range.")
        return 2
    if mode == "monitor" and not webhook:
        print("Missing DISCORD_WEBHOOK_URL secret.")
        return 2
    from playwright.sync_api import sync_playwright
    state = read_state()
    errors = 0
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(locale="th-TH", timezone_id="Asia/Bangkok")
        try:
            for i, origin in enumerate(w.origins,start=1):
                key = route_key(w,origin)
                try:
                    found = scan_route(context,w,origin)
                    new = new_matches(found,state.get(key,[]))
                    if mode == "monitor":
                        if new:
                            discord_send(webhook,notify_text(w,origin,new))
                        state[key] = [r["id"] for r in found]
                        save_state(state)
                    print(f"Route {i}: {len(found)} selectable coach options; {len(new)} new.")
                except Exception:
                    # Do not leak itinerary, webhook URL, or page contents to public CI logs.
                    # Treat any ambiguous result as unknown, not full.
                    print(f"Route {i}: check failed/unknown; previous alert state retained.",file=sys.stderr)
                    errors += 1
                    # Stop this cycle on any unexpected response; no bypass/retry.
                    break
                time.sleep(2)
        finally:
            context.close()
            browser.close()
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
