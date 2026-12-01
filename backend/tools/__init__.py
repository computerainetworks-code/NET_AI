"""Net.ai LangChain/LangGraph tools package."""

from tools.calculator import (
    calculate_cidr,
    calculate_vlsm,
    calculate_delays,
    calculate_crc,
    calculate_internet_checksum,
    run_dijkstra,
    run_bellman_ford,
    calculate_throughput_bdp,
    CALCULATOR_TOOLS,
)
from tools.diagram import generate_diagram, DIAGRAM_TOOLS
from tools.quiz import generate_quiz_data, QuizRequest, QuizResponse, QuizQuestion
from tools.video import (
    enqueue_video_job,
    generate_educational_video,
    get_video_job,
    list_user_videos,
    process_video_job,
    VIDEO_TOOLS,
)

ALL_AGENT_TOOLS = [
    *CALCULATOR_TOOLS,
    *DIAGRAM_TOOLS,
    *VIDEO_TOOLS,
]

__all__ = [
    "calculate_cidr",
    "calculate_vlsm",
    "calculate_delays",
    "calculate_crc",
    "calculate_internet_checksum",
    "run_dijkstra",
    "run_bellman_ford",
    "calculate_throughput_bdp",
    "generate_diagram",
    "generate_quiz_data",
    "QuizRequest",
    "QuizResponse",
    "QuizQuestion",
    "enqueue_video_job",
    "process_video_job",
    "get_video_job",
    "list_user_videos",
    "generate_educational_video",
    "CALCULATOR_TOOLS",
    "DIAGRAM_TOOLS",
    "VIDEO_TOOLS",
    "ALL_AGENT_TOOLS",
]
