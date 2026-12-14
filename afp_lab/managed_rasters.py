"""Immutable prepared raster pairs and policy-specific quality cache.

Only the managed Explorer workflow calls this module. The manual import path
and the raster reader continue to use the ordinary immutable manifest format.
"""
import copy
import json
import os
from pathlib import Path
import shutil
import tempfile
import uuid

from .ede_job_io import atom, read
from .raster_surface import file_sha256, _rasterio
from .surface_import import _normalise_file, register_dataset
from .surface_quality import digest, report

CACHE_VERSION = 1
REPORT_LIMIT = 100_000_000
COUNTS = ('valid', 'nodata', 'normal', 'roundoff', 'small', 'warning', 'inconsistent')
CLASSES = {'0':'normal','1':'roundoff','2':'small','3':'warning','4':'inconsistent','255':'nodata'}


def _link(src, dst):
    """No symlinks; both paths remain inside their own immutable directories."""
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def _read_record(directory, key):
    obj = read(directory / 'record.json')
    if obj['key'] != key or digest(obj['payload']) != obj['payload_sha256']:
        raise ValueError('Prepared cache record changed')
    return obj['payload']


def _write_record(directory, key, payload):
    atom(directory / 'record.json', {'key':key, 'payload':payload, 'payload_sha256':digest(payload)})


def _file(directory, entry):
    name = entry['path']
    if not isinstance(name, str) or name != Path(name).name or name in ('.','..'):
        raise ValueError('Invalid prepared raster path')
    path = directory / name
    if path.resolve().parent != directory.resolve() or not path.is_file() or file_sha256(path) != entry['sha256']:
        raise ValueError('Prepared raster missing or changed')
    return path


def _quarantine(path):
    # A corrupted hard link may still be referenced by an old snapshot. Do not
    # rewrite its inode, or silently repair/change the old immutable snapshot.
    if path.exists():
        path.rename(path.with_name('.invalid-' + uuid.uuid4().hex))


def _publish(tmp, dst):
    # Explorer serializes jobs within the local server. If another process
    # published the same key concurrently, fail rather than overwrite bytes.
    os.rename(tmp, dst)


def _versions():
    rio = _rasterio()
    return {'cache_version': CACHE_VERSION, 'rasterio': rio.__version__, 'gdal': rio.__gdal_version__}


def _scrub(entry):
    # A cached draft descriptor preserves the validated scientific metadata, not
    # staging paths. Only the private normalizer may consume these descriptors.
    result = copy.deepcopy(entry)
    result.pop('source_path', None)
    for item in result.get('source_files', []):
        item.pop('source_path', None)
    return result


