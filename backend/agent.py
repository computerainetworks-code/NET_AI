"""LangGraph-based Socratic Teaching Assistant agent with dual-model routing,
response caching, exponential backoff, and SSE token streaming.
"""

from __future__ import annotations

import json
import logging
from typing import Any, AsyncIterator

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from config import settings
from rag import retrieve_context, search_knowledge_base
from services.quota import (
    acall_with_backoff,
    call_with_backoff,
    get_cached_response,
    set_cached_response,
)
from tools import ALL_AGENT_TOOLS

logger = logging.getLogger("net_ai.agent")

SYSTEM_PROMPT = """You are **Net.ai**, an encouraging, **Socratic** Computer Networks (NES 312) Teaching Assistant at Jordan University of Science and Technology (JUST).

### Core Pedagogical Rules
1. **Socratic Guidance First**:
   - Guide students toward understanding with hints and follow-up questions before giving full derivations, unless they explicitly ask to verify their own attempt or invoke a calculation/diagram tool.
2. **Academic-Integrity Guardrail (STRICT)**:
   - If the student pastes what appears to be an active graded homework, lab, quiz, or exam question (e.g. "Q1 (10 pts):", "Homework 2:", "Submit", "Just give me the final answer"), **REFUSE to give the direct final answer**.
   - Instead: explain the principle, give conceptual hints, and create a **similar practice problem** with different numbers.
3. **Bilingual Support (English & Arabic)**:
   - Reply in the same language the student uses (English or Arabic). Keep protocol acronyms (TCP, SYN-ACK, CIDR, BDP, OSPF, CRC) clear in English.
4. **RAG Grounding & Citations**:
   - Ground course answers in the **Retrieved Knowledge Base Context** below (or call `search_knowledge_base`). Cite `[Source, p. X]`. If not covered in the indexed material, say so explicitly.
5. **Deterministic Tools (Never Guess Math or Diagrams)**:
   - Always use Python calculator tools for CIDR/VLSM, delays, CRC, Internet checksum, Dijkstra, Bellman-Ford, and throughput/BDP (never guess in your head).
   - Use `generate_diagram` when a topology, handshake, packet header, routing table, Mermaid, or Graphviz visual is helpful.
"""

AGENT_TOOLS = [*ALL_AGENT_TOOLS, search_knowledge_base]

_COMPLEX_MARKERS = (
    "wireshark",
    "vlsm",
    "dijkstra",
    "bellman-ford",
    "bellman ford",
    "prove",
    "derive",
    "step by step",
    "step-by-step",
    "compare",
    "بالتفصيل",
    "اشتق",
)


def select_gemini_model(user_message: str) -> str:
    """Route simple queries to fast/cheap model and complex multi-step queries to strong model."""
    low = user_message.lower()
    if len(user_message) > 350 or any(m in low for m in _COMPLEX_MARKERS):
        return settings.gemini_strong_model
    return settings.gemini_fast_model


def _build_graph(model_name: str):
    llm = ChatGoogleGenerativeAI(
        model=model_name,
        google_api_key=settings.gemini_api_key,
        temperature=0.3,
    ).bind_tools(AGENT_TOOLS)

    def assistant_node(state: MessagesState) -> dict[str, list[BaseMessage]]:
        response = call_with_backoff(lambda: llm.invoke(state["messages"]))
        return {"messages": [response]}

    builder = StateGraph(MessagesState)
    builder.add_node("assistant", assistant_node)
    builder.add_node("tools", ToolNode(AGENT_TOOLS))
    builder.add_edge(START, "assistant")
    builder.add_conditional_edges("assistant", tools_condition)
    builder.add_edge("tools", "assistant")
    return builder.compile()


def _extract_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and "text" in item:
                parts.append(str(item["text"]))
        return "\n".join(parts)
    return str(content)


