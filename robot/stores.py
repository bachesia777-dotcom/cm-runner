"""1) download Google Maps datasets  2) crawl each store site for competitor brands  3) web-search brand stockists
-> fetched/stores_checked.csv, fetched/brand_search.csv"""
import requests,re,csv,json,time,sys
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse,urljoin,unquote,parse_qs
H={'User-Agent':'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36','Accept-Language':'en'}
DS=dict(x.split(':') for x in sys.argv[1].split(',')) if sys.argv[1]!='OSM' else {}
A="Gallery Dept|Rhude|Amiri|Fear of God|Chrome Hearts|Palm Angels|Acne Studios|Warren Lotas|Purple Brand|Who Decides War|Denim Tears|Balenciaga|Vetements|Enfants Riches|ALYX|A-COLD-WALL|Off-White|R13|Kapital|Mastermind Japan|Undercover|Junya Watanabe|Number \\(N\\)ine|Hysteric Glamour|Rick Owens|Y-3|DSQUARED2|Balmain|Philipp Plein|GCDS|Just Cavalli|MISBHV|Faith Connexion|C2H4|KidSuper|Mowalola|Feng Chen Wang|Sankuanz|Ottolinger|Namacheko|032c|Doublet|Readymade"
B="Represent|Cole Buxton|Cold Culture|Derschutze|DRMERS|Nude Project|EME Studios|Mertra|Peso Clo|Live Fast Die Young|Guapi|Hellstar|Syna World|Corteiz|Unknown London|Trapstar|Hoodrich|HNR LDN|Sixth June|TwoJeys|Scuffers|Pegador|Project X Paris|Entire Studios|Pangaia|Colorful Standard|Daily Paper|Arte Antwerp|Filling Pieces|Les Benjamins|Adanola|Honor The Gift|Pleasures|Stussy|Stüssy|Awake NY|Hélas|Valabasas|Embellish|Smoke Rise|Rock Revival|Cult of Individuality|Ksubi|Basketcase|No Faith Studios|Born x Raised|Hardies|SikSilk|MNML|Haculla|Civil Regime|Madhappy|Vuja D|Jaded London|Paly Hollywood|I Love Ugly|A Better Mistake|Sinners Attire|Prevu|Zanerobe|EPTM|Brooklyn Projects|Karl Kani|Billionaire Studios|Siberia Hills|Born Fly|Aelfric Eden|Cactus Plant Flea Market|The Hundreds|Patta|Thisisneverthat|Thug Club|Aime Leon Dore|Axel Arigato|Our Legacy|Casablanca|Carhartt WIP|Wood Wood|Norse Projects|Les Deux|Ami Paris|Kith|Maharishi|Neighborhood|Noah NY|Satisfy|Soulland|Anti Social Social Club|C.P. Company|Cav Empt|Whoisjacov|Sporty & Rich|Lownn|John Elliott|Represent Clo"
RA=re.compile(r'\b('+A+r')\b',re.I); RB=re.compile(r'\b('+B+r')\b',re.I)
EM=re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z.]{2,}')
BAD=('.png','.jpg','.gif','.webp','example.','sentry','wixpress','domain.com','email.com')
rows=[]
for city,d in DS.items():
    try:
        it=requests.get(f'https://api.apify.com/v2/datasets/{d}/items?clean=true&format=json',timeout=60).json()
    except Exception as e: print('dl fail',city,e); continue
    print('dl',city,len(it))
    for x in it:
        rows.append({'city':city,'name':x.get('title',''),'category':x.get('categoryName',''),'website':x.get('website') or '',
          'phone':x.get('phone') or '','emails':';'.join(x.get('emails') or []),'instagram':';'.join(x.get('instagrams') or []),
          'address':x.get('address') or '','rating':x.get('totalScore') or '','reviews':x.get('reviewsCount') or ''})
import os
if os.path.exists(f"fetched/osm_stores{os.environ.get('TAG','')}.csv") and sys.argv[1]=='OSM': rows=list(csv.DictReader(open(f"fetched/osm_stores{os.environ.get('TAG','')}.csv")))
seen=set();R=[]
for r in rows:
    k=(r['name'].lower(),r['city'])
    if k not in seen: seen.add(k);R.append(r)
print('unique stores',len(R))
PATHS=['','/pages/brands','/brands','/collections','/pages/designers','/designers','/collections/all','/pages/about','/pages/contact','/contact']
def check(r):
    u=r['website']
    if not u: r.update(a='',b='',site_emails='',checked='no site');return r
    if not u.startswith('http'): u='https://'+u
    base='{0.scheme}://{0.netloc}'.format(urlparse(u))
    fa,fb,em=set(),set(),set();ok=0
    for p in PATHS:
        try:
            t=requests.get(base+p,headers=H,timeout=12).text
        except Exception: continue
        ok+=1
        fa|={m.lower() for m in RA.findall(t)}; fb|={m.lower() for m in RB.findall(t)}
        em|={e.lower() for e in EM.findall(t) if not e.lower().endswith(BAD) and not any(b in e.lower() for b in BAD)}
    r.update(a=';'.join(sorted(fa)),b=';'.join(sorted(fb)),site_emails=';'.join(sorted(em))[:300],checked='ok' if ok else 'unreachable')
    return r
with ThreadPoolExecutor(40) as ex: R=list(ex.map(check,R))
R.sort(key=lambda r:-(len(r['a'].split(';'))*0+ (len([x for x in r['b'].split(';') if x])*2+len([x for x in r['a'].split(';') if x]))))
f=['city','name','category','website','emails','site_emails','instagram','phone','a','b','checked','address','rating','reviews']
OUT=f"fetched/osm_checked{os.environ.get('TAG','')}.csv" if sys.argv[1]=='OSM' else 'fetched/stores_checked.csv'
w=csv.DictWriter(open(OUT,'w',newline=''),fieldnames=f,extrasaction='ignore');w.writeheader();w.writerows(R)
print('with A or B brands',sum(1 for r in R if r['a'] or r['b']))
if sys.argv[1]=='OSM': sys.exit(0)
# 3) search retailers per brand (DuckDuckGo html)
brands=[b.replace('\\','') for b in B.split('|')][:80]+[a.replace('\\','') for a in A.split('|')][:30]
SKIP=('instagram','facebook','tiktok','youtube','pinterest','reddit','wikipedia','twitter','x.com','linkedin','amazon','ebay','depop','grailed','vinted','stockx','goat.com','lyst','google','duckduckgo','apple.com')
out=[]
for b in brands:
    for q in [f'"{b}" stockist',f'buy "{b}" online store']:
        try:
            t=requests.post('https://html.duckduckgo.com/html/',data={'q':q},headers=H,timeout=20).text
        except Exception: continue
        for l in re.findall(r'class="result__a" href="([^"]+)"',t):
            if 'uddg=' in l: l=unquote(parse_qs(urlparse(l).query).get('uddg',[l])[0])
            dom=urlparse(l).netloc.replace('www.','')
            if dom and not any(s in dom for s in SKIP) and b.lower().replace(' ','') not in dom.replace('-',''):
                out.append((b,dom,l))
        time.sleep(1.5)
    print('search',b,len(out))
w=csv.writer(open('fetched/brand_search.csv','w',newline=''));w.writerow(['brand','domain','url']);w.writerows(out)
