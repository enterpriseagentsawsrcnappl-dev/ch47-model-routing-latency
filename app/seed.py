"""Demo data: synthetic principals, and a synthetic travel test set. No real customer data."""

from __future__ import annotations

from app.store import Store

PRINCIPALS = [
    {"id": "customer-demo", "role": "customer", "name": "Synthetic customer"},
    {"id": "platform-01", "role": "platform", "name": "Synthetic platform engineer"},
    {"id": "product-01", "role": "product_owner", "name": "Synthetic product owner"},
]

# Labelled synthetic set: expected route is what the classifier should choose with the default rule.
TEST_SET = [
    {"id": "t01", "question": "What time does check-in open at the hotel?"},
    {"id": "t02", "question": "Can I bring a carry-on bag on the train?"},
    {"id": "t03", "question": "Where is the nearest airport lounge in Lisbon?"},
    {"id": "t04", "question": "Do I need a visa for a short trip to Japan?"},
    {"id": "t05", "question": "How early should I arrive for a domestic flight?"},
    {"id": "t06", "question": "Is breakfast included with the standard room rate?"},
    {"id": "t07", "question": "What is the baggage allowance on regional flights?"},
    {"id": "t08", "question": "I need to change my flight to Lisbon and also add a hotel for two nights, what are my options?"},
    {"id": "t09", "question": "My connection was cancelled; what compensation can I claim and how do I rebook the rest of my trip?"},
    {"id": "t10", "question": "Can I book a multi-city ticket and also keep my seat selection for both legs?"},
]


def seed(store: Store) -> None:
    if store.list("principal"):
        return
    for principal in PRINCIPALS:
        store.put("principal", principal)
