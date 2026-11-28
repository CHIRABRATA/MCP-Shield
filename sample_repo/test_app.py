import pytest
from app import calculate_discounted_total, calculate_effective_rate, process_order


def test_standard_order():
    """Test normal order with discount applied."""
    items = [{"name": "Widget", "price": 50.0, "qty": 2}]
    result = process_order(items, global_discount=10.0)
    assert result["subtotal"] == 100.0
    assert result["discounted_total"] == 90.0
    assert result["discount_amount"] == 10.0
    assert result["effective_rate"] == 10.0


def test_zero_discount_order():
    """Test order with zero discount."""
    items = [{"name": "Gadget", "price": 25.0, "qty": 4}]
    result = process_order(items, global_discount=0.0)
    assert result["subtotal"] == 100.0
    assert result["discounted_total"] == 100.0
    assert result["discount_amount"] == 0.0
    assert result["effective_rate"] == 0.0


def test_empty_order_zero_total():
    """
    Test empty order where total == 0.
    Fails with ZeroDivisionError due to intentional bug in calculate_effective_rate.
    """
    result = process_order([], global_discount=0.0)
    assert result["subtotal"] == 0.0
    assert result["effective_rate"] == 0.0

