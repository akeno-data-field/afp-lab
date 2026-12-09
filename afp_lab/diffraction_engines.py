"""P.526-16 (11/2025) Annex 1 §§3.1.1, 3.2, 4.1, 4.5.

Independent implementation, SI units internally. The default land/polarization
parameters are explicit research assumptions; this is not ITU certification.
Reference: https://www.itu.int/rec/R-REC-P.526-16-202511-I/en
No measurement calibration and no changes to the legacy single-edge evaluator.
"""
import math

SINGLE = 'single-dominant-knife-edge-v1'
DELTA = 'p526-16-delta-bullington-land-v1'
ENGINES = (SINGLE, DELTA)
EARTH_EFFECTIVE_M = 6371008.8 * (4 / 3)
LIGHT_SPEED = 299792458.0
# P.526 Fig. 2 includes these illustrative land properties. They are NOT
# measured at the site. Freeze them in the engine version and snapshot.
EPSILON = 15.0
SIGMA = .001
POLARIZATION = 'vertical'


def descriptor():
    return {'id': DELTA, 'recommendation': 'ITU-R P.526-16 (2025-11), Annex 1 §§3.1.1, 3.2, 4.5',
            'effective_earth_radius_m': EARTH_EFFECTIVE_M,
            'relative_permittivity': EPSILON, 'conductivity_s_m': SIGMA,
            'polarization': POLARIZATION, 'surface_assumption': 'uniform_land_unmeasured',
            'profile_preparation': 'unique-distance-maximum-interior-height-ground-endpoints-v1',
            'spherical_field': 'first-term-with-smooth-path-interpolation',
            'soft_obstacle_ray': 'unchanged-direct-ray-proxy'}


def knife(v):
    return 0.0 if v <= -.78 else 6.9 + 20 * math.asinh(v - .1) / math.log(10)


def prepare(samples, d, za, zb, *, surface=False, endpoint_ground=None):
    """Raw (not curvature-corrected) profile; endpoints must be bare ground.

    Native raster profiles may contain multiple elevations at one distance.
    Retain the maximum interior obstacle, but use actual endpoint ground.
    This is an explicit AFP approximation for discontinuous DSM/hard columns.
    """
    if not all(math.isfinite(x) for x in (d, za, zb)) or d < 1:
        raise ValueError('Invalid diffraction path')
    pairs = []
    for s, g, top in samples:
        z = top if surface else g
        if not isinstance(z, (int, float)) or not math.isfinite(z) or not math.isfinite(s) or not 0 <= s <= d:
            raise ValueError('Invalid diffraction sample')
        if pairs and s < pairs[-1][0]:
            raise ValueError('Diffraction samples not sorted')
        if pairs and s == pairs[-1][0]:
            pairs[-1] = (s, max(pairs[-1][1], z))
        else:
            pairs.append((s, z))
    if len(pairs) < 3 or pairs[0][0] != 0 or pairs[-1][0] != d:
        raise ValueError('Diffraction path requires both endpoints and an interior sample')
    if endpoint_ground is not None:
        ga, gb = endpoint_ground
        pairs[0] = (0., ga); pairs[-1] = (d, gb)
    if za <= pairs[0][1] or zb <= pairs[-1][1]:
        raise ValueError('Diffraction requires positive antenna heights above endpoint ground')
    return pairs


