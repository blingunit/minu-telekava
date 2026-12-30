import gzip
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

URLS = [
    ("FI", "https://epgshare01.online/epgshare01/epg_ripper_FI1.xml.gz"),
]

ESTONIAN_CHANNELS = [
    "ETV", "ETV2", "Kanal 2", "TV3", "TV3.ee", "TV6", "TV6.ee",
    "Duo Drama", "Duo Crime", "Duo Comedy", "Duo Star",
]

FINNISH_CHANNELS = [
    # --- SOOME: PERUSKANAVAT ---
    "YLE TV1", "YLE TV2", "MTV3", "Nelonen", "JIM", "MTV Sub", "Liv",
    "Kutonen", "TLC", "Star Channel", "Hero", "Frii", "National Geographic",
    "Eveo", "TV 5", "TV5", "Yle Teema", "MTV Ava", "Viaplay TV Finland",

    # --- SOOME: URHEILU ---
    "Eurosport 1", "Eurosport 2", "MTV Max", "MTV Urheilu", "MTV Liiga",
    "V Sport", "Viaplay 1 Urheilu", "Viaplay 2 Urheilu", "Viaplay 3 Urheilu",
    "Extreme Sports Channel", "TotoTV",

    # --- SOOME: ELOKUVAT & V FILM ---
    "MTV Aitio", "MTV Viihde", "V Film",

    # --- SOOME: MTV KATSOMO & SARJAT ---
    "MTV Juniori", "SF-kanalen", "Disney Channel", "Cartoon Network",

    # --- SOOME: DOKUMENTIT ---
    "Animal Planet", "Discovery Channel", "Discovery Science",
    "Investigation Discovery", "History", "Travel Channel",
    "Viasat History", "Viasat Explore", "Viasat Nature", "BBC Earth Nordics",
]


def parse_xmltv_time(ts: str) -> str:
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


