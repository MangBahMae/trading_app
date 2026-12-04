"""조건 비교군 대비 방향 적중률 차이의 탐색적 블록 재표집(v1).

같은 방향·기간의 확정 결과만 입력한다. 신호와 무신호를 같은 달력 블록으로
재표집하여 양쪽 표본 변동을 함께 반영한다. 원래 표본에서 비교군이 있는
층에 한정하며, 재표집에서 신호가 있는 층의 비교군이 사라지면 그 반복은
폐기한다. 이는 인과 추론이나 독립 표본 외 성능 검정이 아니다.
"""
from collections import Counter
from dataclasses import dataclass
from datetime import date
from random import Random
from statistics import quantiles

VERSION = "matched-gap-block-v1"
BLOCK_LENGTHS = (15, 30, 60)
REPEATS = 2000
SEED = 20261205
MIN_INFORMATIVE_BLOCKS = 5
MIN_VALID_FRACTION = 0.90


@dataclass(frozen=True)
class MatchedDay:
    day: date
    trend: str
    volatility: str
    signal: bool
    hit: bool

    @property
    def stratum(self):
        return self.trend, self.volatility


def _counts(rows):
    return Counter((r.stratum, r.signal, r.hit) for r in rows)


def _estimate(counts, strata):
    n = hits = controls = 0
    expected = 0.0
    for key in sorted(strata):
        a = counts[key, True, True]
        b = counts[key, True, False]
        c = counts[key, False, True]
        d = counts[key, False, False]
        if not a + b:
            continue
        if not c + d:
            return None
        n += a + b
        hits += a
        controls += c + d
        expected += (a + b) * c / (c + d)
    if not n:
        return None
    return dict(signal_n=n, control_n=controls, signal_hit_pct=100 * hits / n,
                control_hit_pct=100 * expected / n, gap_pp=100 * (hits - expected) / n)


def matched_gap(rows, first_day: date, last_day: date, *, block_lengths=BLOCK_LENGTHS,
                repeats=REPEATS, seed=SEED):
    """한 방향·기간의 관찰을 입력한다. 날짜는 신호/비교 기준봉의 UTC 날짜다.

    last_day는 해당 고정 데이터의 마지막 날짜(미확정 결과는 입력에서 제외).
    같은 날짜를 여러 사건으로 중복 입력하지 않는다. 기본 30일 외 15/60일
    결과를 함께 출력하며 블록 크기를 보고 좋은 결과만 고르지 않는다.
    """
    rows = tuple(rows)
    block_lengths = tuple(block_lengths)
    if first_day > last_day or type(repeats) is not int or repeats < 40:
        raise ValueError("기간 또는 반복 수 오류")
    if (not block_lengths or len(set(block_lengths)) != len(block_lengths)
            or any(type(b) is not int or b < 1 for b in block_lengths)):
        raise ValueError("블록 길이 오류")
    if len({r.day for r in rows}) != len(rows):
        raise ValueError("방향·기간별 중복 날짜")
    if any(not first_day <= r.day <= last_day or type(r.signal) is not bool
           or type(r.hit) is not bool for r in rows):
        raise ValueError("날짜 또는 확정 결과 오류")
    known = [r for r in rows if r.trend != "unknown" and r.volatility != "unknown"]
    strata = {r.stratum for r in known if r.signal} & {r.stratum for r in known if not r.signal}
    supported = [r for r in known if r.stratum in strata]
    estimate = _estimate(_counts(supported), strata)
    result = dict(version=VERSION, first_day=first_day.isoformat(), last_day=last_day.isoformat(),
                  total_signal_n=sum(r.signal for r in rows), total_control_n=sum(not r.signal for r in rows),
                  supported_strata=[list(k) for k in sorted(strata)], estimate=estimate,
                  unsupported_signal_n=sum(r.signal for r in rows) - (estimate["signal_n"] if estimate else 0),
                  intervals=[])
    for length in block_lengths:
        # 원래 달력의 마지막 짧은 블록과 빈 블록도 보존한다.
        n_blocks = (last_day - first_day).days // length + 1
        blocks = [Counter() for _ in range(n_blocks)]
        for row in supported:
            index = (row.day - first_day).days // length
            blocks[index][row.stratum, row.signal, row.hit] += 1
        signal_blocks = sum(any(k[1] and v for k, v in block.items()) for block in blocks)
        control_blocks = sum(any(not k[1] and v for k, v in block.items()) for block in blocks)
        entry = dict(block_days=length, blocks=n_blocks, signal_blocks=signal_blocks,
                     control_blocks=control_blocks, requested_repeats=repeats, valid_repeats=0,
                     ci95_gap_pp=None, status="insufficient_blocks")
        if estimate is not None and min(signal_blocks, control_blocks) >= MIN_INFORMATIVE_BLOCKS:
            rng = Random(seed)
            gaps = []
            for _ in range(repeats):
                counts = Counter()
                for i in rng.choices(range(n_blocks), k=n_blocks):
                    counts.update(blocks[i])
                sampled = _estimate(counts, strata)
                if sampled is not None:
                    gaps.append(sampled["gap_pp"])
            entry["valid_repeats"] = len(gaps)
            entry["status"] = "insufficient_valid_repeats"
            if len(gaps) >= repeats * MIN_VALID_FRACTION:
                cuts = quantiles(gaps, n=40, method="inclusive")
                entry.update(ci95_gap_pp=[cuts[0], cuts[-1]], status="exploratory")
        if estimate is None:
            entry["status"] = "no_matched_strata"
        result["intervals"].append(entry)
    return result
