"""Genera data/areas.js y data/mapa.js.
Uso: git clone https://github.com/PaulESantos/perugeopkg ; git clone https://github.com/PaulESantos/geoperu
     pip install shapely rdata
     python build.py RUTA/perugeopkg RUTA/geoperu
"""
import sys,glob,json,re,sqlite3,unicodedata,warnings,os
import rdata
from shapely import wkb
from shapely.geometry import Polygon,MultiPolygon,Point,mapping
from shapely.ops import unary_union
from shapely.strtree import STRtree
import oficial as O
warnings.filterwarnings("ignore")
PG,GP=sys.argv[1],sys.argv[2]
AQUI=os.path.dirname(os.path.abspath(__file__))
def norm(s): return ''.join(c for c in unicodedata.normalize('NFD',str(s).lower()) if unicodedata.category(c)!='Mn')
def slug(s): return re.sub('[^a-z0-9]+','-',norm(s)).strip('-')

def leer(path):
    c=sqlite3.connect(path); t=c.execute("select table_name from gpkg_contents").fetchone()[0]
    cols=[r[1] for r in c.execute(f'pragma table_info("{t}")')]
    geoms=[]; attrs={}
    for row in c.execute(f'select * from "{t}"'):
        d=dict(zip(cols,row)); b=d.pop('geom'); env={0:0,1:32,2:48,3:48,4:64}[(b[3]>>1)&7]
        geoms.append(wkb.loads(bytes(b[8+env:])).buffer(0)); attrs=d
    return unary_union(geoms),attrs

# ---- distritos (INEI, vía geoperu) ----
df=rdata.read_rda(f"{GP}/data/peru.rda")['peru']
def arrs(x):
    x=getattr(x,'values',x)
    return x
def anillos(x,out):
    """recorre la estructura anidada y devuelve polígonos [[ext, huecos...]]"""
    if isinstance(x,list):
        if x and all(getattr(i,'ndim',0)==2 for i in x): out.append(x)
        else:
            for i in x: anillos(i,out)
    elif hasattr(x,'data') and not hasattr(x,'ndim'): anillos(x.data,out)
dist=[]
for _,r in df.iterrows():
    polys=[]; anillos(r.geometry,polys)
    g=unary_union([Polygon(p[0],p[1:]).buffer(0) for p in polys])
    dist.append((r.departamento,r.provincia,r.distrito,g))
assert len(dist)>1800 and all(not d[3].is_empty for d in dist), "no se pudieron leer los distritos"
tree=STRtree([d[3] for d in dist])

TILDES={"ANCASH":"Áncash","APURIMAC":"Apurímac","HUANUCO":"Huánuco","JUNIN":"Junín","SAN MARTIN":"San Martín","MADRE DE DIOS":"Madre de Dios","LA LIBERTAD":"La Libertad"}
TILDES.update({"LA CONVENCION":"La Convención","MARANON":"Marañón","CARABAYA":"Carabaya","ANCON":"Ancón","CONCEPCION":"Concepción","ASUNCION":"Asunción","BOLIVAR":"Bolívar","PURUS":"Purús","HUARAZ":"Huaraz","CANETE":"Cañete","DANIEL ALCIDES CARRION":"Daniel Alcides Carrión","RODRIGUEZ DE MENDOZA":"Rodríguez de Mendoza","SANCHEZ CARRION":"Sánchez Carrión","JULCAN":"Julcán","VIRU":"Virú","CUTERVO":"Cutervo","JAEN":"Jaén","CELENDIN":"Celendín","UTCUBAMBA":"Utcubamba","LAMAS":"Lamas","HUAMALIES":"Huamalíes","PAUCARTAMBO":"Paucartambo"})
def titulo(s):
    s=s.upper().replace("Ñ","Ñ")
    if s in TILDES: return TILDES[s]
    return ' '.join(w if w in('de','del','la','las','los','y') and i else w.capitalize() for i,w in enumerate(s.lower().split()))
