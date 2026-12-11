"""LangChain agent powered by Claude (Anthropic) with custom tools."""

import logging
from typing import Any, Dict, List, Optional

from langchain_anthropic import ChatAnthropic
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.tools.course_search import search_courses
from app.tools.roadmap_generator import generate_learning_roadmap
from app.tools.skill_analyzer import analyze_learner_skills, identify_missing_skills

logger = logging.getLogger(__name__)


class CourseRecommendationAgent:
    """Intelligent learning assistant backed by Claude and LangChain tools."""

    def __init__(
        self,
        api_key: str,
        model: str = "claude-3-5-sonnet-latest",
        llm: Optional[Any] = None,
    ) -> None:
        self.tools = [
            analyze_learner_skills,
            identify_missing_skills,
            search_courses,
            generate_learning_roadmap,
        ]
        self.tool_map = {t.name: t for t in self.tools}

        if llm is not None:
            self.llm = llm
        elif api_key and api_key != "your_anthropic_api_key_here":
            base_llm = ChatAnthropic(
                model=model,
                anthropic_api_key=api_key,
                temperature=0.2,
                max_tokens=1024,
            )
            self.llm = base_llm.bind_tools(self.tools)
        else:
            self.llm = None

    def generate_summary(
        self,
        learner_name: str,
        target_job_role: str,
        strong_skills: List[str],
        weak_skills: List[str],
        missing_skills: List[str],
        recommended_courses: List[Dict[str, Any]],
    ) -> str:
        """Generate a personalized explanation of the recommendations using Claude."""
        fallback = (
            f"Hi {learner_name}, based on your goal to become a {target_job_role}, "
            f"you have {len(strong_skills)} strong skill(s), {len(weak_skills)} skill(s) "
            f"to strengthen, and {len(missing_skills)} missing skill(s). "
            f"We recommended {len(recommended_courses)} course(s) organized into a "
            f"step-by-step learning roadmap."
        )

        if self.llm is None:
            return fallback

        prompt = (
            f"Learner: {learner_name}\n"
            f"Target Role: {target_job_role}\n"
            f"Strong Skills (5/5): {', '.join(strong_skills) or 'None'}\n"
            f"Weak Skills (<5/5): {', '.join(weak_skills) or 'None'}\n"
            f"Missing Skills: {', '.join(missing_skills) or 'None'}\n"
            f"Recommended Courses: {[c['title'] for c in recommended_courses]}\n\n"
            "Write a concise, encouraging 3-4 sentence summary explaining why these "
            "courses and roadmap stages fit the learner's goals."
        )

        try:
            response = self.llm.invoke(
                [
                    SystemMessage(
                        content="You are an expert AI career and learning advisor."
                    ),
                    HumanMessage(content=prompt),
                ]
            )
            return str(response.content) if response.content else fallback
        except Exception as exc:
            logger.warning("LLM summary generation failed, using fallback: %s", exc)
            return fallback

    def answer_followup(
        self,
        learner_profile: Dict[str, Any],
        latest_recommendation: Optional[Dict[str, Any]],
        history: List[Dict[str, str]],
        question: str,
    ) -> str:
        """Answer a learner's follow-up question using conversation context and tools."""
        if self.llm is None:
            return (
                "Anthropic API key is not configured. Please set ANTHROPIC_API_KEY in "
                "your .env file to enable interactive follow-up Q&A."
            )

        context_parts = [
            f"Learner Name: {learner_profile.get('name')}",
            f"Target Role: {learner_profile.get('target_job_role')}",
            f"Current Skills: {learner_profile.get('current_skills')}",
            f"Interests: {learner_profile.get('learning_interests')}",
        ]
        if latest_recommendation:
            context_parts.append(
                f"Latest Recommendations: {latest_recommendation.get('recommended_courses', [])}"
            )

        messages: List[Any] = [
            SystemMessage(
                content=(
                    "You are an intelligent AI Course Recommendation Assistant. "
                    "Answer the learner's follow-up question using their profile and "
                    "recommendation context. Call tools if you need to search courses "
                    "or re-analyze skills.\n\n" + "\n".join(context_parts)
                )
            )
        ]

        for msg in history[-10:]:
            if msg["role"] == "user":
                messages.append(HumanMessage(content=msg["content"]))
            else:
                messages.append(AIMessage(content=msg["content"]))

        messages.append(HumanMessage(content=question))

        try:
            response = self.llm.invoke(messages)
            # Handle tool calls if the LLM decides a tool is required
            if getattr(response, "tool_calls", None):
                tool_outputs = []
                for call in response.tool_calls:
                    tool_fn = self.tool_map.get(call["name"])
                    if tool_fn:
                        result = tool_fn.invoke(call["args"])
                        tool_outputs.append(f"{call['name']}: {result}")
                if tool_outputs:
                    messages.append(response)
                    messages.append(
                        HumanMessage(
                            content="Tool results:\n" + "\n".join(tool_outputs)
                        )
                    )
                    final = self.llm.invoke(messages)
                    return str(final.content)
            return str(response.content)
        except Exception as exc:
            logger.error("Follow-up Q&A failed: %s", exc)
            raise RuntimeError("Failed to generate follow-up response from LLM.") from exc
