from tim_advice_core import reorder_after_later


def test_later_moves_one_slot_only():
    order = ["A", "B", "C", "D"]
    assert reorder_after_later(order, "A") == ["B", "A", "C", "D"]
    assert reorder_after_later(reorder_after_later(order, "A"), "A") == ["B", "C", "A", "D"]


def test_later_preserves_other_relative_order_and_end():
    order = ["A", "B", "C", "D"]
    assert reorder_after_later(order, "C") == ["A", "B", "D", "C"]
    assert reorder_after_later(order, "D") == order
    assert reorder_after_later(order, "missing") == order