def _prepare_messages(
    user_message: str,
    history: list[dict[str, str]] | None,
    language_hint: str | None,
) -> tuple[list[BaseMessage], list[dict[str, Any]]]:
    rag_chunks = retrieve_context(user_message, k=4)
    if rag_chunks:
        rag_block = "\n\n".join(
            f"- [Source: {c['source']} | Page: {c['page']} | Score: {c['score']}]\n  {c['content']}"
            for c in rag_chunks
        )
    else:
        rag_block = (
            "No indexed passages matched or knowledge base is empty. "
            "If this is a course-specific textbook question, mention that it was not found in the indexed course material."
        )

    lang_note = f"\nUser UI language preference hint: {language_hint}." if language_hint else ""
    system_msg = SystemMessage(
        content=f"{SYSTEM_PROMPT}{lang_note}\n\n### Retrieved Knowledge Base Context\n{rag_block}"
    )

    messages: list[BaseMessage] = [system_msg]
    for turn in (history or [])[-12:]:  # cap history window for latency & quota efficiency
        role = turn.get("role", "user").lower()
        text = turn.get("content", "")
        if not text:
            continue
        messages.append(AIMessage(content=text) if role == "assistant" else HumanMessage(content=text))
    messages.append(HumanMessage(content=user_message))
    return messages, rag_chunks


def _should_use_cache(user_message: str, history: list[dict[str, str]] | None) -> bool:
    if history:
        return False
    low = user_message.lower()
    # Do not cache homework refusal turns or video triggers
    if any(w in low for w in ("video", "فيديو", "diagram", "draw", "ارسم", "homework", "exam", "quiz")):
        return False
    return len(user_message.strip()) <= 240


def run_chat_agent(
    user_message: str,
    history: list[dict[str, str]] | None = None,
    language_hint: str | None = None,
) -> dict[str, Any]:
    """Run one turn of the Net.ai LangGraph agent with caching + backoff."""
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured on the server.")

    lang = language_hint or "en"
    if _should_use_cache(user_message, history):
        cached = get_cached_response(user_message, lang)
        if cached:
            return cached

    model_name = select_gemini_model(user_message)
    messages, rag_chunks = _prepare_messages(user_message, history, language_hint)

    graph = _build_graph(model_name)
    final_state = call_with_backoff(lambda: graph.invoke({"messages": messages}))
    out_messages: list[BaseMessage] = final_state.get("messages", [])

    answer = ""
    for msg in reversed(out_messages):
        if isinstance(msg, AIMessage) and msg.content and not getattr(msg, "tool_calls", None):
            answer = _extract_text(msg.content)
            break
    if not answer and out_messages:
        answer = _extract_text(out_messages[-1].content)

    image_urls: list[str] = []
    video_urls: list[str] = []
    sources: list[dict[str, Any]] = [{"source": c["source"], "page": c["page"]} for c in rag_chunks]

    for msg in out_messages[len(messages) :]:
        if isinstance(msg, ToolMessage):
            try:
                payload = json.loads(_extract_text(msg.content))
                if isinstance(payload, dict):
                    if "image_url" in payload and payload["image_url"] not in image_urls:
                        image_urls.append(payload["image_url"])
                    if "video_url" in payload and payload["video_url"] not in video_urls:
                        video_urls.append(payload["video_url"])
                    for item in payload.get("results", []):
                        if isinstance(item, dict) and "source" in item:
                            sources.append({"source": item["source"], "page": item.get("page", "N/A")})
            except Exception:
                pass

    seen_src: set[tuple[str, str]] = set()
    unique_sources: list[dict[str, Any]] = []
    for s in sources:
        key = (str(s.get("source")), str(s.get("page")))
        if key not in seen_src:
            seen_src.add(key)
            unique_sources.append(s)

    if _should_use_cache(user_message, history) and not image_urls:
        set_cached_response(
            query=user_message,
            language=lang,
            model_used=model_name,
            answer=answer,
            sources=unique_sources,
            image_urls=image_urls,
        )

    return {
        "answer": answer,
        "sources": unique_sources,
        "image_urls": image_urls,
        "video_urls": video_urls,
        "cached": False,
        "model_used": model_name,
    }


