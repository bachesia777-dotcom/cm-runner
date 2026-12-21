"""OpenStreetMap (Overpass) clothing stores per city -> fetched/osm_stores.csv (name,city,website,email,phone,instagram)"""
import requests,csv,sys,time
CITIES=sys.argv[1].split(';')
URL='https://overpass-api.de/api/interpreter'
H={'User-Agent':'jaffary-research/1.0'}
out=[];seen=set()
for c in CITIES:
    q=f'''[out:json][timeout:120];area[name="{c}"]["boundary"="administrative"]->.a;
(nwr["shop"~"clothes|boutique|fashion|shoes"](area.a););out tags center;'''
    for tries in range(3):
        try:
            r=requests.post(URL,data={'data':q},headers=H,timeout=180); js=r.json(); break
        except Exception as e: print('retry',c,e); time.sleep(20); js={'elements':[]}
    n=0
    for el in js.get('elements',[]):
        t=el.get('tags',{}); name=t.get('name','')
        web=t.get('website') or t.get('contact:website') or t.get('url') or ''
        if not name or not web: continue
        k=(name.lower(),c)
        if k in seen: continue
        seen.add(k); n+=1
        ig=t.get('contact:instagram') or t.get('instagram') or ''
        out.append({'city':c,'name':name,'category':t.get('shop',''),'website':web,'phone':t.get('phone') or t.get('contact:phone') or '','emails':t.get('email') or t.get('contact:email') or '','instagram':ig,'address':' '.join(filter(None,[t.get('addr:street',''),t.get('addr:housenumber','')])),'rating':'','reviews':''})
    print(c,n); time.sleep(5)
w=csv.DictWriter(open(f"fetched/osm_stores{__import__('os').environ.get('TAG','')}.csv",'w',newline=''),fieldnames=['city','name','category','website','phone','emails','instagram','address','rating','reviews']);w.writeheader();w.writerows(out)
print('total',len(out))
