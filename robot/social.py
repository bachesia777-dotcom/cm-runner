"""Post ONE approved slideshow to every connected channel. A channel without its keys is skipped.
Logs are public: only channel names and short results are printed. Details go to status.json in the private repo.
Usage: python robot/social.py check|post --root q --id best-1 [--only instagram,x]
"""
import argparse, datetime as dt, json, os, re, subprocess, sys, time
import requests
sys.path.insert(0, os.path.dirname(__file__))
import ig

E = lambda k: os.environ.get(k, "").strip()
V = E("GRAPH_VERSION") or "v27.0"
X_MAX_MONTH = 120          # 120 x $0.015 = $1.80. Hard stop: X can never cost more.
ap = argparse.ArgumentParser(); ap.add_argument("mode", choices=["check", "post", "grab"]); ap.add_argument("--root", required=True); ap.add_argument("--id", required=True); ap.add_argument("--only", default="")
a = ap.parse_args()
assert re.fullmatch(r"[\w-]{1,60}", a.id)
D = os.path.join(a.root, "posts", a.id)
if a.mode == "grab":      # --id new name, --only account/shortcode: copy one of OUR OWN Instagram carousels to the private repo
    acct, code = a.only.split("/"); assert acct in ("jaffarym", "jaffarystudios") and re.fullmatch(r"[\w-]+", code)
    tok, uid, _ = ig._cfg(acct); url = f"{ig.GRAPH}/{V}/{uid}/media"; par = {"fields": "permalink,caption,timestamp,like_count,children{media_url,media_type}", "limit": 50, "access_token": tok}; hit = None
    for _ in range(6):
        d = requests.get(url, params=par, timeout=60).json(); hit = next((m for m in d.get("data", []) if f"/{code}" in m["permalink"]), None)
        if hit or not (d.get("paging") or {}).get("next"): break
        url, par = d["paging"]["next"], {}
    if not hit: print("post not found"); sys.exit(1)
    G = os.path.join(a.root, "grab", a.id); os.makedirs(G, exist_ok=True); n = 0
    for c in hit["children"]["data"]:
        if c["media_type"] == "IMAGE": n += 1; open(os.path.join(G, f"{n}.jpg"), "wb").write(requests.get(c["media_url"], timeout=120).content)
    json.dump({k: hit.get(k) for k in ("permalink", "caption", "timestamp", "like_count")}, open(os.path.join(G, "info.json"), "w"), ensure_ascii=False, indent=1)
    g = lambda *c: subprocess.run(["git", "-C", a.root, *c], check=True, capture_output=True)
    g("add", "-A"); g("commit", "-qm", "grab"); g("pull", "-q", "--rebase", "origin", "social"); g("push", "-q", "origin", "HEAD:social"); print("saved", n, "images"); sys.exit(0)
P = json.load(open(os.path.join(D, "post.json"), encoding="utf-8")); N = P["count"]; CAP = P["caption"]; TEXTS = P.get("texts") or {}; TITLE = lambda ch: (P.get("titles") or {}).get(ch) or P["title"]      # texts/titles: own version per channel
LABEL = P.get("ai_label", False) is True      # per slideshow: true = the robot adds the AI label, false = it does not
AI = "\n\nImages made with AI." if LABEL else ""      # for channels that have no AI label of their own
SF = os.path.join(D, "status.json"); S = json.load(open(SF)) if os.path.exists(SF) else {}
f = lambda n: os.path.join(D, n)


class Skip(Exception):
    pass


def need(*ks):
    v = [E(k) for k in ks]
    if not all(v):
        raise Skip("not connected")
    return v


def J(r, what):
    try: d = r.json()
    except ValueError: d = {"raw": r.text[:300]}
    if r.status_code >= 400 or (isinstance(d, dict) and d.get("error")):
        raise RuntimeError(f"{what}: HTTP {r.status_code} {json.dumps(d)[:500]}")
    return d


