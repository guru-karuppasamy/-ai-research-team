import streamlit as st
from research_team.pipeline import run_research

st.set_page_config(page_title="AI Research Team", page_icon="🔎", layout="wide")

st.title("🔎 AI Research Team")
st.caption("A multi-agent research workflow: plan → research → write → verify.")

with st.sidebar:
    st.header("Run settings")
    max_tasks = st.slider("Research tasks", 2, 5, 3)
    max_results = st.slider("Search results per task", 2, 8, 5)
    st.markdown("---")
    st.caption("Configure `OPENAI_API_KEY` and `TAVILY_API_KEY` in Streamlit secrets for live research.")

topic = st.text_area(
    "What should the team research?",
    placeholder="Example: How are AI agents being used in software engineering?",
    height=110,
)

run_col, info_col = st.columns([1, 3])
with run_col:
    run = st.button("Start research", type="primary", use_container_width=True)
with info_col:
    st.info("Live mode uses OpenAI for planning and writing, and Tavily for web search.")

if run:
    if not topic.strip():
        st.warning("Enter a research question first.")
    else:
        try:
            with st.spinner("The research team is working..."):
                output = run_research(
                    topic=topic.strip(),
                    max_tasks=max_tasks,
                    max_results=max_results,
                )
            st.session_state["last_output"] = output
        except Exception as exc:
            st.error(f"Run failed safely: {type(exc).__name__}: {exc}")

output = st.session_state.get("last_output")
if output:
    st.markdown("---")
    st.subheader("Run overview")
    a, b, c, d = st.columns(4)
    a.metric("Research tasks", len(output["tasks"]))
    b.metric("Sources collected", len(output["sources"]))
    c.metric("Claims checked", len(output["checks"]["sentences"]))
    d.metric("Report passed", "Yes" if output["checks"]["ok"] else "Needs review")

    if output.get("mode") == "demo":
        st.warning("Demo mode: this is illustrative sample content, not live research. Add API keys to enable live research.")

    st.subheader("Research plan")
    for task in output["tasks"]:
        with st.expander(f'{task["id"]}: {task["question"]}', expanded=False):
            st.write(task.get("why", ""))

    st.subheader("Final report")
    st.markdown(output["report"])

    st.subheader("Source checks")
    counts = output["checks"]["counts"]
    cols = st.columns(4)
    for col, key in zip(cols, ("ok", "uncited", "unknown_id", "unsupported")):
        col.metric(key.replace("_", " ").title(), counts[key])

    for item in output["checks"]["sentences"]:
        icon = "✅" if item["status"] == "ok" else "⚠️"
        st.write(f'{icon} **{item["status"]}** · support {item["support"]:.2f} · {item["text"]}')
        if item["ids"]:
            st.caption("Citations: " + ", ".join(f'[{x}]' for x in item["ids"]))

    st.subheader("Sources")
    for source in output["sources"]:
        st.markdown(f'**[{source["id"]}] {source.get("title") or source["url"]}**  \n{source["url"]}')
        if source.get("quotes"):
            st.caption(source["quotes"][0])

    st.download_button(
        "Download report (Markdown)",
        data=output["report"],
        file_name="research_report.md",
        mime="text/markdown",
    )
