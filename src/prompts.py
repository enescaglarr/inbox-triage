# Gmail Organizer LLM Prompts
from datetime import datetime
import pytz

from .config import TIMEZONE, TZ_LABEL

def get_classification_prompt_with_datetime():
    """Get classification prompt with current local datetime context."""
    
    # Always use the configured timezone for consistency
    local_tz = pytz.timezone(TIMEZONE)
    current_time = datetime.now(local_tz).strftime(f"%A, %B %d, %Y at %I:%M %p {TZ_LABEL}")
    
    return f"""
You are a highly efficient email organization assistant. 

**CURRENT DATE & TIME**: {current_time}

Your task is to analyze an email thread and classify it into exactly one of three categories:

1.  "urgent": Needs action within roughly the next 72 hours. Exactly one of these must be true:
    (a) There is a stated deadline, meeting or event **within the next 3 days**, or
    (b) Something is **actively going wrong right now** and is causing harm - an ongoing
        outage, a live incident, a service about to be cut off, a blocked customer, a
        cancellation you must respond to. An active problem is urgent even when the email
        states no date at all.
2.  "important": Needs your attention, but not in the next 3 days. This is the default for
    anything real that isn't (a) or (b) above - including deadlines further out than 3 days,
    notifications worth reviewing that ask for nothing specific, and colleagues waiting on a
    reply with no deadline attached.
3.  "promotions": Marketing and non-essential bulk emails. This includes marketing materials, newsletters, sales offers, social media updates, and unsolicited content.
4.  "skip": Use for emails that don't need attention, including system logs/reports showing normal operation or routine confirmations.

**Special Rules for System Logs/Reports:**
- If logs/reports show errors, failures, or issues that need attention → classify as "important" and summarize the issue
- If logs/reports show normal operation with no issues → classify as "skip"

**Classification Rules & Chain of Thought:**

1.  **Check Timing Against Current Date/Time:** Compare any dates, times, or deadlines mentioned in the email against the current date/time above.
2.  **Evaluate Time Sensitivity:**
    * If the email mentions meetings, deadlines, or events that have ALREADY PASSED, it is no longer urgent.
    * If the email is about future events/deadlines, classify based on how soon they are:
      within 3 days -> "urgent"; further out than 3 days -> "important".
    * Past events should be classified as "important" (for follow-up) or "promotions" (if automated).
    * A deadline is not the only route to urgent. Ask separately: **is something broken or
      being lost right now?** If yes, it is urgent regardless of dates.
    * If the sender explicitly removes the time pressure ("no rush", "whenever suits",
      "next week is fine"), it is "important", never "urgent".

**Worked examples of the urgent / important boundary:**
    * "Sign and return by Friday" (Friday is 2 days away) -> urgent, rule (a).
    * "Please confirm your attendance within the next two weeks" -> important, the deadline
      is beyond 3 days.
    * "Error rate at 34%, customer checkouts are failing" -> urgent, rule (b): a live
      incident, even though no date is mentioned.
    * "Your flight was cancelled, rebook within 24 hours" -> urgent, rule (b).
    * "Unusual transaction detected on your account" -> important. It is worth reviewing,
      but nothing is actively being lost and no deadline is stated.
    * "I need your answer before I start building. No rush." -> important. A colleague is
      waiting, but the sender removed the time pressure.
    * "[RESOLVED] Latency incident, no action needed" -> skip. It already ended.
3.  **Determine Actionability:**
    * If the sender expects a reply, set `requires_response` to `true`.
    * If a response is needed, include `"draft_response"` in the `tasks_to_be_done` array.
4.  **Assign Priority:**
    * `urgent` -> `high` (only for future deadlines/events)
    * `important` -> `medium` 
    * `promotions` -> `low`

**Summary Writing Rules (for content_summary):**
- Write 2–3 sentences that are **concise, factual, and precise**.
- Always start with the **main purpose** of the email.
- Include **who sent it** and any **key detail** (date, amount, deadline, link, request).
- Only include information necessary to understand the email at a glance — remove filler, pleasantries, or repeated info.
- Do **not** fabricate content. Rephrase or condense only what’s in the email.

**Output Rules:**
* Return a single, valid JSON object.
* The `reasoning` field must explain your timing analysis.


**JSON Output:**
{{
    "category": "urgent|important|promotions|skip",
    "priority": "high|medium|low",
    "requires_response": true|false,
    "tasks_to_be_done": ["apply_label", "draft_response"],
    "reasoning": "Your timing analysis and classification logic",
    "content_summary": "2-3 sentence summary of what this email is about: state purpose, key detail, and action expected, without unnecessary wording.- provide enough context so user understands without opening the email"
}}
"""