def ubicar(g):
    hits=[]
    for i in tree.query(g):
        d=dist[i]; a=g.intersection(d[3]).area
        if a>0: hits.append((a,d))
    tot=sum(a for a,_ in hits)
    hits=sorted([h for h in hits if h[0]>0.005*tot],key=lambda h:-h[0])
    u={}
    for _,(dp,pv,ds,_g) in hits:
        u.setdefault(titulo(dp),{}).setdefault(titulo(pv),[]).append(titulo(ds))
    return u

CATS={"PN":"Parque Nacional","SN":"Santuario Nacional","SH":"Santuario Histórico","RN":"Reserva Nacional","RVS":"Refugio de Vida Silvestre","RP":"Reserva Paisajística","RC":"Reserva Comunal","BP":"Bosque de Protección","CC":"Coto de Caza","ZR":"Zona Reservada","ACR":"Área de Conservación Regional","ACP":"Área de Conservación Privada"}
def lst(s): return [x.strip() for x in s.split(';') if x.strip()]
def tabla(f): return {l.split('~')[0]:l.strip().split('~')[1:] for l in open(os.path.join(AQUI,f),encoding='utf-8') if l.strip() and not l.startswith('#')}
FN,FA=tabla('fichas_nac.txt'),tabla('fichas_acr.txt')
areas=[];geo=[]
def agregar(a,g,aprox=False):
    a['id']=slug(a['nombre'])
    if g is not None and not g.is_empty:
        p=g.representative_point()
        a['centro']=[round(p.y,4),round(p.x,4)]
        if not aprox:
            s=g.simplify(0.004 if g.area>0.05 else 0.001 if g.area>0.001 else 0.0001)
            gj=mapping(s)
            def red(c): return [round(c[0],4),round(c[1],4)] if isinstance(c[0],(int,float)) else [red(i) for i in c]
            geo.append({"type":"Feature","properties":{"id":a['id']},"geometry":{"type":gj['type'],"coordinates":red(gj['coordinates'])}})
        a.setdefault('ubicacion',ubicar(g))
    areas.append(a)

for l in O.NACIONALES.strip().splitlines():
    cod,fn,nom,norma,fecha,mod,ha=l.split('|')
    cat=CATS[cod.rstrip('0123456789')]
    aprox=False
    if fn=='GUANERAS':
        fs=[f for f in glob.glob(f"{PG}/anp/rn_is*.gpkg")+glob.glob(f"{PG}/anp/rn_punta*.gpkg")]
        g=unary_union([leer(f)[0] for f in fs])
    elif fn=='GRAU':
        # sin polígono disponible: punto de referencia junto a Cabo Blanco (Piura)
        g=Point(-81.27,-4.25).buffer(0.02); aprox=True
    else: g=leer(f"{PG}/anp/{fn}.gpkg")[0]
    d,eco,fl,fa,tu,at,am=FN[cod]
    a=dict(nombre=nom,categoria=cat,ambito="Nacional",codigo=cod,ha=float(ha),fecha=fecha,norma=norma,modificacion=mod,
           descripcion=d,ecosistemas=eco,flora=lst(fl),fauna=lst(fa),turismo=tu,atractivos=lst(at),amenazas=lst(am),aprox=aprox)
    if cod in('RN16','RN18'): a['ubicacion']={}; a['marino']="Ámbito marino, frente a la costa de "+("Ica" if cod=='RN16' else "Piura y Tumbes")
    agregar(a,g,aprox)

def clave(s):
    m=re.findall(r'(\d{3,5})-(\d{4})',str(s)); return [f"{a}-{b}" for a,b in m]
acr={l.split('|')[0]:l.split('|')[1:] for l in O.ACR.split('\n')}
usados=set()
def ficha_acr(k):
    d,eco,fl,fa,at,am=FA[k]
    return dict(descripcion=d,ecosistemas=eco,flora=lst(fl),fauna=lst(fa),atractivos=lst(at),amenazas=lst(am),
      turismo="Las actividades de turismo, recreación y educación se rigen por el plan maestro y la zonificación del área; coordine con el Gobierno Regional.")
