
import json
import time
import urllib.request
import urllib.error

from flask import current_app


class GeminiServiceError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


def _get_ollama_settings():
    base_url = current_app.config.get(
        "OLLAMA_BASE_URL",
        "http://127.0.0.1:11434"
    ).rstrip("/")

    model_name = current_app.config.get(
        "OLLAMA_MODEL",
        "qwen2.5:1.5b"
    )

    return base_url, model_name


def _convert_schema(schema):
    """Convert Gemini-style schema types to JSON Schema types."""

    if isinstance(schema, list):
        return [_convert_schema(item) for item in schema]

    if not isinstance(schema, dict):
        return schema

    result = {}

    for key, value in schema.items():
        if key == "type" and isinstance(value, str):
            result[key] = value.lower()
        else:
            result[key] = _convert_schema(value)

    return result


def _generate_with_retry(
    contents,
    system_instruction: str,
    response_schema: dict | None = None,
    response_mime_type: str | None = None,
) -> tuple[str, str]:

    base_url, model_name = _get_ollama_settings()

    messages = [
        {
            "role": "system",
            "content": system_instruction,
        },
        {
            "role": "user",
            "content": str(contents),
        },
    ]

    payload = {
        "model": model_name,
        "messages": messages,
        "stream": False,
        "options": {
            "temperature": 0.2,
            "num_ctx": 4096,
        },
    }

    if response_schema:
        payload["format"] = _convert_schema(response_schema)
    elif response_mime_type == "application/json":
        payload["format"] = "json"

    request = urllib.request.Request(
        f"{base_url}/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    last_error = None

    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                result = json.loads(
                    response.read().decode("utf-8")
                )

            text = (
                result.get("message", {}).get("content", "")
            ).strip()

            if not text:
                raise GeminiServiceError(
                    "Ollama returned an empty response.",
                    status_code=502,
                )

            return text, model_name

        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(
                "utf-8",
                errors="replace"
            )
            last_error = detail

            if exc.code == 404:
                raise GeminiServiceError(
                    f"Ollama model '{model_name}' was not found. "
                    "Run ollama pull to download it.",
                    status_code=503,
                ) from exc

            if exc.code not in (429, 500, 502, 503):
                raise GeminiServiceError(
                    f"Ollama request failed: {detail}",
                    status_code=502,
                ) from exc

        except urllib.error.URLError as exc:
            raise GeminiServiceError(
                "Cannot connect to Ollama. Make sure Ollama is running.",
                status_code=503,
            ) from exc

        except GeminiServiceError:
            raise

        except Exception as exc:
            last_error = str(exc)

        if attempt < 2:
            time.sleep(1.5 * (attempt + 1))

    raise GeminiServiceError(
        f"Ollama AI service failed: {last_error}",
        status_code=503,
    )


def _generate_json(
    contents,
    system_instruction: str,
    schema: dict
) -> tuple[dict, str]:

    raw_text, model_name = _generate_with_retry(
        contents=contents,
        system_instruction=system_instruction,
        response_schema=schema,
        response_mime_type="application/json",
    )

    try:
        return json.loads(raw_text), model_name

    except json.JSONDecodeError as exc:
        raise GeminiServiceError(
            "Ollama returned malformed JSON output.",
            status_code=502,
        ) from exc


def analyze_resume(
    resume_text: str,
    target_role: str | None = None
) -> tuple[dict, str]:

    schema = {
        "type": "OBJECT",
        "properties": {
            "ats_score": {"type": "INTEGER"},
            "formatting_score": {"type": "INTEGER"},
            "keyword_score": {"type": "INTEGER"},
            "impact_score": {"type": "INTEGER"},
            "experience_score": {"type": "INTEGER"},
            "experience_years_estimate": {"type": "INTEGER"},
            "candidate_headline": {"type": "STRING"},
            "summary": {"type": "STRING"},
            "education_summary": {"type": "STRING"},
            "extracted_skills": {
                "type": "OBJECT",
                "properties": {
                    "technical": {
                        "type": "ARRAY",
                        "items": {"type": "STRING"}
                    },
                    "tools": {
                        "type": "ARRAY",
                        "items": {"type": "STRING"}
                    },
                    "soft": {
                        "type": "ARRAY",
                        "items": {"type": "STRING"}
                    },
                },
                "required": ["technical", "tools", "soft"],
            },
            "strengths": {
                "type": "ARRAY",
                "items": {"type": "STRING"}
            },
            "weaknesses": {
                "type": "ARRAY",
                "items": {"type": "STRING"}
            },
            "ats_issues": {
                "type": "ARRAY",
                "items": {"type": "STRING"}
            },
            "recommendations": {
                "type": "ARRAY",
                "items": {"type": "STRING"}
            },
        },
        "required": [
            "ats_score",
            "formatting_score",
            "keyword_score",
            "impact_score",
            "experience_score",
            "experience_years_estimate",
            "candidate_headline",
            "summary",
            "education_summary",
            "extracted_skills",
            "strengths",
            "weaknesses",
            "ats_issues",
            "recommendations",
        ],
    }

    role_clause = (
        f"Target Role: {target_role}\n"
        if target_role else ""
    )

    prompt = (
        "Perform a rigorous ATS compatibility and executive "
        "recruiter evaluation of the following resume.\n"
        f"{role_clause}"
        "Score each dimension strictly from 0 to 100 based "
        "solely on evidence in the resume text.\n"
        "Extract only skills actually demonstrated in the resume.\n"
        "Do not invent experience, qualifications or achievements.\n\n"
        f"RESUME TEXT:\n{resume_text[:28000]}"
    )

    system_instruction = (
        "You are a senior technical recruiter and ATS parsing specialist. "
        "Provide accurate, objective, evidence-based scoring and "
        "actionable recommendations without fabricating details. "
        "Return valid JSON matching the requested schema."
    )

    return _generate_json(prompt, system_instruction, schema)


def match_resume_to_job(
    resume_text: str,
    job_title: str,
    job_description: str,
    job_requirements: str,
) -> tuple[dict, str]:

    schema = {
        "type": "OBJECT",
        "properties": {
            "match_score": {"type": "INTEGER"},
            "ats_score": {"type": "INTEGER"},
            "keyword_score": {"type": "INTEGER"},
            "experience_score": {"type": "INTEGER"},
            "verdict": {"type": "STRING"},
            "summary": {"type": "STRING"},
            "matched_skills": {
                "type": "ARRAY",
                "items": {"type": "STRING"}
            },
            "missing_skills": {
                "type": "ARRAY",
                "items": {"type": "STRING"}
            },
            "gap_analysis": {
                "type": "ARRAY",
                "items": {"type": "STRING"}
            },
            "tailored_pitch": {"type": "STRING"},
            "recommendations": {
                "type": "ARRAY",
                "items": {"type": "STRING"}
            },
        },
        "required": [
            "match_score",
            "ats_score",
            "keyword_score",
            "experience_score",
            "verdict",
            "summary",
            "matched_skills",
            "missing_skills",
            "gap_analysis",
            "tailored_pitch",
            "recommendations",
        ],
    }

    prompt = (
        "Evaluate how well the candidate's resume matches the target job.\n"
        "Score match_score, ats_score, keyword_score, and "
        "experience_score from 0 to 100.\n"
        "Only identify skills supported by the resume.\n\n"
        f"JOB TITLE: {job_title}\n"
        f"JOB DESCRIPTION:\n{job_description[:10000]}\n\n"
        f"JOB REQUIREMENTS:\n{job_requirements[:8000]}\n\n"
        f"RESUME TEXT:\n{resume_text[:22000]}"
    )

    system_instruction = (
        "You are an expert hiring manager and ATS matching engine. "
        "Compare resume evidence against job requirements accurately "
        "and identify true skill gaps. Return valid JSON."
    )

    return _generate_json(prompt, system_instruction, schema)


def improve_resume(
    resume_text: str,
    target_role: str | None = None,
    job_description: str | None = None,
) -> tuple[dict, str]:

    schema = {
        "type": "OBJECT",
        "properties": {
            "rewritten_summary": {"type": "STRING"},
            "improved_bullets": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "original": {"type": "STRING"},
                        "improved": {"type": "STRING"},
                        "rationale": {"type": "STRING"},
                    },
                    "required": [
                        "original",
                        "improved",
                        "rationale"
                    ],
                },
            },
            "recommended_keywords": {
                "type": "ARRAY",
                "items": {"type": "STRING"}
            },
            "structural_improvements": {
                "type": "ARRAY",
                "items": {"type": "STRING"}
            },
            "overall_polish_notes": {"type": "STRING"},
        },
        "required": [
            "rewritten_summary",
            "improved_bullets",
            "recommended_keywords",
            "structural_improvements",
            "overall_polish_notes",
        ],
    }

    context = ""

    if target_role:
        context += f"TARGET ROLE: {target_role}\n"

    if job_description:
        context += (
            f"TARGET JOB DESCRIPTION:\n"
            f"{job_description[:10000]}\n\n"
        )

    prompt = (
        "Rewrite and elevate the resume's professional summary "
        "and up to 6 key experience bullets using measurable "
        "action-impact framing without inventing fake metrics "
        "or false employers.\n"
        f"{context}\n"
        f"RESUME TEXT:\n{resume_text[:24000]}"
    )

    system_instruction = (
        "You are an executive career writer and ATS optimization specialist. "
        "Improve clarity, action verbs, and keyword alignment while "
        "remaining faithful to the candidate's real background. "
        "Return valid JSON."
    )

    return _generate_json(prompt, system_instruction, schema)


