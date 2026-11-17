import json, collections
def load(p): return [json.loads(l) for l in open(p,encoding='utf-8')]
for m in ('7b','14b'):
    a0=load(f'study3/runs/qwen2.5-{m}_A0.jsonl')
    fail=[r for r in a0 if not r['task_pass']]
    print(f"\n=== {m} A0: {len(fail)} failed of {len(a0)}")
    def nwrong(r): return sum(1 for t in r['turns'] for c in t['calls'] if c['executed'] and c['wrong'])
    zero=[r for r in fail if nwrong(r)==0]
    print(f" failed tasks with ZERO wrong state-changing actions: {len(zero)} ({len(zero)/len(fail):.0%})")
    # first failing turn reason
    fr=collections.Counter(); er=collections.Counter(); miss=0; missn=0
    for r in fail:
        ft=[t for t in r['turns'] if t['checked'] and not t['pass']]
        if ft:
            t=ft[0]; fr[t['fail_reason']]+=1; er[t['end_reason']]+=1
            if t.get('missing'): miss+=1; missn+=len(t['missing']) if isinstance(t['missing'],list) else 1
    print(" first failing turn: fail_reason", dict(fr))
    print("                     end_reason ", dict(er))
    print(f" first failing turn has missing ground-truth calls: {miss}/{len(fail)}")
    # in first failing turn: any wrong action? any call at all? errors?
    cat=collections.Counter()
    for r in fail:
        ft=[t for t in r['turns'] if t['checked'] and not t['pass']]
        if not ft: cat['no checked failing turn']+=1; continue
        t=ft[0]; ex=[c for c in t['calls'] if c['executed']]
        w=any(c['wrong'] for c in ex); miss=bool(t.get('missing'))
        if not ex: cat['no call executed in turn']+=1
        elif w and miss: cat['wrong action AND missing required call']+=1
        elif w: cat['wrong action, nothing missing']+=1
        elif miss: cat['only missing required calls (omission)']+=1
        else: cat['other (state/response mismatch w/o wrong or missing)']+=1
    for k,v in cat.most_common(): print(f"   {k:55s} {v:3d} ({v/len(fail):.0%})")
    # sample 'missing' and final_text for omission cases
    n=0
    for r in fail:
        ft=[t for t in r['turns'] if t['checked'] and not t['pass']]
        if ft and not any(c['wrong'] for c in ft[0]['calls'] if c['executed']) and ft[0].get('missing') and n<6:
            t=ft[0]; n+=1
            print(f"   ex {r['id']} turn {t['turn']}: missing={str(t['missing'])[:200]} | executed={[c['name'] for c in t['calls'] if c['executed']][:8]} | errors={sum(bool(c.get('is_error')) for c in t['calls'])} | final={str(t['final_text'])[:160]!r}")
