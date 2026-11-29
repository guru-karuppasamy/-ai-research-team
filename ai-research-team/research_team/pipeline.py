
import os
import re
import json
import requests
import streamlit as st

from google import genai
from research_team.core import Memory, check_report, PlanError


# ==========================================
# 1. CONFIGURATION
# ==========================================

def _secret(name, default=""):
    """Read secrets from Streamlit or environment variables."""
    try:
        return st.secrets.get(name, os.getenv(name, default))
    except Exception:
        return os.getenv(name, default)


def _client():
    """Initialize Gemini client."""

    api_key = _secret("GEMINI_API_KEY")

    if not api_key:
        return None

    return genai.Client(api_key=api_key)


def _model():
    return _secret("GEMINI_MODEL", "gemini-2.5-flash")


# ==========================================
# 2. JSON EXTRACTION
# ==========================================

def _parse_json(text):
    """Extract JSON from a model response."""

    if not isinstance(text, str) or not text.strip():
        raise ValueError("Empty Gemini response")

    # Try direct JSON
    try:
        return json.loads(text)
    except ValueError:
        pass

    # Try fenced JSON
    fences = re.findall(
        r"```(?:json)?\s*(.*?)```",
        text,
        re.S | re.I
    )

    for block in fences:
        try:
            return json.loads(block)
        except ValueError:
            continue

    # Try JSON embedded in prose
    decoder = json.JSONDecoder()

    for i, char in enumerate(text):
        if char in "{[":
            try:
                value, _ = decoder.raw_decode(text[i:])
                return value
            except ValueError:
                continue

    raise ValueError("No valid JSON found in Gemini response")


# ==========================================
# 3. PLANNER AGENT
# ==========================================

def _plan(topic, max_tasks, client):

    # Fallback when Gemini is not configured
    if client is None:
        return [
            {
                "id": "T1",
                "question": f"What is the background and current state of {topic}?",
                "why": "Establish context."
            },
            {
                "id": "T2",
                "question": f"What are the main benefits and applications of {topic}?",
                "why": "Identify practical value."
            },
            {
                "id": "T3",
                "question": f"What are the limitations, risks, and future directions of {topic}?",
                "why": "Provide a balanced assessment."
            }
        ][:max_tasks]

    prompt = f"""
You are an expert research planner.

Your task is to divide the user's research topic
into {max_tasks} or fewer distinct research questions.

Topic:
{topic}

Requirements:
1. Create at least 2 distinct questions.
2. Questions must cover different aspects.
3. Avoid duplicate questions.
4. Each question must be specific and researchable.
5. Include a short reason for each question.

Return ONLY valid JSON in this format:

{{
    "tasks": [
        {{
            "question": "Research question 1?",
            "why": "Reason for researching it."
        }},
        {{
            "question": "Research question 2?",
            "why": "Reason for researching it."
        }}
    ]
}}
"""

    response = client.models.generate_content(
        model=_model(),
        contents=prompt
    )

    data = _parse_json(response.text or "")

    if isinstance(data, dict):
        tasks = data.get("tasks")
    elif isinstance(data, list):
        tasks = data
    else:
        raise PlanError("Invalid planner response")

    if not isinstance(tasks, list):
        raise PlanError("Planner tasks must be a list")

    clean = []
    seen = set()

    for item in tasks:

        if not isinstance(item, dict):
            raise PlanError("Planner task must be an object")

        question = item.get("question")

        if not isinstance(question, str) or not question.strip():
            raise PlanError("Planner task has no valid question")

        question = " ".join(question.split())
        normalized = question.rstrip("?").strip().casefold()

        if normalized in seen:
            continue

        seen.add(normalized)

        why = item.get("why", "")

        if not isinstance(why, str):
            why = ""

        clean.append({
            "id": f"T{len(clean) + 1}",
            "question": question,
            "why": why.strip()
        })

        if len(clean) >= max_tasks:
            break

    if len(clean) < 2:
        raise PlanError("Fewer than 2 distinct research tasks")

    return clean


# ==========================================
# 4. TAVILY RESEARCH TOOL
# ==========================================

def _tavily_search(query, limit=5):

    api_key = _secret("TAVILY_API_KEY")

    if not api_key:
        raise RuntimeError("TAVILY_API_KEY is missing")

    response = requests.post(
        "https://api.tavily.com/search",
        json={
            "api_key": api_key,
            "query": query,
            "max_results": limit,
            "include_raw_content": True
        },
        timeout=30
    )

    response.raise_for_status()

    return response.json().get("results", [])


# ==========================================
# 5. RESEARCHER AGENT
# ==========================================

