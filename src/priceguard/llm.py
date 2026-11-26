"""LLM access. Uses Azure OpenAI or OpenAI when credentials are set, otherwise an offline
deterministic assessor, so the project runs anywhere and results are reproducible.

Env vars (optional):
  AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_API_KEY, AZURE_OPENAI_DEPLOYMENT   -> Azure OpenAI
  OPENAI_API_KEY, OPENAI_MODEL (default gpt-4o-mini)                    -> OpenAI
"""
import json, os

SYSTEM_PROMPT = """You are an assistant for an exchange market-operations team.
You receive ONE alert about a trade plus verified context (numbers computed by the pipeline).
Decide whether the alert is most likely a data/entry ERROR or a GENUINE market move.
Use ONLY the numbers in the context. Never invent figures.
Answer as JSON: {"verdict": one of ["likely_error","genuine_market_move","genuine_news_move","needs_review"],
"confidence": number 0-1, "reason": max 40 words, plain English, citing the context numbers you used}"""

def mode():
    if os.getenv("AZURE_OPENAI_ENDPOINT") and os.getenv("AZURE_OPENAI_API_KEY"):
        return "azure-openai"
    if os.getenv("OPENAI_API_KEY"):
        return "openai"
    return "offline"

def call_llm(context: dict, system_prompt: str = None) -> dict:
    """Returns the parsed JSON answer. Raises on any failure (the graph falls back)."""
    m = mode()
    if m == "offline":
        raise RuntimeError("no LLM configured")
    if m == "azure-openai":
        from openai import AzureOpenAI
        client = AzureOpenAI(azure_endpoint=os.environ["AZURE_OPENAI_ENDPOINT"], api_key=os.environ["AZURE_OPENAI_API_KEY"],
                             api_version=os.getenv("AZURE_OPENAI_API_VERSION", "2024-06-01"))
        model = os.environ.get("AZURE_OPENAI_DEPLOYMENT", "gpt-4o-mini")
    else:
        from openai import OpenAI
        client, model = OpenAI(), os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    r = client.chat.completions.create(model=model, temperature=0.1, max_tokens=200,
                                       response_format={"type": "json_object"},
                                       messages=[{"role": "system", "content": system_prompt or SYSTEM_PROMPT},
                                                 {"role": "user", "content": json.dumps(context, default=str)}])
    return json.loads(r.choices[0].message.content)