def save():
    json.dump(S, open(SF, "w"), indent=1)
    g = lambda *c: subprocess.run(["git", "-C", a.root, *c], check=True, capture_output=True)
    g("add", "-A")
    if subprocess.run(["git", "-C", a.root, "diff", "--cached", "--quiet"]).returncode:
        g("commit", "-qm", "status"); g("pull", "-q", "--rebase", "origin", "social"); g("push", "-q", "origin", "HEAD:social")


def link(name):
    return ig.temp_link(None, f"posts/{a.id}/{name}", "social")


def wait(url, params, key, tries=40):
    for _ in range(tries):
        d = J(requests.get(url, params=params, timeout=60), "status"); c = d.get(key)
        if c == "FINISHED": return
        if c in ("ERROR", "EXPIRED"): raise RuntimeError(f"media {c} {d}")
        time.sleep(4)
    raise RuntimeError("media took too long")


def ig_child(acct, name):
    tok, uid, _ = ig._cfg(acct)
    c = J(requests.post(f"{ig.GRAPH}/{V}/{uid}/media", data={"image_url": link(name), "is_carousel_item": "true", "access_token": tok}, timeout=90), "image")["id"]
    wait(f"{ig.GRAPH}/{V}/{c}", {"fields": "status_code,status", "access_token": tok}, "status_code"); return c


def instagram(acct):
    tok, uid, _ = ig._cfg(acct); kids = [ig_child(acct, f"ig{i}.jpg") for i in range(1, N + 1)]
    c = J(requests.post(f"{ig.GRAPH}/{V}/{uid}/media", data={"media_type": "CAROUSEL", "children": ",".join(kids), "caption": CAP, **({"is_ai_generated": "true"} if LABEL else {}), "access_token": tok}, timeout=90), "carousel")["id"]
    wait(f"{ig.GRAPH}/{V}/{c}", {"fields": "status_code,status", "access_token": tok}, "status_code")
    m = J(requests.post(f"{ig.GRAPH}/{V}/{uid}/media_publish", data={"creation_id": c, "access_token": tok}, timeout=90), "publish")["id"]
    return J(requests.get(f"{ig.GRAPH}/{V}/{m}", params={"fields": "permalink", "access_token": tok}, timeout=60), "link").get("permalink", m)


def fb_page(acct):
    tok, uid, _ = ig._cfg(acct)
    me = J(requests.get(f"{ig.GRAPH}/{V}/me", params={"fields": "id,name,instagram_business_account", "access_token": tok}, timeout=60), "page")
    if (me.get("instagram_business_account") or {}).get("id") != uid: raise RuntimeError("no Page token for this account")
    return tok, me["id"]


def facebook(acct="jaffarystudios"):
    tok, pid = fb_page(acct); ids = []
    for i in range(1, N + 1):
        with open(f(f"{i}.jpg"), "rb") as h:
            ids.append(J(requests.post(f"{ig.GRAPH}/{V}/{pid}/photos", data={"published": "false", "access_token": tok}, files={"source": h}, timeout=180), "photo")["id"])
    d = {"message": CAP, "access_token": tok}; d.update({f"attached_media[{k}]": json.dumps({"media_fbid": x}) for k, x in enumerate(ids)})
    post = J(requests.post(f"{ig.GRAPH}/{V}/{pid}/feed", data=d, timeout=90), "feed")["id"]
    if not LABEL: return f"https://www.facebook.com/{post}"
    r = requests.post(f"{ig.GRAPH}/{V}/{post}", data={"is_ai_generated": "true", "access_token": tok}, timeout=60)
    return f"https://www.facebook.com/{post}" + ("" if r.status_code < 400 else " AI LABEL FAILED, add it by hand")


