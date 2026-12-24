"""Revenue metrics helpers used by the daily revenue DAG."""


def avg_item_price(order):
    # average price per item for an order
    return order.total / order.item_count if order.item_count else 0.0


def net_revenue(order):
    return order.total - order.discount