def fetch_kava_ee(cutoff_past, cutoff_future):
    print("Laadin alla Eesti kava: https://www.kava.ee/telekava")
    ee_channels = {}
    ee_programmes = []

    try:
        req = urllib.request.Request(
            "https://www.kava.ee/telekava",
            headers={"User-Agent": "Mozilla/5.0"},
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
    except Exception as e:
        print(f"Viga kava.ee laadimisel: {e}")
        return ee_channels, ee_programmes

    # 1. Leiame HTML-ist kanalite UUID ja nime paarid (logo URL-is on UUID, alt-tekstis nimi)
    uuid_to_name = {}
    for m in re.finditer(
        r'channel-logos/web/([0-9a-f-]{36})/logo\.webp[^>]*alt="([^"]+)"',
        html,
    ):
        ch_uuid, ch_name = m.group(1), m.group(2).strip()
        uuid_to_name[ch_uuid] = ch_name

    # Teisaldame ka Next.js skriptide sisu lahti (eemaldame escape-kaldkriipsud)
    unescaped = html.replace('\\"', '"')

    # Leiame soovitud Eesti kanalite UUID-id
    wanted_lower = {c.lower() for c in ESTONIAN_CHANNELS}
    selected_uuids = {}
    for ch_uuid, ch_name in uuid_to_name.items():
        if ch_name.lower() in wanted_lower:
            selected_uuids[ch_uuid] = ch_name

    # 2. Otsime programmes JSON-ploki
    m_prog = re.search(r'"programmes"\s*:\s*(\{.*?\})\s*,\s*"[a-zA-Z_]+"', unescaped)
    if not m_prog:
        # Varumeetod: otsime iga valitud UUID kaupa saateid otse tekstist
        print(f"Leitud Eesti kanaleid HTML-ist: {len(selected_uuids)}")
        for ch_uuid, ch_name in selected_uuids.items():
            unique_id = f"EE_{ch_uuid}"
            ee_channels[unique_id] = {
                "id": unique_id,
                "name": ch_name,
                "country": "EE",
            }
            pos = unescaped.find(f'"{ch_uuid}":[')
            if pos == -1:
                continue
            arr_start = unescaped.find("[", pos)
            arr_end = unescaped.find("]", arr_start)
            if arr_start == -1 or arr_end == -1:
                continue
            try:
                items = json.loads(unescaped[arr_start:arr_end + 1])
                for item in items:
                    start_iso = item.get("start_ts", "")
                    stop_iso = item.get("end_ts", "")
                    if not start_iso or not stop_iso:
                        continue
                    stop_dt = datetime.fromisoformat(stop_iso.replace("Z", "+00:00"))
                    start_dt = datetime.fromisoformat(start_iso.replace("Z", "+00:00"))
                    if stop_dt < cutoff_past or start_dt > cutoff_future:
                        continue
                    ee_programmes.append({
                        "channel": unique_id,
                        "start": start_iso,
                        "stop": stop_iso,
                        "title": item.get("title", "Pealkiri puudub"),
                        "desc": item.get("description", "") or "",
                    })
            except Exception as e:
                print(f"Viga kanali {ch_name} lugemisel: {e}")
    else:
        try:
            prog_dict = json.loads(m_prog.group(1))
            for ch_uuid, items in prog_dict.items():
                if ch_uuid not in selected_uuids:
                    continue
                ch_name = selected_uuids[ch_uuid]
                unique_id = f"EE_{ch_uuid}"
                ee_channels[unique_id] = {
                    "id": unique_id,
                    "name": ch_name,
                    "country": "EE",
                }
                for item in items:
                    start_iso = item.get("start_ts", "")
                    stop_iso = item.get("end_ts", "")
                    if not start_iso or not stop_iso:
                        continue
                    try:
                        stop_dt = datetime.fromisoformat(stop_iso.replace("Z", "+00:00"))
                        start_dt = datetime.fromisoformat(start_iso.replace("Z", "+00:00"))
                        if stop_dt < cutoff_past or start_dt > cutoff_future:
                            continue
                    except Exception:
                        continue
                    ee_programmes.append({
                        "channel": unique_id,
                        "start": start_iso,
                        "stop": stop_iso,
                        "title": item.get("title", "Pealkiri puudub"),
                        "desc": item.get("description", "") or "",
                    })
        except Exception as e:
            print(f"JSON parsimise viga kava.ee-s: {e}")

    print(f"Eesti (kava.ee): {len(ee_channels)} kanalit, {len(ee_programmes)} saadet.")
    return ee_channels, ee_programmes


def fetch_and_parse():
    now = datetime.now(timezone.utc)
    cutoff_past = now - timedelta(hours=4)
    cutoff_future = now + timedelta(days=2)

    channels_out = {}
    programmes_out = []

    # 1. Soome kanalid (XMLTV)
    for country, url in URLS:
        print(f"Laadin alla: {url}")
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw_data = resp.read()
            xml_data = gzip.decompress(raw_data) if url.endswith(".gz") else raw_data
            root = ET.fromstring(xml_data)
        except Exception as e:
            print(f"Viga {url} laadimisel: {e}")
            continue

        valid_ids = set()
        for ch in root.findall("channel"):
            ch_id = ch.attrib.get("id", "")
            name_el = ch.find("display-name")
            name = name_el.text.strip() if name_el is not None and name_el.text else ch_id

            if not FINNISH_CHANNELS or any(k.lower() in name.lower() for k in FINNISH_CHANNELS):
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

    # 2. Eesti kanalid (kava.ee)
    ee_ch, ee_prog = fetch_kava_ee(cutoff_past, cutoff_future)
    channels_out.update(ee_ch)
    programmes_out.extend(ee_prog)

    result = {
        "updated": now.isoformat(),
        "channels": sorted(channels_out.values(), key=lambda c: (c["country"], c["name"])),
        "programmes": sorted(programmes_out, key=lambda p: p["start"]),
    }

    with open("kava.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False)
    print(f"KOKKU VALMIS! {len(result['channels'])} kanalit, {len(result['programmes'])} saadet.")


if __name__ == "__main__":
    fetch_and_parse()
