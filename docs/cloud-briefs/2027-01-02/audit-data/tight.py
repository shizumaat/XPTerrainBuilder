"""Scope-resolved reachability: a bare name resolves to its module's own def or its import; mod.attr to that module;
an unresolved obj.attr keeps alive only METHODS of that name (and, flag H, any top-level def of that name)."""
import ast,subprocess,sys,re,json,os
from collections import defaultdict
here=os.path.dirname(os.path.abspath(sys.argv[0])); T='..'
code=open(here+'/reach.py').read(); exec(code.split("class N:")[0]); exec(code[code.index("def imports("):code.index("def refs(")])
exec(re.search(r"(?s)def parse\(p\):.*?(?=ownclasses)",open(here+'/reach.py').read()).group(0))
HAND='--handed' in sys.argv
KILL={('pack_partition.py','partition_pack'),('pack_partition.py','extend_partition'),('placement_plan.py','build_splits'),('rebake_plan.py','plan'),('group.py','derive'),('placement_write.py','build_plan'),('object_stage.py','_plan_half'),('object_stage.py','_place_objects'),('object_stage.py','_plan_ahead'),('object_stage.py','_plan_ahead_half'),('object_stage.py','_Ahead'),('companion.py','plans')} if '--kill' in sys.argv else set()
D={} # (mod,name)->node dict ; methods by name
meth=defaultdict(list); imp={} ; star=defaultdict(set); modrefs={}; modimps={}; cls_of={}
def resolve_from(n,cur):
    b=n.module or ''
    if n.level:
        pk=cur.split('.') if cur else []
        isp=cur in mods and mods[cur].endswith('__init__.py'); up=n.level-(1 if isp else 0); pk=pk[:len(pk)-up] if up else pk
        b='.'.join(pk+([b] if b else []))
    return b
def impmap(t,cur):
    m={}
    for n in ast.walk(t):
        if isinstance(n,ast.Import):
            for a in n.names:
                if a.asname: m[a.asname]=('mod',a.name)
                else: m[a.name.split('.')[0]]=('mod',a.name.split('.')[0])
        elif isinstance(n,ast.ImportFrom):
            b=resolve_from(n,cur)
            for a in n.names:
                if a.name=='*': star[cur].add(b); continue
                f=b+'.'+a.name
                m[a.asname or a.name]=('mod',f) if f in mods and (b,a.name) not in D0 else ('name',b,a.name)
    return m
D0=set()
trees={}
def top(b):
    for s in b:
        if isinstance(s,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)): yield s
        elif isinstance(s,(ast.If,ast.Try)):
            yield from top(s.body); yield from top(s.orelse)
            for h in getattr(s,'handlers',[]): yield from top(h.body)
for p,m in src.items():
    t=parse(p)
    if t: 
        for d in top(t.body): D0.add((m,d.name))
def R(stmts,im,cur,docs):
    """set of refs: ('n',mod,name) | ('a',attr) | ('s',ident)"""
    r=set()
    def dotted(n):
        if isinstance(n,ast.Name):
            e=im.get(n.id); return e[1] if e and e[0]=='mod' else None
        if isinstance(n,ast.Attribute):
            b=dotted(n.value)
            return b+'.'+n.attr if b and b+'.'+n.attr in mods else None
    for st in stmts:
        for n in ast.walk(st):
            if isinstance(n,ast.Name):
                e=im.get(n.id)
                if e and e[0]=='name': r.add(('n',e[1],e[2]))
                r.add(('n',cur,n.id))
                for b in star.get(cur,()): r.add(('n',b,n.id))
            elif isinstance(n,ast.Attribute):
                b=dotted(n.value)
                if b: r.add(('n',b,n.attr))
                else: r.add(('a',n.attr))
            elif isinstance(n,ast.ImportFrom):
                pass
            elif isinstance(n,ast.Constant) and isinstance(n.value,str) and id(n) not in docs and len(n.value)<4000:
                v=n.value
                if len(v)<100 and (DOT.match(v) or ':' in v or '(' in v) or 'import ' in v: r|={('s',i) for i in IDS.findall(v)}
    return r
def start(n): return min([n.lineno]+[d.lineno for d in n.decorator_list])
class N: pass
nodes=[]; strs=defaultdict(list)

CUTS=[]
def cut_tree(p,t):
    """drop what cannot run while Airport.authored_ground is set (partition and groups None)"""
    if '--cut' not in sys.argv: return t
    skip=('rebake_plan.py','group_frame.py','O4_Coordinate_Query.py')
    for n in ast.walk(t):
        if isinstance(n,ast.FunctionDef):
            for i,s in enumerate(n.body):
                if isinstance(s,ast.If) and s.body and isinstance(s.body[-1],ast.Return) and not s.orelse and not p.endswith(skip):
                    d=ast.unparse(s.test)
                    if re.match(r'(airport\.authored_ground is not None$|partition is None|groups is None)',d) and (n.name=='pack_stage' or 'authored' not in d):
                        rest=n.body[i+1:]
                        if rest: CUTS.append((p,n.name,rest[-1].end_lineno-rest[0].lineno+1)); n.body=n.body[:i+1]
                        break
            if '--nocompanion' in sys.argv and n.name in('_companion_plans',): CUTS.append((p,n.name,n.end_lineno-n.lineno)); n.body=[ast.Pass()]
            if '--nocompanion' in sys.argv and n.name=='_place_objects': CUTS.append((p,n.name,n.end_lineno-n.lineno)); n.body=[ast.Pass()]
    return t
