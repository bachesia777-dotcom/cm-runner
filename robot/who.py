"""Public business info (Instagram business_discovery) for a list of handles in the private repo. Saved only in the private repo. Logs show counts only."""
import json, os, subprocess, sys, requests
sys.path.insert(0, os.path.dirname(__file__)); import ig
root = sys.argv[1]; tok, uid, ver = ig._cfg("jaffarystudios"); out = {}
for h in open(os.path.join(root, "who_in.txt")).read().split():
    f = "business_discovery.username(%s){username,name,biography,website,followers_count,media_count}" % h
    d = requests.get(f"{ig.GRAPH}/{ver}/{uid}", params={"fields": f, "access_token": tok}, timeout=60).json()
    out[h] = d.get("business_discovery") or {"error": (d.get("error") or {}).get("code"), "sub": (d.get("error") or {}).get("error_subcode")}
json.dump(out, open(os.path.join(root, "who_out.json"), "w"), ensure_ascii=False, indent=0)
print(sum("error" not in v for v in out.values()), "found of", len(out), "errors", sorted({str(v["error"]) for v in out.values() if "error" in v}))
g = lambda *c: subprocess.run(["git", "-C", root, *c], check=True, capture_output=True)
g("add", "-A"); g("commit", "-qm", "who"); g("pull", "-q", "--rebase", "origin", "social"); g("push", "-q", "origin", "HEAD:social")
