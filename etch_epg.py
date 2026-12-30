import gzip
import json
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

# Avalikud EPG allikad (Eesti ja Soome)
URLS = [
    ("EE", "https://epgshare01.online/epgshare01/epg_ripper_EE1.xml.gz"),
    ("FI", "https://epgshare01.online/epgshare01/epg_ripper_FI1.xml.gz"),
]

# Jäta alles ainult kanalid, mille nimi sisaldab mõnda neist märksõnadest (tõstutundetu).
# Kui tahad KÕIKI kanaleid, jäta nimekiri tühjaks: ALLOWED_CHANNELS = []
ALLOWED_CHANNELS = [
    "ETV", "Kanal 2", "TV3", "Duo",
    "Yle TV1", "Yle TV2", "MTV3", "Nelonen", "Yle Teema", "Sub", "TV5", "Liv", "Jim"
]

def parse_xmltv_time(ts: str) -> str:
    """Teisendab XMLTV ajatempli (nt 20261230183000 +0200) ISO formaati."""
    try:
        dt = datetime.strptime(ts[:14], "%Y%m%d%H%M%S")
        if len(ts) >= 20:
            sign = 1 if ts[15] == "+" else -1
            tz_h = int(ts[16:18])
            tz_m = int(ts[18:20])
            tz = timezone(timedelta(hours=sign * tz_h, minutes=sign * tz_m))
            dt = dt.replace(tzinfo=tz)
        else:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.isoformat()
    except Exception:
        return ts

def fetch_and_parse():
    now = datetime.now(timezone.utc)
    cutoff_past = now - timedelta(hours=4)
    cutoff_future = now + timedelta(days=2)

    channels_out = {}
    programmes_out = []

    for country, url in URLS:
        print(f"Laadin alla: {url}")
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw_data = resp.read()
        xml_data = gzip.decompress(raw_data)
        root = ET.fromstring(xml_data)

        valid_ids = set()
        for ch in root.findall("channel"):
            ch_id = ch.attrib.get("id", "")
            name_el = ch.find("display-name")
            name = name_el.text.strip() if name_el is not None and name_el.text else ch_id

            if not ALLOWED_CHANNELS or any(k.lower() in name.lower() for k in ALLOWED_CHANNELS):
                unique_id = f"{country}_{ch_id}"
                valid_ids.add(ch_id)
                channels_out[unique_id] = {
                    "id": unique_id,
                    "name": name,
                    "country": country,
                }

        for prog in root.findall("programme"):
            ch_id = prog.attrib.get("channel", "")
            if ch_id not in valid_ids:
                continue
            start_iso = parse_xmltv_time(prog.attrib.get("start", ""))
            stop_iso = parse_xmltv_time(prog.attrib.get("stop", ""))

            try:
                stop_dt = datetime.fromisoformat(stop_iso)
                start_dt = datetime.fromisoformat(start_iso)
                if stop_dt < cutoff_past or start_dt > cutoff_future:
                    continue
            except Exception:
                continue

            title_el = prog.find("title")
            desc_el = prog.find("desc")
            programmes_out.append({
                "channel": f"{country}_{ch_id}",
                "start": start_iso,
                "stop": stop_iso,
                "title": title_el.text.strip() if title_el is not None and title_el.text else "Pealkiri puudub",
                "desc": desc_el.text.strip() if desc_el is not None and desc_el.text else "",
            })

    result = {
        "updated": now.isoformat(),
        "channels": sorted(channels_out.values(), key=lambda c: (c["country"], c["name"])),
        "programmes": sorted(programmes_out, key=lambda p: p["start"]),
    }

    with open("kava.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False)
    print(f"Valmis! {len(result['channels'])} kanalit, {len(result['programmes'])} saadet.")

if __name__ == "__main__":
    fetch_and_parse()