def threads():
    tok, = need("THREADS_TOKEN"); B = "https://graph.threads.net/v1.0"; kids = []
    for i in range(1, N + 1):
        c = J(requests.post(f"{B}/me/threads", data={"media_type": "IMAGE", "is_carousel_item": "true", "image_url": link(f"{i}.jpg"), "access_token": tok}, timeout=90), "image")["id"]
        wait(f"{B}/{c}", {"fields": "status", "access_token": tok}, "status"); kids.append(c)
    c = J(requests.post(f"{B}/me/threads", data={"media_type": "CAROUSEL", "children": ",".join(kids), "text": (CAP + AI)[:500], "access_token": tok}, timeout=90), "carousel")["id"]
    wait(f"{B}/{c}", {"fields": "status", "access_token": tok}, "status")
    m = J(requests.post(f"{B}/me/threads_publish", data={"creation_id": c, "access_token": tok}, timeout=90), "publish")["id"]
    return J(requests.get(f"{B}/{m}", params={"fields": "permalink", "access_token": tok}, timeout=60), "link").get("permalink", m)


def telegram():
    tok, chat = need("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHANNEL"); hs = {f"p{i}": open(f(f"s{i}.jpg"), "rb") for i in range(1, N + 1)}
    med = [{"type": "photo", "media": f"attach://p{i}", **({"caption": (CAP + AI)[:1024]} if i == 1 else {})} for i in range(1, N + 1)]
    r = requests.post(f"https://api.telegram.org/bot{tok}/sendMediaGroup", data={"chat_id": chat, "media": json.dumps(med)}, files=hs, timeout=180)
    return "message " + str(J(r, "album")["result"][0]["message_id"])


