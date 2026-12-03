from registry import FUNCTIONS

# sample order:
#   {
#       "type": "tool_use"
#       "id": "t1",
#       "name": "open_app"
#       "input": {
#               "app": "Spotify"
#           }
#   }

# The water should 
# 1. Read the tool name from the order. 
# 2. Look up the function in FUNCTIONS. 
# 3. Call it with the order's input. 
# 4. Return the results tring
def dispatch(order: dict) -> str:
    name = order.get("name")
    inputs = order.get("input", {})

    if name not in FUNCTIONS:
        availabile_functions = ", ".join(sorted(FUNCTIONS))
        return f"Error: tool name {name} does not exist. Available tools are: {availabile_functions}"
    if order["type"] != "tool_use":
        return "This function is for using tools. Not anything else."

    try:
        return FUNCTIONS[name](**inputs)
    # 2. Wrong/missing input names: Python's message already says what's wrong.
    except TypeError as e:
        return f"Error: wrong inputs for {name}: {e}"
    # 3. Safety net: nothing gets past the waiter.
    except Exception as e:
        return f"Error: {name} crashed: {type(e).__name__}: {e}"

if __name__ == "__main__":
    tests = [
        {"type": "tool_use", "id": "t1", "name": "list_open_apps", "input": {}},
        {"type": "tool_use", "id": "t2", "name": "open_ap", "input": {"app": "Spotify"}},
        {"type": "tool_use", "id": "t3", "name": "open_app", "input": {"application": "Spotify"}},
        {"type": "tool_use", "id": "t4", "name": "speak", "input": {"speech": "Hello from Tao"}},
    ]
    for order in tests:
        print(f"{order['name']} → {dispatch(order)}\n")