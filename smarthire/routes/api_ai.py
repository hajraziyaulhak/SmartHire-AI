from flask import Blueprint, Response, jsonify, request

from smarthire.extensions import db
from smarthire.models import Analysis, ChatMessage, ChatSession, InterviewPrep, Job, Resume, User
from smarthire.services.auth_helpers import create_notification, login_required_api, record_audit
from smarthire.services.gemini_service import (
    GeminiServiceError,
    analyze_resume,
    career_assistant_reply,
    evaluate_interview_answer,
    generate_interview_prep,
    improve_resume,
    match_resume_to_job,
)
from smarthire.services.pdf_report import build_analysis_pdf_report

api_ai_bp = Blueprint("api_ai", __name__, url_prefix="/api")


def _get_owned_resume(user: User, resume_id: int | None) -> Resume | None:
    if not resume_id:
        return None
    resume = db.session.get(Resume, resume_id)
    if not resume:
        return None
    if resume.user_id != user.id and user.role != "admin":
        return None
    return resume


@api_ai_bp.post("/ai/analyze-resume")
@login_required_api
def api_analyze_resume(user: User):
    data = request.get_json(silent=True) or {}
    resume_id = data.get("resume_id")
    target_role = (data.get("target_role") or "").strip() or None

    resume = _get_owned_resume(user, resume_id)
    if not resume:
        return jsonify({"error": "Valid resume owned by your account is required."}), 404

    try:
        result, model_name = analyze_resume(resume.extracted_text, target_role=target_role)
    except GeminiServiceError as exc:
        return jsonify({"error": str(exc)}), exc.status_code

    # Persist extracted skills back onto resume and user profile
    skills_obj = result.get("extracted_skills") or {}
    flat_skills = []
    for key in ("technical", "tools", "soft"):
        for item in skills_obj.get(key) or []:
            if item not in flat_skills:
                flat_skills.append(item)

    resume.parsed_skills_json = flat_skills[:50]
    if isinstance(result.get("experience_years_estimate"), int):
        resume.experience_years = result["experience_years_estimate"]
    if flat_skills and not user.skills_json:
        user.skills_json = flat_skills[:30]

    analysis = Analysis(
        user_id=user.id,
        resume_id=resume.id,
        analysis_type="resume_audit",
        target_job_title=target_role or result.get("candidate_headline") or resume.title,
        ats_score=result.get("ats_score"),
        formatting_score=result.get("formatting_score"),
        keyword_score=result.get("keyword_score"),
        impact_score=result.get("impact_score"),
        experience_score=result.get("experience_score"),
        result_json=result,
        model_name=model_name,
    )
    db.session.add(analysis)
    db.session.flush()

    create_notification(
        user_id=user.id,
        title="ATS Resume Analysis Complete",
        message=f"'{resume.title}' scored {analysis.ats_score}/100 ATS compatibility.",
        category="analysis",
        link_url="/candidate/history",
    )
    record_audit(user.id, "ai.analyze_resume", "analysis", analysis.id, {"ats_score": analysis.ats_score})
    db.session.commit()

    return jsonify({"analysis": analysis.to_dict(), "resume": resume.to_dict(include_text=False)}), 201


