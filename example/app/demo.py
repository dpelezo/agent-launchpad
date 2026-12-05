"""The public demo page: one HTML file and the sample customers it offers.

A lean stand-in for the full console (#7, Milestone 2): no build step, no keys in the
browser. The page calls `/chat` on the same origin, so every guard still applies.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel

PAGE = Path(__file__).parent / "static" / "index.html"


class SampleCustomer(BaseModel):
    email: str
    order_id: str
    try_asking: str


# Fictional customers from data/store.json, each with a question that shows one behaviour.
SAMPLES = (
    SampleCustomer(
        email="ben.okafor@example.com",
        order_id="BP-1002",
        try_asking="Where is my order BP-1002?",
    ),
    SampleCustomer(
        email="lena.fischer@example.com",
        order_id="BP-1027",
        try_asking="Can I send back the socks from BP-1027?",
    ),
    SampleCustomer(
        email="maya.chen@example.com",
        order_id="BP-1029",
        try_asking="Please cancel BP-1029.",
    ),
    SampleCustomer(
        email="rosa.lindgren@example.com",
        order_id="BP-1016",
        try_asking="Has my refund for BP-1016 come through?",
    ),
)


def page() -> str:
    return PAGE.read_text(encoding="utf-8")
