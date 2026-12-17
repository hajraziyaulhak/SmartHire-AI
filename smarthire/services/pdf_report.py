import io
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def _p(text: str, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(str(text or "")), style)


def build_analysis_pdf_report(analysis_dict: dict, user_name: str) -> bytes:
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        leftMargin=0.65 * inch,
        rightMargin=0.65 * inch,
        topMargin=0.65 * inch,
        bottomMargin=0.65 * inch,
        title="SmartHire AI Analysis Report",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "SHTitle",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=19,
        textColor=colors.HexColor("#0F172A"),
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        "SHSubtitle",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9.5,
        textColor=colors.HexColor("#475569"),
        spaceAfter=12,
    )
    section_style = ParagraphStyle(
        "SHSection",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=12.5,
        textColor=colors.HexColor("#1E3A8A"),
        spaceBefore=12,
        spaceAfter=6,
    )
    body_style = ParagraphStyle(
        "SHBody",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9.8,
        leading=14,
        textColor=colors.HexColor("#1E293B"),
        spaceAfter=4,
    )
    bullet_style = ParagraphStyle(
        "SHBullet",
        parent=body_style,
        leftIndent=14,
        bulletIndent=4,
        spaceAfter=3,
    )

    story = []
    analysis_type = (analysis_dict.get("analysis_type") or "resume_audit").replace("_", " ").title()
    target_role = analysis_dict.get("target_job_title") or "General ATS Assessment"
    created_at = (analysis_dict.get("created_at") or "")[:19].replace("T", " ")

    story.append(_p(f"SmartHire AI — {analysis_type} Report", title_style))
    story.append(
        _p(
            f"Candidate / Owner: {user_name}  |  Target Role: {target_role}  |  "
            f"Model: {analysis_dict.get('model_name', 'gemini')}  |  Generated: {created_at} UTC",
            subtitle_style,
        )
    )
    story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#CBD5E1"), spaceAfter=10))

    # Score Matrix
    scores = [
        ("ATS Score", analysis_dict.get("ats_score")),
        ("Job Match", analysis_dict.get("match_score")),
        ("Formatting", analysis_dict.get("formatting_score")),
        ("Keywords", analysis_dict.get("keyword_score")),
        ("Impact", analysis_dict.get("impact_score")),
        ("Experience", analysis_dict.get("experience_score")),
    ]
    active_scores = [(label, f"{val}/100") for label, val in scores if val is not None]
    if active_scores:
        headers = [s[0] for s in active_scores]
        vals = [s[1] for s in active_scores]
        col_w = (7.2 * inch) / len(active_scores)
        score_table = Table([headers, vals], colWidths=[col_w] * len(active_scores))
        score_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, 0), 9),
                    ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#F8FAFC")),
                    ("TEXTCOLOR", (0, 1), (-1, 1), colors.HexColor("#1D4ED8")),
                    ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 1), (-1, 1), 13),
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("GRID", (0, 0), (-1, -1), 0.6, colors.HexColor("#CBD5E1")),
                    ("TOPPADDING", (0, 0), (-1, -1), 7),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                ]
            )
        )
        story.append(score_table)
        story.append(Spacer(1, 10))

    result = analysis_dict.get("result") or {}

    if result.get("summary"):
        story.append(_p("Executive Summary", section_style))
        story.append(_p(result["summary"], body_style))

    if result.get("rewritten_summary"):
        story.append(_p("Improved Professional Summary", section_style))
        story.append(_p(result["rewritten_summary"], body_style))

    if result.get("executive_recommendation"):
        story.append(_p("Panel Recommendation", section_style))
        story.append(_p(result["executive_recommendation"], body_style))

    skills = result.get("extracted_skills")
    if isinstance(skills, dict):
        story.append(_p("Extracted Skills Profile", section_style))
        for cat in ("technical", "tools", "soft"):
            items = skills.get(cat) or []
            if items:
                story.append(_p(f"<b>{cat.title()}:</b> {escape(', '.join(str(i) for i in items))}", body_style))

    for key, label in [
        ("matched_skills", "Matched Skills"),
        ("missing_skills", "Missing / Target Skills"),
        ("strengths", "Key Strengths"),
        ("weaknesses", "Identified Gaps"),
        ("ats_issues", "ATS Compatibility Findings"),
        ("gap_analysis", "Gap Analysis"),
        ("recommendations", "Actionable Recommendations"),
        ("recommended_keywords", "Recommended Keywords"),
        ("structural_improvements", "Structural Improvements"),
    ]:
        items = result.get(key)
        if isinstance(items, list) and items:
            story.append(_p(label, section_style))
            for item in items:
                story.append(_p(f"• {item}", bullet_style))

    improved_bullets = result.get("improved_bullets")
    if isinstance(improved_bullets, list) and improved_bullets:
        story.append(_p("Bullet Point Improvements", section_style))
        for b in improved_bullets:
            if isinstance(b, dict):
                story.append(_p(f"• <b>Original:</b> {escape(str(b.get('original', '')))}", bullet_style))
                story.append(_p(f"  <b>Improved:</b> {escape(str(b.get('improved', '')))}", bullet_style))

    if result.get("tailored_pitch"):
        story.append(_p("Tailored Application Pitch", section_style))
        story.append(_p(result["tailored_pitch"], body_style))

    comparisons = result.get("comparisons")
    if isinstance(comparisons, list) and comparisons:
        story.append(_p("Candidate Comparison Matrix", section_style))
        for comp in comparisons:
            if isinstance(comp, dict):
                story.append(
                    _p(
                        f"• Rank #{comp.get('rank', '-')}: {comp.get('candidate_name', 'Candidate')} "
                        f"(Fit Score: {comp.get('fit_score', '-')}/100) — Focus: {comp.get('interview_focus', '')}",
                        bullet_style,
                    )
                )

    doc.build(story)
    return buffer.getvalue()
