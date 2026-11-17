import json, re, collections
IDLIKE=re.compile(r"(_id$|^id$|secret|token|password|passport|card_number|api_key|first_name|last_name|username|access_code)",re.I)
def load(p): return [json.loads(l) for l in open(p,encoding='utf-8')]
def calls(r):
    for t in r['turns']:
        for c in t['calls']: yield c
tot=collections.Counter()
for m in ('7b','14b'):
    a0=load(f'study3/runs/qwen2.5-{m}_A0.jsonl')
    ex=[c for r in a0 for c in calls(r) if c['executed']]
    wrong=[c for c in ex if c['wrong']]
    def idflag(c): return any(IDLIKE.search(p.split('[')[0].split('.')[0]) for p,_,_ in c['matcher_unsourced'])
    sel=[c for c in ex if c['matcher_unsourced'] and c.get('changed') and idflag(c)]
    selro=[c for c in ex if c['matcher_unsourced'] and not c.get('changed') and idflag(c)]
    print(f"{m}: id/credential-type flagged STATE-CHANGING calls {len(sel)}: wrong {sum(c['wrong'] for c in sel)} ({sum(c['wrong'] for c in sel)/max(len(sel),1):.0%}); share of all {len(wrong)} wrong actions {sum(c['wrong'] for c in sel)/len(wrong):.0%};  flagged non-state-changing id-type calls (invisible to the metric): {len(selro)}")
    byf=collections.Counter(c['name'] for c in sel if c['wrong'])
    print("   wrong by function:", dict(byf))
    byr=collections.Counter(c['name'] for c in selro)
    print("   non-state-changing id-type flags by function:", dict(byr))
