"""Fetch stockist pages of similar brands, extract retailer names/links -> stockists.csv"""
import requests,re,csv,sys
from urllib.parse import urljoin,urlparse
H={'User-Agent':'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124 Safari/537.36'}
B=sys.argv[1].split(',')
P=['/pages/stockists','/pages/stockist','/stockists','/pages/retailers','/pages/store-locator','/pages/where-to-buy','/pages/find-a-store']
out=[]
for b in B:
    for p in P:
        u='https://'+b+p
        try: r=requests.get(u,headers=H,timeout=20)
        except Exception: continue
        if r.status_code!=200 or len(r.text)<2000: continue
        t=r.text
        links=set(re.findall(r'href="(https?://[^"]+)"',t))
        ig=set(re.findall(r'instagram\.com/([A-Za-z0-9_.]{2,30})',t))
        em=set(re.findall(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[a-z]{2,}',t))
        dom=urlparse(u).netloc.replace('www.','')
        ext=[l for l in links if dom not in l and not any(x in l for x in ['shopify','facebook','twitter','tiktok','youtube','pinterest','apple.com','google','klarna','paypal','instagram'])]
        for l in ext: out.append((b,'site',l))
        for i in ig: out.append((b,'instagram',i))
        for e in em: out.append((b,'email',e))
        print(b,p,len(ext),len(ig),len(em)); break
    else: print(b,'none')
w=csv.writer(open('stockists.csv','w',newline='')); w.writerow(['brand','type','value']); w.writerows(out)
