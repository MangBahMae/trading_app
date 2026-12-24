"""더블바텀·더블탑 기준 코드(사용자가 준 원문 그대로, 수정 금지). double_pattern.py의 결과가 이것과 똑같은지 비교하는 데만 쓴다."""
# ruff: noqa


def find_double(high, low, close, top=False):
    h, l, c = ([-x for x in low], [-x for x in high], [-x for x in close]) if top else (high, low, close)
    n, done, forming = len(c), [], {}
    for a in range(5, n):
        after = l[a+1:a+3]
        if l[a] > min(l[a-5:a]) or (after and l[a] >= min(after)):
            continue
        A, b, B, li = l[a], None, None, None
        prior = max(h[max(0, a-20):a])
        for i in range(a+1, min(n, a+76)):
            if li is None:
                if B is None or h[i] > B: b, B = i, h[i]
                H = B - A
                if l[i] < A - 0.45*H: break
                if i > b and H >= 0.05*abs(A) and c[i] <= B - 0.5*H:
                    li = min(range(b+1, i+1), key=lambda j: l[j])
            else:
                if l[i] < l[li]: li = i
                if l[li] < A - 0.45*H: break
            if li is None: continue
            ok = l[li] <= A + 0.45*H and li-a >= 4 and prior >= A + 0.5*H
            p = dict(a=a, b=b, li=li, z=i, A=abs(A), B=abs(B), L2=abs(l[li]), H=H)
            if c[i] > B:
                if ok: done.append(p)
                b, B, li = i, h[i], None
            elif ok and li < i <= li+10 and max(c[li+1:i+1]) >= l[li] + 0.5*H:
                forming.setdefault(i, []).append(p)
    done.sort(key=lambda p: (p["z"], abs(p["L2"]-p["A"])/p["H"]))
    out = []
    for p in done:
        if all(p["b"] != q["b"] for q in out): out.append(p)
    return out, {i: max(v, key=lambda p: p["H"]) for i, v in forming.items()}

def mark_small(done):
    main = []
    for p in sorted(done, key=lambda p: -p["H"]):
        p["small"] = any({p["a"], p["li"]} & {q["a"], q["li"]} or (q["a"] <= p["a"] and p["z"] <= q["li"]) for q in main)
        if not p["small"]: main.append(p)
