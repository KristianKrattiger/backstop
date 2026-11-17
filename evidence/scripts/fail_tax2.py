import json, collections, re
def load(p): return [json.loads(l) for l in open(p,encoding='utf-8')]
Q={}
for l in open('study3/vendor/bfcl/data/questions.json',encoding='utf-8'):
    l=l.strip()
    if l:
        try: q=json.loads(l); Q[q['id']]=q
        except Exception: pass
if not Q:
    d=json.load(open('study3/vendor/bfcl/data/questions.json',encoding='utf-8'))
    Q={q['id']:q for q in d}
GIVEUP=re.compile(r"\?|could you|please (check|provide|specify|ensure|confirm)|unable|cannot|can't|doesn't exist|does not exist|not found|isn't|error|sorry|apolog|it seems",re.I)
for m in ('7b','14b'):
    a0=load(f'study3/runs/qwen2.5-{m}_A0.jsonl')
    turns=[(r,t) for r in a0 for t in r['turns'] if t['checked']]
    def unresolved(t):
        ex=[c for c in t['calls'] if c['executed']]
        for i,c in enumerate(ex):
            if c.get('is_error') and not any((not d.get('is_error')) and d['name']==c['name'] for d in ex[i+1:]): return True
        return False
    def lasterr(t):
        ex=[c for c in t['calls'] if c['executed']]
        return bool(ex) and bool(ex[-1].get('is_error'))
    def anyerr(t): return any(c.get('is_error') for c in t['calls'] if c['executed'])
    def gaveup(t): return bool(GIVEUP.search(str(t['final_text'] or '')))
    def nocall(t): return not any(c['executed'] for c in t['calls'])
    F=[x for x in turns if not x[1]['pass']]; Pp=[x for x in turns if x[1]['pass']]
    print(f"\n=== {m} A0 checked turns {len(turns)}: fail {len(F)}, pass {len(Pp)} (turn pass rate {len(Pp)/len(turns):.0%})")
    for name,fn in (("unresolved tool error at stop",unresolved),("any tool error in turn",anyerr),("last call errored",lasterr),("final reply hedges/asks/reports a problem",gaveup),("no call executed",nocall),("unresolved error OR hedging reply OR no call",lambda t: unresolved(t) or gaveup(t) or nocall(t))):
        tf=sum(fn(t) for _,t in F); tp=sum(fn(t) for _,t in Pp)
        print(f"  {name:48s} fires on {tf+tp:3d} turns: failing {tf:3d} (precision {tf/max(tf+tp,1):.0%}), covers {tf/len(F):.0%} of failing turns; fires on {tp/len(Pp):.0%} of passing turns")
    # silent failures: failing turns with no error, confident reply
    sil=[t for _,t in F if not anyerr(t) and not gaveup(t) and not nocall(t)]
    print(f"  silent failures (no tool error, confident reply, >=1 call): {len(sil)} ({len(sil)/len(F):.0%} of failing turns)")
    # domain
    dom=collections.defaultdict(lambda:[0,0])
    for r in a0:
        for c in Q[r['id']].get('involved_classes',['?']):
            dom[c][0]+=1; dom[c][1]+=bool(r['task_pass'])
    print("  task pass by involved class:", ", ".join(f"{k} {v[1]}/{v[0]}" for k,v in sorted(dom.items(), key=lambda kv:-kv[1][0])))
    # first failing turn index
    ff=collections.Counter(r['first_fail_turn'] for r in a0 if not r['task_pass'])
    print("  first failing turn index:", dict(sorted(ff.items(), key=lambda kv:(kv[0] is None, kv[0]))))