def _research(task, limit, memory):

    results = _tavily_search(
        task["question"],
        limit
    )

    added = 0

    for result in results:

        url = result.get("url", "")
        title = result.get("title", "")

        content = (
            result.get("raw_content")
            or result.get("content")
            or ""
        )

        if not isinstance(url, str) or not url.strip():
            continue

        if not isinstance(content, str) or not content.strip():
            continue

        note = {
            "task_id": task["id"],
            "agent": f'researcher:{task["id"]}',
            "claim": title or task["question"],
            "quote": content[:1200],
            "url": url,
            "title": title or url
        }

        note_id = memory.add(note)

        if note_id:
            added += 1

    return added


# ==========================================
# 6. WRITER AGENT
# ==========================================

def _write(topic, tasks, memory, client):

    notes = memory.notes

    if not notes:
        return (
            f"# Research Report: {topic}\n\n"
            "No usable research sources were collected.\n\n"
            "Please configure your Tavily API key and try again."
        )

    # Prepare evidence
    evidence = []

    for note in notes:

        evidence.append({
            "source": note["source"],
            "title": note.get("title", ""),
            "claim": note["claim"],
            "quote": note["quote"][:1000],
            "url": note["url"]
        })

    # Fallback writer without Gemini
    if client is None:

        lines = [
            f"# Research Report: {topic}",
            "",
            "## Research Findings",
            ""
        ]

        for note in notes:
            lines.append(
                f'- {note["claim"]} [{note["source"]}]'
            )

        lines.extend([
            "",
            "## Methodology",
            "",
            "This report uses research excerpts collected from web search."
        ])

        return "\n".join(lines)

    prompt = f"""
You are a professional research report writer.

Write a detailed, well-organized research report
based ONLY on the evidence provided below.

Research topic:
{topic}

Research tasks:
{json.dumps(tasks, ensure_ascii=False)}

Available evidence:
{json.dumps(evidence, ensure_ascii=False)}

STRICT RULES:

1. Never invent facts.
2. Never invent sources.
3. Every factual sentence must have a citation.
4. Use citation IDs exactly as provided: [S1], [S2], etc.
5. Do not create new source IDs.
6. If evidence is insufficient, clearly mention it.
7. Write a meaningful introduction.
8. Organize findings using headings.
9. Include limitations and a conclusion.
10. Use professional, clear English.

Return the complete report in Markdown.
"""

    response = client.models.generate_content(
        model=_model(),
        contents=prompt
    )

    report = response.text

    if not report or not report.strip():
        raise RuntimeError("Gemini returned an empty report")

    return report.strip()


# ==========================================
# 7. SOURCE CHECKER
# ==========================================

def _check_sources(memory, report):

    source_map = {}

    for source in memory.source_list():

        source_map[source["id"]] = {
            "quotes": [
                note["quote"]
                for note in memory.notes
                if note["source"] == source["id"]
            ]
        }

    return check_report(
        report,
        source_map,
        min_overlap=0.3
    )


# ==========================================
# 8. COMPLETE TEAM PIPELINE
# ==========================================

def run_research(
    topic,
    max_tasks=3,
    max_results=5
):

    if not isinstance(topic, str) or not topic.strip():
        raise ValueError("Research topic cannot be empty")

    if not 2 <= max_tasks <= 5:
        raise ValueError("max_tasks must be between 2 and 5")

    if max_results < 1:
        raise ValueError("max_results must be at least 1")

    client = _client()

    tavily_key = _secret("TAVILY_API_KEY")

    live_search = bool(tavily_key)

    # STEP 1: Planner
    tasks = _plan(
        topic,
        max_tasks,
        client
    )

    # STEP 2: Shared Memory
    memory = Memory()

    errors = []

    # STEP 3: Researchers
    if live_search:

        for task in tasks:

            try:
                _research(
                    task,
                    max_results,
                    memory
                )

            except Exception as exc:

                errors.append({
                    "task_id": task["id"],
                    "error": f"{type(exc).__name__}: {exc}"
                })

    # STEP 4: Writer
    report = _write(
        topic,
        tasks,
        memory,
        client
    )

    # STEP 5: Source Checker
    checks = _check_sources(
        memory,
        report
    )

    # STEP 6: Return complete result
    if live_search and client:
        mode = "live"
    elif live_search or client:
        mode = "partial"
    else:
        mode = "demo"

    return {
        "mode": mode,
        "tasks": tasks,
        "notes": memory.notes,
        "sources": memory.source_list(),
        "report": report,
        "checks": checks,
        "errors": errors
    }