def bullington(pairs, d, wavelength, za, zb, ae=EARTH_EFFECTIVE_M):
    """§4.5.1, including transition term. Slopes relative to the direct ray.
    The equivalent point is not a measured scatterer or a propagation ray.
    """
    best = (-math.inf, None, None)
    tx = (-math.inf, None, None)
    rx = (-math.inf, None, None)
    # Terrain above the direct ray (with effective-earth bulge).
    blocked = 0.; maximum = -math.inf
    prev_s, prev_h = 0., pairs[0][1]-za
    for s, z in pairs[1:-1]:
        height = z + s*(d-s)/(2*ae)
        excess = height - (za + (zb-za)*s/d)
        maximum = max(maximum, excess)
        v = excess * math.sqrt(2*d/(wavelength*s*(d-s)))
        if v > best[0]: best = (v, s, height)
        if excess/s > tx[0]: tx = (excess/s, s, height)
        if excess/(d-s) > rx[0]: rx = (excess/(d-s), s, height)
        blocked += _positive_span(prev_s, prev_h, s, excess)
        prev_s, prev_h = s, excess
    blocked += _positive_span(prev_s, prev_h, d, pairs[-1][1]-zb)
    if tx[0] <= 0:
        v, x, z = best
        mode = 'los' if tx[0] < 0 else 'grazing'
        is_virtual = False
    else:
        mode = 'trans_horizon'
        x = d * rx[0] / (tx[0] + rx[0])
        z = za + (zb-za)*x/d + tx[0]*x
        v = tx[0]*x * math.sqrt(2*d/(wavelength*x*(d-x)))
        is_virtual = True
    luc = knife(v)
    correction = -math.expm1(-luc/6) * (10 + .02*d/1000)
    return {'mode': mode, 'point': {'distance_m':x,'height_m':z,'virtual':is_virtual},
            'tx_horizon': {'distance_m':tx[1],'height_m':tx[2]},
            'rx_horizon': {'distance_m':rx[1],'height_m':rx[2]},
            'v': v, 'knife_db': luc, 'transition_db': correction, 'loss_db':luc+correction,
            'blocked_length_m':blocked, 'maximum_obstruction_m':max(0., maximum)}


def _positive_span(s0,h0,s1,h1):
    """Length above a line, using linear interpolation of sampled excess."""
    if h0 > 0 and h1 > 0: return s1-s0
    if h0 <= 0 and h1 <= 0: return 0.
    return (s1-s0)*max(h0,h1)/abs(h1-h0)


def smooth_heights(pairs,d,za,zb):
    """§4.5.2, distance-weighted fit and horizon-dependent correction."""
    # Scale distances to 0..1 and remove a common altitude for stability.
    z0 = pairs[0][1]
    v1 = v2 = 0.
    x0, h0 = 0., 0.
    for s,z in pairs[1:]:
        x,h = s/d,z-z0
        dx = x-x0
        v1 += dx*(h+h0)
        v2 += dx*(h*(2*x+x0)+h0*(x+2*x0))
        x0,h0=x,h
    st = z0+2*v1-v2
    sr = z0+v2-v1
    highest = at = ar = -math.inf
    for s,z in pairs[1:-1]:
        excess = z-(za+(zb-za)*s/d)
        highest=max(highest,excess);at=max(at,excess/s);ar=max(ar,excess/(d-s))
    if highest>0:
        st -= highest*at/(at+ar)
        sr -= highest*ar/(at+ar)
    st=min(st,pairs[0][1]);sr=min(sr,pairs[-1][1])
    return st,sr,za-st,zb-sr


def spherical_field_loss(d,wavelength,h1,h2,ae):
    """§3.1.1: field relative to free space, first residue term.

    Use the general beta equation rather than the optional beta=1 shortcut.
    K>1 requires a different method and is not silently extrapolated.
    """
    k = (2*math.pi*ae/wavelength)**(-1/3)*((EPSILON-1)**2+(60*wavelength*SIGMA)**2)**(-.25)
    if POLARIZATION == 'vertical':
        k *= math.hypot(EPSILON,60*wavelength*SIGMA)
    if k > 1:
        raise ValueError('P.526 spherical-earth approximation outside K<=1 domain')
    k2=k*k
    beta=(1+1.6*k2+.67*k2*k2)/(1+4.5*k2+1.53*k2*k2)
    x=beta*(math.pi/(wavelength*ae*ae))**(1/3)*d
    fac=2*beta*beta*(math.pi**2/(wavelength*wavelength*ae))**(1/3)
    fx=11+10*math.log10(x)-17.6*x if x>=1.6 else -20*math.log10(x)-5.6488*x**1.425
    def gain(h):
        b=fac*h
        g=17.6*math.sqrt(b-1.1)-5*math.log10(b-1.1)-8 if b>2 else 20*math.log10(b+.1*b**3)
        return max(g,2+20*math.log10(k))
    return -(fx+gain(h1)+gain(h2))


