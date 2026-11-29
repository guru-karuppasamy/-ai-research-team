# AI Research Team

A Streamlit-based multi-agent research and source-verification demo.

## What it does

1. **Planner** breaks a topic into focused research questions.
2. **Researchers** search the web through Tavily.
3. **Shared memory** deduplicates sources and evidence notes.
4. **Writer** creates a report grounded in collected excerpts.
5. **Source checker** checks sentence citations against stored evidence.
6. **Download** exports the report as Markdown.

The project also includes reusable URL canonicalization, memory, and budget utilities.

## Run locally

Requires Python 3.10+.

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
streamlit run app.py
```

The UI starts even without API keys, but live research requires both keys below.

## Configure API keys

Create `.streamlit/secrets.toml` locally (this file is ignored by Git):

```toml
OPENAI_API_KEY = "your-openai-api-key"
TAVILY_API_KEY = "your-tavily-api-key"
OPENAI_MODEL = "gpt-4o-mini"
```

- OpenAI: https://platform.openai.com/api-keys
- Tavily: https://tavily.com/

Never commit API keys or put them in source code.

## Run tests

```bash
pytest -q
```

## Deploy on Streamlit Community Cloud

1. Push this project to a **public GitHub repository**.
2. Sign in to https://share.streamlit.io/ with GitHub.
3. Select **Create app**, choose the repository, branch `main`, and file `app.py`.
4. Open **Advanced settings → Secrets** and paste the same TOML key/value format shown above.
5. Deploy. Streamlit will install `requirements.txt` automatically.

## Suggested repository description

A multi-agent AI research assistant that plans research tasks, gathers web evidence, deduplicates sources, writes cited reports, and checks citation support.

## Security

- `.streamlit/secrets.toml` is excluded from Git.
- Do not commit `.env`, API keys, private data, or access tokens.
- Treat search excerpts as untrusted input; the report writer is instructed to use only retrieved evidence.
- This is a learning/demo project. Review all generated claims before relying on them.
