import json
import os
import streamlit as st
from openai import OpenAI
import requests
from .core import Memory, check_report, PlanError


def _secret(name):
    try:
        return st.secrets.get(name, os.getenv(name, ""))
    except Exception:
        return os.getenv(name, "")


def _client():
    key = _secret("OPENAI_API_KEY")
    if not key:
        return None
    return OpenAI(api_key=key)


def _tavily_search(query, limit):
    key = _secret("TAVILY_API_KEY")
    if not key:
        raise RuntimeError("TAVILY_API_KEY is not configured")
    response = requests.post(
        "https://api.tavily.com/search",
        json={"api_key": key, "query": query, "max_results": limit, "include_raw_content": True},
        timeout=30,
    )
    response.raise_for_status()
    return response.json().get("results", [])


def _parse_json(text):
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end > start:
            return json.loads(text[start:end + 1])
        raise


def _plan(topic, max_tasks, client):
    if client is None:
        return [
            {"id": "T1", "question": f"What is the background and current state of {topic}?", "why": "Establish context."},
            {"id": "T2", "question": f"What are the main benefits and applications of {topic}?", "why": "Identify practical value."},
            {"id": "T3", "question": f"What are the limitations, risks, and future directions of {topic}?", "why": "Provide a balanced assessment."},
        ][:max_tasks]
    prompt = (
        "Create 2 to 5 distinct research sub-questions for the topic. "
        'Return only JSON: {"tasks":[{"question":"...","why":"..."}]}. '
        f"Topic: {topic}"
    )
    response = client.chat.completions.create(
        model=_secret("OPENAI_MODEL") or "gpt-4o-mini",
        messages=[{"role": "user", "content": prompt}],
        temperature=0.2,
    )
    data = _parse_json(response.choices[0].message.content or "")
    tasks = data.get("tasks") if isinstance(data, dict) else data
    if not isinstance(tasks, list):
        raise PlanError("planner did not return a task list")
    clean, seen = [], set()
    for item in tasks:
        if not isinstance(item, dict) or not isinstance(item.get("question"), str) or not item["question"].strip():
            continue
        q = " ".join(item["question"].split())
        key = q.rstrip("?").casefold()
        if key in seen:
            continue
        seen.add(key)
        clean.append({"id": f"T{len(clean)+1}", "question": q, "why": item.get("why", "") if isinstance(item.get("why"), str) else ""})
        if len(clean) >= max_tasks:
            break
    if len(clean) < 2:
        raise PlanError("planner returned fewer than two distinct tasks")
    return clean


def _research(task, limit, memory):
    results = _tavily_search(task["question"], limit)
    for result in results:
        url = result.get("url", "")
        title = result.get("title", "")
        content = result.get("content") or result.get("raw_content") or ""
        if not url or not content:
            continue
        # Use the returned search excerpt as the evidence quote; the writer must stay grounded in it.
        memory.add({
            "task_id": task["id"],
            "agent": f'researcher:{task["id"]}',
            "claim": title or task["question"],
            "quote": content[:1200],
            "url": url,
            "title": title,
        })


def _write(topic, tasks, memory, client):
    notes = memory.notes
    if not notes:
        return (
            f"# Research report: {topic}\n\n"
            "No usable source excerpts were returned. Configure a working Tavily API key and run again."
        )
    evidence = []
    for note in notes:
        evidence.append({
            "source": note["source"],
            "title": note.get("title", ""),
            "claim": note["claim"],
            "quote": note["quote"][:1000],
            "url": note["url"],
        })
    if client is None:
        lines = [f"# Research report: {topic}", "", "## Findings"]
        for note in notes:
            lines.append(f'- {note["claim"]} [{note["source"]}]')
        lines += ["", "## Method", "Findings are based on search excerpts collected for the research tasks."]
        return "\n".join(lines)
    prompt = (
        "Write a concise, balanced research report using ONLY the evidence below. "
        "Cite every factual sentence with the supplied source IDs exactly like [S1]. "
        "Do not invent facts or sources. If evidence is insufficient, say so. "
        f"\nTopic: {topic}\nTasks: {json.dumps(tasks)}\nEvidence: {json.dumps(evidence)}"
    )
    response = client.chat.completions.create(
        model=_secret("OPENAI_MODEL") or "gpt-4o-mini",
        messages=[{"role": "user", "content": prompt}],
        temperature=0.2,
    )
    return response.choices[0].message.content or ""


def run_research(topic, max_tasks=3, max_results=5):
    client = _client()
    live_search = bool(_secret("TAVILY_API_KEY"))
    tasks = _plan(topic, max_tasks, client)
    memory = Memory()

    if live_search:
        for task in tasks:
            _research(task, max_results, memory)
    else:
        # No fabricated research: leave memory empty and explain how to enable live mode.
        pass

    report = _write(topic, tasks, memory, client)
    source_map = {}
    for source in memory.source_list():
        source_map[source["id"]] = {
            "quotes": [n["quote"] for n in memory.notes if n["source"] == source["id"]]
        }
    checks = check_report(report, source_map)
    return {
        "mode": "live" if live_search and client else "partial" if live_search else "demo",
        "tasks": tasks,
        "notes": memory.notes,
        "sources": memory.source_list(),
        "report": report,
        "checks": checks,
    }
