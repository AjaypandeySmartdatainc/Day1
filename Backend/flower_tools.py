"""
flower_tools.py  🌸
-------------------
Tools for the FLOWER industry.

What is a "tool"?
  A tool is a normal Python function that the AI agent is ALLOWED to call.
  The @tool decorator turns the function into something the LLM can use.
  The docstring (text inside triple quotes) is VERY important:
  the LLM reads it to decide WHEN to use the tool and WHAT to pass.

We don't have a real flower-shop API, so we use simple Python
dictionaries as a fake database and log every action.
"""

from langchain_core.tools import tool

from action_logger import log_action

# ---------------- Fake database ----------------
# flower name -> how many pieces are in the shop
FLOWER_STOCK = {
    "rose": 120,
    "lily": 40,
    "tulip": 0,
    "sunflower": 25,
    "orchid": 10,
    "marigold": 300,
}

# flower name -> price of one piece (in ₹)
FLOWER_PRICE = {
    "rose": 20,
    "lily": 35,
    "tulip": 50,
    "sunflower": 30,
    "orchid": 150,
    "marigold": 5,
}

# all orders placed while the server is running: order_id -> order details
ORDERS = {}


# ---------------- Tools ----------------
@tool
def check_flower_stock(flower_name: str) -> str:
    """Check how many pieces of a flower are in stock and its price.
    flower_name must be singular and lowercase, for example: rose, lily, tulip."""
    name = flower_name.lower().strip()

    if name not in FLOWER_STOCK:
        return f"We don't sell '{flower_name}'. Available flowers: {', '.join(FLOWER_STOCK)}."

    details = {"flower": name, "in_stock": FLOWER_STOCK[name], "price_per_piece": FLOWER_PRICE[name]}
    log_action("flower", "CHECK_STOCK", details)

    return f"{name}: {FLOWER_STOCK[name]} pieces in stock, ₹{FLOWER_PRICE[name]} per piece."


@tool
def place_flower_order(customer_name: str, flower_name: str, quantity: int, delivery_address: str) -> str:
    """Place a new flower order for a customer.
    flower_name must be singular and lowercase, for example: rose, lily."""
    name = flower_name.lower().strip()

    if name not in FLOWER_STOCK:
        return f"We don't sell '{flower_name}'. Available flowers: {', '.join(FLOWER_STOCK)}."
    if quantity <= 0:
        return "Quantity must be at least 1."
    if FLOWER_STOCK[name] < quantity:
        return f"Sorry, only {FLOWER_STOCK[name]} {name}(s) are in stock."

    order_id = f"FLW-{1001 + len(ORDERS)}"
    order = {
        "order_id": order_id,
        "customer_name": customer_name,
        "flower": name,
        "quantity": quantity,
        "total_price": quantity * FLOWER_PRICE[name],
        "delivery_address": delivery_address,
        "status": "CONFIRMED",
    }

    ORDERS[order_id] = order          # save the order
    FLOWER_STOCK[name] -= quantity    # reduce the stock
    log_action("flower", "PLACE_ORDER", order)

    return f"Order placed! Order ID: {order_id}, total ₹{order['total_price']}, status CONFIRMED."


@tool
def track_flower_order(order_id: str) -> str:
    """Get the details and current status of a flower order using its order ID (like FLW-1001)."""
    order = ORDERS.get(order_id.upper().strip())

    if order is None:
        return f"No flower order found with ID {order_id}."

    log_action("flower", "TRACK_ORDER", order)
    return f"Order details: {order}"


@tool
def cancel_flower_order(order_id: str) -> str:
    """Cancel a flower order using its order ID (like FLW-1001)."""
    order = ORDERS.get(order_id.upper().strip())

    if order is None:
        return f"No flower order found with ID {order_id}."
    if order["status"] == "CANCELLED":
        return f"Order {order['order_id']} is already cancelled."

    order["status"] = "CANCELLED"
    FLOWER_STOCK[order["flower"]] += order["quantity"]   # put flowers back in stock
    log_action("flower", "CANCEL_ORDER", order)

    return f"Order {order['order_id']} has been cancelled."


# The flower agent gets ONLY these tools
flower_tools = [check_flower_stock, place_flower_order, track_flower_order, cancel_flower_order]
