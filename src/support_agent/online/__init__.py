"""Online evaluation: grade live conversations, collect feedback, build datasets from them.

    chat page (support_agent.ui) --> session.ChatSession --> the same LangGraph agent
                                           |
                                           +--> store (SQLite: turns, scores, feedback)
                                           +--> evaluators (score each live turn)
                                           +--> langsmith_sync (feedback on the trace)
    export: flagged turns --> evals/datasets/review_queue.yaml (+ LangSmith dataset)

Offline evals (evals/) ask "does the agent pass the cases we wrote?". Online evals ask
"how is it doing on conversations we didn't predict?" and feed the answer back into
the offline dataset. See testing-philosophy/online-evals.md.
"""
