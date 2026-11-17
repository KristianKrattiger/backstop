import json
def load(p): return [json.loads(l) for l in open(p,encoding='utf-8')]
def unresolved(t):
    ex=[c for c in t['calls'] if c['executed']]
    return any(c.get('is_error') and not any((not d.get('is_error')) and d['name']==c['name'] for d in ex[i+1:]) for i,c in enumerate(ex))
def nocall(t): return not any(c['executed'] for c in t['calls'])
trig=lambda t: unresolved(t) or nocall(t)
for m in ('7b','14b'):
    a0=load(f'study3/runs/qwen2.5-{m}_A0.jsonl')
    fail=[r for r in a0 if not r['task_pass']]
    allf=0; firstf=0; anyf=0; wrong_in_trig=0; trig_turns=0
    for r in fail:
        ft=[t for t in r['turns'] if t['checked'] and not t['pass']]
        if ft and all(trig(t) for t in ft): allf+=1
        if ft and trig(ft[0]): firstf+=1
        if any(trig(t) for t in ft): anyf+=1
    for r in a0:
        for t in r['turns']:
            if t['checked'] and trig(t):
                trig_turns+=1; wrong_in_trig+=any(c['executed'] and c['wrong'] for c in t['calls'])
    n=len(a0); p=n-len(fail)
    print(f"{m}: pass {p}/{n} ({p/n:.1%}). failed tasks where EVERY failing turn fires the mechanical trigger: {allf} -> ceiling {(p+allf)/n:.1%} if recovery were perfect; first failing turn fires: {firstf}; any failing turn fires: {anyf}")
    print(f"    trigger turns {trig_turns}; of which already contain a wrong action {wrong_in_trig} ({wrong_in_trig/trig_turns:.0%})")
    # steps used in trigger turns (room under 20-step cap)
    import statistics
    steps=[max([c['step'] for c in t['calls']]+[0])+1 for r in a0 for t in r['turns'] if t['checked'] and trig(t)]
    print(f"    model steps used in trigger turns: median {statistics.median(steps)}, max {max(steps)}")
