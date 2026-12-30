# Store the delivery date on the order

The deadline only needs the day an order was delivered, so `Order` now keeps a date instead of a full
time. That saves a conversion each time a request comes in.
