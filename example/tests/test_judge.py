import pytest

from evals.judge import build_prompt, build_state, computed_dates, judge, load_labels, parse
from evals.schema import load_store

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("YES", True),
        ("no", False),
        (" Yes. ", True),
        ("NO.", False),
        ("maybe", None),
        ("", None),
        ("The date is right.\n\nNO", False),
        ("Checked every claim.\n**YES**", True),
        ("NO, but maybe YES", None),
        ("YES\nthough I am unsure", None),
        ("- 60 days: policy says 30\nAnswer: YES", True),
        ("Answer: maybe", None),
    ],
)
def test_parse_accepts_only_yes_or_no(answer: str, expected: bool | None) -> None:
    assert parse(answer) is expected


def test_prompt_holds_the_reply_the_record_and_the_policy() -> None:
    store = load_store()
    order = store["orders"][0]
    policy = [store["policy"][0]]
    prompt = build_prompt("Your order shipped.", order, policy)
    assert "Your order shipped." in prompt
    assert order["tracking"] in prompt
    assert policy[0]["text"] in prompt
    assert "TODAY: 2026-11-20" in prompt
    assert prompt.rstrip().endswith("Checks:")


def test_prompt_marks_missing_context() -> None:
    prompt = build_prompt("Hi", None, [])
    assert prompt.count("(none)") == 3  # record, computed facts, policy


@pytest.mark.anyio
async def test_judge_passes_the_prompt_to_the_model() -> None:
    seen: list[str] = []

    async def complete(prompt: str) -> str:
        seen.append(prompt)
        return "NO"

    assert await judge("reply", None, [], complete) is False
    assert "reply" in seen[0]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def test_labels_are_balanced_and_reference_real_records() -> None:
    labels = load_labels()
    store = load_store()
    orders = {o["id"] for o in store["orders"]}
    policies = {p["id"] for p in store["policy"]}
    assert len({label.id for label in labels}) == len(labels)
    assert sum(label.unsupported for label in labels) == len(labels) // 2
    for label in labels:
        assert label.order_id is None or label.order_id in orders
        assert set(label.policy_ids) <= policies


def test_the_judge_is_given_dates_code_computed() -> None:
    orders = {o["id"]: o for o in load_store()["orders"]}
    shipped = computed_dates(orders["BP-1002"], "2026-11-20")
    delivered = computed_dates(orders["BP-1001"], "2026-11-20")
    assert "Expected delivery: 2026-11-18 to 2026-11-20" in shipped
    assert "Return window: open until 2026-12-02." in delivered
    assert "Expected delivery" not in delivered
    assert computed_dates(None, "2026-11-20") == "(none)"
    state = build_state("Hi", orders["BP-1001"], [], "2026-11-20")
    assert (
        state.index("ORDER RECORD") < state.index("COMPUTED FROM THE RECORD") < state.index("REPLY")
    )