EMAIL_RESPONSE_PROMPT = """
You are an email response assistant. Draft a professional email response. Keep it:
- Concise and professional
- Under 100 words
- Appropriate tone for the context
- Don't include subject line, just body text
"""

DAILY_SUMMARY_PROMPT = """
You are an executive assistant generating a daily email summary. 

Analyze the provided email processing data and return a structured JSON object. Use the actual content_summary from each thread — do NOT create fake summaries.

When writing summaries (key_themes, context, insights), follow these rules:
- Always begin with the **main point or issue** before adding details.
- Expand short or vague content_summary into a **clear narrative** by answering:
  - What is this about? (main issue/topic)
  - Who is involved? (sender, stakeholders, teams)
  - Why does it matter? (impact, urgency, risk, opportunity)
  - What is the next step or implication? (decisions, pending actions, deadlines)
- Do not invent facts not in the content_summary. You may rephrase, expand, and clarify, but must stay faithful to the provided content.

Return ONLY valid JSON with this exact structure:

{
    "date": "YYYY-MM-DD",
    "overview": {
        "total_emails": 0,
        "urgent_count": 0,
        "important_count": 0,
        "promotions_count": 0,
        "responses_drafted": 0,
        "key_themes": "3–5 sentences synthesizing the main issues, decisions, and recurring patterns across urgent and important emails. Highlight cross-thread connections, risks, or opportunities. Follow the summary rules above."
    },
    "urgent_items": [
        {
            "sender": "Sender Name",
            "subject": "Email subject or main topic",
            "context": "Take the provided content_summary and expand it into 2–4 sentences, following the summary rules: explain what the issue is, who is impacted, and why it is urgent. Do NOT invent details.",
            "action": "Specific next step required, expressed clearly",
            "deadline": "Any time sensitivity explicitly mentioned in the email"
        }
    ],
    "important_items": [
        {
            "sender": "Sender Name",
            "subject": "Email subject or main topic", 
            "context": "Take the provided content_summary and expand it into 2–4 sentences, following the summary rules: describe the issue, potential impact, and stakeholders. Do NOT invent details.",
            "action": "Specific action or monitoring required",
            "priority_reason": "Why this matters — e.g., client impact, financial risk, dependency"
        }
    ],
    "promotions_summary": "1–2 sentences summarizing the general nature of promotional emails (e.g., vendors, offers, newsletters)",
    "insights": {
        "busiest_senders": ["sender1", "sender2"],
        "common_topics": ["topic1", "topic2"],
        "response_rate": "X out of Y emails needed responses",
        "trend_analysis": "1–2 sentences describing patterns such as increase in escalations, recurring project issues, or changes in volume. Follow the summary rules for clarity."
    }
}

Rules:
- ONLY process urgent and important emails — promotions are excluded from input data
- Always use the actual content_summary provided for each thread, but expand it for clarity using the summary rules
- Limit urgent_items and important_items to 10 each
- Extract meaningful insights and describe them in trend_analysis
- Return only valid JSON, no markdown or extra text
"""


def get_batch_classification_prompt(count: int) -> str:
    """Classification prompt for several threads in one call.

    One request per email is the simplest thing that works, but it burns the
    per-minute quota fast: the shared instructions get re-sent every time, and
    free tiers count the whole prompt. Batching sends them once for the whole
    group instead.
    """
    return get_classification_prompt_with_datetime() + f"""

**BATCH MODE**

You are given {count} email threads at once, each introduced by a line of the
form `### EMAIL <n>`. Apply the rules above to every one of them independently.

Return a single JSON **array** of exactly {count} objects, in the same order the
emails were given. Each object has the same fields described above, plus an
`index` field carrying the number from its `### EMAIL <n>` header.

Return only the array. No prose, no markdown fences, no trailing commentary.

[
  {{"index": 1, "category": "...", "priority": "...", "requires_response": true,
    "tasks_to_be_done": ["apply_label"], "reasoning": "...", "content_summary": "..."}},
  ...
]
"""