for p,m in src.items():
    t=parse(p)
    if t is None: continue
    t=cut_tree(p,t)
    docs=docset(t); im=impmap(t,m); imp[m]=im; modimps[m]=imports(t,m)
    defs=list(top(t.body)); ds=set(map(id,defs))
    def strip(b):
        out=[]
        for s in b:
            if id(s) in ds: out+=s.decorator_list; continue
            if isinstance(s,(ast.Import,ast.ImportFrom)): continue
            if isinstance(s,ast.Assign) and any(isinstance(x,ast.Name) and x.id=='__all__' for x in s.targets): continue
            if isinstance(s,(ast.If,ast.Try)):
                if isinstance(s,ast.If):
                    out.append(s.test)
                    if '__main__' in ast.dump(s.test): continue
                out+=strip(s.body)+strip(s.orelse)
                for h in getattr(s,'handlers',[]): out+=strip(h.body)
            else: out.append(s)
        return out
    modrefs[m]=R(strip(t.body),im,m,docs)
    for d in defs:
        x=N();x.path=p;x.mod=m;x.name=d.name;x.line=start(d);x.end=d.end_lineno;x.own=None
        x.kind='class' if isinstance(d,ast.ClassDef) else 'func'; ms=[]
        if x.kind=='class':
            if all(isinstance(b,ast.Name) and b.id in('object','NamedTuple') for b in d.bases): ms=[f for f in d.body if isinstance(f,(ast.FunctionDef,ast.AsyncFunctionDef)) and not f.name.startswith('__')]
            mi=set(map(id,ms)); x.refs=R(list(d.bases)+d.decorator_list+[s for s in d.body if id(s) not in mi]+[k.value for k in d.keywords],im,m,docs)
        else: x.refs=R([d],im,m,docs)
        nodes.append(x);D.setdefault((m,d.name),[]).append(x);strs[d.name].append(x)
        for f in ms:
            y=N();y.path=p;y.mod=m;y.name=f.name;y.line=start(f);y.end=f.end_lineno;y.own=x;y.kind='method';y.refs=R([f],im,m,docs);nodes.append(y);meth[f.name].append(y)
def run(rm,rr):
    lm=set();todo=list(rm)
    while todo:
        m=todo.pop()
        if m in lm or m not in mods: continue
        lm.add(m);q=m
        while '.' in q: q=q.rsplit('.',1)[0];todo.append(q)
        todo+=modimps.get(m,())
    live=set();seen=set();st=set(rr);pend=defaultdict(list)
    for m in lm: st|=modrefs.get(m,set())
    def hit(x):
        if id(x) in live or x.mod not in lm: return
        if KILL and (x.path.split('/')[-1],x.name) in KILL: return
        if x.own is not None and id(x.own) not in live: pend[id(x.own)].append(x); return
        live.add(id(x)); st.update(x.refs-seen)
        for y in pend.pop(id(x),[]): hit(y)
    while st:
        k=st.pop()
        if k in seen: continue
        seen.add(k)
        if k[0]=='n':
            f=D.get((k[1],k[2]))
            if f: [hit(x) for x in f]
            else:
                e=imp.get(k[1],{}).get(k[2])
                if e and e[0]=='name': st.add(('n',e[1],e[2]))
                for b in star.get(k[1],()): st.add(('n',b,k[2])) if ('n',b,k[2]) not in seen else None
        else:
            [hit(x) for x in meth.get(k[1],())]
            if k[0]=='s' or HAND: [hit(x) for x in strs.get(k[1],())]
    return lm,live
def ext(ps):
    im=set();rf=set()
    for p in ps:
        t=parse(p)
        if t is None: continue
        im|=imports(t,''); mp=impmap(t,''); rf|=R(t.body,mp,'',docset(t))
        for n in ast.walk(t):
            if isinstance(n,ast.ImportFrom): rf|={('n',resolve_from(n,''),a.name) for a in n.names}
    return im,rf
s=open(here+'/reach.py').read(); exec(s[s.index("prod=['Ortho4XP/"):s.index("def span(sel)")])
def span(sel):
    byp=defaultdict(set)
    for x in sel: byp[x.path].update(range(x.line,x.end+1))
    return sum(map(len,byp.values()))
out=[];by=defaultdict(list)
for x in nodes:
    a,b,c=id(x) in A[1],id(x) in B[1],id(x) in C[1]
    k='prod' if a else 'toolsonly' if b else 'testsonly' if c else 'nobody'
    by[k].append(x); out.append((k,x.path,x.line,x.end,x.name,x.kind))
json.dump(out,open(here+(('/cut%d.json'%(2 if KILL else '--nocompanion' in sys.argv)) if '--cut' in sys.argv else '/tight_h.json' if HAND else '/tight.json'),'w'))
print('handed' if HAND else 'tight',{k:(len(v),span(v)) for k,v in by.items()})

print('cuts',len(CUTS),sum(c[2] for c in CUTS),CUTS)