@api_ai_bp.post("/ai/match-job")
@login_required_api
def api_match_job(user: User):
    data = request.get_json(silent=True) or {}
    resume_id = data.get("resume_id")
    job_id = data.get("job_id")
    custom_title = (data.get("job_title") or "").strip()
    custom_desc = (data.get("job_description") or "").strip()
    custom_req = (data.get("job_requirements") or "").strip()

    resume = _get_owned_resume(user, resume_id)
    if not resume:
        return jsonify({"error": "Valid resume owned by your account is required."}), 404

    job = None
    if job_id:
        job = db.session.get(Job, int(job_id))
        if not job:
            return jsonify({"error": "Selected job posting not found."}), 404
        job_title = job.title
        job_desc = job.description
        job_req = job.requirements
    else:
        if not custom_title or not custom_desc:
            return jsonify({"error": "Provide either a job posting or a target job title and description."}), 400
        job_title = custom_title
        job_desc = custom_desc
        job_req = custom_req or custom_desc

    try:
        result, model_name = match_resume_to_job(resume.extracted_text, job_title, job_desc, job_req)
    except GeminiServiceError as exc:
        return jsonify({"error": str(exc)}), exc.status_code

    analysis = Analysis(
        user_id=user.id,
        resume_id=resume.id,
        job_id=job.id if job else None,
        analysis_type="job_match",
        target_job_title=job_title[:200],
        job_description_snapshot=job_desc[:10000],
        ats_score=result.get("ats_score"),
        match_score=result.get("match_score"),
        keyword_score=result.get("keyword_score"),
        experience_score=result.get("experience_score"),
        result_json=result,
        model_name=model_name,
    )
    db.session.add(analysis)
    db.session.flush()

    create_notification(
        user_id=user.id,
        title="Job Match Evaluation Ready",
        message=f"'{resume.title}' matched {analysis.match_score}% with '{job_title}'.",
        category="analysis",
        link_url="/candidate/history",
    )
    record_audit(user.id, "ai.match_job", "analysis", analysis.id, {"match_score": analysis.match_score})
    db.session.commit()

    return jsonify({"analysis": analysis.to_dict()}), 201


@api_ai_bp.post("/ai/improve-resume")
@login_required_api
def api_improve_resume(user: User):
    data = request.get_json(silent=True) or {}
    resume_id = data.get("resume_id")
    target_role = (data.get("target_role") or "").strip() or None
    job_description = (data.get("job_description") or "").strip() or None

    resume = _get_owned_resume(user, resume_id)
    if not resume:
        return jsonify({"error": "Valid resume owned by your account is required."}), 404

    try:
        result, model_name = improve_resume(
            resume.extracted_text, target_role=target_role, job_description=job_description
        )
    except GeminiServiceError as exc:
        return jsonify({"error": str(exc)}), exc.status_code

    analysis = Analysis(
        user_id=user.id,
        resume_id=resume.id,
        analysis_type="resume_improvement",
        target_job_title=target_role or f"Improvement: {resume.title}",
        job_description_snapshot=job_description,
        result_json=result,
        model_name=model_name,
    )
    db.session.add(analysis)
    db.session.flush()
    record_audit(user.id, "ai.improve_resume", "analysis", analysis.id, {})
    db.session.commit()

    return jsonify({"analysis": analysis.to_dict()}), 201


@api_ai_bp.get("/analyses")
@login_required_api
def list_analyses(user: User):
    analysis_type = (request.args.get("type") or "").strip()
    query = db.session.query(Analysis).filter(Analysis.user_id == user.id)
    if analysis_type:
        query = query.filter(Analysis.analysis_type == analysis_type)
    items = query.order_by(Analysis.created_at.desc()).limit(100).all()
    return jsonify({"analyses": [a.to_dict() for a in items]})


@api_ai_bp.get("/analyses/<int:analysis_id>")
@login_required_api
def get_analysis(user: User, analysis_id: int):
    analysis = db.session.get(Analysis, analysis_id)
    if not analysis:
        return jsonify({"error": "Analysis not found."}), 404
    if analysis.user_id != user.id and user.role != "admin":
        return jsonify({"error": "Access denied to this analysis."}), 403
    return jsonify({"analysis": analysis.to_dict()})


@api_ai_bp.delete("/analyses/<int:analysis_id>")
@login_required_api
def delete_analysis(user: User, analysis_id: int):
    analysis = db.session.get(Analysis, analysis_id)
    if not analysis:
        return jsonify({"error": "Analysis not found."}), 404
    if analysis.user_id != user.id and user.role != "admin":
        return jsonify({"error": "Access denied."}), 403
    db.session.delete(analysis)
    db.session.commit()
    return jsonify({"ok": True})