def bluesky():
    user, pw = need("BLUESKY_HANDLE", "BLUESKY_APP_PASSWORD"); B = "https://bsky.social/xrpc"
    s = J(requests.post(f"{B}/com.atproto.server.createSession", json={"identifier": user, "password": pw}, timeout=60), "login"); H = {"Authorization": "Bearer " + s["accessJwt"]}; im = []
    for i in range(1, min(N, 4) + 1):
        b = J(requests.post(f"{B}/com.atproto.repo.uploadBlob", headers={**H, "Content-Type": "image/jpeg"}, data=open(f(f"s{i}.jpg"), "rb").read(), timeout=120), "image")["blob"]
        im.append({"alt": P["title"], "image": b, "aspectRatio": {"width": 9, "height": 16}})
    rec = {"$type": "app.bsky.feed.post", "text": (short(300 - len(AI)) + AI), "createdAt": dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z"), "embed": {"$type": "app.bsky.embed.images", "images": im}}
    u = J(requests.post(f"{B}/com.atproto.repo.createRecord", headers=H, json={"repo": s["did"], "collection": "app.bsky.feed.post", "record": rec}, timeout=60), "post")["uri"]
    return f"https://bsky.app/profile/{user}/post/" + u.split("/")[-1]


def short(n):
    t = (TEXTS.get("short") or CAP).replace("1 to 6", "1 to 4")    # these channels show 4 images
    return t if len(t) <= n else t[:n - 1].rsplit(" ", 1)[0] + "…"


def used(channel, period):
    """How many posts this channel already has this month or today (this post itself not counted)."""
    now = dt.datetime.now(dt.timezone.utc).strftime(period); n = 0
    for d in os.listdir(os.path.join(a.root, "posts")):
        p = os.path.join(a.root, "posts", d, "status.json")
        if d != a.id and os.path.exists(p):
            e = json.load(open(p)).get(channel, {}); n += e.get("state") in ("posted", "posting", "failed") and e.get("at", "").startswith(now)
    return n


def snapchat():
    """Spotlight through bundle.social. Free plan: 20 posts a month, so at most 1 a day and 20 a month."""
    k, = need("BUNDLE_API_KEY"); B = "https://api.bundle.social/api/v1"; H = {"x-api-key": k}
    if used("snapchat", "%Y-%m-%d") >= 1: raise Skip("already 1 Spotlight today (free plan)")
    if used("snapchat", "%Y-%m") >= 20: raise Skip("20 free posts this month are used")
    team = E("BUNDLE_TEAM_ID")
    if not team:
        t = J(requests.get(f"{B}/team", headers=H, timeout=60), "team"); t = t.get("items", t) if isinstance(t, dict) else t; team = t[0]["id"]
    with open(f("video.mp4"), "rb") as h:
        up = J(requests.post(f"{B}/upload", headers=H, data={"teamId": team}, files={"file": ("video.mp4", h, "video/mp4")}, timeout=300), "upload")["id"]
    when = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    pid = J(requests.post(f"{B}/post", headers=H, json={"teamId": team, "title": P["title"], "postDate": when, "status": "SCHEDULED", "socialAccountTypes": ["SNAPCHAT"],
            "data": {"SNAPCHAT": {"type": "SPOTLIGHT", "description": (P["title"] + AI.replace("\n\n", " "))[:160], "uploadIds": [up]}}}, timeout=90), "post")["id"]
    for _ in range(30):
        time.sleep(10); d = J(requests.get(f"{B}/post/{pid}", headers=H, timeout=60), "status")
        if d.get("status") == "POSTED": return "bundle " + pid
        if d.get("status") == "ERROR": raise RuntimeError("Snapchat: " + json.dumps(d.get("errors") or d.get("error"))[:400])
    return "bundle " + pid + " (sent, not confirmed yet)"


def x():
    k = need("X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_SECRET"); text = short(270)
    if re.search(r"https?://|www\.|\b[\w-]+\.(com|co|net|org|nl|io|shop|store)\b", text, re.I): raise RuntimeError("a link costs $0.20, take it out")
    if used("x", "%Y-%m") >= X_MAX_MONTH: raise RuntimeError("X budget for this month is used")
    from requests_oauthlib import OAuth1
    au = OAuth1(*k); ids = []
    for i in range(1, min(N, 4) + 1):
        d = J(requests.post("https://api.x.com/2/media/upload", auth=au, data={"media_category": "tweet_image"}, files={"media": open(f(f"s{i}.jpg"), "rb")}, timeout=120), "image"); ids.append(str(d["data"]["id"]))
    d = J(requests.post("https://api.x.com/2/tweets", auth=au, json={"text": text, "media": {"media_ids": ids}, **({"made_with_ai": True} if LABEL else {})}, timeout=60), "post")
    return "https://x.com/i/status/" + d["data"]["id"]


def linkedin():
    tok, who = need("LINKEDIN_TOKEN", "LINKEDIN_AUTHOR"); B = "https://api.linkedin.com/rest"
    H = {"Authorization": "Bearer " + tok, "LinkedIn-Version": E("LINKEDIN_VERSION") or "202611", "X-Restli-Protocol-Version": "2.0.0"}
    v = J(requests.post(f"{B}/documents?action=initializeUpload", headers=H, json={"initializeUploadRequest": {"owner": who}}, timeout=60), "start")["value"]
    r = requests.put(v["uploadUrl"], headers={"Authorization": "Bearer " + tok}, data=open(f("slides.pdf"), "rb").read(), timeout=300)
    if r.status_code >= 400: raise RuntimeError(f"upload HTTP {r.status_code}")
    time.sleep(15); t = re.sub(r"([\\|{}@\[\]()<>#*_~])", r"\\\1", CAP + AI)
    r = requests.post(f"{B}/posts", headers=H, json={"author": who, "commentary": t, "visibility": "PUBLIC", "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
                      "content": {"media": {"title": P["title"], "id": v["document"]}}, "lifecycleState": "PUBLISHED", "isReshareDisabledByAuthor": False}, timeout=60)
    if r.status_code >= 400: raise RuntimeError(f"post HTTP {r.status_code} {r.text[:400]}")
    return "https://www.linkedin.com/feed/update/" + r.headers.get("x-restli-id", "")


def gql(q, v=None):
    k, = need("BUFFER_API_KEY"); d = J(requests.post("https://api.buffer.com", headers={"Authorization": "Bearer " + k}, json={"query": q, "variables": v or {}}, timeout=90), "buffer")
    if d.get("errors"): raise RuntimeError("buffer: " + json.dumps(d["errors"])[:500])
    return d["data"]


_B = {}


def buffer_info():
    if not _B:
        _B["org"] = gql("{ account { organizations { id } } }")["account"]["organizations"][0]["id"]
        _B["ch"] = gql("query($o: OrganizationId!){ channels(input:{organizationId:$o}){ id service metadata { ... on PinterestMetadata { boards { name serviceId } } } } }", {"o": _B["org"]})["channels"]
    return _B["org"], {c["service"].lower(): c for c in _B["ch"]}


def asset(name):
    import base64
    b = lambda s: base64.b64encode(s.encode()).decode(); body = open(f(name), "rb").read(); org, _ = buffer_info()
    if name in _B: return _B[name]
    r = requests.post("https://uploads.buffer.com/uploads", headers={"Authorization": "Bearer " + E("BUFFER_API_KEY"), "Tus-Resumable": "1.0.0", "Content-Type": "application/offset+octet-stream",
                      "Upload-Length": str(len(body)), "Upload-Metadata": f"filename {b(name)},organizationId {b(org)}"}, data=body, timeout=300)
    _B[name] = J(r, "upload")["id"]; return _B[name]


def buffered(service):
    need("BUFFER_API_KEY"); _, ch = buffer_info(); c = ch.get(service)
    if not c: raise Skip("not connected in Buffer")
    if service == "pinterest":
        bs = (c.get("metadata") or {}).get("boards") or []; want = (E("PINTEREST_BOARD") or "Jaffary Studios").lower()
        bd = next((x for x in bs if x["name"].lower() == want), None)
        if not bd: raise RuntimeError("Pinterest board not found: " + want)      # never post on his private reference boards
        meta = {"pinterest": {"boardServiceId": bd["serviceId"], "title": TITLE("pinterest")[:100], "url": "https://jaffary.com"}}; assets = [{"image": {"id": asset("1.jpg")}}]; text = ((TEXTS.get("pinterest") or CAP.split("\n\nWhich one")[0]) + AI)[:500]
    elif service == "tiktok":
        meta = {"tiktok": {"isAiGenerated": LABEL, "isBrandOrganic": True}}; assets = [{"video": {"id": asset("video.mp4")}}]; text = TEXTS.get(service) or CAP
    else:
        meta = {"youtube": {"title": TITLE("youtube")[:100], "categoryId": "26", "isAiGenerated": LABEL, "madeForKids": False, "type": "short"}}; assets = [{"video": {"id": asset("video.mp4")}}]; text = TEXTS.get(service) or CAP
    d = gql("mutation($i: CreatePostInput!){ createPost(input:$i){ __typename ... on PostActionSuccess { post { id } } ... on MutationError { message } } }",
            {"i": {"channelId": c["id"], "text": text, "schedulingType": "automatic", "mode": "shareNow", "assets": assets, "metadata": meta}})["createPost"]
    if d.get("message"): raise RuntimeError(d["message"])
    return "buffer " + d["post"]["id"]


JOBS = {f"instagram:{k}": (lambda k=k: instagram(k)) for k in P.get("instagram_accounts", [])}
JOBS.update(facebook=facebook, threads=threads, x=x, linkedin=linkedin, telegram=telegram, bluesky=bluesky,
            tiktok=lambda: buffered("tiktok"), pinterest=lambda: buffered("pinterest"), youtube=lambda: buffered("youtube"), snapchat=snapchat)


def check():
    """Test the connections. Nothing is published."""
    out = {}
    def t(n, fn):
        try: out[n] = fn()
        except Skip as e: out[n] = str(e)
        except Exception as e: out[n] = "FAIL " + str(e)
        print(n, "->", "ok" if not str(out[n]).startswith(("FAIL", "not")) else str(out[n]).split(":")[0][:40])
    for k in ("jaffarym", "jaffarystudios"):
        t("instagram " + k, lambda: ig_child(k, "ig1.jpg")); t("page " + k, lambda: fb_page(k)[1])
        t("permissions " + k, lambda: J(requests.get(f"{ig.GRAPH}/{V}/debug_token", params={"input_token": ig._cfg(k)[0], "access_token": ig._cfg(k)[0]}, timeout=60), "token")["data"].get("scopes"))
        def up():
            tok, pid = fb_page(k)
            i = J(requests.post(f"{ig.GRAPH}/{V}/{pid}/photos", data={"published": "false", "temporary": "true", "access_token": tok}, files={"source": open(f("1.jpg"), "rb")}, timeout=120), "photo")["id"]
            return i
        t("facebook upload " + k, up)
    t("buffer", lambda: {k: [b["name"] for b in ((c.get("metadata") or {}).get("boards") or [])] for k, c in buffer_info()[1].items()})
    for n in ("threads", "x", "linkedin", "telegram", "bluesky", "snapchat"): t(n, lambda: who(n))
    json.dump(out, open(os.path.join(a.root, "check.json"), "w"), indent=1, default=str); save_plain()


def who(name):
    """Real login test per channel, nothing is posted."""
    if name == "threads": return J(requests.get("https://graph.threads.net/v1.0/me", params={"fields": "username", "access_token": need("THREADS_TOKEN")[0]}, timeout=60), "threads")["username"]
    if name == "telegram":
        t, c = need("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHANNEL"); b = J(requests.get(f"https://api.telegram.org/bot{t}/getMe", timeout=60), "bot")["result"]["id"]
        m = J(requests.get(f"https://api.telegram.org/bot{t}/getChatMember", params={"chat_id": c, "user_id": b}, timeout=60), "channel")["result"]
        if not m.get("can_post_messages"): raise RuntimeError("the bot is no admin of the channel")
        return "ok"
    if name == "bluesky":
        u, w = need("BLUESKY_HANDLE", "BLUESKY_APP_PASSWORD"); return J(requests.post("https://bsky.social/xrpc/com.atproto.server.createSession", json={"identifier": u, "password": w}, timeout=60), "login")["handle"]
    if name == "linkedin": need("LINKEDIN_AUTHOR"); return J(requests.get("https://api.linkedin.com/v2/userinfo", headers={"Authorization": "Bearer " + need("LINKEDIN_TOKEN")[0]}, timeout=60), "linkedin")["sub"]
    if name == "snapchat": return J(requests.get("https://api.bundle.social/api/v1/team", headers={"x-api-key": need("BUNDLE_API_KEY")[0]}, timeout=60), "bundle") and "ok"
    need("X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_SECRET"); return "keys are there, not tested (a test costs money)"


def save_plain():
    g = lambda *c: subprocess.run(["git", "-C", a.root, *c], check=True, capture_output=True)
    g("add", "-A"); g("commit", "-qm", "check"); g("pull", "-q", "--rebase", "origin", "social"); g("push", "-q", "origin", "HEAD:social")


if a.mode == "check": check(); sys.exit(0)
if P.get("approved") is not True: print("Not approved. Nothing posted."); sys.exit(1)
only = [o for o in a.only.split(",") if o]
bad = 0
for name, fn in JOBS.items():
    if only and name.split(":")[0] not in only: continue
    if S.get(name, {}).get("state") in ("posted", "posting"): print(name, "-> already done"); continue     # never twice, not even after a crash
    now = lambda: dt.datetime.now(dt.timezone.utc).isoformat()[:19]
    S[name] = {"state": "posting", "at": now()}; save()
    try: S[name] = {"state": "posted", "at": now(), "link": fn()}
    except Skip as e: S[name] = {"state": "skipped", "why": str(e)}
    except Exception as e: bad += 1; S[name] = {"state": "failed", "at": now(), "why": re.sub(r"(access_token=|bot)[\w:%-]{20,}", r"\1***", str(e))[:700]}
    print(name, "->", S[name]["state"]); save()
sys.exit(1 if bad else 0)
