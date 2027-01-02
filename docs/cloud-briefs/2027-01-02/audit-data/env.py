import subprocess,re,ast
from collections import defaultdict
T='..'; fs=subprocess.check_output(['git','-C',T,'ls-files'],text=True).split('\n')
rd=defaultdict(set); txt={}
E=re.compile(r'''(?:environ(?:\.get|\.pop|\.setdefault)?\s*[\(\[]|getenv\()\s*f?["']([A-Z][A-Z0-9_]+)["']''')
for f in fs:
    if f.endswith(('.py','.swift','.sh','.yml','.spec','.toml','.md','.json','.bat')):
        try: txt[f]=open(T+'/'+f,encoding='utf-8',errors='replace').read()
        except OSError: pass
for f,s in txt.items():
    if f.startswith('Ortho4XP/src/') and f.endswith('.py'):
        for m in E.finditer(s): rd[m.group(1)].add(f)
        # constants: NAME_ENV = "O4_X"
        for m in re.finditer(r'''=\s*["'](O4_[A-Z0-9_]+)["']''',s): rd[m.group(1)].add(f)
def area(f): return f.split('/')[1] if f.startswith('Ortho4XP/') else f.split('/')[0]
print(len(rd),'env names read in src')
never=[];testonly=[];docs=[]
for e in sorted(rd):
    w=defaultdict(int)
    for f,s in txt.items():
        if f in rd[e] and f.startswith('Ortho4XP/src/'):
            # is it assigned here? environ["X"]= or env["X"]=
            if re.search(r'["\']'+e+r'["\']\s*\]\s*=|["\']'+e+r'["\']\s*:',s): w['setsrc']+=1
            continue
        if re.search(r'\b'+e+r'\b',s): w['docs' if f.endswith('.md') else area(f)]+=1
    k=set(w)
    code=k-{'docs'}
    if not code: never.append((e,dict(w)))
    elif code=={'tests'}: testonly.append(e)
print('never named outside src code (docs at most):',len(never)); print(never)
print('only tests name them:',len(testonly)); print(testonly)
