"""둘 이상의 독립 원본 후보가 한 날짜에 살아 있는 통합 요약용 합성 데이터."""
from test_chart_structure import bars
from triple_examples import horizontal


def opposite_candidates():
    # 110 하향 이탈 뒤 100을 회복한다. 마지막 봉은 100 위에서 지지되면서
    # 110을 아래에서 재시험하고 전일 종가 106보다 낮게 마감한다.
    frame = bars([(112, 114, 111, 112), (112, 113, 104, 105), (105, 106, 98, 99),
                  (99, 107, 98, 106), (106, 110.5, 99.9, 104)])
    return frame, [horizontal(100.), dict(horizontal(110.), key='manual:8:v1', support_id='manual:8')]
