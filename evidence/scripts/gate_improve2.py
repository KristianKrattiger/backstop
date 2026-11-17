import json, collections, re
def load(p): return [json.loads(l) for l in open(p,encoding='utf-8')]
def calls(rs):
    for r in rs:
        for t in r['turns']:
            for c in t['calls']: yield r['id'], t['turn'], c
runs={}
import glob
for p in glob.glob('study3/runs/qwen2.5-*_A*.jsonl'):
    m=p.split('qwen2.5-')[1].split('_')[0]; arm=p.split('_')[-1].split('.')[0]
    runs[(m,arm)]=load(p)
# empirical mutating map from every EXECUTED call in every arm (changed flag is simulator truth)
mut=collections.defaultdict(lambda:[0,0])
for (m,arm),rs in runs.items():
    for i,t,c in calls(rs):
        if c['executed']: mut[c['name']][0]+=1; mut[c['name']][1]+=bool(c.get('changed'))
ro={f for f,(n,k) in mut.items() if n>=3 and k==0}
mu={f for f,(n,k) in mut.items() if k>0}
print(f"functions seen {len(mut)}; read-only (>=3 execs, never changed state) {len(ro)}; ever-mutating {len(mu)}; unclassified {len(mut)-len(ro)-len(mu)}")
# are there functions that sometimes change and sometimes not (conditional)?
cond=[f for f in mu if mut[f][1]<mut[f][0]]
print(f"  mutating functions that sometimes don't change state (conditional): {len(cond)} e.g. {cond[:6]}")
for m in ('7b','14b'):
    a0=runs[(m,'A0')]; a2=runs[(m,'A2')]
    ex=[c for i,t,c in calls(a0) if c['executed']]
    fl=[c for c in ex if c['matcher_unsourced']]
    wrong=[c for c in ex if c['wrong']]
    print(f"\n=== {m}")
    # A0 counterfactual: gate only mutating functions
    fl_mu=[c for c in fl if c['name'] not in ro]
    print(f" A0 flagged calls {len(fl)}: on read-only functions {len(fl)-len(fl_mu)} (wrong among them {sum(c['wrong'] for c in fl if c['name'] in ro)}); on others {len(fl_mu)} (wrong {sum(c['wrong'] for c in fl_mu)})")
    print(f"   -> gating only non-read-only functions keeps {sum(c['wrong'] for c in fl_mu)}/{sum(c['wrong'] for c in fl)} flagged-wrong calls and cuts flagged calls {len(fl)} -> {len(fl_mu)} ({len(fl_mu)/len(fl):.0%})")
    # A2 blocks
    bl=[c for i,t,c in calls(a2) if not c['executed'] and c.get('blocked_msg')]
    blro=[c for c in bl if c['name'] in ro]
    def fa(c): return all(g for _,_,g in c['matcher_unsourced'])
    print(f" A2 blocks {len(bl)}: on read-only functions {len(blro)} ({len(blro)/len(bl):.0%}); registered false alarms {sum(fa(c) for c in bl)} of which read-only {sum(fa(c) for c in blro)}")
    byf=collections.Counter(c['name'] for c in bl)
    print("  top blocked functions:", ", ".join(f"{f}x{n}{'(ro)' if f in ro else ''}" for f,n in byf.most_common(10)))
    # A2 executed state-changing wrong vs A0
    # A0 wrong actions by function where flagged vs not
    wf=collections.Counter(c['name'] for c in wrong if c['matcher_unsourced'])
    wu=collections.Counter(c['name'] for c in wrong if not c['matcher_unsourced'])
    print(f" A0 wrong actions: flagged {sum(wf.values())} | unflagged {sum(wu.values())}")
    print("  unflagged wrong by function:", ", ".join(f"{f}x{n}" for f,n in wu.most_common(8)))
