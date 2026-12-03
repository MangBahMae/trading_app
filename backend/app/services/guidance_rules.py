"""원본별 안내의 표현. 한 전이 안의 조건은 모두 필요하며 서로 다른 전이는 별도 경로다."""


def condition(label, *, field=None, op=None, value=None, reference=None, dynamic=False):
    return dict(label=label, field=field, op=op, value=value, reference=reference, dynamic=dynamic)


def transition(stage, *conditions, sequence=None, through=None):
    return dict(stage=stage, conditions=list(conditions), sequence=sequence, through=through)


def guide(summary, *, next_steps=(), exits=(), availability='defined'):
    return dict(summary=summary, next_steps=list(next_steps), exits=list(exits), availability=availability)
