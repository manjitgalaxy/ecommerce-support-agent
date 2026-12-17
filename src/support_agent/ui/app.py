"""ShopNest support chat page with live feedback and online evals.

Run with `support-agent-ui` (or `streamlit run src/support_agent/ui/app.py`).

All logic lives in support_agent.online.session.ChatSession; this file only draws it.
That split is deliberate: the session is covered by pytest, the page is a thin shell.
"""

from __future__ import annotations

import streamlit as st

from support_agent.config import get_settings
from support_agent.db import repository as repo
from support_agent.graph.build import build_graph
from support_agent.online import store
from support_agent.online.session import ChatSession

st.set_page_config(page_title="ShopNest support (test bench)", page_icon="🛒", layout="wide")
settings = get_settings()


@st.cache_resource
def shared_graph():
    return build_graph()


@st.cache_data(ttl=30)
def model_status(spec: str) -> tuple[bool, str]:
    if spec == "offline":
        return True, "offline mode (rules router + template answers)"
    from support_agent.llm import check_model

    return check_model(spec)


def new_session(customer_id: str) -> None:
    st.session_state.session = ChatSession(customer_id, graph=shared_graph())


# ------------------------------------------------------------------ sidebar
customers = repo.list_customers()
labels = {c["id"]: f"{c['name']} ({c['id']})" for c in customers}
with st.sidebar:
    st.header("Test bench")
    customer_id = st.selectbox("Signed in as", list(labels), format_func=labels.get)
    if ("session" not in st.session_state
            or st.session_state.session.customer_id != customer_id):
        new_session(customer_id)
    if st.button("New conversation", use_container_width=True):
        new_session(customer_id)

    ok, msg = model_status(settings.agent_model)
    st.caption(f"LLM_PROVIDER = **{settings.provider}**  \nModel: `{settings.agent_model}`  \n"
               f"Router: {settings.router}")
    if not ok:
        st.error(f"Can't use the model: {msg}")
    show_debug = st.toggle("Show intent, tools and flags", value=True)

    st.divider()
    st.subheader("Online evals")
    rate = settings.online_judge_sample_rate
    st.caption("Code checks score every turn. LLM judge: "
               + (f"{rate:.0%} of turns" if rate > 0 and not settings.offline else "off"))
    summ = store.summary()
    st.write(f"{summ['turns']} turns logged · 👍 {summ['thumbs_up']} · 👎 {summ['thumbs_down']}")
    for name, e in sorted(summ["evaluators"].items()):
        st.progress(e["pass_rate"], text=f"{name}: {e['pass_rate']:.0%} of {e['runs']}")

    st.divider()
    st.subheader("Build the dataset")
    st.caption("Thumbs down, ticked, failed-eval and attack turns become eval-case "
               "candidates in evals/datasets/review_queue.yaml.")
    to_langsmith = st.checkbox("Also add to LangSmith", value=settings.langsmith_enabled,
                               disabled=not settings.langsmith_enabled)
    if st.button("Export flagged turns", use_container_width=True):
        try:
            from evals.from_live import REVIEW_QUEUE, export, push_to_langsmith
        except ImportError:
            st.error("Run the page from the repo root (support-agent-ui does this).")
        else:
            new = export()
            sent = push_to_langsmith(new) if to_langsmith else 0
            st.success(f"{len(new)} new candidate(s) in {REVIEW_QUEUE.name}"
                       + (f", {sent} sent to LangSmith" if sent else ""))

session: ChatSession = st.session_state.session

# ------------------------------------------------------------------ chat
st.title("🛒 ShopNest support")
st.caption(f"You're chatting as {labels[customer_id]}. Rate answers with 👍/👎; "
           "online evals score each turn in the background.")


@st.fragment(run_every=2)
def scores_panel(turn_id: str) -> None:
    scores = session.scores(turn_id)
    if scores is None:
        st.caption("⏳ scoring…")
        return
    if not scores:
        st.caption("no online eval scores")
        return
    failed = [s for s in scores if not s["passed"]]
    with st.expander(("❌ " if failed else "✅ ") + "online evals: "
                     + (", ".join(s["name"] for s in failed) + " failed" if failed
                        else f"{len(scores)} passed")):
        for s in scores:
            st.markdown(f"{'✅' if s['passed'] else '❌'} **{s['name']}** "
                        f"({s['score']:.2f}): {s['detail']}")


def feedback_controls(turn: dict) -> None:
    tid = turn["id"]
    saved = store.get_feedback(tid) or {}
    cols = st.columns([1, 4, 2])
    with cols[0]:
        thumbs = st.feedback("thumbs", key=f"thumbs_{tid}")  # 0 = down, 1 = up
        if thumbs is not None and thumbs != saved.get("thumbs"):
            session.feedback(tid, thumbs=thumbs)
    with cols[1]:
        comment = st.text_input("Comment", value=saved.get("comment") or "",
                                key=f"comment_{tid}", label_visibility="collapsed",
                                placeholder="What was wrong or good? (Enter to save)")
        if comment != (saved.get("comment") or ""):
            session.feedback(tid, comment=comment)
    with cols[2]:
        flagged = st.checkbox("Add to dataset", value=bool(saved.get("flagged")),
                              key=f"flag_{tid}")
        if flagged != bool(saved.get("flagged")):
            session.feedback(tid, flagged=flagged)


for turn in session.turns:
    with st.chat_message("user"):
        st.write(turn["user_text"])
    with st.chat_message("assistant"):
        st.write(turn["answer"])
        if show_debug:
            st.caption(f"intent `{turn['intent']}` · tools {turn['tool_calls'] or '-'} · "
                       f"flags {turn['flags'] or '-'} · {turn['latency_s']:.1f}s")
        scores_panel(turn["id"])
        feedback_controls(turn)

if prompt := st.chat_input("Ask about an order, a return, a product or a policy",
                           disabled=not ok):
    with st.spinner("Thinking…"):
        try:
            session.send(prompt)
        except Exception as exc:  # noqa: BLE001 - show provider errors instead of crashing
            st.error(f"The agent failed: {type(exc).__name__}: {exc}")
    st.rerun()
