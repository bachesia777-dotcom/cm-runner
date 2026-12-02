"""parser.im API helper. Key from env PARSER_KEY only, never printed.
Usage: python robot/parser_api.py status            -> data/parser/status.json
       python robot/parser_api.py result <tid,...>  -> data/parser/result-<tid>.csv"""
import json, os, sys, requests
K = os.environ["PARSER_KEY"].strip()
U = "https://parser.im/api.php"
os.makedirs("data/parser", exist_ok=True)
def get(**p):
    r = requests.get(U, params={"key": K, **p}, timeout=120)
    return r
if sys.argv[1] == "status":
    r = get(mode="status", status=7)
    try: d = r.json()
    except Exception: d = {"http": r.status_code, "text": r.text[:300].replace(K, "***")}
    json.dump(d, open("data/parser/status.json", "w"), indent=1, ensure_ascii=False)
    print("ok" if isinstance(d, dict) and d.get("status") == "ok" else "check data/parser/status.json")
elif sys.argv[1] == "result":
    for tid in sys.argv[2].split(","):
        r = get(mode="result", tid=tid, format="csv")
        open(f"data/parser/result-{tid}.csv", "w").write(r.text.replace(K, "***"))
        print(tid, len(r.text.splitlines()))
