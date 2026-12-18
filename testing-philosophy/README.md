# testing-philosophy

**Prefer pictures?** Open [visual-guide.html](visual-guide.html) in your browser
(double-click it in Finder or File Explorer). It explains the whole project with flowcharts:
one chat turn, the router, tools, policy search, guardrails, memory, the model switch, what
happens when evals run, the release gate, online evals, the feedback-to-dataset loop, the
pytest layers and CI. The diagrams load a drawing library from the internet, so stay online.

Three written guides:

| Guide | Read it when you want to... |
|---|---|
| [agent-testing-pathway.md](agent-testing-pathway.md) | understand **how to test AI agents properly**: the concepts, mapped to a Playwright framework, plus a learning path with exercises in this repo |
| [eval-workflow.md](eval-workflow.md) | **run and read** this chatbot's tests and evals: exact commands, thresholds, CI, go/no-go decisions |
| [online-evals.md](online-evals.md) | **chat as a real user** on the web page while online evals score each answer, collect 👍/👎 feedback, and turn flagged chats into new eval cases |
