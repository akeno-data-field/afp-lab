"""Local Explorer service: source profiles, bounded assets, immutable registrations.

No client-supplied server paths. Original downloads/uploads and their hashes
are retained separately from normalized datasets. Network I/O is opt-in.
"""
from datetime import datetime, timezone
import copy
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import tempfile
import time
import threading
import uuid
import zipfile
from . import ede_catalog as catalog
from .surface_quality import digest, policy, report
from .surface_import import inspect_dataset, _normalise_file, register_dataset
from .raster_surface import file_sha256, list_datasets

MAX_FILE = 512 * 1024**2
MAX_EXPANDED = 4 * 1024**3
MAX_FILES = 4000
IDENT = re.compile('[0-9a-f]{32}\\Z')


def now(): return datetime.now(timezone.utc).isoformat()


from .ede_job_io import atom, read


def ident(value):
    if not isinstance(value,str) or not IDENT.fullmatch(value):raise ValueError('Invalid Explorer record ID')
    return value


def filename(name):
    if not isinstance(name,str) or not name or len(name)>180 or name in ('.','..') or any(c in name for c in '/\\:\x00'):
        raise ValueError('Invalid upload filename')
    if re.fullmatch(r'(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])',name.split('.')[0]) or name.endswith((' ','.')):raise ValueError('Reserved asset filename')
    if Path(name).suffix.lower() not in ('.zip','.tif','.tiff','.webp','.png'):raise ValueError('Unsupported asset filename')
    return name


def safe_member(info):
    name=info.filename.replace('\\','/')
    p=PurePosixPath(name)
    if p.is_absolute() or any(x in ('..','.') or ':' in x for x in p.parts) or not p.parts or '\x00' in name or any(PurePosixPath(x).name.endswith((' ','.')) for x in p.parts):
        raise ValueError('Unsafe ZIP member path')
    mode=(info.external_attr>>16)&0xffff
    if stat.S_ISLNK(mode):raise ValueError('ZIP symlinks are not accepted')
    if info.flag_bits&1:raise ValueError('Encrypted ZIP is not accepted')
    return p


def role_for(parts, explicit):
    if explicit in ('ground','surface'):return explicit
    for value in reversed(parts):
        s=value.lower()
        if s in ('dsm','dsm1','dsm2','surface') or re.match(r'^(dsm2?|surface)[_-]',s):return 'surface'
        if s in ('dem','ground') or re.match(r'^(dem|ground)[_-]',s):return 'ground'
    raise ValueError('Cannot determine DEM/DSM role: '+str(parts[-1])+'; upload separately with explicit role')


class Cancelled(RuntimeError):pass


def review_metadata(entries):
    """A profile suggestion applies only to a homogeneous, paired download set.

    Manual files, mixed profiles and unmatched asset IDs must be reviewed by
    the manual workflow. The final register consent is still required.
    """
    if not entries or any(not e.get('profile') or not e.get('asset') for e in entries):
        return None
    profile=entries[0]['profile']
    if any(e['profile']!=profile for e in entries):return None
    data=catalog.validate_profile(profile)['data'];hint=data.get('review_metadata')
    if not hint:return None
    roles={r:set() for r in ('ground','surface')}
    for entry in entries:
        asset=entry['asset'];role=asset.get('role');ident=asset.get('asset_id')
        if role not in roles or not isinstance(ident,str) or ident in roles[role]:return None
        roles[role].add(ident)
    if not roles['ground'] or roles['ground']!=roles['surface']:return None
    return dict(dataset_id=data['source_id'],label=data['label'],unit=hint['unit'],
                vertical_reference=data['vertical_reference'],alignment_mode='profile_relative',
                alignment_evidence='[Paired download only; absolute reference unverified] '+hint['evidence']+' '+hint['reference_url'],
                source=data['source'],license=data['license']+' / '+data['license_url'])


def with_builtin_review(profile, builtin):
    # Local profiles from the trials may shadow the updated bundled ones.
    # Inherit the suggestion only when data identity/decoding/terms match.
    if not builtin or 'review_metadata' in profile['data']:return profile
    ignore={'hosts','alignment_evidence','review_metadata'}
    comparable=lambda p:{k:v for k,v in p['data'].items() if k not in ignore}
    if comparable(profile)==comparable(builtin) and builtin['data'].get('review_metadata'):
        profile=copy.deepcopy(profile)
        profile['data']['review_metadata']=copy.deepcopy(builtin['data']['review_metadata'])
    return profile