def spherical(d,wavelength,h1,h2,ae=EARTH_EFFECTIVE_M):
    """§3.2, any distance. Solve Eq. 22c's cubic by bisection.

    This avoids cancellation of the trigonometric expression on short paths.
    """
    if min(d,wavelength,h1,h2,ae)<=0 or not all(math.isfinite(x) for x in (d,wavelength,h1,h2,ae)):
        raise ValueError('Invalid spherical-earth inputs')
    roots=math.sqrt(h1)+math.sqrt(h2)
    if d>=math.sqrt(2*ae)*roots:
        return max(0.,spherical_field_loss(d,wavelength,h1,h2,ae))
    m=d*d/(4*ae*(h1+h2));c=(h1-h2)/(h1+h2)
    lo,hi=-1.,1.
    for _ in range(64):
        b=(lo+hi)/2
        if b*(1+m-m*b*b)<c:lo=b
        else:hi=b
    t=(1+(lo+hi)/2)/2
    h=h1*(1-t)+h2*t-d*d*t*(1-t)/(2*ae)
    req=.552*math.sqrt(d*t*(1-t)*wavelength)
    if h>=req:return 0.
    modified=.5*(d/roots)**2
    ah=spherical_field_loss(d,wavelength,h1,h2,modified)
    return max(0., (1-h/req)*max(0.,ah))


def delta_bullington(samples,d,wavelength,za,zb,*,surface=False,endpoint_ground=None):
    if not math.isfinite(wavelength) or wavelength<=0:
        raise ValueError('Invalid wavelength')
    pairs=prepare(samples,d,za,zb,surface=surface,endpoint_ground=endpoint_ground)
    actual=bullington(pairs,d,wavelength,za,zb)
    st,sr,ht,hr=smooth_heights(pairs,d,za,zb)
    smooth=bullington([(s,0.) for s,_ in pairs],d,wavelength,ht,hr)
    sph=spherical(d,wavelength,ht,hr)
    increment=max(0.,sph-smooth['loss_db'])
    total=actual['loss_db']+increment
    if not math.isfinite(total):raise ValueError('Nonfinite Delta-Bullington loss')
    return {'engine':DELTA,'loss_db':total,'actual':actual,
            'smooth_bullington_db':smooth['loss_db'],'spherical_earth_db':sph,
            'smooth_correction_db':increment,'smooth_surface_m':[st,sr],
            'effective_antenna_heights_m':[ht,hr], 'sample_count':len(pairs)}


def evaluate(samples,d,wavelength,za,zb,*,surface=False,endpoint_ground=None,legacy):
    """Preserve LOS, Fresnel, and display profile from the existing evaluator.
    Only replace diffraction loss. No new geometric visibility claim is made.
    """
    result=legacy(samples,d,wavelength,za,zb,surface=surface)
    evidence=delta_bullington(samples,d,wavelength,za,zb,surface=surface,endpoint_ground=endpoint_ground)
    result['diffraction_db']=evidence['loss_db']
    result['obstacle_m']=evidence['actual']['point']['distance_m']
    result['diffraction_evidence']=evidence
    return result


def reverse_evidence(value, distance):
    """Orient the calculation diagnostics for a reversed saved network link."""
    import copy
    result=copy.deepcopy(value)
    for key in ('ground','base','hard'):
        item=value.get(key)
        if item is None:continue
        # Do not mutate a shared ground/base dictionary twice.
        item=copy.deepcopy(item);result[key]=item
        a=item['actual']
        a['tx_horizon'],a['rx_horizon']=a['rx_horizon'],a['tx_horizon']
        for p in (a['point'],a['tx_horizon'],a['rx_horizon']):
            if p is not None:p['distance_m']=max(0.,min(distance,distance-p['distance_m']))
        item['smooth_surface_m'].reverse()
        item['effective_antenna_heights_m'].reverse()
    return result
