"""Checks the booking tools without calling the API: python test_tools.py"""
import datetime as dt

import booking_agent as b

tomorrow = (dt.date.today() + dt.timedelta(days=1)).isoformat()
yesterday = (dt.date.today() - dt.timedelta(days=1)).isoformat()


def raises(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return True
    return False


# clinic: booking removes the slot, double-booking and past dates fail
assert "10:00" in b.get_available_slots("Dr. Rao", tomorrow)
appt = b.book_appointment("Dr. Rao", tomorrow, "10:00", "Asha", "9999999999")
assert appt["id"].startswith("APT-")
assert "10:00" not in b.get_available_slots("Dr. Rao", tomorrow)
assert raises(b.book_appointment, "Dr. Rao", tomorrow, "10:00", "Ravi", "1")
assert raises(b.get_available_slots, "Dr. Rao", yesterday)
assert raises(b.get_available_slots, "Dr. Who", tomorrow)

# flower shop: stock decrements, over-ordering fails
order = b.place_order("Orchid Pot", 2, tomorrow, "Asha", "MG Road")
assert order["total_inr"] == 2 * 1499 and b.PRODUCTS["Orchid Pot"]["stock"] == 1
assert raises(b.place_order, "Orchid Pot", 2, tomorrow, "Asha", "MG Road")

# schemas build for every tool
for biz in b.BUSINESSES.values():
    for fn, desc, *props in biz["tools"]:
        s = b.schema(fn, desc, **(props[0] if props else {}))
        assert s["input_schema"]["required"] == list(props[0] if props else {})

print("all tool checks passed")