class Explorer:
    def __init__(self, store, *, fetcher=catalog.fetch, offline=False):
        self.store=Path(store).resolve();self.root=self.store/'_explorer';self.root.mkdir(parents=True,exist_ok=True)
        self.fetcher=fetcher;self.offline=offline;self.lock=threading.RLock();self.active={};self.job_io_errors={}
        for path in (self.root/'jobs').glob('*.json'):
            j=read(path)
            if j['state'] in ('queued','running','cancelling'):
                j.update(state='interrupted',message='Local server stopped before completion',updated_at=now());atom(path,j)

    def record(self,kind,key):return self.root/kind/(ident(key)+'.json')
    def get(self,kind,key):return read(self.record(kind,key))
    def new(self,kind,value):
        key=uuid.uuid4().hex;atom(self.record(kind,key),value);return key
    def profiles(self):
        builtins=Path(__file__).with_name('environment_sources');out={}
        for path in sorted(builtins.glob('*.json')):
            p=catalog.validate_profile(read(path));out[p['data']['source_id']]=p
        for path in sorted((self.root/'sources').glob('*.json')):
            p=catalog.validate_profile(read(path));sid=p['data']['source_id'];out[sid]=with_builtin_review(p,out.get(sid))
        return list(out.values())
    def save_profile(self,p):
        p=catalog.validate_profile(p);sid=p['data']['source_id'];path=self.root/'sources'/(sid+'.json')
        atom(path,p);return p
    def profile(self,key):
        for p in self.profiles():
            if p['data']['source_id']==key:return p
        raise ValueError('Source profile not found')
    def blob(self,stream,length,name):
        name=filename(name)
        if type(length) is not int or not 0<length<=MAX_FILE:raise ValueError('Asset size outside limits')
        parent=self.root/'blobs';parent.mkdir(exist_ok=True);fd,tmp=tempfile.mkstemp(dir=parent,prefix='.part-');h=hashlib.sha256()
        try:
            with os.fdopen(fd,'wb') as f:
                left=length
                while left:
                    chunk=stream.read(min(left,1024*1024))
                    if not chunk:raise ValueError('Truncated asset upload')
                    f.write(chunk);h.update(chunk);left-=len(chunk)
            sha=h.hexdigest();dest=parent/sha/name;dest.parent.mkdir(exist_ok=True)
            if dest.exists():
                if file_sha256(dest)!=sha:raise ValueError('Cached asset hash mismatch')
                os.unlink(tmp)
            else:os.replace(tmp,dest)
            return {'sha256':sha,'name':name,'bytes':length}
        finally:
            if os.path.exists(tmp):os.unlink(tmp)
    def upload(self,stream,length,name):
        entry=self.blob(stream,length,name);entry['received_at']=now();key=self.new('inputs',entry)
        return {'input_id':key,**entry}
    def blob_path(self,entry):
        sha=entry['sha256']
        if not re.fullmatch('[0-9a-f]{64}',sha):raise ValueError('Invalid asset hash')
        p=self.root/'blobs'/sha/filename(entry['name'])
        if not p.is_file() or file_sha256(p)!=sha:raise ValueError('Original asset missing or changed')
        return p
    def query(self,args,check,progress):
        if self.offline:raise ValueError('Planner offline mode: catalog network access is disabled')
        p=self.profile(args['source_id']);area=catalog.bbox(args['bounds'])
        def get(u,hosts,limit):
            check();progress('catalog',None,u);return self.fetcher(u,hosts,limit,cancel=check) if self.fetcher is catalog.fetch else self.fetcher(u,hosts,limit)
        snapshot=catalog.query(p,area,get)
        check()
        # The plan freezes profile, asset URLs, index receipts and AOI.
        plan={'format':'afp-ede-download-plan','schema_version':1,'profile':p,'catalog':snapshot}
        key=self.new('plans',plan)
        return {'plan_id':key,'plan_sha256':digest(plan),'catalog':snapshot,'profile':p,
                'asset_count':len(snapshot['assets']),'unknown_size_count':len(snapshot['assets'])}
    def download(self,args,check,progress):
        plan=self.get('plans',args['plan_id'])
        if digest(plan)!=args.get('plan_sha256'):raise ValueError('Download plan changed')
        if args.get('accept_terms') is not True:raise ValueError('Confirm both source and distributor terms before download')
        if self.offline:raise ValueError('Planner offline mode: downloads disabled')
        p=catalog.validate_profile(plan['profile'])['data'];assets=plan['catalog']['assets']
        if not assets:raise ValueError('No assets identified; inspect catalog warnings')
        import io
        inputs=[];receipts=[];downloaded=0;reused=0
        for i,a in enumerate(assets):
            check();progress('download',i/len(assets),a['role']+' '+a['asset_id'])
            cachekey=digest({'profile':plan['profile'],'role':a['role'],'id':a['asset_id'],'url':a['url']})
            receipt_path=self.root/'receipts'/(cachekey+'.json')
            entry=None
            if receipt_path.is_file():
                candidate=read(receipt_path)
                try:self.blob_path(candidate);entry=candidate;reused+=1
                except ValueError:pass
            if entry is None:
                raw=self.fetcher(a['url'],p['hosts'],MAX_FILE,cancel=check) if self.fetcher is catalog.fetch else self.fetcher(a['url'],p['hosts'],MAX_FILE);check()
                suffix='.zip' if a['format']=='zip-geotiff' else ('.png' if raw.startswith(b'\x89PNG') else '.webp')
                name=re.sub('[^A-Za-z0-9_-]','_',a['asset_id'])+suffix
                entry=self.blob(io.BytesIO(raw),len(raw),name)
                entry.update(asset=a,profile=plan['profile'],received_at=now());atom(receipt_path,entry);downloaded+=1
            key=self.new('inputs',entry);inputs.append({'input_id':key,'role':a['role']});receipts.append(entry)
        return {'inputs':inputs,'downloaded':downloaded,'reused':reused,'profile':plan['profile'],'review_metadata':review_metadata(receipts)}
    def extract(self,path,directory,parts,depth,budget,check):
        if depth>3:raise ValueError('Nested ZIP depth exceeds 3')
        with zipfile.ZipFile(path) as z:
            for info in z.infolist():
                check();rel=safe_member(info)
                if info.is_dir():continue
                budget['files']+=1;budget['bytes']+=info.file_size
                if budget['files']>MAX_FILES or budget['bytes']>MAX_EXPANDED or info.file_size>MAX_FILE:raise ValueError('ZIP expansion exceeds limits')
                dest=directory.joinpath(*rel.parts);dest.parent.mkdir(parents=True,exist_ok=True)
                if dest.exists():raise ValueError('Duplicate ZIP member path')
                with z.open(info) as src,dest.open('xb') as out:
                    remaining=info.file_size
                    while remaining:
                        check();chunk=src.read(min(1024*1024,remaining))
                        if not chunk:raise ValueError('Truncated ZIP member')
                        out.write(chunk);remaining-=len(chunk)
                    if src.read(1):raise ValueError('Unexpected ZIP member length')
                suffix=dest.suffix.lower();child=parts+list(rel.parts)
                if suffix=='.zip':yield from self.extract(dest,dest.with_suffix('.members'),child,depth+1,budget,check)
                elif suffix in ('.tif','.tiff'):yield dest,child
    def inspect(self,args,check,progress,*,defer_quality=False):
        inputs=args.get('inputs')
        if not isinstance(inputs,list) or not 1<=len(inputs)<=catalog.MAX_ASSETS:raise ValueError('Select input assets')
        meta=args.get('metadata',{});p=policy(args.get('quality_policy') if args.get('quality_policy') is not None else {'id':'clamp-v1'});key=uuid.uuid4().hex
        if meta.get('alignment_mode')=='profile_relative':
            suggested=review_metadata([self.get('inputs',selection['input_id']) for selection in inputs])
            if not suggested or any(meta.get(k)!=v for k,v in suggested.items() if k not in ('dataset_id','label')):
                raise ValueError('Source review metadata does not match the paired download inputs; use manual vertical review')
        stage=self.root/'staging'/key;stage.mkdir(parents=True);ground=[];surface=[];origins=[];budget={'files':0,'bytes':0}
        try:
            for i,selection in enumerate(inputs):
                check();entry=self.get('inputs',selection['input_id']);path=self.blob_path(entry);a=entry.get('asset',{});role=a.get('role') or selection.get('role');base=stage/f'input-{i:04d}';base.mkdir()
                progress('inspect',i/len(inputs),entry['name'])
                suffix=path.suffix.lower()
                if suffix=='.zip':members=self.extract(path,base,[],0,budget,check)
                elif suffix in ('.tif','.tiff'):members=[(path,[path.name])]
                elif suffix in ('.webp','.png'):
                    if not a or 'tile' not in a:raise ValueError('Numeric image requires an explicit registered tile profile and tile identity')
                    d=catalog.validate_profile(entry['profile'])['data'];dest=base/'decoded.tif';catalog.decode_image(path.read_bytes(),dest,a['tile'],d['grid'],d['decoder']);members=[(dest,[dest.name])]
                else:raise ValueError('Unsupported input format')
                member_count=0
                for f,parts in members:
                    check();r=role_for(parts,role)
                    expected=entry.get('profile',{}).get('data',{}).get('expected_crs')
                    if expected:
                        import rasterio
                        with rasterio.open(f) as raster:
                            if raster.crs != rasterio.crs.CRS.from_user_input(expected):raise ValueError('Raster CRS differs from Source Profile: '+f.name)
                    (ground if r=='ground' else surface).append(f);member_count+=1
                    origins.append({'role':r,'original_sha256':entry['sha256'],'member_sha256':file_sha256(f),'member': '/'.join(parts),
                                    **({'asset':a,'profile_sha256':digest(entry['profile'])} if a else {})})
                if member_count==0:raise ValueError('No numeric GeoTIFF members in '+entry['name'])
            if not ground or not surface:raise ValueError('Both DEM and DSM are required for this Explorer workflow')
            draft=inspect_dataset(ground,surface,dataset_id=meta.get('dataset_id','regional-environment'),label=meta.get('label'),
                    ground_unit=meta.get('unit') or None,surface_unit=meta.get('unit') or None,vertical_reference=meta.get('vertical_reference') or None,
                    alignment_evidence=meta.get('alignment_evidence') or None,source=meta.get('source') or None,license=meta.get('license') or None)
            if meta.get('alignment_mode') in ('relative','profile_relative'):draft['alignment_status']='paired_relative_verified'
            if meta.get('alignment_mode') not in ('relative','profile_relative','documented'):draft['alignment_status']='unverified'
            from .surface_import import _validate_draft
            ready=True;issue=None
            try:_validate_draft(draft)
            except ValueError as exc:ready=False;issue=str(exc)
            result={'draft_id':key,'ground_count':len(ground),'surface_count':len(surface),'ready':ready,'issue':issue,'quality_policy':p,
                    'ground_files':[{'bounds_wgs84':v['bounds_wgs84'],'pixel_size':v['pixel_size']} for v in draft['ground_files']],
                    'surface_files':[{'bounds_wgs84':v['bounds_wgs84'],'pixel_size':v['pixel_size']} for v in draft['surface_files']]}
            # Full review with the same meter normalization that registration uses.
            if ready and not defer_quality:
                review=stage/'review';review.mkdir();entries={}
                try:
                    for kind in ('ground','surface'):
                        entries[kind]=[]
                        for j,e in enumerate(draft[kind+'_files']):
                            check();progress('quality',None,kind+f' {j+1}/{len(draft[kind+"_files"])}');entries[kind].append(_normalise_file(e,review/f'{kind}-{j:04d}.tif',allow_empty=True))
                    q,_=report(entries['ground'],entries['surface'],review,p);result['quality_report']=q
                finally:shutil.rmtree(review)
            atom(self.record('drafts',key),{'draft':draft,'source_assets':origins,'quality_policy':p,'ready':ready,'preview':result})
            return result
        except BaseException:
            shutil.rmtree(stage,ignore_errors=True);raise
    def register(self,args,check,progress):
        obj=self.get('drafts',args['draft_id'])
        if not obj['ready']:raise ValueError('Draft metadata is unresolved; inspect again with evidence')
        if args.get('accept_policy') is not True:raise ValueError('Explicitly confirm the inspected policy')
        check();progress('register',None,'Freeze raster and quality evidence')
        # Registration is atomic. Cancellation is checked before publication work.
        value=register_dataset(obj['draft'],self.store,quality_policy=obj['quality_policy'],source_assets=obj['source_assets'])
        return {'dataset':value}
    def managed_status(self,args,check,progress):
        from .environment_cache import status
        return status(self,args,check,progress)
    def managed_prepare(self,args,check,progress):
        from .environment_cache import prepare
        return prepare(self,args,check,progress)
    def prepare_managed_dataset(self,chosen,entries,metadata,pol,check,progress):
        from .managed_rasters import prepare
        return prepare(self,chosen,entries,metadata,pol,check,progress)
    def regional_status(self,args,check,progress):
        from .regional_environment import status
        return status(self,args,check,progress)
    def regional_prepare(self,args,check,progress):
        from .regional_environment import prepare
        return prepare(self,args,check,progress)
    def classification(self,args,check,progress):
        from .classification_jobs import acquire
        return acquire(self,args,check,progress)
    def status(self,key):
        with self.lock:
            if key in self.job_io_errors:
                return copy.deepcopy(self.job_io_errors[key])
            return self.get('jobs',key)
    def start(self,op,args):
        if op not in ('query','download','inspect','register','classification','managed_status','managed_prepare','regional_status','regional_prepare'):raise ValueError('Unknown Explorer job')
        if not isinstance(args,dict):raise ValueError('Job arguments must be an object')
        key=self.new('jobs',{'format':'afp-ede-job','schema_version':1,'op':op,'args':args,'state':'queued','created_at':now()});return self.resume(key,initial=True)
    def resume(self,key,initial=False):
        with self.lock:
            job=self.status(key)
            if key in self.active or job['state'] not in ('queued','failed','interrupted','cancelled'):raise ValueError('Job cannot be resumed')
            if self.active:raise ValueError('Another Explorer job is active')
            event=threading.Event();job.update(state='running',updated_at=now(),message='');atom(self.record('jobs',key),job)
            self.job_io_errors.pop(key,None);self.active[key]=event
            def check():
                if event.is_set():raise Cancelled('Cancelled by user')
            started=time.monotonic(); phase_started=started; phase_name='starting'; timings={}
            job.update(phase='starting',fraction=None,phase_started_at=now(),attempt_started_at=now())
            def close_phase():
                timings[phase_name]=timings.get(phase_name,0.)+time.monotonic()-phase_started
            def progress(phase,fraction,message):
                nonlocal phase_started,phase_name
                check()
                if phase!=phase_name:
                    close_phase();phase_name=phase;phase_started=time.monotonic();job['phase_started_at']=now()
                job.update(phase=phase,fraction=fraction,message=message,updated_at=now(),
                           elapsed_s=round(time.monotonic()-started,2),phase_timing_s={k:round(v,2) for k,v in timings.items()})
                with self.lock:atom(self.record('jobs',key),job)
            def run():
                try:
                    result=getattr(self,job['op'])(job['args'],check,progress);job.update(state='complete',result=result,fraction=1,message='Complete')
                except Cancelled as exc:job.update(state='cancelled',message=str(exc))
                except Exception as exc:job.update(state='failed',message=str(exc))
                finally:
                    close_phase();job['elapsed_s']=round(time.monotonic()-started,2)
                    job['phase_timing_s']={k:round(v,2) for k,v in timings.items()}
                    if job['state']=='complete' and job['op'] in ('managed_status','managed_prepare','regional_status','regional_prepare'):
                        job['result']['timing']={'elapsed_s':job['elapsed_s'],'phases_s':job['phase_timing_s'].copy()}
                    job['updated_at']=now()
                    with self.lock:
                        try:
                            atom(self.record('jobs',key),job)
                        except OSError as exc:
                            # Registration may already have published an immutable result.
                            # Do not retry that work automatically after a status IO error.
                            job['message']=str(job.get('message',''))+' / Job status save failed: '+str(exc)
                            job['status_persistence_failed']=True
                            self.job_io_errors[key]=copy.deepcopy(job)
                        finally:
                            self.active.pop(key,None)
            threading.Thread(target=run,daemon=True,name='ede-'+key[:8]).start()
        return {'job_id':key}
    def cancel(self,key):
        with self.lock:
            if key not in self.active:raise ValueError('Job is not active')
            self.active[key].set();return {'job_id':key,'cancellation_requested':True}
    def jobs(self):
        result=[]
        for path in sorted((self.root/'jobs').glob('*.json'),key=lambda p:p.stat().st_mtime,reverse=True)[:30]:
            j=self.status(path.stem);result.append({'job_id':path.stem,**{k:j.get(k) for k in ('op','state','phase','fraction','message','updated_at')}})
        return result
