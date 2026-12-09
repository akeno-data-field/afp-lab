"""C1 loss extension. Stage B is left unchanged when no layers are selected.
The classifier supplies nonoverlapping intervals; all RF parameters are inherited
from the frozen obstacle profile. Building loss is not material identification.
"""
from .obstacle_loss import (band_for, nonoverlapping, occupied_length, saturated_loss,
                           SameAssumedTerminalObstacle, GeometryError)


def evaluate(geometry, profile, frequency, actual_absolute, ground_result, knife_edge, wavelength, path):
    d=geometry['distance_m']; za,zb=actual_absolute; threshold=profile['min_obstacle_height_m']; band=band_for(profile,frequency)
    intervals=list(path.split(nonoverlapping(geometry['obstacle_intervals'],d)))
    if len(intervals)>200_000:raise GeometryError('Classified obstacle segment limit exceeded')
    rows=[];flags={'dsm_vertical_column_approximation','classified_obstacle_hypothesis','classification_temporal_alignment_unverified'}
    if not ground_result['los']:flags.add('obstructed_ray_proxy')
    for s,e,g,top,decision in intervals:
        occupied=top-g>=threshold
        cls=decision['cls'] if occupied else 'open'
        conflict=list(decision['conflict_flags'])
        if not occupied and decision['cls']=='building':conflict.append('building_footprint_low_dsm')
        flags.update(conflict)
        ev=decision['evidence']
        rule={'building':'building_footprint_and_height','vegetation':'landcover_or_feature_and_height',
              'greenhouse':'explicit_greenhouse_and_height','unknown_obstacle':'height_only','open':'height_below_threshold'}[cls]
        level=('feature_supported' if any('feature_id' in v for v in ev if v['classification']==cls) else 'cover_supported') if cls in ('building','vegetation','greenhouse') else ('height_only_assumed' if occupied else 'height_only')
        if cls=='unknown_obstacle':flags.add('height_only_assumed')
        if any(v['original_class']=='nodata_or_outside' for v in ev):flags.add('classification_nodata_or_outside')
        hard=cls=='building' or (cls=='unknown_obstacle' and profile['unknown_policy']=='unknown-as-hard')
        rows.append(dict(s0_m=s,s1_m=e,ground_m=g,surface_m=top,height_m=top-g,
                         **{'class':cls},evidence_level=level,evidence=ev,rule_id=rule,conflict_flags=conflict,
                         occupied_ray_m=occupied_length(s,e,g,top,d,za,zb) if occupied else 0.,role='interior',
                         treatment='hard' if hard else ('none' if cls=='open' else 'soft')))
    below=[z<geometry['endpoints'][key]['surface_m'] and geometry['endpoints'][key]['surface_m']-geometry['endpoints'][key]['ground_m']>=threshold for z,key in zip(actual_absolute,('a','b'))]
    terminals=set();excluded=set();endpoint_states={};terminal_count=0
    for key,inside,indices,position in zip(('a','b'),below,(range(len(rows)),range(len(rows)-1,-1,-1)),(0.,d)):
        if not inside:
            endpoint_states[key]='above_surface';continue
        flags.add('endpoint_class_assumed')
        # Endpoints are classified using path-edge evidence and actual endpoint
        # height. A one-sided boundary disagreement remains explicit.
        dec=path.at(position,contact=True);cls=dec['cls']
        hard=cls=='building' or (cls=='unknown_obstacle' and profile['unknown_policy']=='unknown-as-hard')
        endpoint_states[key]=cls+'_endpoint_assumed'
        if hard:
            terminal_count+=1;flags.add('terminal_hard_loss_assumed')
        for i in indices:
            r=rows[i]
            if r['class']!=cls:break
            if i in terminals:r['role']='both_terminals'
            else:r['role']='terminal_'+key
            terminals.add(i)
            if hard:
                if i in excluded:raise SameAssumedTerminalObstacle('Both endpoints in same contiguous assumed hard run')
                excluded.add(i);r['treatment']='terminal_hard'
        # Adjacent clipped building polygons are intentionally treated as one
        # connected run. Identity cannot be proven from tile fragments.
        if hard and cls=='building':flags.add('terminal_building_contiguous_run_assumption')
    # Endpoint building run exclusions cover the same distances for corner-only contacts.
    excluded_ranges=[]
    for i in sorted(excluded):
        lo,hi=rows[i]['s0_m'],rows[i]['s1_m']
        if excluded_ranges and excluded_ranges[-1][1]==lo: excluded_ranges[-1]=(excluded_ranges[-1][0],hi)
        else: excluded_ranges.append((lo,hi))
    hard_samples=[(s,g,g) for s,g,_ in geometry['samples']]
    lengths={c:0. for c in ('unknown_obstacle','vegetation','greenhouse')}
    class_lengths={c:0. for c in ('open','building','unknown_obstacle','vegetation','greenhouse')}
    hard_present=False
    for i,r in enumerate(rows):
        cls=r['class'];class_lengths[cls]+=r['s1_m']-r['s0_m']
        if r['treatment']=='soft':lengths[cls]+=r['occupied_ray_m']
        elif r['treatment']=='hard':
            s,e,g,top=r['s0_m'],r['s1_m'],r['ground_m'],r['surface_m'];hard_present=True
            hard_samples.extend((x,g,top) for x in (s,(s+e)/2,e))
    for s,g,top in geometry.get('obstacle_contacts',()):
        if top-g<threshold or any(a<=s<=b for a,b in excluded_ranges):continue
        cls=path.at(s,contact=True)['cls']
        if cls=='building' or cls=='unknown_obstacle' and profile['unknown_policy']=='unknown-as-hard':
            hard_samples.append((s,g,top));hard_present=True
    # Zero-width polygon contacts are also hard candidates, never penetration length.
    import bisect
    starts=[r['s0_m'] for r in rows]
    for s in path.contacts:
        if any(a<=s<=b for a,b in excluded_ranges):continue
        i=max(0,min(len(rows)-1,bisect.bisect_right(starts,s)-1));r=rows[i]
        if r['height_m']>=threshold and path.at(s,contact=True)['cls']=='building':
            hard_samples.append((s,r['ground_m'],r['surface_m']));hard_present=True
    hard_increment=0.
    if hard_present:
        hard_samples.sort(key=lambda row:row[0]);combined=knife_edge(hard_samples,d,wavelength,za,zb,surface=True)
        hard_increment=max(0.,combined['diffraction_db']-ground_result['diffraction_db'])
    soft_groups={c:saturated_loss(lengths[c],band['vegetation_gamma'] if c=='vegetation' else band['generic_gamma'],band['vegetation_amax'] if c=='vegetation' else band['generic_amax']) for c in lengths}
    if sum(v>0 for v in soft_groups.values())>1 or hard_increment>0 and any(v>0 for v in soft_groups.values()):flags.add('mixed_loss_additive_approximation')
    return dict(hard_increment_db=hard_increment,soft_db=sum(soft_groups.values()),terminal_building_db=terminal_count*band['terminal_db'],
                generic_length_m=lengths['unknown_obstacle'],soft_lengths_m=lengths,soft_groups_db=soft_groups,class_lengths_m=class_lengths,
                quality_flags=sorted(flags),segments=rows,endpoint_below_surface=dict(zip(('a','b'),below)),endpoint_states=endpoint_states,
                unknown_policy=profile['unknown_policy'],evidence_level='classified_hypothesis',classification_algorithm='classification-path-v1')