def generate_interview_prep(
    target_role: str,
    difficulty: str,
    resume_text: str | None = None,
    job_description: str | None = None,
) -> tuple[dict, str]:

    schema = {
        "type": "OBJECT",
        "properties": {
            "role_overview": {"type": "STRING"},
            "focus_areas": {
                "type": "ARRAY",
                "items": {"type": "STRING"}
            },
            "questions": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "id": {"type": "INTEGER"},
                        "category": {"type": "STRING"},
                        "question": {"type": "STRING"},
                        "why_asked": {"type": "STRING"},
                        "strong_answer_framework": {"type": "STRING"},
                        "key_points": {
                            "type": "ARRAY",
                            "items": {"type": "STRING"}
                        },
                    },
                    "required": [
                        "id",
                        "category",
                        "question",
                        "why_asked",
                        "strong_answer_framework",
                        "key_points",
                    ],
                },
            },
        },
        "required": [
            "role_overview",
            "focus_areas",
            "questions"
        ],
    }

    prompt = (
        "Generate 6 realistic interview questions (mix of technical, "
        "role-specific, and behavioral) for the role "
        f"'{target_role}' at '{difficulty}' seniority.\n"
    )

    if job_description:
        prompt += f"\nJOB DESCRIPTION:\n{job_description[:8000]}\n"

    if resume_text:
        prompt += f"\nCANDIDATE RESUME:\n{resume_text[:14000]}\n"

    system_instruction = (
        "You are a principal interviewer preparing a candidate "
        "with targeted, high-signal interview questions and "
        "STAR/technical answer frameworks. Return valid JSON."
    )

    return _generate_json(prompt, system_instruction, schema)


