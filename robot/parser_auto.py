"""Parser autopilot. Runs inside the PRIVATE data repo (cwd); prints only counts, because these logs are public.
Usage: parser_auto.py test <handles>   read a few bios, save the raw answers in data/parser/info-test.json
       parser_auto.py run <minutes>[,most bios]  collect finished tasks, start the next approved one, read bios
plan.csv: name,kind(creators|brands|stores),collect(likes|comments|authors|tags),links,approved(yes),tid,state
parser_auto.py finish <tid>   end one task early, its people are kept
Never deletes a task, finishes only the one task you name, never uses paid filtering, starts only rows with approved=yes."""
import csv, glob, io, json, os, re, sys, time
import requests
U, P, A = "https://parser.im/api.php", "data/parser", "data/affiliates"
PLAN, SEEN, OUT = f"{P}/plan.csv", f"{P}/processed.json", f"{A}/bio-parser.csv"
COLS = ["name", "kind", "collect", "links", "approved", "tid", "state"]
KINDS = ("creators", "brands", "stores")
HIT = re.compile(r"dfyne|@alo|ambassador|affiliate|\bcode\b|discount|athlete|\bugc\b|partner|creator|collab|model|stylist|outfit|streetwear|fashion", re.I)
STORE = re.compile(r"multi.?brand|boutique|concept store|retailer|stockist|sneaker (store|shop)|visit us|opening hours", re.I)
BRAND = re.compile(r"clothing brand|streetwear brand|fashion brand|apparel brand|official (account|page|brand)|worldwide shipping|new drop|shop now", re.I)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}")
OKNAME = re.compile(r"[a-z0-9._]{1,30}")
class Stop(Exception): pass

def call(**p):
    """POST keeps the key out of every address and error text."""
    try: r = requests.post(U, data={"key": os.environ["PARSER_KEY"].strip(), **p}, timeout=300)
    except requests.RequestException as e: raise Stop("no connection: " + type(e).__name__) from None
    if r.status_code == 429: raise Stop("429")
    if r.status_code != 200 and not r.text.lstrip().startswith("{"): raise Stop(f"http {r.status_code}")
    return r
def js(**p):
    try: return call(**p).json()
    except ValueError: raise Stop("answer was not json") from None

def read_plan():
    if not os.path.exists(PLAN): return []
    return [{c: (r.get(c) or "").strip() for c in COLS} for r in csv.DictReader(open(PLAN, encoding="utf-8-sig"))]
def write_plan(rows):
    with open(PLAN + ".tmp", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, COLS); w.writeheader(); w.writerows(rows)
    os.replace(PLAN + ".tmp", PLAN)

def logins(text):
    rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff")), delimiter=";"))
    if not rows or "login" not in rows[0]: return None
    i = rows[0].index("login"); s = rows[0].index("source") if "source" in rows[0] else None
    return [(r[i].strip().lower(), r[s].strip() if s is not None else "") for r in rows[1:] if len(r) > i and OKNAME.fullmatch(r[i].strip().lower())]
FIRST = {"dfyne.official"}  # the brand we work on now goes to the front of the bio line
def known(kind):
    k = set()
    if kind == "creators":  # someone whose bio was never read is not "known", even if collected before
        for f in glob.glob(f"{A}/bio-*.csv") + glob.glob(f"{A}/bio-queue.txt") + glob.glob(f"{P}/queue-*.txt"):
            with open(f, encoding="utf-8-sig") as fh:
                for line in fh: k.add(line.split(",", 1)[0].strip().lower())
        return k
    for f in glob.glob(f"{P}/*-clean.csv") + glob.glob(f"{P}/*-new-followers.csv") + glob.glob(f"{P}/*followers*.txt"):
        with open(f, encoding="utf-8-sig") as fh:
            for line in fh: k.add(re.split(r"[,;]", line, maxsplit=1)[0].strip().lower())
    return k

