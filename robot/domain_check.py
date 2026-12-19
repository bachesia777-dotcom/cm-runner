"""python robot/domain_check.py a.com,b.com -> prints FREE/TAKEN via RDAP"""
import sys,requests
for d in sys.argv[1].split(','):
    tld=d.rsplit('.',1)[1]
    u={'com':'https://rdap.verisign.com/com/v1/domain/','net':'https://rdap.verisign.com/net/v1/domain/'}.get(tld,'https://rdap.org/domain/')+d
    try:
        r=requests.get(u,timeout=20);s='TAKEN' if r.status_code==200 else 'FREE' if r.status_code==404 else f'?{r.status_code}'
    except Exception as e: s='?err'
    print(s,d)
