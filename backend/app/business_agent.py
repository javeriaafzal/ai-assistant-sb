import json
import os
import re
from time import monotonic
from typing import Literal, TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from openai import OpenAIError
from pydantic import Field, ValidationError

from . import business_reads as reads
from .contracts import Contract
from .embedding import AI_MODE, client
from .owner_proposals import requested_action

Tool = Literal["sales", "popular", "orders", "order_details", "pickups", "inventory",
               "low_stock", "escalations", "performance", "payment_attempts"]
REGISTRY = {
    "sales": reads.sales,
    "popular": reads.popular,
    "orders": reads.orders,
    "order_details": lambda db, context, args: reads.orders(db, context, args, details=True),
    "pickups": lambda db, context, args: reads.orders(db, context, args, upcoming=True),
    "inventory": reads.inventory,
    "low_stock": lambda db, context, args: reads.inventory(db, context, args, low=True),
    "escalations": reads.escalations,
    "performance": reads.performance,
    "payment_attempts": reads.payment_attempts,
}


class Call(Contract):
    tool: Tool
    args: reads.ReadArgs = Field(default_factory=reads.ReadArgs)


class Plan(Contract):
    calls: list[Call] = Field(max_length=4)


class Reply(Contract):
    text: str
    proposal_id: UUID | None = None
    cards: list[reads.Card] = Field(max_length=4)
    calls: list[Call] = Field(max_length=4)
    planner: Literal["mock", "openai", "fallback"]


class State(TypedDict, total=False):
    question: str
    proposal_id: UUID | None
    proposal_requested: bool
    previous: list[Call]
    plan: Plan
    cards: list[reads.Card]
    planner: Literal["mock", "openai", "fallback"]


def mock_plan(question, previous):
    query = question.casefold()
    found = []
    if re.search(r"\b(priorities|focus|overview)\b", query):
        found.extend(("pickups", "low_stock", "escalations"))
    rules = (
        (r"best.sell|popular|top product", "popular"),
        (r"sales|revenue|paid orders|recorded payments", "sales"),
        (r"pickup|pick.up", "pickups"),
        (r"low.stock|replenish", "low_stock"),
        (r"inventory|stock", "inventory"),
        (r"escalat|support|complaint", "escalations"),
        (r"performance|usage|tokens|feedback|resolution|outcomes", "performance"),
        (r"pending (?:orders|payments|checkout)|unpaid", "payment_attempts"),
        (r"orders?", "orders"),
    )
    for pattern, tool in rules:
        if re.search(pattern, query) and not (tool == "inventory" and "low_stock" in found):
            found.append(tool)
    identifier = re.search(r"\b[a-z0-9]{8}-(?:[a-z0-9]{4}-){3}[a-z0-9]{12}\b", query)
    order_id = None
    if identifier and "order" in query:
        try:
            order_id = UUID(identifier.group())
            found = ["order_details"]
        except ValueError:
            pass
    base = previous[0].args if not found and previous else reads.ReadArgs()
    period = base.period
    if "yesterday" in query:
        period = "yesterday"
    elif "today" in query:
        period = "today"
    elif "30 days" in query or "month" in query:
        period = "last_30_days"
    elif "7 days" in query or "week" in query:
        period = "last_7_days"
    mode = "stripe_test" if "stripe" in query else ("simulated" if "simulated" in query else base.mode)
    selected = list(dict.fromkeys(found or [call.tool for call in previous if call.tool != "order_details"]))[:4]
    return Plan(calls=[Call(tool=tool, args=reads.ReadArgs(
        period=period, mode=mode, metric="revenue" if "by revenue" in query else base.metric, order_id=order_id))
        for tool in selected])


def hosted_plan(question, previous):
    question = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[email]", question)
    question = re.sub(r"(?<!\w)(?:\+?1[ .-]?)?\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4}(?!\w)", "[phone]", question)
    response = client().chat.completions.create(
        model=os.getenv("OPENAI_CHAT_MODEL", "gpt-4.1-mini"),
        max_tokens=500, response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": "Select up to four read-only reports. Never propose or execute a write. "
             "Return only JSON matching this schema. Do not invent order identifiers or infer authorization. "
             + json.dumps(Plan.model_json_schema())},
            {"role": "user", "content": json.dumps({"question": question,
                "previous": [call.model_dump(mode="json") for call in previous]})},
        ],
    )
    return Plan.model_validate_json(response.choices[0].message.content or "{}")


def build_graph(db, context, authorize, prepare=None):
    deadline = monotonic() + 18

    def plan(state):
        action = requested_action(state["question"]) if prepare else None
        if action is not None:
            authorize()
            proposal = prepare(action)
            return {"plan": Plan(calls=[]), "planner": "mock", "proposal_requested": True, "proposal_id": proposal}
        if AI_MODE == "mock":
            return {"plan": mock_plan(state["question"], state["previous"]), "planner": "mock"}
        try:
            return {"plan": hosted_plan(state["question"], state["previous"]), "planner": "openai"}
        except (OpenAIError, ValidationError, IndexError, TypeError, ValueError):
            return {"plan": mock_plan(state["question"], state["previous"]), "planner": "fallback"}

    def read(state):
        cards = []
        for call in state["plan"].calls:
            if monotonic() >= deadline:
                raise TimeoutError
            authorize()
            result = REGISTRY[call.tool](db, context, call.args)
            if monotonic() >= deadline:
                raise TimeoutError
            cards.append(result)
        return {"cards": cards}

    graph = StateGraph(State)
    graph.add_node("plan", plan)
    graph.add_node("read", read)
    graph.add_edge(START, "plan")
    graph.add_edge("plan", "read")
    graph.add_edge("read", END)
    return graph.compile()


def run(db, context, question, previous, authorize, prepare=None):
    state = build_graph(db, context, authorize, prepare).invoke({"question": question, "previous": previous},
                                                        config={"recursion_limit": 5})
    cards = state["cards"]
    if state.get("proposal_requested"):
        text = ("Proposal saved for your approval." if state.get("proposal_id") else
                "The record or requested change is unavailable for this business.")
    elif cards:
        text = "Here are the records I can verify for this business."
        if any(card.availability == "unavailable" for card in cards):
            text += " Some sources are unavailable."
        if any(card.title == "Low stock" and card.rows for card in cards):
            text += " Recommendation: review items below the stock threshold."
        if any(card.title == "Scheduled pickups" and card.rows for card in cards):
            text += " Recommendation: review the earliest scheduled pickup."
    else:
        text = "I can read sales, orders, pickups, inventory, support and assistant performance."
    if state["planner"] == "fallback":
        text += " The model was unavailable, so I used the local report selector."
    return Reply(text=text, proposal_id=state.get("proposal_id"), cards=cards, calls=state["plan"].calls, planner=state["planner"])
