import subprocess,re
from collections import defaultdict
T='/Users/noah/XPTerrainBuilder/.claude/worktrees/exciting-diffie-fbbed1'
fs=subprocess.check_output(['git','-C',T,'ls-files'],text=True).split('\n'); W=re.compile(r'\b(O4_[A-Z][A-Z0-9_]+|XPTB_[A-Z0-9_]+)\b')
rd=defaultdict(set); use=defaultdict(lambda:defaultdict(int)); sets=set()
R=re.compile(r'''(?:environ(?:\.get|\.pop)?\s*[\(\[]|getenv\()\s*["']([A-Z][A-Z0-9_]+)["']|^\s*_?[A-Z_]*\s*=\s*["']((?:O4|XPTB)_[A-Z0-9_]+)["']''',re.M)
S=re.compile(r'''environ\[["']([A-Z0-9_]+)["']\]\s*=|["']((?:O4|XPTB)_[A-Z0-9_]+)["']\s*:|["']((?:O4|XPTB)_[A-Z0-9_]+)["']\]\s*=''')
for f in fs:
    if not f.endswith(('.py','.swift','.sh','.yml','.spec','.toml','.md','.bat')): continue
    try: s=open(T+'/'+f,encoding='utf-8',errors='replace').read()
    except OSError: continue
    a='src' if f.startswith('Ortho4XP/src/') else f.split('/')[1] if f.startswith('Ortho4XP/') else f.split('/')[0]
    if f.endswith('.md'): a='docs'
    if a=='src':
        for m in R.finditer(s): rd[m.group(1) or m.group(2)].add(f.replace('Ortho4XP/src/','')+':%d'%(s.count('\n',0,m.start(1) if m.group(1) else m.start(2))+1))
    for m in S.finditer(s):
        if a in('src','Sources'): sets.add(m.group(1) or m.group(2) or m.group(3))
    for n in set(W.findall(s)): use[n][a]+=1
rd={k:v for k,v in rd.items() if k.startswith(('O4_','XPTB_'))}
print(len(rd),'O4_/XPTB_ variables read in src')
cat=defaultdict(list)
for e in sorted(rd):
    u=set(use[e])-{'docs','src'}
    c='set by product (src/Swift)' if e in sets or 'Sources' in u else 'nobody sets' if not u else 'tests only' if u=={'tests'} else 'tools/tests/CI only'
    cat[c].append((e,sorted(rd[e])[0]))
for c,v in cat.items(): print(c,len(v)); [print('   ',*x) for x in (v if c in('nobody sets','tests only') else v[:0])]
