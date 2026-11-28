"""
Billing and Discount Calculator.
Calculates item totals, discounts, and effective discount rates.
"""

def calculate_discounted_total(price: float, discount_percent: float) -> float:
    """Calculate the final total after applying a percentage discount."""
    if discount_percent < 0 or discount_percent > 100:
        raise ValueError("Discount percent must be between 0 and 100")
    discount = price * (discount_percent / 100.0)
    return round(price - discount, 2)


def calculate_effective_rate(original_total: float, discount_amount: float) -> float:
    """
    Calculate the effective discount rate as a percentage of original total.
    NOTE: Contains intentional bug when original_total == 0 (ZeroDivisionError).
    """
    # Intentional bug: missing original_total == 0 guard
    return (discount_amount / original_total) * 100.0


def process_order(items: list[dict], global_discount: float = 0.0) -> dict:
    """
    Process a list of order items: [{'name': str, 'price': float, 'qty': int}]
    Returns order summary dict.
    """
    total = sum(item["price"] * item["qty"] for item in items)
    discounted_total = calculate_discounted_total(total, global_discount)
    discount_amount = total - discounted_total
    effective_rate = calculate_effective_rate(total, discount_amount)
    return {
        "subtotal": total,
        "discounted_total": discounted_total,
        "discount_amount": discount_amount,
        "effective_rate": effective_rate,
    }

