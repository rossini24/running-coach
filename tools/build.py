# Costruisce running-coach/tracks.enc (tracce cifrate AES-GCM, chiave PBKDF2-SHA256)
import json,os,math,base64,sys
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes
H='/home/claude/tracks';REPO='/home/claude/running-coach'
PW=open(H+'/.pw').read().strip()
D=json.load(open(REPO+'/data.json'))
meta={r[0]:r for r in D['history']['rows']}
extra=json.load(open(H+'/extra_meta.json')) if os.path.exists(H+'/extra_meta.json') else {}
REG=[(45.767,9.256,'Brianza','Italia'),(45.597,12.872,'Caorle','Italia'),(43.591,7.126,'Antibes','Francia'),
     (35.67,139.703,'Tokyo','Giappone'),(43.73,7.354,'Nizza e Monaco','Francia'),(26.219,127.672,'Okinawa','Giappone'),
     (45.523,9.208,'Milano','Italia'),(45.46,9.19,'Milano','Italia'),(45.695,6.92,'La Thuile','Italia'),(51.525,-0.124,'Londra','Regno Unito'),(45.046,6.694,'Bardonecchia','Italia')]
def region(P):
    la=sum(p[0] for p in P)/len(P);lo=sum(p[1] for p in P)/len(P)
    best=min(REG,key=lambda r:(r[0]-la)**2+(r[1]-lo)**2)
    if (best[0]-la)**2+(best[1]-lo)**2>0.5: return ('Altro','')
    return best[2],best[3]
def dist(a,b):
    R=6371000;t=math.pi/180;dl=(b[0]-a[0])*t;dn=(b[1]-a[1])*t
    x=math.sin(dl/2)**2+math.cos(a[0]*t)*math.cos(b[0]*t)*math.sin(dn/2)**2
    return 2*R*math.asin(math.sqrt(min(1,x)))
def rdp(P,eps):
    if len(P)<3: return P
    # iterative RDP in local meters
    la0=P[0][0];k=111320;kc=111320*math.cos(la0*math.pi/180)
    Q=[((p[1]-P[0][1])*kc,(p[0]-la0)*k) for p in P]
    keep=[False]*len(P);keep[0]=keep[-1]=True;st=[(0,len(P)-1)]
    while st:
        i,j=st.pop();ax,ay=Q[i];bx,by=Q[j];dx,dy=bx-ax,by-ay;L=math.hypot(dx,dy) or 1e-9
        m=-1;mi=None
        for t in range(i+1,j):
            px,py=Q[t];d=abs(dy*px-dx*py+bx*ay-by*ax)/L if L>1e-6 else math.hypot(px-ax,py-ay)
            if d>m:m=d;mi=t
        if m>eps: keep[mi]=True;st+=[(i,mi),(mi,j)]
    return [p for p,k in zip(P,keep) if k]
def enc(P):
    out=[];pl=0;pn=0
    for la,lo in P:
        a=round(la*1e5);b=round(lo*1e5)
        for v in (a-pl,b-pn):
            v=~(v<<1) if v<0 else v<<1
            while v>=0x20: out.append(chr((0x20|(v&0x1f))+63));v>>=5
            out.append(chr(v+63))
        pl,pn=a,b
    return ''.join(out)
acts=[]
files=[(H+'/raw/',f) for f in os.listdir(H+'/raw')]+([(H+'/raw_strava/',f) for f in os.listdir(H+'/raw_strava')] if os.path.isdir(H+'/raw_strava') else [])
for dd,f in sorted(files):
    aid=f[:-5];P=json.load(open(dd+f))
    # drop GPS glitches (jumps >200 m between consecutive points)
    # togli solo i punti isolati sballati (salto avanti e subito indietro), non i buchi del segnale
    Q=[p for i,p in enumerate(P) if not (0<i<len(P)-1 and dist(P[i-1],p)>200 and dist(p,P[i+1])>200 and dist(P[i-1],P[i+1])<200)]
    if len(Q)<10: continue
    m=meta.get(aid) or extra.get(aid)
    if not m: continue
    S=rdp([(p[0],p[1]) for p in Q],3.0)
    km=sum(dist(Q[i-1],Q[i]) for i in range(1,len(Q)))/1000
    rg,co=region(Q)
    acts.append({'id':aid,'d':m[1],'t':m[2],'n':(D['notes'].get(aid) or {}).get('title') or m[3],'s':m[4],'km':round(m[5] or km,2),'sec':m[6],'r':rg,'c':co,'p':enc(S)})
# merge: tieni le attività già in tracks.enc aggiunte dalla sincronizzazione automatica
try:
    old=json.load(open(REPO+'/tracks.enc'));d64=base64.b64decode
    k=PBKDF2HMAC(algorithm=hashes.SHA256(),length=32,salt=d64(old['salt']),iterations=old['it']).derive(PW.encode())
    prev=json.loads(AESGCM(k).decrypt(d64(old['iv']),d64(old['ct']),None))['acts']
    have={a['id'] for a in acts};acts+=[a for a in prev if a['id'] not in have]
except Exception as e: print('merge: niente da unire',e)
acts.sort(key=lambda a:(a['d'],a['t']))
blob=json.dumps({'v':1,'acts':acts},ensure_ascii=False,separators=(',',':')).encode()
salt=os.urandom(16);iv=os.urandom(12)
key=PBKDF2HMAC(algorithm=hashes.SHA256(),length=32,salt=salt,iterations=150000).derive(PW.encode())
ct=AESGCM(key).encrypt(iv,blob,None)
b=lambda x:base64.b64encode(x).decode()
json.dump({'v':1,'it':150000,'salt':b(salt),'iv':b(iv),'ct':b(ct)},open(REPO+'/tracks.enc','w'))
print(len(acts),'attività',len(blob)//1024,'KB in chiaro',os.path.getsize(REPO+'/tracks.enc')//1024,'KB cifrato')
from collections import Counter;print(Counter((a['r'],a['c']) for a in acts))
