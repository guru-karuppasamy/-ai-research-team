from research_team.core import Budget, Memory, canonical_url, check_report


def test_canonical_url():
    assert canonical_url("HTTP://WWW.Example.com/a/?utm_source=x&b=2&a=1#top") == \
           "https://example.com/a?a=1&b=2"


def test_memory_deduplicates_quote_and_copies():
    memory = Memory()
    note = {"task_id": "T1", "claim": "Claim", "quote": "Same   QUOTE", "url": "http://www.example.com"}
    assert memory.add(note) == "N1"
    note["claim"] = "mutated"
    duplicate = {"task_id": "T2", "claim": "Other", "quote": "same quote", "url": "https://example.com/"}
    assert memory.add(duplicate) is None
    assert memory.notes[0]["claim"] == "Claim"


def test_budget_role_cap_is_per_agent():
    budget = Budget(total_tokens=100, per_role={"researcher": 10}, max_calls=5)
    budget.charge("researcher:T1", 10)
    assert budget.remaining("researcher:T1") == 0
    assert budget.remaining("researcher:T2") == 10
    budget.check("researcher:T2")


def test_report_checker():
    sources = {"S1": {"quotes": ["AI agents can plan and use tools to complete tasks"]}}
    report = "AI agents can plan and use tools to complete tasks [S1]."
    result = check_report(report, sources)
    assert result["ok"] is True
    assert result["counts"]["ok"] == 1