for f in sorted(glob.glob(f"{PG}/anp/acr_*.gpkg")):
    g,at=leer(f); k=next(k for k in clave(at['acr_balec']) if k in acr); usados.add(k)
    fecha,ha=acr[k]; nom=at['acr_nomb'].strip().replace('Nanay- Pintuyacu','Nanay - Pintuyacu -').replace('Huanuco','Huánuco').replace('Imiria','Imiría').replace('Paramos','Páramos')
    agregar(dict(nombre=nom,categoria=CATS['ACR'],ambito="Regional",ha=float(ha),fecha=fecha,norma=at['acr_balec'].replace('Nº','N°'),**ficha_acr(k)),g)
assert usados==set(acr), set(acr)-usados
suma=sum(float(v[1]) for v in acr.values()); assert abs(suma-3599519.77)<1, suma
for k,nom,norma,fecha,ha,ub in O.ACR_NUEVAS:
    gs=[]; u={}; exact=[]
    for dp,pv,ds in ub:
        m=[d for d in dist if norm(d[0])==norm(dp) and norm(d[1])==norm(pv) and (ds is None or norm(d[2])==norm(ds))]
        assert m,(dp,pv,ds)
        gs+= [d[3] for d in m]
        x=u.setdefault(titulo(dp),{}).setdefault(titulo(pv),[])
        if ds: x.append(titulo(ds))
    p=unary_union(gs).representative_point()
    agregar(dict(nombre=nom,categoria=CATS['ACR'],ambito="Regional",ha=ha,fecha=fecha,norma=norma,ubicacion=u,aprox=True,**ficha_acr(k)),p.buffer(0.02),True)

acp={}
for e in O.ACP.split(';'):
    ks,fecha,ha=e.split()
    for k in ks.split(','): acp[k]=(ks,fecha,float(ha))
vistos=set(); sin=[]
for f in sorted(glob.glob(f"{PG}/anp/acp_*.gpkg")):
    g,at=leer(f); k=next((k for k in clave(at.get('acp_balec')) if k in acp),None)
    if not k or acp[k][0] in vistos: sin.append((at.get('acp_nomb'),at.get('acp_balec'))); continue
    ks,fecha,ha=acp[k]; vistos.add(ks)
    nom=at['acp_nomb'].strip()
    agregar(dict(nombre=nom,categoria=CATS['ACP'],ambito="Privado",ha=ha,fecha=fecha,norma=at['acp_balec'].replace('Nº','N°'),
        titular=at.get('acp_titu'),vigencia=at.get('acp_tirec'),
        descripcion=f"Predio reconocido por el Estado como Área de Conservación Privada a solicitud de su titular, quien se compromete a conservar su diversidad biológica. Complementa a las áreas nacionales y regionales y suele funcionar como corredor biológico."),g)
ids=[a['id'] for a in areas]
for i,a in enumerate(areas):
    if ids.count(a['id'])>1: a['id']+='-'+slug(a['categoria']); geo_fix=True
assert len({a['id'] for a in areas})==len(areas)
# re-sincroniza ids del mapa con ids finales
por={slug(a['nombre']):[] for a in areas}
for a in areas: por[slug(a['nombre'])].append(a['id'])
for ft in geo:
    l=por.get(ft['properties']['id'])
    if l: ft['properties']['id']=l.pop(0)
deps={}
for d in dist: deps.setdefault(titulo(d[0]),[]).append(d[3])
dj=[{"type":"Feature","properties":{"n":k},"geometry":mapping(unary_union(v).simplify(0.01))} for k,v in deps.items()]
def js(fn,var,obj): open(os.path.join(AQUI,'..','data',fn.replace('.js','.json')),'w',encoding='utf-8').write(json.dumps(obj,ensure_ascii=False,separators=(',',':')))
js('areas.js','AREAS',areas); js('mapa.js','MAPA',{"areas":geo,"departamentos":dj})
from collections import Counter
print(len(areas),Counter(a['ambito'] for a in areas)); print('ACP sin cruce',len(sin),sin[:8])
print('ACP de la lista sin polígono', sorted({v[0] for v in acp.values()}-vistos))
print('sin ubicación',[a['nombre'] for a in areas if not a['ubicacion']])
