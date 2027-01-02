import tomllib,glob,re,subprocess,tokenize,io,json
from collections import Counter,defaultdict
T='/Users/noah/XPTerrainBuilder/.claude/worktrees/exciting-diffie-fbbed1/'
fs=[f for f in subprocess.check_output(['git','-C',T,'ls-files'],text=True).split('\n') if f.endswith('.py')]
W=re.compile(r'[A-Za-z_]\w*'); where=defaultdict(lambda:defaultdict(list))
for f in fs:
    if 'auto_patch_v2/law/' in f: a='law'
    elif f.startswith('Ortho4XP/src'): a='src'
    elif '/tests/' in f: a='tests'
    else: a='tools'
    try:
        for k in tokenize.generate_tokens(io.StringIO(open(T+f,encoding='utf-8',errors='replace').read()).readline):
            if k.type==tokenize.NAME: where[k.string][a].append((f,k.start[0]))
            elif k.type==tokenize.STRING and len(k.string)<80:
                for w in W.findall(k.string): where[w][a].append((f,k.start[0]))
    except Exception: pass
keys=[]
def walk(d,p,f):
    for k,v in d.items():
        if isinstance(v,dict): walk(v,p+[k],f)
        else: keys.append((f.split('/')[-1],'.'.join(p),k,v))
for f in sorted(glob.glob(T+'Ortho4XP/src/auto_patch_v2/**/*.toml',recursive=True)): walk(tomllib.load(open(f,'rb')),[],f)
d=[k for k in keys if not where[k[2]]['src'] and W.fullmatch(k[2])]
inlaw=Counter(len(set(where[k[2]]['law']))>0 for k in d)
print('law values',len(keys),'never read by name outside law/',len(d))
# those law/tables.py itself uses (beyond the schema field line)
d2=[k for k in d if not any(f.endswith('tables.py') or f.endswith('model.py') for f,_ in where[k[2]]['law'])]
print(' and not in law/tables.py or model.py either:',len(d2)); print([(k[1]+'.'+k[2],k[3] if not isinstance(k[3],list) else '[]') for k in d2][:70])
print('tests read them:',sum(1 for k in d2 if where[k[2]]['tests']))
print('BOOLS:'); 
for k in keys:
    if isinstance(k[3],bool) and not k[1].startswith('roles') and k[2]!='enabled':
        r=where[k[2]]['src']; print(k[3],k[1]+'.'+k[2],len(r),'tables',sum(f.endswith('tables.py') for f,_ in where[k[2]]['law']),'%s:%d'%(r[0][0].split('auto_patch_v2/')[-1],r[0][1]) if r else 'NONE')
for n in ('ground_from_models','airside_floor','pad_between_aprons','railing_links','emit_wall_band','staged_solve'): print(n,[(a.split('/src/')[-1],b) for a,b in where[n]['src']],[(a.split('/')[-1],b) for a,b in where[n]['law']])
