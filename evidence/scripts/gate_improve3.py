import json, collections, glob
def load(p): return {json.loads(l)['id']:json.loads(l) for l in open(p,encoding='utf-8')}
def calls(r):
    for t in r['turns']:
        for c in t['calls']: yield t, c
runs={}
for p in glob.glob('study3/runs/qwen2.5-*_A*.jsonl'):
    m=p.split('qwen2.5-')[1].split('_')[0]; arm=p.split('_')[-1].split('.')[0]; runs[(m,arm)]=load(p)
mut=collections.defaultdict(lambda:[0,0])
for rs in runs.values():
    for r in rs.values():
        for t,c in calls(r):
            if c['executed']: mut[c['name']][0]+=1; mut[c['name']][1]+=bool(c.get('changed'))
ro={f for f,(n,k) in mut.items() if n>=3 and k==0}
fa=lambda c: all(g for _,_,g in c['matcher_unsourced'])
for m in ('7b','14b'):
    a0,a2=runs[(m,'A0')],runs[(m,'A2')]
    lost=[i for i in a0 if a0[i]['task_pass'] and not a2[i]['task_pass']]
    won=[i for i in a0 if not a0[i]['task_pass'] and a2[i]['task_pass']]
    print(f"\n=== {m}: A0 pass & A2 fail = {len(lost)} tasks; A0 fail & A2 pass = {len(won)}")
    for i in lost:
        r=a2[i]; bl=[c for t,c in calls(r) if not c['executed'] and c.get('blocked_msg')]
        stopped=sum(t['end_reason']=='gate_stopped' for t in r['turns'])
        kinds=[]
        for c in bl:
            kinds.append(f"{c['name']}{'(ro)' if c['name'] in ro else ''}{'[FA]' if fa(c) else '[unsrc]'}")
        print(f"  {i:22s} blocks={len(bl)} gate_stopped_turns={stopped} fail_reason={[t['fail_reason'] for t in r['turns'] if not t['pass'] and t['checked']][:1]}")
        print(f"      {' '.join(kinds[:8])}")
    # summary over lost tasks
    nb=sum(1 for i in lost for t,c in calls(a2[i]) if not c['executed'] and c.get('blocked_msg'))
    print(f" lost tasks with >=1 gate_stopped turn: {sum(any(t['end_reason']=='gate_stopped' for t in a2[i]['turns']) for i in lost)}/{len(lost)}; with a block on a read-only function: {sum(any(c['name'] in ro for t,c in calls(a2[i]) if not c['executed'] and c.get('blocked_msg')) for i in lost)}/{len(lost)}; with a registered false alarm: {sum(any(fa(c) for t,c in calls(a2[i]) if not c['executed'] and c.get('blocked_msg')) for i in lost)}/{len(lost)}")
