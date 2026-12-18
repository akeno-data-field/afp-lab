"""Recover a stopped Cardputer session and package the exact Mac run."""
import argparse, csv, hashlib, io, json, re, zipfile, sys
from pathlib import Path
from urllib.request import build_opener, ProxyHandler
from urllib.parse import urlencode

def archive(log, url, plan=None):
    log=Path(log)
    rows=[json.loads(line) for line in log.read_text().splitlines()]
    starts=[r for r in rows if r['event']=='START']
    session=starts[-1]['session'][0].lstrip('/') if starts else None
    result=next((r['event'] for r in reversed(rows) if r['event'].startswith('COMPLETE')), 'ABORTED_OR_INCOMPLETE')
    manifest={'session':session,'test_result':result,'files':{},'errors':[]}
    path=Path.home()/'Downloads'/('AFP_Subzero_'+log.stem+'.zip')
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.zip.tmp')
    opener=build_opener(ProxyHandler({}))
    base=url.rstrip('/')+'/api/'
    def get(endpoint):
        with opener.open(base+endpoint,timeout=10) as r: return json.load(r)
    def add(z,name,data):
        z.writestr(name,data)
        manifest['files'][name]={'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()}
    with zipfile.ZipFile(tmp,'w',compression=zipfile.ZIP_DEFLATED) as z:
        add(z,'mac/'+log.name,log.read_bytes())
        plans=[r['plan'] for r in rows if r['event']=='PLAN']
        if plans: add(z,'plan.json',json.dumps(plans[-1],indent=2).encode())
        elif plan: add(z,'plan.json',Path(plan).read_bytes())
        try:
            if not session or not re.fullmatch(r'SZ[0-9]{4}',session): raise ValueError('No confirmed session')
            if get('status')['recording']: raise ValueError('Logger still recording; stop manually before recovery')
            for name in ('events.csv','temperature.csv','power.csv'):
                print('Downloading',session,name,flush=True)
                try:
                    q=urlencode(dict(session=session,file=name,offset=0))
                    with opener.open(base+'session/binary?'+q,timeout=30) as r:
                        size=int(r.headers['Content-Length'])
                        if r.headers.get_content_type()!='application/octet-stream': raise ValueError('Unexpected content type')
                        data=r.read()
                        if len(data)!=size: raise ValueError('Truncated binary transfer')
                    print('Binary:',len(data),'bytes',flush=True)
                except Exception as e:
                    print('Binary unavailable; HEX fallback:',e,flush=True)
                    data=bytearray(); size=None
                    while size is None or len(data)<size:
                        q=urlencode(dict(session=session,file=name,offset=len(data)))
                        r=get('session/read?'+q)
                        if size is None: size=r['size']
                        chunk=bytes.fromhex(r['hex'])
                        if r['size']!=size or r['offset']!=len(data) or not chunk or len(data)+len(chunk)>size: raise ValueError('Invalid chunk')
                        data.extend(chunk)
                add(z,'cardputer/'+session+'/'+name,bytes(data))
                if name=='events.csv':
                    events=list(csv.DictReader(io.StringIO(data.decode())))
                    if not events or events[0]['event']!='START' or events[-1]['event']!='STOP':
                        manifest['errors'].append('Missing START/STOP')
        except (Exception,KeyboardInterrupt) as e:
            manifest['errors'].append(str(e) or type(e).__name__)
        manifest['archive_complete']=not manifest['errors']
        z.writestr('manifest.json',json.dumps(manifest,indent=2))
    with zipfile.ZipFile(tmp) as z:
        if z.testzip() is not None: raise RuntimeError('ZIP CRC check failed')
    tmp.replace(path)
    return path,manifest['archive_complete']

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('log',type=Path); p.add_argument('--url',default='http://192.168.4.1')
    a=p.parse_args(); path,ok=archive(a.log,a.url)
    print(path,'COMPLETE' if ok else 'PARTIAL'); sys.exit(0 if ok else 2)
