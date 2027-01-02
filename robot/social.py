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
ap = argparse.ArgumentParser(); ap.add_argument("mode", choices=["check", "post"]); ap.add_argument("--root", required=True); ap.add_argument("--id", required=True); ap.add_argument("--only", default="")
a = ap.parse_args()
assert re.fullmatch(r"[\w-]{1,60}", a.id)
D = os.path.join(a.root, "posts", a.id); P = json.load(open(os.path.join(D, "post.json"), encoding="utf-8")); N = P["count"]; CAP = P["caption"]
AI = "\n\nImages made with AI."      # for channels that have no AI label of their own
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
    c = J(requests.post(f"{ig.GRAPH}/{V}/{uid}/media", data={"media_type": "CAROUSEL", "children": ",".join(kids), "caption": CAP, "is_ai_generated": "true", "access_token": tok}, timeout=90), "carousel")["id"]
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
    t = CAP.replace("1 to 6", "1 to 4")    # these channels show 4 images
    return t if len(t) <= n else t[:n - 1].rsplit(" ", 1)[0] + "…"


def x():
    k = need("X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_SECRET"); text = short(270)
    if re.search(r"https?://|www\.|\b[\w-]+\.(com|co|net|org|nl|io|shop|store)\b", text, re.I): raise RuntimeError("a link costs $0.20, take it out")
    month = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m"); used = 0
    for d in os.listdir(os.path.join(a.root, "posts")):
        p = os.path.join(a.root, "posts", d, "status.json")
        if os.path.exists(p): used += json.load(open(p)).get("x", {}).get("at", "").startswith(month)
    if used >= X_MAX_MONTH: raise RuntimeError("X budget for this month is used")
    from requests_oauthlib import OAuth1
    au = OAuth1(*k); ids = []
    for i in range(1, min(N, 4) + 1):
        d = J(requests.post("https://api.x.com/2/media/upload", auth=au, data={"media_category": "tweet_image"}, files={"media": open(f(f"s{i}.jpg"), "rb")}, timeout=120), "image"); ids.append(str(d["data"]["id"]))
    d = J(requests.post("https://api.x.com/2/tweets", auth=au, json={"text": text, "media": {"media_ids": ids}, "made_with_ai": True}, timeout=60), "post")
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
        bs = (c.get("metadata") or {}).get("boards") or []; want = (E("PINTEREST_BOARD") or "jaffary").lower()
        bd = next((x for x in bs if x["name"].lower() == want), None)
        if not bd: raise RuntimeError("Pinterest board not found: " + want)      # never post on his private reference boards
        meta = {"pinterest": {"boardServiceId": bd["serviceId"], "title": P["title"][:100], "url": "https://jaffary.com"}}; assets = [{"image": {"id": asset("1.jpg")}}]; text = (CAP.split("\n\nWhich one")[0] + AI)[:500]
    elif service == "tiktok":
        meta = {"tiktok": {"isAiGenerated": True, "isBrandOrganic": True}}; assets = [{"video": {"id": asset("video.mp4")}}]; text = CAP
    else:
        meta = {"youtube": {"title": P["title"][:100], "categoryId": "26", "isAiGenerated": True, "madeForKids": False, "type": "short"}}; assets = [{"video": {"id": asset("video.mp4")}}]; text = CAP
    d = gql("mutation($i: CreatePostInput!){ createPost(input:$i){ __typename ... on PostActionSuccess { post { id } } ... on MutationError { message } } }",
            {"i": {"channelId": c["id"], "text": text, "schedulingType": "automatic", "mode": "shareNow", "assets": assets, "metadata": meta}})["createPost"]
    if d.get("message"): raise RuntimeError(d["message"])
    return "buffer " + d["post"]["id"]


JOBS = {f"instagram:{k}": (lambda k=k: instagram(k)) for k in P.get("instagram_accounts", [])}
JOBS.update(facebook=facebook, threads=threads, x=x, linkedin=linkedin, telegram=telegram, bluesky=bluesky,
            tiktok=lambda: buffered("tiktok"), pinterest=lambda: buffered("pinterest"), youtube=lambda: buffered("youtube"))


def check():
    """Test the connections. Nothing is published."""
    out = {}
    def t(n, fn):
        try: out[n] = fn()
        except Skip as e: out[n] = str(e)
        except Exception as e: out[n] = "FAIL " + str(e)
        print(n, "->", "ok" if not str(out[n]).startswith(("FAIL", "not")) else str(out[n]).split(":")[0][:40])
    for k in ("jaffarym", "jaffarystudios"):
        def tall():
            tok, uid, _ = ig._cfg(k); kids = [ig_child(k, f"{i}.jpg") for i in (1, 2)]
            c = J(requests.post(f"{ig.GRAPH}/{V}/{uid}/media", data={"media_type": "CAROUSEL", "children": ",".join(kids), "caption": "test", "is_ai_generated": "true", "access_token": tok}, timeout=90), "carousel")["id"]
            wait(f"{ig.GRAPH}/{V}/{c}", {"fields": "status_code,status", "access_token": tok}, "status_code"); return c
        t("carousel 9:16, not published " + k, tall)
        def sizes():
            import io; from PIL import Image
            tok, uid, _ = ig._cfg(k); o = []
            for m in J(requests.get(f"{ig.GRAPH}/{V}/{uid}/media", params={"fields": "permalink,media_type,children{media_url,media_type}", "limit": 40, "access_token": tok}, timeout=60), "media")["data"]:
                if m["media_type"] == "CAROUSEL_ALBUM" and len(o) < 4:
                    o.append([m["permalink"]] + [Image.open(io.BytesIO(requests.get(c["media_url"], timeout=60).content)).size for c in m["children"]["data"][:3] if c["media_type"] == "IMAGE"])
            return o
        t("sizes of his carousels " + k, sizes)
        t("instagram " + k, lambda: ig_child(k, "ig1.jpg")); t("instagram 9:16 " + k, lambda: ig_child(k, "1.jpg")); t("page " + k, lambda: fb_page(k)[1])
        t("permissions " + k, lambda: J(requests.get(f"{ig.GRAPH}/{V}/debug_token", params={"input_token": ig._cfg(k)[0], "access_token": ig._cfg(k)[0]}, timeout=60), "token")["data"].get("scopes"))
        def up():
            tok, pid = fb_page(k)
            i = J(requests.post(f"{ig.GRAPH}/{V}/{pid}/photos", data={"published": "false", "temporary": "true", "access_token": tok}, files={"source": open(f("1.jpg"), "rb")}, timeout=120), "photo")["id"]
            return i
        t("facebook upload " + k, up)
    t("buffer", lambda: [c for c in buffer_info()[1]])
    for n, ks in {"threads": ["THREADS_TOKEN"], "x": ["X_ACCESS_TOKEN"], "linkedin": ["LINKEDIN_TOKEN"], "telegram": ["TELEGRAM_BOT_TOKEN"], "bluesky": ["BLUESKY_HANDLE"]}.items(): t(n, lambda: bool(need(*ks)))
    json.dump(out, open(os.path.join(a.root, "check.json"), "w"), indent=1, default=str); save_plain()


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
