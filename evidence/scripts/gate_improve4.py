import json, collections, glob
def load(p): return [json.loads(l) for l in open(p,encoding='utf-8')]
def calls(r):
    for t in r['turns']:
        for c in t['calls']: yield c
runs={}
for p in glob.glob('study3/runs/qwen2.5-*_A*.jsonl'):
    m=p.split('qwen2.5-')[1].split('_')[0]; arm=p.split('_')[-1].split('.')[0]; runs[(m,arm)]=load(p)
mut=collections.defaultdict(lambda:[0,0,0])
for rs in runs.values():
    for r in rs:
        for c in calls(r):
            if c['executed']: mut[c['name']][0]+=1; mut[c['name']][1]+=bool(c.get('changed')); mut[c['name']][2]+=bool(c.get('is_error'))
ro=sorted(f for f,(n,k,e) in mut.items() if n>=3 and k==0)
sus=[f for f in ro if any(w in f.lower() for w in ('login','auth','verify','token','cred','pass'))]
print("read-only-by-observation functions that look auth-like:", sus)
for f in sus: print(f"   {f}: executions {mut[f][0]}, errors {mut[f][2]}, ever changed state {mut[f][1]}")
print("\nFlagged STATE-CHANGING calls in A0 (7b+14b): per param -> n flags | calls where every flagged value in GT | call wrong")
agg=collections.defaultdict(lambda:[0,0,0])
tot=[0,0,0]
for m in ('7b','14b'):
    for r in runs[(m,'A0')]:
        for c in calls(r):
            if c['executed'] and c.get('changed') and c['matcher_unsourced']:
                allgt=all(g for _,_,g in c['matcher_unsourced'])
                tot[0]+=1; tot[1]+=allgt; tot[2]+=bool(c['wrong'])
                for p,v,g in c['matcher_unsourced']:
                    agg[(c['name'],p.split('[')[0].split('.')[0])][0]+=1
                    agg[(c['name'],p.split('[')[0].split('.')[0])][1]+=bool(g)
                    agg[(c['name'],p.split('[')[0].split('.')[0])][2]+=bool(c['wrong'])
print(f" calls {tot[0]}: all-flagged-values-in-GT {tot[1]} (wrong {0}) ; wrong {tot[2]}")
for k,(n,g,w) in sorted(agg.items(), key=lambda kv:-kv[1][0])[:16]:
    print(f"  {k[0]:20s}.{k[1]:16s} {n:3d} | in GT {g:3d} ({g/n:4.0%}) | call wrong {w:3d} ({w/n:4.0%})")
# sample of values for in-GT flagged on mutating calls
print("\nexamples of in-GT flagged values on state-changing calls:")
seen=0
for r in runs[('14b','A0')]:
    for c in calls(r):
        if c['executed'] and c.get('changed') and c['matcher_unsourced'] and all(g for _,_,g in c['matcher_unsourced']) and seen<10:
            print("  ",c['name'],[(p,v) for p,v,_ in c['matcher_unsourced']]); seen+=1
