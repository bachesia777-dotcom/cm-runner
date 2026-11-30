"""Long, throttled sweep with the official Business Discovery API (public business/creator accounts only).
Usage:
  python robot/sweep.py snowball data/snow_seeds.txt data/snow_known.txt   -> find NEW service-provider accounts via @mentions
  python robot/sweep.py score data/us_brands_ranked.txt                   -> followers/engagement/last post for brand list
Spacing ~18s/call (stays under ~200 calls/hour), backs off 15 min on rate limit, stops at TIME_LIMIT seconds.
Writes data/research/<mode>-<date>.json and commits nothing itself (workflow commits)."""
import json, os, re, sys, time, statistics, collections, glob
from datetime import datetime, timezone
import requests
sys.path.insert(0, os.path.dirname(__file__))
import ig  # noqa: E402

F = "username,name,followers_count,media_count,biography,website,media.limit(12){caption,like_count,comments_count,timestamp}"
SERVICE = re.compile(r"(for (clothing|fashion|apparel|streetwear)? ?brands|help(ing)? (you|brands|people)|agency|manufactur|production|sourcing|"
                     r"consult|coach|mentor|creative (director|studio)|content (for|creator)|\bugc\b|\bai\b|photograph|videograph|"
                     r"design(er|s|ing) (for|studio)|tech ?pack|sampl|private label|wholesale|blank|scale|e-?com|shopify|marketing)", re.I)
BRAND = re.compile(r"(shop|store|clothing|apparel|wear|drop|collection|est\.?|official|link below|new release|restock)", re.I)
LIMIT = int(os.environ.get("TIME_LIMIT", "19800"))
T0 = time.time()


def call(cfgs, n, h):
    token, ig_id, ver = cfgs[n % len(cfgs)]
    r = requests.get(f"{ig.GRAPH}/{ver}/{ig_id}", params={"fields": f"business_discovery.username({h}){{{F}}}", "access_token": token}, timeout=60)
    return ig._check(r)["business_discovery"]


def row(bd):
    media = (bd.get("media") or {}).get("data", [])
    eng = [(m.get("like_count") or 0) + (m.get("comments_count") or 0) for m in media]
    ments = collections.Counter(u.lower().rstrip(".") for m in media for u in re.findall(r"@([A-Za-z0-9_.]{2,30})", m.get("caption") or ""))
    bio = bd.get("biography") or ""
    ments.update(u.lower().rstrip(".") for u in re.findall(r"@([A-Za-z0-9_.]{2,30})", bio))
    return {"username": (bd.get("username") or "").lower(), "name": bd.get("name"), "followers": bd.get("followers_count"),
            "posts": bd.get("media_count"), "bio": bio, "website": bd.get("website"),
            "median_engagement": statistics.median(eng) if eng else 0, "last_post": media[0].get("timestamp") if media else None,
            "type": "service" if SERVICE.search(bio) else ("brand" if BRAND.search(bio) or bd.get("website") else "other")}, ments


def run(handles_iter, on_row, out_name, state):
    acct = os.environ.get("ACCT")
    cfgs = [ig._cfg(acct or None)] if acct else [ig._cfg(None)] + ([ig._cfg("jaffarystudios")] if os.environ.get("IG_USER_ID_2") else [])
    n = 0
    for h in handles_iter:
        if time.time() - T0 > LIMIT:
            break
        for attempt in range(3):
            try:
                on_row(*row(call(cfgs, n, h)))
                break
            except Exception as e:
                s = str(e)
                if any(k in s for k in ("(#4)", "(#17)", "(#32)", "code': 4", "code': 17", "rate limit", "too many calls")):
                    state["rate_waits"] = state.get("rate_waits", 0) + 1
                    time.sleep(900)
                    continue
                state["errors"][h] = s[:120]
                break
        n += 1
        time.sleep(18)
        if n % 25 == 0:
            save(out_name, state)
    save(out_name, state)


def save(name, state):
    os.makedirs("data/research", exist_ok=True)
    json.dump(state, open(f"data/research/{name}.json", "w"), indent=1, ensure_ascii=False, default=list)


def snowball(seeds_f, known_f):
    known = {l.strip().lower() for l in open(known_f) if l.strip()}
    seeds = [l.strip().lower() for l in open(seeds_f) if l.strip()]
    pq = collections.Counter()
    for f in glob.glob("data/research/verify-*.json"):  # free head start: mentions already collected
        for u, c in json.load(open(f)).get("mentions", []):
            pq[u] += c
    state = {"mode": "snowball", "found": [], "errors": {}, "checked": []}
    seen = set(known)
    def gen():
        for s in seeds[:40]:  # refresh a few seeds for fresh mentions
            yield s
        while True:
            cand = [(c, u) for u, c in pq.items() if u not in seen]
            if not cand:
                return
            c, u = max(cand)
            seen.add(u)
            yield u
    def on_row(r, ments):
        state["checked"].append(r["username"])
        if r["username"] not in known:
            state["found"].append(r)
        if r["type"] == "service" or r["username"] in seeds:
            for u, c in ments.items():
                pq[u] += c
    run(gen(), on_row, f"snowball-{datetime.now(timezone.utc):%Y%m%d}", state)


AFF = re.compile(r"(\bcode\b|\bcodes?:|ambassador|affiliate|use my|discount|% off|partner(ed)? with|collab|pr friendly|for business|contact@|@gmail|booking)", re.I)


def affiliates(seeds_f, known_f=None):
    """Find creators who promote fashion brands (brand @ + 'code' in bio). Brands they tag become new seeds."""
    known = {l.strip().lower() for l in open(known_f)} if known_f and os.path.exists(known_f) else set()
    brands = collections.deque(l.strip().lower() for l in open(seeds_f) if l.strip())
    state = {"mode": "affiliates", "creators": [], "errors": {}, "brands_done": []}
    pq, seen = collections.Counter(), set(known) | set(brands)
    def gen():
        while True:
            if brands and (len(state["brands_done"]) < 8 or not pq or len(state["creators"]) % 5 == 0):
                b = brands.popleft(); state["brands_done"].append(b); yield b; continue
            cand = [(c, u) for u, c in pq.items() if u not in seen]
            if not cand:
                if not brands: return
                continue
            c, u = max(cand); seen.add(u); yield u
    def on_row(r, ments):
        bio = r["bio"] or ""
        if r["username"] in state["brands_done"]:
            for u, c in ments.items(): pq[u] += c
            return
        tags = re.findall(r"@([A-Za-z0-9_.]{2,30})", bio)
        if AFF.search(bio) and tags and 3000 <= (r["followers"] or 0) <= 500000:
            r["promotes"] = tags; state["creators"].append(r)
            for t in tags:
                t = t.lower().rstrip(".")
                if t not in seen: seen.add(t); brands.append(t)
    run(gen(), on_row, f"affiliates-{datetime.now(timezone.utc):%Y%m%d}", state)


def score(list_f):
    hs = [l.strip().lower() for l in open(list_f) if l.strip()]
    state = {"mode": "score", "rows": [], "errors": {}}
    run(iter(hs), lambda r, m: state["rows"].append(r), f"score-{datetime.now(timezone.utc):%Y%m%d}", state)


if __name__ == "__main__":
    {"snowball": snowball, "score": score, "affiliates": affiliates}[sys.argv[1]](*sys.argv[2:])