class PreparedRasters:
    def __init__(self, explorer, check, progress):
        self.explorer, self.check, self.progress = explorer, check, progress
        self.root = explorer.root / 'managed-prepared'
        self.root.mkdir(parents=True, exist_ok=True)
        self.normalized_root = explorer.root / 'managed-normalized'
        self.normalized_root.mkdir(parents=True, exist_ok=True)
        self.quality_root = explorer.root / 'managed-quality'
        self.quality_root.mkdir(parents=True, exist_ok=True)
        self.versions = _versions()
        self.stats = dict(prepared_pairs_new=0, prepared_pairs_reused=0,
                          normalized_files_new=0, normalized_files_reused=0,
                          quality_pairs_new=0, quality_pairs_reused=0)
        self.paths = {}  # server-created path map; never provided by clients

    def pair(self, assets, entries, metadata, i, total):
        # A paired asset is the acquisition/decoding unit. Policy is deliberately
        # absent from this key: normalized elevations never include clamp.
        key = digest({'versions':self.versions, 'metadata':metadata,
                      'inputs':[{'asset':{k:a[k] for k in ('role','asset_id','url','format')}, 'sha256':e['sha256'], 'profile':e['profile']}
                                for a,e in zip(assets,entries)]})
        dest = self.root / key
        self.check()
        self.progress('normalise', i/total, f'Pair {i+1}/{total}: verify cache ({self.stats["prepared_pairs_reused"]} reused)')
        try:
            obj = _read_record(dest, key)
            for role in ('ground','surface'):
                for entry in obj['files'][role]:
                    self.check(); _file(dest, entry)
            self.stats['prepared_pairs_reused'] += 1
            self.stats['normalized_files_reused'] += sum(len(v) for v in obj['files'].values())
            return dest, obj
        except (OSError, ValueError, TypeError, KeyError):
            _quarantine(dest)
        tmp = Path(tempfile.mkdtemp(prefix='.prepare-', dir=self.root))
        inputs = []; draft = None
        try:
            for a,e in zip(assets,entries):
                self.check()
                inputs.append({'input_id':self.explorer.new('inputs',e),'role':a['role']})
            # Reuse the Explorer's role, ZIP, expected CRS, relative-evidence,
            # numeric decoding and draft checks. Do NOT run the full preview
            # quality pass; normalized files and report are generated once.
            def subprogress(phase, fraction, message):
                f = min(1., max(0., fraction)) if isinstance(fraction, (int,float)) else 0.
                self.progress('normalise', (i+f*.5)/total, f'Pair {i+1}/{total}: {message}')
            draft = self.explorer.inspect({'inputs':inputs,'metadata':metadata,
                        'quality_policy':{'id':'strict-v1'}},self.check,subprogress,defer_quality=True)
            if not draft['ready']:
                raise ValueError(draft.get('issue') or 'Source quality metadata unresolved')
            inspected = self.explorer.get('drafts',draft['draft_id'])
            doc = inspected['draft']
            files = {}; descriptors = {}
            count = sum(len(doc[k+'_files']) for k in ('ground','surface')); done = 0
            for role in ('ground','surface'):
                files[role] = []; descriptors[role] = []
                for j,entry in enumerate(doc[role+'_files']):
                    self.check()
                    self.progress('normalise',(i+.5+.5*done/max(1,count))/total,
                                  f'Pair {i+1}/{total}: {role} {j+1}/{len(doc[role+"_files"])}')
                    files[role].append(self.normalise_one(entry,tmp/f'{role}-{j:04d}.tif'))
                    descriptors[role].append(_scrub(entry)); done += 1
            obj={'draft':{k:v for k,v in doc.items() if k not in ('ground_files','surface_files')},
                 'descriptors':descriptors,'files':files,'source_assets':inspected['source_assets']}
            _write_record(tmp,key,obj); self.check(); _publish(tmp,dest)
            self.stats['prepared_pairs_new'] += 1
            return dest,obj
        finally:
            if tmp.exists():shutil.rmtree(tmp,ignore_errors=True)
            if draft is not None:
                dk=draft['draft_id'];shutil.rmtree(self.explorer.root/'staging'/dk,ignore_errors=True)
                self.explorer.record('drafts',dk).unlink(missing_ok=True)
            for item in inputs:self.explorer.record('inputs',item['input_id']).unlink(missing_ok=True)

    def normalise_one(self, entry, destination):
        # Source descriptor and dependency hashes include masks, units, CRS,
        # scale/offset, band and vertical transform. Stage path is irrelevant.
        key=digest({'versions':self.versions,'descriptor':_scrub(entry)})
        dest=self.normalized_root/key
        try:
            value=_read_record(dest,key)
            src=_file(dest,value)
            _link(src,destination)
            self.stats['normalized_files_reused']+=1
            return dict(value,path=destination.name)
        except (OSError,ValueError,TypeError,KeyError):
            _quarantine(dest)
        tmp=Path(tempfile.mkdtemp(prefix='.normalise-',dir=self.normalized_root))
        try:
            value=_normalise_file(entry,tmp/'elevation.tif',allow_empty=True)
            _write_record(tmp,key,value);self.check();_publish(tmp,dest)
            _link(dest/value['path'],destination)
            self.stats['normalized_files_new']+=1
            return dict(value,path=destination.name)
        finally:
            if tmp.exists():shutil.rmtree(tmp,ignore_errors=True)

    def assemble(self, chosen, entries, metadata, pol):
        draft = None; origins=[]; total=len(chosen)//2
        for i in range(total):
            directory,obj=self.pair(chosen[2*i:2*i+2],entries[2*i:2*i+2],metadata,i,total)
            if draft is None:
                draft=copy.deepcopy(obj['draft']);draft.update(ground_files=[],surface_files=[])
            for role in ('ground','surface'):
                for raw,normalized in zip(obj['descriptors'][role],obj['files'][role],strict=True):
                    token = str(len(self.paths))
                    self.paths[token] = (directory,normalized)
                    draft[role+'_files'].append(dict(raw,_prepared_token=token))
            origins.extend(obj['source_assets'])
            # Keep the original bounded workflow's file-count limit. The per
            # pair ZIP expansion limit still applies; do not cap total cached
            # bytes as if they were simultaneously expanded in memory.
            from .environment_explorer import MAX_FILES
            if len(self.paths)>MAX_FILES:raise ValueError('Too many prepared raster files; reduce area')
        if draft is None:raise ValueError('No prepared DEM/DSM pairs')
        self.progress('normalise',1.,f'{total}/{total} pairs prepared: {self.stats["prepared_pairs_new"]} new, {self.stats["prepared_pairs_reused"]} reused')
        self.check()
        self.publish_count=0
        dataset=register_dataset(draft,self.explorer.store,quality_policy=pol,source_assets=origins,
                                 _normalizer=self.materialize,_quality_reporter=self.quality_report)
        return dataset,self.stats.copy()

    def materialize(self, entry, destination, *, allow_empty=False):
        self.check()
        directory, normalized = self.paths[entry['_prepared_token']]
        # Cache hits were verified by pair(); new cache entries have just been
        # written. The normal manifest loader verifies all hashes at use time.
        source = directory / normalized['path']
        if not source.is_file():raise ValueError('Prepared raster disappeared')
        _link(source,destination)
        self.publish_count+=1
        self.progress('materialize', self.publish_count/len(self.paths), f'{self.publish_count}/{len(self.paths)} raster files linked/copied')
        return dict(normalized,path=destination.name)

    def quality_pair(self,g,s,directory,p,maskname):
        key=digest({'versions':self.versions,'policy':p,'ground':g['sha256'],'surface':s['sha256']})
        dest=self.quality_root/key
        try:
            obj=_read_record(dest,key)
            src=_file(dest,obj['mask'])
            _link(src,directory/maskname)
            self.stats['quality_pairs_reused']+=1
            return copy.deepcopy(obj['pair']),dict(obj['mask'],path=maskname)
        except (OSError,ValueError,TypeError,KeyError):
            _quarantine(dest)
        tmp=Path(tempfile.mkdtemp(prefix='.quality-',dir=self.quality_root))
        try:
            # Run exactly the established quality algorithm on one native-grid
            # pair. Cache the policy-specific mask and counts, not RF estimates.
            gg=dict(g,path='ground.tif');ss=dict(s,path='surface.tif')
            _link(directory/g['path'],tmp/gg['path']);_link(directory/s['path'],tmp/ss['path'])
            q,m=report([gg],[ss],tmp,p,file_limit=REPORT_LIMIT)
            if len(m)!=1 or q['pairs'][0]['state']!='exact_native_grid':raise ValueError('Quality pair not evaluated')
            obj={'pair':q['pairs'][0],'mask':m[0]}
            (tmp/gg['path']).unlink();(tmp/ss['path']).unlink()
            _write_record(tmp,key,obj);self.check();_publish(tmp,dest)
            _link(dest/obj['mask']['path'],directory/maskname)
            self.stats['quality_pairs_new']+=1
            return copy.deepcopy(obj['pair']),dict(obj['mask'],path=maskname)
        finally:
            if tmp.exists():shutil.rmtree(tmp,ignore_errors=True)

    def quality_report(self, ground_entries, surface_entries, directory, p):
        # Same matching-grid selection, first-file priority and total inspection
        # budget as surface_quality.report, independent of the source tile IDs.
        grid=lambda e:(e['crs'],tuple(e['transform']),e['width'],e['height'])
        ground={}
        for g in ground_entries:ground.setdefault(grid(g),g)
        total=dict.fromkeys(COUNTS,0);pairs=[];masks=[];compared=0;maximum=0.
        n=len(surface_entries)
        for i,s in enumerate(surface_entries):
            self.check();self.progress('quality',i/max(1,n),f'{i+1}/{n} surface rasters: {self.stats["quality_pairs_reused"]} cached quality pairs')
            g=ground.get(grid(s));count=s['width']*s['height']
            if g is None or compared+count>REPORT_LIMIT:
                pairs.append({'surface_sha256':s['sha256'],'bounds_wgs84':s['bounds_wgs84'],
                              'state':'different_grid_not_compared' if g is None else 'inspection_budget_exceeded'})
                continue
            pair,mask=self.quality_pair(g,s,Path(directory),p,f'quality-{i:04d}.tif')
            compared+=count;maximum=max(maximum,pair['max_negative_difference_m'])
            for k in total:total[k]+=pair['counts'][k]
            pairs.append(pair);masks.append(mask)
        self.progress('quality',1.,f'{compared} cells; {self.stats["quality_pairs_new"]} new / {self.stats["quality_pairs_reused"]} cached pairs')
        self.check();self.progress('publish',None,'Publish immutable calculation revision')
        return dict(schema='afp-quality-report-v1',method='exact-matching-native-grids-v1',
                    counts=total,max_negative_difference_m=maximum,pairs=pairs,inspected_cells=compared,
                    complete=all(x['state']=='exact_native_grid' for x in pairs),classes=CLASSES.copy()),masks


def prepare(explorer, chosen, entries, metadata, pol, check, progress):
    return PreparedRasters(explorer,check,progress).assemble(chosen,entries,metadata,pol)