@api_ai_bp.get("/analyses/<int:analysis_id>/report.pdf")
@login_required_api
def download_analysis_pdf(user: User, analysis_id: int):
    analysis = db.session.get(Analysis, analysis_id)
    if not analysis:
        return jsonify({"error": "Analysis not found."}), 404
    if analysis.user_id != user.id and user.role != "admin":
        return jsonify({"error": "Access denied to this report."}), 403

    owner = db.session.get(User, analysis.user_id)
    pdf_bytes = build_analysis_pdf_report(
        analysis.to_dict(),
        user_name=owner.full_name if owner else user.full_name,
    )
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="smarthire-report-{analysis.id}.pdf"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@api_ai_bp.get("/ai/interview-prep")
@login_required_api
def list_interview_preps(user: User):
    items = (
        db.session.query(InterviewPrep)
        .filter(InterviewPrep.user_id == user.id)
        .order_by(InterviewPrep.created_at.desc())
        .limit(30)
        .all()
    )
    return jsonify({"preps": [p.to_dict() for p in items]})


@api_ai_bp.post("/ai/interview-prep")
@login_required_api
def create_interview_prep(user: User):
    data = request.get_json(silent=True) or {}
    target_role = (data.get("target_role") or "").strip()
    difficulty = (data.get("difficulty") or "mid").strip().lower()
    resume_id = data.get("resume_id")
    job_id = data.get("job_id")

    if not target_role and not job_id:
        return jsonify({"error": "Target role or job posting is required."}), 400
    if difficulty not in {"entry", "mid", "senior", "lead"}:
        difficulty = "mid"

    resume_text = None
    if resume_id:
        resume = _get_owned_resume(user, int(resume_id))
        if not resume:
            return jsonify({"error": "Selected resume not found."}), 404
        resume_text = resume.extracted_text

    job_desc = None
    if job_id:
        job = db.session.get(Job, int(job_id))
        if not job:
            return jsonify({"error": "Selected job not found."}), 404
        target_role = target_role or job.title
        job_desc = f"{job.description}\n\nRequirements:\n{job.requirements}"

    try:
        questions_data, _ = generate_interview_prep(
            target_role=target_role,
            difficulty=difficulty,
            resume_text=resume_text,
            job_description=job_desc,
        )
    except GeminiServiceError as exc:
        return jsonify({"error": str(exc)}), exc.status_code

    prep = InterviewPrep(
        user_id=user.id,
        resume_id=int(resume_id) if resume_id else None,
        job_id=int(job_id) if job_id else None,
        target_role=target_role[:200],
        difficulty=difficulty,
        questions_json=questions_data,
        practice_feedback_json=[],
    )
    db.session.add(prep)
    db.session.commit()
    return jsonify({"prep": prep.to_dict()}), 201


@api_ai_bp.post("/ai/interview-prep/<int:prep_id>/evaluate")
@login_required_api
def evaluate_prep_answer(user: User, prep_id: int):
    prep = db.session.get(InterviewPrep, prep_id)
    if not prep:
        return jsonify({"error": "Interview prep session not found."}), 404
    if prep.user_id != user.id and user.role != "admin":
        return jsonify({"error": "Access denied."}), 403

    data = request.get_json(silent=True) or {}
    question_id = data.get("question_id")
    answer = (data.get("answer") or "").strip()
    if len(answer) < 15:
        return jsonify({"error": "Please write a more detailed practice answer (at least 15 characters)."}), 400

    questions = (prep.questions_json or {}).get("questions") or []
    matched_q = next((q for q in questions if q.get("id") == question_id), None)
    if not matched_q:
        return jsonify({"error": "Question not found in this prep session."}), 404

    try:
        feedback, _ = evaluate_interview_answer(
            target_role=prep.target_role,
            question=matched_q.get("question", ""),
            answer=answer,
            strong_framework=matched_q.get("strong_answer_framework", ""),
        )
    except GeminiServiceError as exc:
        return jsonify({"error": str(exc)}), exc.status_code

    existing_fb = list(prep.practice_feedback_json or [])
    existing_fb = [item for item in existing_fb if item.get("question_id") != question_id]
    existing_fb.append({"question_id": question_id, "answer": answer, "feedback": feedback})
    prep.practice_feedback_json = existing_fb
    db.session.commit()
    return jsonify({"feedback": feedback, "prep": prep.to_dict()})


