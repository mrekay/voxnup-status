#!/usr/bin/env python3
"""Voxnup durum ölçümü (İstanbul VPS).

  voxstatus.py probe    -> her dakika: servisleri ölç, raw/<gün>.jsonl'e ekle
  voxstatus.py publish  -> her 10 dk: saatlik/günlük özet üret, GitHub 'data' dalına it

Günler ve saatler İstanbul saatine göre (UTC+3, yaz saati yok).
"""
import json, os, socket, subprocess, sys, time, shutil
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta

BASE = "/opt/voxstatus"
VAR = "/var/lib/voxstatus"
RAW = f"{VAR}/raw"
OUT = f"{VAR}/out"
TZ = timezone(timedelta(hours=3))
KEEP_DAYS = 90
RAW_KEEP_DAYS = 400
REMOTE = "git@github.com:mrekay/voxnup-status.git"

SERVICES = json.load(open(f"{BASE}/services.json", encoding="utf-8"))


def probe_http(s):
    t0 = time.monotonic()
    try:
        r = subprocess.run(
            ["curl", "-s", "-o", "/dev/null", "--max-time", "20", "-A", "VoxnupStatus/1 (+https://status.voxnup.com)",
             "-w", "%{http_code} %{time_total}", s["url"]],
            capture_output=True, text=True, timeout=25)
        code, tt = r.stdout.split()
        code = int(code)
        ms = round(float(tt) * 1000)
    except Exception:
        return 0, round((time.monotonic() - t0) * 1000), 0
    ok = code in s.get("codes", [200])
    return (1 if ok else 0), ms, code


def probe_tcp(s):
    t0 = time.monotonic()
    try:
        with socket.create_connection((s["host"], s["port"]), timeout=10):
            pass
        return 1, round((time.monotonic() - t0) * 1000), 0
    except Exception:
        return 0, round((time.monotonic() - t0) * 1000), 0


def probe():
    os.makedirs(RAW, exist_ok=True)
    now = int(time.time())

    def one(s):
        ok, ms, code = (probe_tcp if s.get("type") == "tcp" else probe_http)(s)
        # Tek hata ağ kıpırtısı olabilir: hemen bir kez daha dene
        if not ok:
            time.sleep(3)
            ok, ms, code = (probe_tcp if s.get("type") == "tcp" else probe_http)(s)
        return {"t": now, "s": s["slug"], "ok": ok, "ms": ms, "c": code}

    with ThreadPoolExecutor(len(SERVICES)) as ex:
        rows = list(ex.map(one, SERVICES))
    day = datetime.fromtimestamp(now, TZ).strftime("%Y-%m-%d")
    with open(f"{RAW}/{day}.jsonl", "a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, separators=(",", ":")) + "\n")


def agg(samples):
    """[kontrol, hatalı, ort ms, p95 ms, en yüksek ms] (ms yalnız başarılı ölçümlerden)"""
    oks = sorted(x["ms"] for x in samples if x["ok"])
    fails = sum(1 for x in samples if not x["ok"])
    if oks:
        avg = round(sum(oks) / len(oks))
        p95 = oks[min(len(oks) - 1, int(len(oks) * 0.95))]
        mx = oks[-1]
    else:
        avg = p95 = mx = None
    return [len(samples), fails, avg, p95, mx]


def publish():
    today = datetime.now(TZ).date()
    days = [(today - timedelta(days=i)).isoformat() for i in range(KEEP_DAYS - 1, -1, -1)]
    if os.path.isdir(OUT):
        shutil.rmtree(OUT)
    os.makedirs(f"{OUT}/hours")
    daily = {s["slug"]: {} for s in SERVICES}
    last = {}
    for d in days:
        p = f"{RAW}/{d}.jsonl"
        if not os.path.exists(p):
            continue
        by = {}
        for line in open(p, encoding="utf-8"):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r["s"] not in daily:
                continue
            h = datetime.fromtimestamp(r["t"], TZ).hour
            by.setdefault(r["s"], {}).setdefault(h, []).append(r)
            if r["s"] not in last or r["t"] >= last[r["s"]]["t"]:
                last[r["s"]] = r
        hours = {}
        for slug, hs in by.items():
            hours[slug] = {str(h): agg(v) for h, v in sorted(hs.items())}
            daily[slug][d] = agg([x for v in hs.values() for x in v])
        with open(f"{OUT}/hours/{d}.json", "w", encoding="utf-8") as f:
            json.dump(hours, f, separators=(",", ":"))
    status = {
        "updated": max((r["t"] for r in last.values()), default=None),
        "interval": 60,
        "fields": ["checks", "fails", "avg_ms", "p95_ms", "max_ms"],
        "services": [
            {"slug": s["slug"], "name": s["name"],
             "ok": last.get(s["slug"], {}).get("ok"), "ms": last.get(s["slug"], {}).get("ms")}
            for s in SERVICES],
    }
    with open(f"{OUT}/status.json", "w", encoding="utf-8") as f:
        json.dump(status, f, ensure_ascii=False, separators=(",", ":"))
    with open(f"{OUT}/days.json", "w", encoding="utf-8") as f:
        json.dump(daily, f, separators=(",", ":"))
    with open(f"{OUT}/README.md", "w", encoding="utf-8") as f:
        f.write("# Voxnup ölçüm verisi\n\nİstanbul sunucusundan dakikada bir alınan ölçümlerin özeti. "
                "Bu dal her 10 dakikada yeniden yazılır.\n\n"
                "- `status.json`: son ölçüm\n- `days.json`: günlük özet (İstanbul günü)\n"
                "- `hours/<gün>.json`: saatlik özet\n\n"
                "Her değer: `[kontrol, hatalı, ortalama ms, p95 ms, en yüksek ms]`. "
                "Kontrol dakikada bir yapılır; hatalı kontrol sayısı kesinti dakikasıdır.\n")
    env = dict(os.environ, GIT_SSH_COMMAND=f"ssh -i {BASE}/.ssh/id_ed25519 -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new")
    g = lambda *a: subprocess.run(["git", "-C", OUT, *a], check=True, env=env, capture_output=True)
    g("init", "-q", "-b", "data")
    g("-c", "user.name=Voxnup Status", "-c", "user.email=status@voxnup.com", "add", "-A")
    g("-c", "user.name=Voxnup Status", "-c", "user.email=status@voxnup.com", "commit", "-q", "-m", "Ölçüm verisi")
    g("push", "-q", "--force", REMOTE, "data:data")
    # Eski ham kayıtları temizle
    cutoff = (today - timedelta(days=RAW_KEEP_DAYS)).isoformat()
    for n in os.listdir(RAW):
        if n.endswith(".jsonl") and n[:10] < cutoff:
            os.remove(f"{RAW}/{n}")


if __name__ == "__main__":
    {"probe": probe, "publish": publish}[sys.argv[1]]()
