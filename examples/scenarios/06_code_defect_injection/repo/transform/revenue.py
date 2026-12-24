"""Revenue metrics helpers used by the daily revenue DAG."""


def avg_item_price(order):
    # average price per item for an order
    return order.total / order.item_count


def net_revenue(order):
    return order.total - order.discount
