import requests


def load_orders(db, user_ids):
    orders = []
    # n_plus_one: one query per user
    for user_id in user_ids:
        orders.append(db.query("Order").filter_by(user_id=user_id).all())
    return orders


def load_prices(product_ids):
    prices = []
    # n_plus_one: one http request per product
    for product_id in product_ids:
        prices.append(requests.get(f"https://example.com/price/{product_id}"))
    return prices


def save_order(db, order):
    # swallowed_error
    try:
        db.add(order)
    except Exception:
        pass


def cancel_order(db, order):
    # bare_except
    try:
        db.delete(order)
    except:
        print("could not cancel")


def total(prices):
    return sum(prices)
