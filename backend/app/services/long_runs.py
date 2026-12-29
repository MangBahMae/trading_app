"""
롱 진행선 (docs/signal-redesign-spec.md 2-7c). 일봉 차트 표시 전용이라 신호, 개수, 위험 단계에 영향이 없다.

롱 신호에 사서 숏 신호마다 1/3씩 판다고 볼 때, 어디서 시작해 어디까지 진행 중이었는지를 구한다.
  시작: 진행 중인 것이 없고 롱 개수가 숏 개수보다 많은 날
  팔기: 다음 날부터, 숏 개수가 롱 개수보다 많은 날마다 한 번
  끝: SELL_PARTS번째로 판 날(done), 또는 종가가 시작한 날 종가보다 STOP_LOSS 이상 낮은 날(stopped). 같은 날이면 손절이 먼저다.

선/존은 그은(마지막으로 고친) 날의 캔들부터만 쓴다. 나중에 그은 선/존이 지난 진행선을 바꾸지 않게 하기 위해서다. 선/존은 위험 단계로
다른 신호의 개수도 바꾸므로, 그날까지 있던 선/존만으로 개수를 다시 센다. 그날 마감까지의 값만 쓴다(미래 참조 없음).
"""
from collections.abc import Callable

SELL_PARTS = 3      # 이만큼 나눠 판다
STOP_LOSS = 0.08    # 시작한 날 종가보다 이만큼 이상 낮게 마감하면 끝낸다


def find_long_runs(close: list[float], longs: list[int], shorts: list[int]) -> list[dict]:
    """longs/shorts: 날마다 개수에 센 롱/숏 수. 반환: [{start, sells, end, status}] (행 번호, 시간순)"""
    runs, run = [], None
    for i in range(len(close)):
        if run is None:
            if longs[i] > shorts[i]:
                run = {"start": i, "sells": [], "end": i, "status": "open"}
                runs.append(run)
            continue
        run["end"] = i
        if close[i] <= close[run["start"]] * (1 - STOP_LOSS):   # 손절이 먼저. 이날은 파는 날로 세지 않는다
            run["status"], run = "stopped", None
        elif shorts[i] > longs[i]:
            run["sells"].append(i)
            if len(run["sells"]) == SELL_PARTS:
                run["status"], run = "done", None
    return runs   # 끝난 날에는 다시 시작하지 않는다(다음 날부터)


def counts_as_drawn(
    dates: list[str], lines: list[dict], count: Callable[[list[dict]], tuple[list[int], list[int]]],
) -> tuple[list[int], list[int]]:
    """날마다 그날까지 그어 둔 선/존만으로 센 (롱 수, 숏 수). count(lines): 그 선/존만 있을 때 패널 개수와 똑같이 센 값"""
    drawn_on = [line["created_at"][:10] for line in lines]   # UTC 날짜
    longs, shorts, cache = [], [], {}
    for i, date in enumerate(dates):
        usable = tuple(k for k, day in enumerate(drawn_on) if day <= date)
        if usable not in cache:
            cache[usable] = count([lines[k] for k in usable])
        longs.append(cache[usable][0][i])
        shorts.append(cache[usable][1][i])
    return longs, shorts


def to_response(runs: list[dict], dates: list[str]) -> list[dict]:
    """행 번호를 날짜로 바꾼 응답"""
    return [
        {"start": dates[run["start"]], "sells": [dates[i] for i in run["sells"]], "end": dates[run["end"]], "status": run["status"]}
        for run in runs
    ]
