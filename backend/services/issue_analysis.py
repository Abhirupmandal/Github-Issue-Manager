"""One place for the issue analysis prompt and its JSON parsing.

The app and the evaluation script both use these functions, so the measured
label quality belongs to the same prompt that production uses.
"""
import json

PROMPT = """Analyze the following GitHub issue and provide a summary, suggested label, priority (low, medium, high), confidence (integer 0-100), a concise evidence-based rationale, and a suggested next action.

Title: {title}
Body: {body}

Return the result in JSON format ONLY, with keys: summary, label, priority, confidence, rationale, suggested_action. Keep labels short, use an existing conventional GitHub label when appropriate, and never recommend closing an issue based only on uncertainty.
Do not include any other text or formatting like markdown code blocks."""


def build_analysis_prompt(title, body):
    return PROMPT.format(title=title or '', body=body or '')


def parse_analysis(text):
    """Return the model answer as a dict. Raise JSONDecodeError on bad output."""
    content = text or ''
    if '```json' in content:
        content = content.split('```json')[1].split('```')[0].strip()
    elif '{' in content:
        content = content[content.find('{'):content.rfind('}') + 1]
    return json.loads(content)