@api_ai_bp.get("/ai/chat/sessions")
@login_required_api
def list_chat_sessions(user: User):
    sessions = (
        db.session.query(ChatSession)
        .filter(ChatSession.user_id == user.id)
        .order_by(ChatSession.updated_at.desc())
        .limit(30)
        .all()
    )
    return jsonify({"sessions": [s.to_dict(include_messages=False) for s in sessions]})


@api_ai_bp.post("/ai/chat/sessions")
@login_required_api
def create_chat_session(user: User):
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "Career Coaching Session").strip()[:200]
    resume_id = data.get("resume_id")
    if resume_id:
        resume = _get_owned_resume(user, int(resume_id))
        if not resume:
            return jsonify({"error": "Selected resume not found."}), 404

    chat_sess = ChatSession(
        user_id=user.id,
        resume_id=int(resume_id) if resume_id else None,
        title=title or "Career Coaching Session",
    )
    db.session.add(chat_sess)
    db.session.commit()
    return jsonify({"session": chat_sess.to_dict(include_messages=True)}), 201


@api_ai_bp.get("/ai/chat/sessions/<int:session_id>")
@login_required_api
def get_chat_session(user: User, session_id: int):
    chat_sess = db.session.get(ChatSession, session_id)
    if not chat_sess:
        return jsonify({"error": "Chat session not found."}), 404
    if chat_sess.user_id != user.id and user.role != "admin":
        return jsonify({"error": "Access denied."}), 403
    return jsonify({"session": chat_sess.to_dict(include_messages=True)})


@api_ai_bp.post("/ai/chat/sessions/<int:session_id>/messages")
@login_required_api
def send_chat_message(user: User, session_id: int):
    chat_sess = db.session.get(ChatSession, session_id)
    if not chat_sess:
        return jsonify({"error": "Chat session not found."}), 404
    if chat_sess.user_id != user.id:
        return jsonify({"error": "Access denied."}), 403

    data = request.get_json(silent=True) or {}
    content = (data.get("message") or "").strip()
    if not content:
        return jsonify({"error": "Message cannot be empty."}), 400

    resume_text = None
    if chat_sess.resume_id:
        res = db.session.get(Resume, chat_sess.resume_id)
        if res and res.user_id == user.id:
            resume_text = res.extracted_text

    history = [{"sender": m.sender, "content": m.content} for m in chat_sess.messages]

    try:
        reply_text, _ = career_assistant_reply(
            user_name=user.full_name,
            resume_text=resume_text,
            history_messages=history,
            user_message=content,
        )
    except GeminiServiceError as exc:
        return jsonify({"error": str(exc)}), exc.status_code

    user_msg = ChatMessage(session_id=chat_sess.id, sender="user", content=content)
    assistant_msg = ChatMessage(session_id=chat_sess.id, sender="assistant", content=reply_text)
    db.session.add(user_msg)
    db.session.add(assistant_msg)
    if chat_sess.title == "Career Coaching Session" and len(history) == 0:
        chat_sess.title = content[:60] + ("..." if len(content) > 60 else "")
    db.session.commit()

    return jsonify(
        {
            "user_message": user_msg.to_dict(),
            "assistant_message": assistant_msg.to_dict(),
            "session": chat_sess.to_dict(include_messages=False),
        }
    ), 201


@api_ai_bp.delete("/ai/chat/sessions/<int:session_id>")
@login_required_api
def delete_chat_session(user: User, session_id: int):
    chat_sess = db.session.get(ChatSession, session_id)
    if not chat_sess:
        return jsonify({"error": "Chat session not found."}), 404
    if chat_sess.user_id != user.id and user.role != "admin":
        return jsonify({"error": "Access denied."}), 403
    db.session.delete(chat_sess)
    db.session.commit()
    return jsonify({"ok": True})
