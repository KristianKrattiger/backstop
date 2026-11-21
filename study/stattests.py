"""Small exact tests and intervals shared by study/analyze.py, study/power.py and scripts/smoke_followup.py.

Moved from scripts/smoke_followup.py (commit 3a449f0) unchanged: wilson, binom_sf, mcnemar_one_sided,
fisher_one_sided. Added: wilson_upper and wilson_lower, one-sided bounds (z = 1.6449).
wilson_upper is copied from backstop study/analyze.py (commit b7de6a6, `wilson_upper`), unchanged except the default z
is passed explicitly as Z below (backstop's Z is the same constant, 1.6449).
"""
import math

Z = 1.6449   # one-sided 95% (backstop study/analyze.py `Z`)


def wilson(k, n, z=1.959964):
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (c - h, c + h)


def wilson_upper(x, n, z=Z):
    p = x / n
    return (p + z * z / (2 * n) + z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / (1 + z * z / n)


def wilson_lower(x, n, z=Z):
    """One-sided 95% Wilson lower bound (the mirror of wilson_upper); nan for n = 0."""
    if n == 0:
        return float("nan")
    p = x / n
    return (p + z * z / (2 * n) - z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / (1 + z * z / n)


def binom_sf(k, n, p=0.5):
    """P(X >= k), X ~ Bin(n, p)."""
    return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k, n + 1))


def mcnemar_one_sided(b, c):
    """Exact one-sided McNemar p for b > c (b = treatment pass & reference fail)."""
    n = b + c
    return 1.0 if n == 0 else binom_sf(b, n)


def fisher_one_sided(k1, n1, k2, n2):
    """P(X >= k1) under the hypergeometric with margins fixed; tests rate1 > rate2."""
    K, N = k1 + k2, n1 + n2
    tot = math.comb(N, n1)
    return sum(math.comb(K, x) * math.comb(N - K, n1 - x) for x in range(k1, min(K, n1) + 1)) / tot
