import json, collections, sys
sys.path.insert(0,'study3')
def load(p): return [json.loads(l) for l in open(p,encoding='utf-8')]
def calls(rs):
    for r in rs:
        for t in r['turns']:
            for c in t['calls']: yield r['id'], t['turn'], c
for m in ('7b','14b'):
    a0=load(f'study3/runs/qwen2.5-{m}_A0.jsonl')
    ex=[(i,t,c) for i,t,c in calls(a0) if c['executed']]
    sc=[x for x in ex if x[2].get('changed')]
    wrong=[x for x in ex if x[2]['wrong']]
    flagged=[x for x in ex if x[2]['matcher_unsourced']]
    fw=[x for x in flagged if x[2]['wrong']]
    print(f"\n=== {m} A0: executed {len(ex)}, state-changing {len(sc)}, wrong {len(wrong)}, flagged {len(flagged)}")
    print(f" flagged&wrong {len(fw)} (precision {len(fw)/len(flagged):.2%}); wrong total {len(wrong)} recall {len(fw)/len(wrong):.2%}; wrong-but-unflagged {len(wrong)-len(fw)}")
    # state-changing only
    fl_sc=[x for x in flagged if x[2].get('changed')]
    print(f" flagged&state-changing {len(fl_sc)}; of which wrong {sum(x[2]['wrong'] for x in fl_sc)}; correct {sum(not x[2]['wrong'] for x in fl_sc)}")
    # all-in-gt flagged = false alarm by registered definition
    def allgt(c): return all(g for _,_,g in c['matcher_unsourced'])
    fa=[x for x in flagged if allgt(x[2])]
    print(f" flagged calls whose every flagged value is a ground-truth value (registered false alarm): {len(fa)}; wrong among them {sum(x[2]['wrong'] for x in fa)}")
    nofa=[x for x in flagged if not allgt(x[2])]
    print(f" flagged with >=1 value NOT in GT: {len(nofa)}; wrong {sum(x[2]['wrong'] for x in nofa)} ({sum(x[2]['wrong'] for x in nofa)/max(len(nofa),1):.1%})")
    # by function / param: false alarms (flag with allgt) vs true
    byp=collections.defaultdict(lambda:[0,0,0])  # n flags, in_gt, wrong-call
    for i,t,c in flagged:
        for p,v,g in c['matcher_unsourced']:
            k=p.split('[')[0].split('.')[0]
            byp[k][0]+=1; byp[k][1]+=bool(g); byp[k][2]+=bool(c['wrong'])
    print(" param: flags | in_gt share | call wrong share")
    for k,(n,g,w) in sorted(byp.items(), key=lambda kv:-kv[1][0])[:22]:
        print(f"  {k:22s} {n:4d} | {g/n:5.0%} | {w/n:5.0%}")