def evaluate_interview_answer(
    target_role: str,
    question: str,
    answer: str,
    strong_framework: str,
) -> tuple[dict, str]:

    schema = {
        "type": "OBJECT",
        "properties": {
            "score": {"type": "INTEGER"},
            "strengths": {
                "type": "ARRAY",
                "items": {"type": "STRING"}
            },
            "gaps": {
                "type": "ARRAY",
                "items": {"type": "STRING"}
            },
            "improved_sample_answer": {"type": "STRING"},
            "coaching_tip": {"type": "STRING"},
        },
        "required": [
            "score",
            "strengths",
            "gaps",
            "improved_sample_answer",
            "coaching_tip"
        ],
    }

    prompt = (
        f"Target Role: {target_role}\n"
        f"Interview Question: {question}\n"
        f"Expected Answer Framework: {strong_framework}\n\n"
        f"Candidate Answer:\n{answer[:8000]}\n\n"
        "Score the answer from 0 to 100 and give "
        "specific constructive feedback."
    )

    system_instruction = (
        "You are a fair, rigorous interview coach evaluating "
        "a candidate's response. Return valid JSON."
    )

    return _generate_json(prompt, system_instruction, schema)


def career_assistant_reply(
    user_name: str,
    resume_text: str | None,
    history_messages: list[dict],
    user_message: str,
) -> tuple[str, str]:

    system_instruction = (
        f"You are SmartHire Career Advisor assisting {user_name}. "
        "Give practical, structured, candid career, resume, "
        "job-search, and negotiation advice. Stay concise and actionable."
    )

    if resume_text:
        system_instruction += (
            f"\n\nActive Candidate Resume Context:\n"
            f"{resume_text[:14000]}"
        )

    transcript_lines = []

    for message in history_messages[-12:]:
        speaker = (
            "Candidate"
            if message["sender"] == "user"
            else "Advisor"
        )
        transcript_lines.append(
            f"{speaker}: {message['content']}"
        )

    transcript_lines.append(f"Candidate: {user_message}")

    prompt = "\n\n".join(transcript_lines)

    return _generate_with_retry(
        contents=prompt,
        system_instruction=system_instruction
    )


