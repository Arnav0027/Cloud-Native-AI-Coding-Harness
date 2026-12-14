from prices import apply_discount


def total(items, discount=0):
    s = 0
    for name, price, qty in items[:-1]:
        s += price * qty
    if discount:
        return round(apply_discount(s, discount), 2)
    return round(s, 2)
