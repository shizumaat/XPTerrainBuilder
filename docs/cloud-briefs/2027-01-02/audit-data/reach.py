"""Name-based reachability over src. Over-approximates use, so the dead list is a lower bound."""
import ast,subprocess,sys,re,json,os
from collections import defaultdict
T='..'
files=[p for p in subprocess.check_output(['git','-C',T,'ls-files'],text=True).split('\n') if p.endswith('.py')]
IDS=re.compile(r'[A-Za-z_]\w*'); DOT=re.compile(r'^[A-Za-z_][\w.]*$')
def modname(p):
    q=p[len('Ortho4XP/src/'):-3].split('/')
    if q[-1]=='__init__': q.pop()
    return '.'.join(q)
src={p:modname(p) for p in files if p.startswith('Ortho4XP/src/')}
mods={m:p for p,m in src.items()}
class N: __slots__=('path','name','line','end','refs','ext','kind')
nodes=[];byname=defaultdict(list)
modrefs={};modimps={}
def imports(tree,cur):
    out=set()
    for n in ast.walk(tree):
        if isinstance(n,ast.Import):
            for a in n.names:
                s=a.name.split('.')
                for i in range(1,len(s)+1): out.add('.'.join(s[:i]))
        elif isinstance(n,ast.ImportFrom):
            b=n.module or ''
            if n.level:
                pk=cur.split('.') if cur else []
                isp=cur in mods and mods[cur].endswith('__init__.py')
                up=n.level-(1 if isp else 0); pk=pk[:len(pk)-up] if up else pk
                b='.'.join(pk+([b] if b else []))
            s=b.split('.')
            for i in range(1,len(s)+1): out.add('.'.join(s[:i]))
            for a in n.names: out.add(b+'.'+a.name)
        elif isinstance(n,ast.Constant) and isinstance(n.value,str) and len(n.value)<120 and DOT.match(n.value):
            s=n.value.split('.')
            if n.value in mods or '.'.join(s[:-1]) in mods:
                for i in range(1,len(s)+1): out.add('.'.join(s[:i]))
    return out & set(mods)
def refs(stmts,alias,docs):
    r=set()
    for st in stmts:
        for n in ast.walk(st):
            if isinstance(n,ast.Name): r.add(alias.get(n.id,n.id)); r.add(n.id)
            elif isinstance(n,ast.Attribute): r.add(n.attr)
            elif isinstance(n,ast.Constant) and isinstance(n.value,str) and id(n) not in docs and len(n.value)<4000:
                v=n.value
                if len(v)<100: r.update(IDS.findall(v)) if (DOT.match(v) or ':' in v or '(' in v) else None
                else: r.update(IDS.findall(v)) if 'import ' in v else None
    return r
def parse(p):
    try:return ast.parse(open(T+'/'+p,encoding='utf-8',errors='replace').read())
    except Exception:return None
def docset(t):
    d=set()
    for n in ast.walk(t):
        if isinstance(n,ast.Expr) and isinstance(n.value,ast.Constant): d.add(id(n.value))
        if isinstance(n,(ast.Assign,ast.AugAssign)) and any(isinstance(x,ast.Name) and x.id=='__all__' for x in (n.targets if isinstance(n,ast.Assign) else [n.target])):
            for c in ast.walk(n.value): d.add(id(c))
    return d
def aliases(t):
    return {a.asname:a.name for n in ast.walk(t) if isinstance(n,ast.ImportFrom) for a in n.names if a.asname}
def start(n): return min([n.lineno]+[d.lineno for d in n.decorator_list])
ownclasses=set()
trees=0
for p,m in src.items():
    t=parse(p)
    if t is None: continue
    al=aliases(t);docs=docset(t); modimps[m]=imports(t,m); top=[]
    def body(b):
        for s in b:
            if isinstance(s,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)): yield s
            elif isinstance(s,(ast.If,ast.Try)):
                yield from body(s.body); yield from body(s.orelse)
                for h in getattr(s,'handlers',[]): yield from body(h.body)
    defs=list(body(t.body)); ds=set(map(id,defs))
    def strip(b):
        out=[]
        for s in b:
            if id(s) in ds: 
                out+= s.decorator_list; continue
            if isinstance(s,(ast.Import,ast.ImportFrom)): continue
            if isinstance(s,ast.Assign) and any(isinstance(x,ast.Name) and x.id=='__all__' for x in s.targets): continue
            if isinstance(s,(ast.If,ast.Try)):
                if isinstance(s,ast.If): out.append(s.test)
                out+=strip(s.body)+strip(s.orelse)
                for h in getattr(s,'handlers',[]): out+=strip(h.body)
            else: out.append(s)
        return out
    modrefs[m]=refs(strip(t.body),al,docs)
    for d in defs:
        x=N();x.path=p;x.name=d.name;x.line=start(d);x.end=d.end_lineno;x.ext=False
        x.kind='class' if isinstance(d,ast.ClassDef) else 'func'
        meth=[]
        if x.kind=='class':
            simple=all(isinstance(b,ast.Name) and b.id in('object','NamedTuple') for b in d.bases) 
            if simple and not d.decorator_list or simple:
                meth=[f for f in d.body if isinstance(f,(ast.FunctionDef,ast.AsyncFunctionDef)) and not f.name.startswith('__')]
            ms=set(map(id,meth)); x.refs=refs(list(d.bases)+d.decorator_list+[s for s in d.body if id(s) not in ms]+[k.value for k in d.keywords],al,docs)
        else: x.refs=refs([d],al,docs)-({d.name} if False else set())
        nodes.append(x);byname[d.name].append(x)
        for f in meth:
            y=N();y.path=p;y.name=f.name;y.line=start(f);y.end=f.end_lineno;y.ext=x;y.kind='method';y.refs=refs([f],al,docs); nodes.append(y);byname[f.name].append(y)
    del t
