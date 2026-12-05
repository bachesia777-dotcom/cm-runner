"""Find premium streetwear stores from brand stockist pages -> their Instagram handles.
Writes data/stockists/stores.csv (brand,name,city,website,instagram) and data/stockists/handles.txt"""
import json, re, os, csv, sys, time, concurrent.futures as cf
import requests
from playwright.sync_api import sync_playwright

BRANDS = {
 "Purple Brand": "purple-brand.com", "Ksubi": "ksubi.com", "Represent": "representclo.com", "Rhude": "rhude.com",
 "Amiri": "amiri.com", "Fear of God": "fearofgod.com", "Gallery Dept": "gallerydept.com", "Denim Tears": "denimtears.com",
 "Eric Emanuel": "ericemanuel.com", "Godspeed": "godspeednewyork.com", "Palm Angels": "palmangels.com",
 "Daily Paper": "dailypaperclothing.com", "Cole Buxton": "colebuxton.com", "Unknown London": "unknownlondon.com",
 "Hellstar": "hellstar.com", "Smoke Rise": "smokerisenyc.com", "Jordan Craig": "jordancraig.com", "Rta": "rtabrand.com",
 "Billionaire Boys Club": "bbcicecream.com", "Embellish": "embellishnyc.com", "Valabasas": "valabasas.com",
 "Kuwalla": "kuwallatee.com", "Pleasures": "pleasuresnow.com", "Stampd": "stampd.com", "Honor the Gift": "honorthegift.com",
 "Mnml": "mnml.la", "Saint Mxxxxxx": "saintmxxxxxx.com", "Who Decides War": "whodecideswar.com", "First Row": "firstrowshop.com",
 "Neighborhood": "neighborhood.jp",
}
PATHS = ["/pages/stockists", "/stockists", "/pages/store-locator", "/store-locator", "/pages/retailers", "/pages/where-to-buy",
         "/pages/stores", "/stores", "/pages/find-a-store", "/en/stockists", "/pages/stockist", "/storelocator"]
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124 Safari/537.36"}
IG = re.compile(r"instagram\.com/([A-Za-z0-9_.]{2,30})", re.I)
SKIPIG = {"p", "reel", "explore", "accounts", "stories", "tv", "about", "developer", "legal"}
NAMEKEYS = ("name", "title", "store_name", "storeName", "location_name")
URLKEYS = ("website", "url", "web", "link", "store_url", "website_url")

def walk(o, out):
    if isinstance(o, dict):
        name = next((o[k] for k in NAMEKEYS if isinstance(o.get(k), str) and 2 < len(o[k]) < 80), None)
        has_place = any(k in o for k in ("address", "address1", "city", "lat", "latitude", "street", "country"))
        if name and has_place:
            web = next((o[k] for k in URLKEYS if isinstance(o.get(k), str) and "." in o[k]), "")
            ig = ""
            blob = json.dumps(o)
            m = IG.search(blob)
            if m and m.group(1).lower() not in SKIPIG: ig = m.group(1)
            city = o.get("city") or o.get("locality") or ""
            out.append({"name": name.strip(), "city": city if isinstance(city, str) else "", "website": web, "instagram": ig})
        for v in o.values(): walk(v, out)
    elif isinstance(o, list):
        for v in o: walk(v, out)

def scrape_brand(page, brand, dom):
    found = []
    for path in PATHS:
        url = f"https://{dom}{path}"
        jsons = []
        def on_resp(r):
            try:
                if "json" in (r.headers.get("content-type") or "") or r.url.endswith(".js") and "stockist" in r.url:
                    t = r.text()
                    if len(t) < 5_000_000: jsons.append(t)
            except Exception: pass
        page.on("response", on_resp)
        try:
            resp = page.goto(url, timeout=30000, wait_until="networkidle")
            if not resp or resp.status >= 400: page.remove_listener("response", on_resp); continue
            time.sleep(3)
            html = page.content()
        except Exception:
            page.remove_listener("response", on_resp); continue
        page.remove_listener("response", on_resp)
        items = []
        for t in jsons:
            t2 = re.sub(r"^[^\[{]*", "", t.strip()); t2 = re.sub(r"[;)\s]*$", "", t2)
            try: walk(json.loads(t2), items)
            except Exception: pass
        # links in rendered page (stockist lists in plain HTML)
        for m in re.finditer(r'href="(https?://[^"]+)"[^>]*>([^<]{2,60})<', html):
            href, txt = m.group(1), m.group(2).strip()
            if dom in href or any(s in href for s in ("facebook", "twitter", "tiktok", "youtube", "shopify", "apple.com", "google")): continue
            g = IG.search(href)
            items.append({"name": txt, "city": "", "website": "" if g else href, "instagram": g.group(1) if g else ""})
        items = [i for i in items if i["name"] and len(i["name"]) > 2]
        if len(items) >= 3:
            for i in items: i["brand"] = brand; i["source"] = url
            found += items
            break
    print(f"{brand}: {len(found)}", flush=True)
    return found

def ig_from_site(url):
    if not url.startswith("http"): url = "https://" + url
    try:
        h = requests.get(url, headers=UA, timeout=15).text
        for m in IG.finditer(h):
            u = m.group(1).rstrip(".")
            if u.lower() not in SKIPIG: return u
    except Exception: pass
    return ""

def main():
    os.makedirs("data/stockists", exist_ok=True)
    allrows = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(user_agent=UA["User-Agent"])
        for brand, dom in BRANDS.items():
            try: allrows += scrape_brand(pg, brand, dom)
            except Exception as e: print(brand, "ERR", e)
        b.close()
    # dedupe by name/website
    seen, rows = set(), []
    for r in allrows:
        k = (r["website"] or r["name"]).lower().split("?")[0].rstrip("/")
        if k in seen: continue
        seen.add(k); rows.append(r)
    need = [r for r in rows if not r["instagram"] and r["website"]]
    with cf.ThreadPoolExecutor(16) as ex:
        for r, ig in zip(need, ex.map(lambda r: ig_from_site(r["website"]), need)): r["instagram"] = ig
    with open("data/stockists/stores.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["brand", "name", "city", "website", "instagram", "source"]); w.writeheader()
        for r in rows: w.writerow({k: r.get(k, "") for k in w.fieldnames})
    hs = sorted({r["instagram"].lower() for r in rows if r["instagram"]})
    open("data/stockists/handles.txt", "w").write("\n".join(hs) + "\n")
    print("stores", len(rows), "with instagram", len(hs))

if __name__ == "__main__":
    main()
