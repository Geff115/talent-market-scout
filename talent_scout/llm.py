"""Model construction with retries and a fallback model."""
import os

from langchain.chat_models import init_chat_model

DEFAULT_MODEL = "groq:openai/gpt-oss-120b"


def _build(name: str):
    kwargs = {"temperature": 0, "max_retries": 6}
    if name.startswith("groq:") and "gpt-oss" in name:
        kwargs["reasoning_effort"] = "low"  # saves tokens on the free tier
    return init_chat_model(name, **kwargs)


def _models() -> list:
    names = [os.getenv("LLM_MODEL") or DEFAULT_MODEL, os.getenv("LLM_FALLBACK_MODEL")]
    return [_build(n) for n in names if n]


def structured(schema, system: str, user: str):
    """Return a validated `schema` instance. Retries bad output, then tries the fallback."""
    chains = []
    for model in _models():
        kwargs = {"method": "json_schema"} if "Groq" in type(model).__name__ else {}
        chains.append(model.with_structured_output(schema, **kwargs).with_retry(stop_after_attempt=3))
    chain = chains[0].with_fallbacks(chains[1:]) if len(chains) > 1 else chains[0]
    result = chain.invoke([("system", system), ("human", user)])
    if result is None:
        raise ValueError(f"model returned no {schema.__name__}")
    return result


def tool_caller(tools: list, system: str, user: str):
    """One model turn with tools bound. Returns the AIMessage holding tool_calls."""
    bound = [m.bind_tools(tools) for m in _models()]
    chain = bound[0].with_fallbacks(bound[1:]) if len(bound) > 1 else bound[0]
    return chain.invoke([("system", system), ("human", user)])
