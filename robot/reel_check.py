"""Looks at reels that creators handed in, with the free official Instagram API. This log is public: print counts only."""
import json, os, re, time, urllib.error, urllib.parse, urllib.request

API = "https://adhrbsmnytgfqqxdtpzf.supabase.co/functions/v1/os-reels"
VER = os.environ.get("GRAPH_VERSION", "v26.0")
ACC = [(os.environ.get("META_PAGE_TOKEN"), os.environ.get("IG_USER_ID")), (os.environ.get("META_PAGE_TOKEN_2"), os.environ.get("IG_USER_ID_2"))]
ACC = [a for a in ACC if all(a)]


def call(url, data=None, headers=None):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read())
        except Exception:
            return e.code, {}


def ours(data=None):
    _, t = call(os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"] + "&audience=jaffary-os-reels", headers={"Authorization": "Bearer " + os.environ["ACTIONS_ID_TOKEN_REQUEST_TOKEN"]})
    s, b = call(API, None if data is None else json.dumps(data).encode(), {"Authorization": "Bearer " + t["value"], "Content-Type": "application/json"})
    if s != 200:
        raise SystemExit(f"our system answered {s}")
    return b


def media(handle, k, views=True):
    token, ig = ACC[k % len(ACC)]
    f = f"business_discovery.username({handle}){{media.limit(60){{permalink,caption,like_count,comments_count{',view_count' if views else ''}}}}}"
    return call(f"https://graph.facebook.com/{VER}/{ig}?" + urllib.parse.urlencode({"fields": f, "access_token": token}))


def main():
    todo = ours()
    print(f"{len(todo)} reels to check")
    by, res, other = {}, [], 0
    for t in todo:
        by.setdefault(t["handle"], []).append(t)
    for k, (h, items) in enumerate(by.items()):
        s, j = media(h, k)
        if s != 200 and (j.get("error") or {}).get("code") == 100:
            s, j = media(h, k, False)
        if s != 200:
            code = (j.get("error") or {}).get("code")
            if code != 110:  # a limit or a broken key says nothing about the reel: try again next time
                other += 1
                time.sleep(5)
                continue
        posts = {}
        for m in (j.get("business_discovery", {}).get("media", {}) or {}).get("data", []):
            c = re.search(r"/(?:reel|reels|p)/([A-Za-z0-9_-]+)", m.get("permalink", ""))
            if c:
                posts[c.group(1)] = m
        for t in items:
            m = posts.get(t["reel"])
            if not m:
                res.append({"id": t["id"], "found": False})
                continue
            cap = (m.get("caption") or "").lower()
            res.append({"id": t["id"], "found": True, "tagged": "@jaffarystudios" in cap, "has_code": bool(t.get("code")) and t["code"].lower() in cap,
                        "likes": m.get("like_count"), "comments": m.get("comments_count"), "views": m.get("view_count")})
        time.sleep(2)
    if res:
        ours(res)
    print(f"checked {len(res)}, found {sum(r['found'] for r in res)}, api errors {other}")
    if other and not res:
        raise SystemExit("Instagram did not answer")


def selftest():
    s, j = media("jaffarystudios", 0)
    v = s == 200
    if not v:
        s, j = media("jaffarystudios", 0, False)
    d = (j.get("business_discovery", {}).get("media", {}) or {}).get("data", [])
    print(f"self test: status {s}, posts read {len(d)}, with views {sum('view_count' in m for m in d)}, views allowed {v}, error {(j.get('error') or {}).get('code')}")


if __name__ == "__main__":
    if os.environ.get("SELFTEST") == "1":
        selftest()
    main()