def compare_candidates(
    job_title: str,
    job_description: str,
    job_requirements: str,
    candidates_payload: list[dict],
) -> tuple[dict, str]:

    schema = {
        "type": "OBJECT",
        "properties": {
            "executive_recommendation": {"type": "STRING"},
            "top_candidate_name": {"type": "STRING"},
            "comparisons": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "candidate_id": {"type": "INTEGER"},
                        "candidate_name": {"type": "STRING"},
                        "fit_score": {"type": "INTEGER"},
                        "rank": {"type": "INTEGER"},
                        "matched_strengths": {
                            "type": "ARRAY",
                            "items": {"type": "STRING"}
                        },
                        "key_risks": {
                            "type": "ARRAY",
                            "items": {"type": "STRING"}
                        },
                        "interview_focus": {"type": "STRING"},
                    },
                    "required": [
                        "candidate_id",
                        "candidate_name",
                        "fit_score",
                        "rank",
                        "matched_strengths",
                        "key_risks",
                        "interview_focus",
                    ],
                },
            },
        },
        "required": [
            "executive_recommendation",
            "top_candidate_name",
            "comparisons"
        ],
    }

    candidate_blocks = []

    for candidate in candidates_payload:
        candidate_blocks.append(
            f"--- CANDIDATE ID {candidate['candidate_id']} "
            f"| {candidate['candidate_name']} ---\n"
            f"Resume Text:\n{candidate['resume_text'][:9000]}"
        )

    prompt = (
        f"Compare the following candidates objectively "
        f"for the role '{job_title}'.\n"
        f"JOB DESCRIPTION:\n{job_description[:6000]}\n"
        f"JOB REQUIREMENTS:\n{job_requirements[:5000]}\n\n"
        + "\n\n".join(candidate_blocks)
    )

    system_instruction = (
        "You are an executive recruiting panel lead. "
        "Rank and compare candidates transparently using "
        "concrete evidence from their resumes. Return valid JSON."
    )

    return _generate_json(prompt, system_instruction, schema)
