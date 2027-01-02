import ast,subprocess,re,json
from collections import defaultdict,Counter
T='/Users/noah/XPTerrainBuilder/.claude/worktrees/exciting-diffie-fbbed1/'
fs=[f for f in subprocess.check_output(['git','-C',T,'ls-files'],text=True).split('\n') if f.endswith('.py')]
W=re.compile(r'[A-Za-z_]\w*')
# code-only identifiers per file (tokenize drops comments; docstrings dropped as STRING unless short)
import tokenize,io
ids={}
dead=json.load(open('/Users/noah/XPTerrainBuilderData/tmp/a656b/audit/tight_h.json')); dl=defaultdict(set)
for k,p,a,b,n,t in dead:
    if k!='prod': dl[p].update(range(a,b+1))
for f in fs:
    c=Counter()
    try:
        for k in tokenize.generate_tokens(io.StringIO(open(T+f,encoding='utf-8',errors='replace').read()).readline):
            if k.start[0] in dl[f]: continue
            if k.type==tokenize.NAME: c[k.string]+=1
            elif k.type==tokenize.STRING and len(k.string)<80:
                for w in W.findall(k.string): c[w]+=1
    except Exception: pass
    ids[f]=c
def area(f): return 'src' if f.startswith('Ortho4XP/src/') else 'tests' if f.startswith('Ortho4XP/tests/') else 'tools'
tot=defaultdict(Counter)
for f,c in ids.items():
    for w,n in c.items(): tot[area(f)][w]+=n
C='Ortho4XP/src/auto_patch/config.py'
t=ast.parse(open(T+C).read()); src=open(T+C).read().split('\n')
asg=[]
for n in t.body:
    for x in (n.targets if isinstance(n,ast.Assign) else [n.target] if isinstance(n,ast.AnnAssign) else []):
        if isinstance(x,ast.Name): asg.append((x.id,n.lineno,n.end_lineno,{m.id for m in ast.walk(n.value) if isinstance(m,ast.Name)} if n.value else set()))
names={a[0] for a in asg}
fn=defaultdict(set)
for n in t.body:
    if isinstance(n,(ast.FunctionDef,ast.ClassDef)):
        for m in ast.walk(n):
            if isinstance(m,ast.Name) and m.id in names: fn[m.id].add(n.name)
live=set()
for a in asg:
    o=tot['src'][a[0]]-ids[C][a[0]]
    if o>0 or fn[a[0]]: live.add(a[0])
ch=True
while ch:
    ch=False
    for a in asg:
        if a[0] in live:
            for r in a[3]&names-live: live.add(r); ch=True
d=[a for a in asg if a[0] not in live]
print('config.py constants',len(names),'read by live engine code',len(live),'not read',len(d))
def why(n): return 'tests' if tot['tests'][n] else ''; 
tt=sum(1 for a in d if tot['tools'][a[0]]); ts=sum(1 for a in d if not tot['tools'][a[0]] and tot['tests'][a[0]]); print('  of the unread: tools read',tt,'only tests read',ts,'nobody',len(d)-tt-ts)
# lines incl. the comment block above each
L=0
for a in d:
    i=a[1]-2
    while i>=0 and src[i].strip().startswith('#'): i-=1
    L+=a[2]-i-1
print('  lines with their comment block:',L); print([a[0]+':%d'%a[1] for a in d][:60])