def collect(tasks, plan):
    if os.path.exists(SEEN): done = json.load(open(SEEN))
    else:  # first run: everything finished before today was already handled by hand
        done = [str(t["tid"]) for t in tasks if t["tid_status"] == "completed"]; json.dump(done, open(SEEN, "w"))
    n = 0
    for t in tasks:
        tid = str(t["tid"])
        if t["tid_status"] != "completed" or tid in done: continue
        row = next((r for r in plan if tid in r["tid"].split(",")), None)
        kind = row["kind"] if row else ("creators" if "affiliat" in t["name"].lower() else "brands")
        got = logins(call(mode="result", tid=tid, format="csv").text)
        if got is None and int(t.get("count") or 0) > 0: print("result unreadable, tried again next run"); continue
        old = known(kind); new = []
        for h, s in got or []:
            if h not in old: old.add(h); new.append((h, s))
        with open(f"{P}/auto-{tid}-clean.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f); w.writerow(["username", "source"]); w.writerows(new)
        for q, pick_ in (("first", True), (kind, False)):
            hs = [h for h, s in new if (kind == "creators" and s.lower() in FIRST) == pick_]
            if hs:
                with open(f"{P}/queue-{q}.txt", "a", encoding="utf-8") as f: f.writelines(h + "\n" for h in hs)
        with open(f"{P}/LOG.md", "a", encoding="utf-8") as f: f.write(f"\n- {time.strftime('%Y-%m-%d')} AUTO {t['name']} {tid} ({kind}): {len(got or [])} raw -> {len(new)} new (auto-{tid}-clean.csv).{' EMPTY, check it.' if not got else ''}\n")
        done.append(tid); json.dump(done, open(SEEN, "w")); n += 1
        if row and all(x in done for x in row["tid"].split(",")): row["state"] = "done" if got else "empty"
    if n: write_plan(plan) if plan else None
    return n

def start(tasks, plan):
    """One batch at a time: nothing starts while any task is running, queued or paused."""
    if any(t["tid_status"] in ("in progress", "queue", "suspended") for t in tasks): return "busy"
    row = next((r for r in plan if r["approved"].lower() == "yes" and not r["tid"] and not r["state"]), None)
    if not row: return "nothing approved"
    src = [x.strip().lstrip("@") for x in re.split(r"[\s,]+", row["links"]) if x.strip()]
    kind = {"likes": ("p2", 2), "comments": ("p2", 3), "authors": ("p6", 5), "tags": ("p6", 9)}.get(row["collect"])
    if not kind or row["kind"] not in KINDS or not 1 <= len(src) <= 10: row["state"] = "wrong row"; write_plan(plan); return "wrong row"
    p = dict(mode="create", type=kind[0], act=kind[1], name=f"AUTO {row['name']}", links=",".join(src), collect_source=1, spec="2")
    p.update(dict(ava=1) if kind[0] == "p2" else dict(limit2=10000, **(dict(postlike1=200, postcom1=5) if row["collect"] == "authors" else {})))
    row["state"] = "starting"; write_plan(plan)  # a crash here can never start the same row twice
    d = js(**p)
    if d.get("status") == "ok" and d.get("tid"): row["tid"], row["state"] = str(d["tid"]).replace(" ", ""), "running"
    else: row["state"] = "refused: " + str(d.get("text"))[:120]
    write_plan(plan); return row["state"].split(":")[0]

def pick(u, *names):
    for n in names:
        v = u.get(n)
        if isinstance(v, dict): v = v.get("count")
        if v not in (None, ""): return v
    return ""
def bios(minutes, cap=0):
    rows_done = set()
    for f in (f"{A}/bio-api.csv", OUT):
        if os.path.exists(f): rows_done |= {r[0].lower() for r in csv.reader(open(f, encoding="utf-8-sig")) if r}
    todo = []
    order = [(f"{P}/queue-first.txt", "creators"), (f"{A}/bio-queue.txt", "creators")] + [(f"{P}/queue-{k}.txt", k) for k in KINDS]
    for f, kind in order:
            if os.path.exists(f):
                for h in open(f, encoding="utf-8"):
                    h = h.strip().lower()
                    if h and h not in rows_done: rows_done.add(h); todo.append((h, kind, 0))
    total = len(todo); end, n, bad = time.time() + minutes * 60, 0, 0
    with open(OUT, "a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        for h, kind, tries in todo:
            if time.time() > end or (cap and n >= cap): break
            t0 = time.time()
            try: d = js(mode="info", user=h)
            except Stop as e:
                if str(e) == "429": time.sleep(60); continue
                bad += 1
                if bad >= 5: print("bios stopped:", e); break
                time.sleep(5); continue
            u = d.get("user")
            if d.get("status") != "ok" or not isinstance(u, dict):
                txt = str(d.get("text") or "")
                if re.search(r"balance|limit|subscri|tariff|key|баланс|лимит|подписк|тариф|ключ", txt, re.I): print("bios stopped: Parser refused"); break
                if re.search(r"not found|не найден", txt, re.I): w.writerow([h, "noprofile", "", "", "", "", kind]); n += 1; bad = 0; continue
                bad += 1  # "unknown error" is common at Parser: try later, twice at most, then leave it for the next run
                if bad >= 40: print("bios stopped: only errors"); break
                if tries < 2: todo.append((h, kind, tries + 1))
                time.sleep(1); continue
            bad = 0; bio = re.sub(r"\s+", " ", str(pick(u, "biography", "bio", "description")))
            m = EMAIL.search(str(pick(u, "public_email", "business_email", "email")) or "") or EMAIL.search(bio)
            k = kind
            if kind == "creators": k = "stores" if STORE.search(bio) else "brands" if BRAND.search(bio) else kind
            w.writerow([h, "hit" if k != "creators" or HIT.search(bio) else "ok", pick(u, "follower_count", "followers_count", "edge_followed_by", "followers"), m.group(0) if m else "", pick(u, "full_name", "name"), bio, k]); n += 1
            time.sleep(max(0, 0.5 - (time.time() - t0)))  # 120 a minute, the limit is 180
    print(total, "waiting,", n, "bios read"); return n

if __name__ == "__main__":
    try:
        if sys.argv[1] == "test":
            res = []
            k = os.environ["PARSER_KEY"].strip()
            for h in sys.argv[2].split(",")[:5]:
                for way in ("post", "get"):
                    q = dict(key=k, mode="info", user=h)
                    r = requests.post(U, data=q, timeout=120) if way == "post" else requests.get(U, params=q, timeout=120)
                    try: a = r.json()
                    except ValueError: a = {"text": r.text[:500].replace(k, "***")}
                    res.append({"asked": h, "way": way, "code": r.status_code, "answer": a}); time.sleep(1)
                    if isinstance(a, dict) and a.get("status") == "ok": break
            json.dump(res, open(f"{P}/info-test.json", "w"), indent=1, ensure_ascii=False); print(sum(r["answer"].get("status") == "ok" for r in res), "of", len(res), "ok")
        elif sys.argv[1] == "finish":
            if not sys.argv[2].isdigit(): raise Stop("one task number, please")
            d = js(mode="finish", tid=sys.argv[2]); print("finish:", d.get("status"), str(d.get("text") or "")[:120])
        elif sys.argv[1] == "run":
            d = js(mode="status", status=7)
            if d.get("status") != "ok": raise Stop("status refused")
            json.dump(d, open(f"{P}/status.json", "w"), indent=1, ensure_ascii=False)
            tasks, plan = d.get("tasks", []), read_plan()
            print("collected", collect(tasks, plan)); print("start:", start(tasks, plan)); bios(*[int(x) for x in sys.argv[2].split(",")])
    except Stop as e: print("stopped:", e); sys.exit(1)
    except requests.RequestException as e: print("no connection:", type(e).__name__); sys.exit(1)
