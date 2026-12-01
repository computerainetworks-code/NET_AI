"""Structured quiz generator for NES 312 using Gemini JSON Schema + pgvector RAG + backoff."""

from __future__ import annotations

import logging
from typing import Literal, Optional

from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel, Field

from config import settings
from rag import retrieve_context
from services.quota import call_with_backoff

logger = logging.getLogger("net_ai.quiz")


class QuizRequest(BaseModel):
    topic: str = Field(..., description="NES 312 topic, e.g., 'TCP Congestion Control'")
    num_questions: int = Field(default=5, ge=1, le=15)
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    question_types: list[Literal["multiple_choice", "fill_in_the_blank", "wireshark_packet_analysis"]] = Field(
        default_factory=lambda: ["multiple_choice", "fill_in_the_blank", "wireshark_packet_analysis"]
    )
    language: Literal["en", "ar"] = "en"


class QuizQuestion(BaseModel):
    id: int
    question_type: Literal["multiple_choice", "fill_in_the_blank", "wireshark_packet_analysis"]
    question_text: str
    packet_capture_snippet: Optional[str] = Field(
        default=None,
        description="Decoded Wireshark frame/header snippet when question_type is wireshark_packet_analysis.",
    )
    options: list[str] = Field(default_factory=list)
    correct_answer: str
    explanation: str
    source_reference: str = Field(default="NES 312 Course Material")


class QuizResponse(BaseModel):
    attempt_id: Optional[str] = None
    topic: str
    difficulty: str
    language: str
    questions: list[QuizQuestion]


def generate_quiz_data(request: QuizRequest) -> QuizResponse:
    """Generate a structured NES 312 quiz using Gemini strong model + exponential backoff."""
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured on the server.")

    rag_docs = retrieve_context(request.topic, k=4)
    context_block = "\n\n".join(
        f"[Source: {d['source']} | Page {d['page']}]\n{d['content']}" for d in rag_docs
    )
    if not context_block:
        context_block = "Align strictly with standard NES 312 (Kurose & Ross / Tanenbaum) curriculum."

    lang_instruction = (
        "Write all questions, options, and explanations in Arabic (technical protocol terms like TCP, SYN, CIDR may stay in English)."
        if request.language == "ar"
        else "Write all questions, options, and explanations in clear academic English."
    )

    prompt = (
        f"You are an expert Computer Networks (NES 312) university professor creating a practice quiz.\n"
        f"Topic: {request.topic}\n"
        f"Difficulty: {request.difficulty}\n"
        f"Number of questions: {request.num_questions}\n"
        f"Allowed question types (include a balanced mix): {', '.join(request.question_types)}\n"
        f"{lang_instruction}\n\n"
        f"Rules:\n"
        f"1. For 'multiple_choice', provide exactly 4 options and set correct_answer to the exact matching option text.\n"
        f"2. For 'fill_in_the_blank', include '____' in question_text, leave options as [], and set correct_answer to the exact missing term/number.\n"
        f"3. For 'wireshark_packet_analysis', provide a realistic decoded Wireshark frame/TCP/IP/HTTP/DNS summary in packet_capture_snippet, provide 4 options, and ask a concrete diagnostic question.\n"
        f"4. Ground questions in the retrieved course material below when relevant and cite source/page in source_reference.\n\n"
        f"Retrieved Knowledge Base Context:\n{context_block}"
    )

    llm = ChatGoogleGenerativeAI(
        model=settings.gemini_strong_model,
        google_api_key=settings.gemini_api_key,
        temperature=0.3,
    )
    structured_llm = llm.with_structured_output(QuizResponse)
    result = call_with_backoff(lambda: structured_llm.invoke(prompt))
    if isinstance(result, dict):
        return QuizResponse(**result)
    return result
