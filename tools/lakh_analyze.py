"""Krok 1 spisu lakh-info.json: analiza wszystkich plików Lakh i Billboard kodem samej aplikacji (parseMidi, defaultTracks, songLevel…).

Uruchamiać w folderze nadrzędnym repozytorium; obok muszą leżeć sklonowane zbiory (commity z lakh.json i bimmuda.json):
  git clone --depth 1 https://github.com/imsparsh/Lakh-MIDI-Dataset-Clean lakhrepo
  git clone https://github.com/madelinehamilton/BiMMuDa bbrepo
  python3 pianino/tools/lakh_analyze.py   →  an.json (ok. 1–2 min)
Potem: python3 pianino/tools/lakh_info.py
"""
import asyncio,json,os,http.server,threading,functools,time
from urllib.parse import quote
from playwright.async_api import async_playwright
class H(http.server.SimpleHTTPRequestHandler):
    def log_message(s,*a):pass
    protocol_version='HTTP/1.1'
srv=http.server.ThreadingHTTPServer(('127.0.0.1',0),functools.partial(H,directory=os.getcwd()));threading.Thread(target=srv.serve_forever,daemon=True).start()
B=f'http://127.0.0.1:{srv.server_port}/'
L=json.load(open('pianino/lakh.json'));bb=json.load(open('pianino/bimmuda.json'))
U=['lakhrepo/'+quote(a)+'/'+quote(t+'.mid') for a,ts in L['a'] for t in ts]+['bbrepo/bimmuda_dataset/'+quote(x[3]) for x in bb['s']]
JS="""async us=>{const o=[];await Promise.all(us.map(async(u,i)=>{try{const r=await fetch('/'+u);if(!r.ok){o[i]={e:r.status};return}const b=await r.arrayBuffer();const s=parseMidi(b,'x');s.src='';const tr=new Set(defaultTracks(s)),mel=s.notes.filter(n=>tr.has(n.track)),f=songLevel(s),m=songLevel(Object.assign({},s,{notes:mel}));
 const h=hands(s,mel.map(n=>({m:n.note,track:n.track})));let l=0;for(const n of mel)if(h({m:n.note,track:n.track})==='L')l++;
 o[i]={m:m.lvl,f:f.lvl,d:Math.round(f.dur),t:new Set(s.notes.map(n=>n.track)).size,n:s.notes.length,mn:mel.length,md:Math.round(m.dur),dr:s.drums,mel:s.melody>=0?s.melody:defaultTracks(s).length===1&&s.tracks.length>1?tr.values().next().value:-1,nm:s.tracks[[...tr][0]]||'',two:l>0&&l<mel.length?1:0,all:tr.size===new Set(s.notes.map(n=>n.track)).size?1:0,z:b.byteLength,sum:s.notes.reduce((a,n)=>(a*31+n.note)%1000003,7)}}catch(e){o[i]={e:String(e.message||e)}}}));return o}"""
async def main():
    out=[None]*len(U);t=time.time()
    async with async_playwright() as p:
        b=await p.chromium.launch();chunks=list(range(0,len(U),60));it=iter(chunks)
        async def w():
            pg=await b.new_page();await pg.route('**/fonts.g*/**',lambda r:r.abort());await pg.goto(B+'pianino/index.html')
            for c in it:
                r=await pg.evaluate(JS,U[c:c+60]);out[c:c+len(r)]=r
        await asyncio.gather(w(),w());await b.close()
    json.dump(out,open('an.json','w'));print(len(out),time.time()-t)
asyncio.run(main())
