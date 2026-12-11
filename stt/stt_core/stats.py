"""수치 정리용 코드"""

import math


def percentile(values, q: float) -> float:
    """q(0~1) 분위수. 가장 가까운 순위(nearest-rank) 방식이라 값 목록 안의 실제 값을 돌려준다.

    예) percentile([1, 2, 3, 4, 5], 0.5) == 3,  percentile(range(1, 21), 0.95) == 19
    """
    s = sorted(values)
    if not s:
        raise ValueError("빈 목록의 분위수는 구할 수 없습니다")
    return s[max(0, min(len(s) - 1, int(math.ceil(q * len(s))) - 1))]
