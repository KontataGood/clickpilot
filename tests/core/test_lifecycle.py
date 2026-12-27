from clickpilot.core.lifecycle import RunState as S


def test_exact_transition_graph() -> None:
    expected = {
        (S.VALIDATED, S.AWAITING_CONSENT),
        (S.AWAITING_CONSENT, S.RUNNING),
        (S.AWAITING_CONSENT, S.REJECTED),
        (S.RUNNING, S.COMPLETED),
        (S.RUNNING, S.STOPPING),
        (S.RUNNING, S.FAILED),
        (S.STOPPING, S.CANCELLED),
        (S.STOPPING, S.FAILED),
    }
    assert {(a, b) for a in S for b in S if a.allows(b)} == expected
    assert {s for s in S if s.terminal} == {
        S.COMPLETED,
        S.REJECTED,
        S.FAILED,
        S.CANCELLED,
    }