def run(rootmods,rootrefs):
    livem=set();todo=list(rootmods)
    while todo:
        m=todo.pop()
        if m in livem or m not in mods: continue
        livem.add(m)
        q=m
        while '.' in q: q=q.rsplit('.',1)[0]; todo.append(q)
        todo+=modimps.get(m,())
    live=set();names=set();st=set(rootrefs)
    for m in livem: st|=modrefs.get(m,set())
    pend={}
    while st:
        n=st.pop()
        if n in names: continue
        names.add(n)
        for x in byname.get(n,()):
            if id(x) in live or src[x.path] not in livem: continue
            if x.kind=='method' and id(x.ext) not in live: pend.setdefault(id(x.ext),[]).append(x); continue
            live.add(id(x)); st|=x.refs-names
            for y in pend.pop(id(x),[]):
                live.add(id(y)); st|=y.refs-names
    return livem,live
def ext(ps):
    im=set();rf=set()
    for p in ps:
        t=parse(p)
        if t is None: continue
        im|=imports(t,''); rf|=refs([s for s in t.body],aliases(t),docset(t))
        for n in ast.walk(t):
            if isinstance(n,ast.ImportFrom): rf|={a.name for a in n.names}
    return im,rf
prod=['Ortho4XP/Ortho4XP.py','Ortho4XP/Ortho4XP_Qt.py']+[p for p in files if p.startswith('Sources/')]
im,rf=ext(prod); prodroots=set(im)
# files run by path / -m: any src file with a __main__ guard named in a spec, swift, sh
blob=''
for p in subprocess.check_output(['git','-C',T,'ls-files'],text=True).split('\n'):
    if p.endswith(('.spec','.swift')) or p.startswith('Ortho4XP/src/o4_engine/'): blob+=open(T+'/'+p,encoding='utf-8',errors='replace').read()
for m in mods:
    if m and re.search(r'(?<![\w.])'+re.escape(m)+r'(?![\w])',blob): prodroots.add(m) if '.' in m or m.startswith('O4_') or m in('o4_engine',) else None
prodroots|={'o4_engine','o4_engine.__main__'}&set(mods)
toolf=[p for p in files if p.startswith(('Ortho4XP/tools/','tools/','scripts/','skills/'))]
tim,trf=ext(toolf)
testf=[p for p in files if p.startswith('Ortho4XP/tests/')]
eim,erf=ext(testf)
A=run(prodroots,rf); B=run(prodroots|tim,rf|trf); C=run(prodroots|tim|eim,rf|trf|erf)
def span(sel):
    byp=defaultdict(set)
    for x in sel: byp[x.path].update(range(x.line,x.end+1))
    return sum(map(len,byp.values())),byp
out=[]
for x in nodes:
    a,b,c=id(x) in A[1],id(x) in B[1],id(x) in C[1]
    cls='prod' if a else 'toolsonly' if b else 'testsonly' if c else 'nobody'
    out.append((cls,x.path,x.line,x.end,x.name,x.kind,src[x.path] in A[0]))
json.dump(out,open(os.path.dirname(os.path.abspath(sys.argv[0]))+'/reach.json','w'))
for cls in('prod','toolsonly','testsonly','nobody'):
    s=[x for x in nodes if (id(x) in A[1],id(x) in B[1],id(x) in C[1])==dict(prod=(1,1,1),toolsonly=(0,1,1),testsonly=(0,0,1),nobody=(0,0,0))[cls]]
    print(cls,len(s),span(s)[0])
print('modules',len(mods),'prod-live',len(A[0]),'+tools',len(B[0]),'+tests',len(C[0]))
dm=[m for m in mods if m not in A[0]]
L=lambda m:open(T+'/'+mods[m],encoding='utf-8',errors='replace').read().count('\n')
print('modules not imported by production:',len(dm),sum(map(L,dm)),'lines')
for m in sorted(dm,key=L,reverse=True)[:45]: print('  ',L(m),mods[m],'tools' if m in B[0] else 'tests' if m in C[0] else 'nobody')