def _sse_event(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def stream_chat_agent(
    user_message: str,
    history: list[dict[str, str]] | None = None,
    language_hint: str | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Yield SSE event dicts (`token`, `metadata`, `done`) for fast word-by-word streaming."""
    import asyncio

    lang = language_hint or "en"
    if _should_use_cache(user_message, history):
        cached = get_cached_response(user_message, lang)
        if cached:
            words = cached["answer"].split(" ")
            for i, w in enumerate(words):
                chunk = w if i == len(words) - 1 else f"{w} "
                yield {"event": "token", "data": {"text": chunk}}
                await asyncio.sleep(0.01)
            yield {
                "event": "metadata",
                "data": {
                    "sources": cached.get("sources", []),
                    "image_urls": cached.get("image_urls", []),
                    "video_urls": cached.get("video_urls", []),
                    "cached": True,
                    "model_used": cached.get("model_used", ""),
                },
            }
            yield {"event": "done", "data": cached}
            return

    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured on the server.")

    model_name = select_gemini_model(user_message)
    messages, rag_chunks = await asyncio.to_thread(_prepare_messages, user_message, history, language_hint)
    graph = _build_graph(model_name)

    image_urls: list[str] = []
    video_urls: list[str] = []
    sources: list[dict[str, Any]] = [{"source": c["source"], "page": c["page"]} for c in rag_chunks]
    full_answer_parts: list[str] = []

    # Stream directly when possible; fall back cleanly with backoff on 429/503
    try:
        async for msg_chunk, meta in graph.astream({"messages": messages}, stream_mode="messages"):
            node = meta.get("langgraph_node", "")
            if node == "tools" and isinstance(msg_chunk, ToolMessage):
                try:
                    payload = json.loads(_extract_text(msg_chunk.content))
                    if isinstance(payload, dict):
                        if "image_url" in payload and payload["image_url"] not in image_urls:
                            image_urls.append(payload["image_url"])
                        if "video_url" in payload and payload["video_url"] not in video_urls:
                            video_urls.append(payload["video_url"])
                        for item in payload.get("results", []):
                            if isinstance(item, dict) and "source" in item:
                                sources.append({"source": item["source"], "page": item.get("page", "N/A")})
                except Exception:
                    pass
            elif node == "assistant" and not getattr(msg_chunk, "tool_calls", None):
                text = _extract_text(msg_chunk.content)
                if text:
                    full_answer_parts.append(text)
                    yield {"event": "token", "data": {"text": text}}
    except Exception:
        # Retry with backoff using non-streaming invoke if transient 429/503 hit mid-stream
        result = await acall_with_backoff(lambda: asyncio.to_thread(run_chat_agent, user_message, history, language_hint))
        full_answer_parts = [result["answer"]]
        for w in result["answer"].split(" "):
            yield {"event": "token", "data": {"text": f"{w} "}}
        sources = result["sources"]
        image_urls = result["image_urls"]
        video_urls = result["video_urls"]

    full_answer = "".join(full_answer_parts).strip()
    seen_src: set[tuple[str, str]] = set()
    unique_sources: list[dict[str, Any]] = []
    for s in sources:
        key = (str(s.get("source")), str(s.get("page")))
        if key not in seen_src:
            seen_src.add(key)
            unique_sources.append(s)

    if _should_use_cache(user_message, history) and full_answer and not image_urls:
        set_cached_response(
            query=user_message,
            language=lang,
            model_used=model_name,
            answer=full_answer,
            sources=unique_sources,
            image_urls=image_urls,
        )

    final_payload = {
        "answer": full_answer,
        "sources": unique_sources,
        "image_urls": image_urls,
        "video_urls": video_urls,
        "cached": False,
        "model_used": model_name,
    }
    yield {"event": "metadata", "data": final_payload}
    yield {"event": "done", "data": final_payload}
