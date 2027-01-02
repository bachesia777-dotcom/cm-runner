"""Collect comments on OUR OWN Instagram posts, without names, to learn what customers ask. Saved only in the private repo. Logs show counts only."""
import json, os, re, subprocess, sys, requests
sys.path.insert(0, os.path.dirname(__file__)); import ig
out = []; root = sys.argv[1]; V = "v26.0"
for acct in ("jaffarystudios",):
    tok, uid, _ = ig._cfg(acct); url = f"{ig.GRAPH}/{V}/{uid}/media"; par = {"fields": "id,permalink,caption,timestamp,like_count,comments_count", "limit": 50, "access_token": tok}; posts = []
    for _ in range(4):
        d = requests.get(url, params=par, timeout=60).json(); posts += d.get("data", [])
        if not (d.get("paging") or {}).get("next"): break
        url, par = d["paging"]["next"], {}
    for p in posts:
        if not p.get("comments_count"): continue
        u = f"{ig.GRAPH}/{V}/{p['id']}/comments"; q = {"fields": "text,like_count,timestamp", "limit": 50, "access_token": tok}
        for _ in range(3):
            d = requests.get(u, params=q, timeout=60).json()
            for c in d.get("data", []): out.append({"p": p["permalink"].split("/")[-2], "t": re.sub(r"@[\w.]+", "@x", c.get("text", ""))[:300], "d": c.get("timestamp", "")[:10]})
            if not (d.get("paging") or {}).get("next"): break
            u, q = d["paging"]["next"], {}
    json.dump([{k: p.get(k) for k in ("permalink", "caption", "timestamp", "like_count", "comments_count")} for p in posts], open(os.path.join(root, "voice_posts.json"), "w"), ensure_ascii=False)
json.dump(out, open(os.path.join(root, "voice_comments.json"), "w"), ensure_ascii=False, indent=0); print(len(out), "comments")
g = lambda *c: subprocess.run(["git", "-C", root, *c], check=True, capture_output=True)
g("add", "-A"); g("commit", "-qm", "voice"); g("pull", "-q", "--rebase", "origin", "social"); g("push", "-q", "origin", "HEAD:social")
