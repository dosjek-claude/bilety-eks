"""Pilnuje biletów na spektakl EKS w Teatrze Ateneum i wysyła e-mail."""
import json, os, re, smtplib, sys, time
from datetime import date
from email.message import EmailMessage
from pathlib import Path

import requests
from bs4 import BeautifulSoup, NavigableString, Tag

URL = "https://teatrateneum.pl/?post_type=events&month={}"
SHOW = re.compile(r"[?&]p=61310(?!\d)")  # strona spektaklu EKS
MONTHS_AHEAD = 6
STATE = Path("state.json")


def months():
    today = date.today()
    for i in range(MONTHS_AHEAD):
        y, m = divmod(today.month - 1 + i, 12)
        yield f"{today.year + y}-{m + 1:02d}"


def parse(html, month):
    """Zwraca listę wszystkich wydarzeń ze strony danego miesiąca."""
    events, ev, day, prev = [], None, "??", ""
    for node in BeautifulSoup(html, "html.parser").body.descendants:
        if isinstance(node, Tag):
            if node.name == "a" and ev:
                href = node.get("href", "")
                if SHOW.search(href):
                    ev["eks"] = True
                if node.get_text(strip=True).lower() == "kup bilet" and not ev["closed"]:
                    ev["link"], ev["closed"] = href, True
        elif type(node) is NavigableString and node.strip():
            text = node.strip()
            if re.fullmatch(r"\d{1,2}:\d{2}", text):
                ev = {"date": f"{month}-{day}", "time": text,
                      "eks": False, "link": None, "closed": False}
                events.append(ev)
            elif re.fullmatch(r"\d{1,2}", text):
                prev = text.zfill(2)
            elif prev and re.match(r"(stycz|lut|mar|kwie|maj|czerw|lip|sierp|wrze|paźdz|listop|grud)", text.lower()):
                day, prev = prev, ""
            elif ev and text.lower() == "wyprzedane":
                ev["closed"] = True
    return events


def fetch(month):
    for attempt in range(3):
        try:
            r = requests.get(URL.format(month), timeout=30,
                             headers={"User-Agent": "Mozilla/5.0 (monitor biletow)"})
            r.raise_for_status()
            return r.text
        except requests.RequestException:
            if attempt == 2:
                raise
            time.sleep(10)


def send(subject, body):
    user = os.environ["SMTP_USER"]
    recipients = [a.strip() for a in os.environ["EMAIL_TO"].split(",") if a.strip()]
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as s:
        s.login(user, os.environ["SMTP_PASSWORD"])
        for to in recipients:  # osobno, żeby adresy nie widziały się nawzajem
            msg = EmailMessage()
            msg["Subject"], msg["From"], msg["To"] = subject, user, to
            msg.set_content(body)
            s.send_message(msg)


def main():
    if os.environ.get("TEST_MAIL") == "true":
        send("Test monitora biletów EKS", "Powiadomienia działają.")

    events = [e for m in months() for e in parse(fetch(m), m)]
    if not events:
        sys.exit("Nie odczytano żadnych wydarzeń - strona mogła się zmienić.")

    eks = [e for e in events if e["eks"]]
    for e in eks:
        print(e["date"], e["time"], "DOSTĘPNE" if e["link"] else "brak biletów")
    print(f"Wydarzeń: {len(events)}, w tym EKS: {len(eks)}")

    available = {f'{e["date"]} {e["time"]}': e["link"] for e in eks if e["link"]}
    old = set(json.loads(STATE.read_text())) if STATE.exists() else set()
    new = sorted(set(available) - old)
    if new:
        lines = [f"{k}\n{available[k]}\n" for k in new]
        send("Są bilety na EKS!", "Dostępne terminy:\n\n" + "\n".join(lines))
    # zapis po wysyłce: jeśli mail się nie uda, spróbuje ponownie
    STATE.write_text(json.dumps(sorted(available)))


if __name__ == "__main__":
    main()
