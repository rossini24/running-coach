import json,glob,os
out='/home/claude/tracks/raw';os.makedirs(out,exist_ok=True)
fs=glob.glob('/tmp/claude-tool-results/*/mcp-remote-devices-garmin__leggi_dati_garmin-*.txt')+glob.glob('/tmp/claude-tool-results/*/toolu_*.json')
for f in fs:
    try: o=json.load(open(f))
    except Exception: continue
    if isinstance(o,list):
        try: o=json.loads(o[0]['text'])
        except Exception: continue
    if not isinstance(o,dict) or o.get('metodo')!='get_activity_details': continue
    d=o['dati'];aid=str(d['activityId']);g=d.get('geoPolylineDTO') or {}
    P=[[round(p['lat'],6),round(p['lon'],6),p.get('time')] for p in (g.get('polyline') or []) if p.get('lat') is not None]
    json.dump(P,open(f'{out}/{aid}.json','w'))
