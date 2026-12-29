#!/usr/bin/env python3
"""
Adaptive Daily TOEIC Pack Generator for GitHub Actions + GitHub Pages.
Reads study_progress.json (synced from the web app) to personalize tomorrow's
vocabulary, Part 5 grammar/vocab questions, and LC questions using Gemini API.
Uses ONLY Python standard library (zero pip install required).
"""
import datetime
import json
import os
import sys
import urllib.request

PACK_FILE = "daily_pack.json"
PROGRESS_FILE = "study_progress.json"
MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()


def load_json(path, default):
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def build_learner_profile(progress):
    analytics = progress.get("analytics") or {}
    target_score = analytics.get("targetScore") or 800
    est_lc = analytics.get("estLC")
    est_rc = analytics.get("estRC")
    avg_p5 = analytics.get("avgP5Sec")
    missed_tags = analytics.get("missedPart5Tags") or {}
    weak_vocab = analytics.get("weakVocab") or []

    sorted_tags = sorted(missed_tags.items(), key=lambda kv: kv[1], reverse=True)
    top_weak_tags = [k for k, _ in sorted_tags[:3]]

    focus_notes = [f"Learner target TOEIC score: {target_score}."]
    if est_lc and est_rc:
        if est_lc < est_rc:
            focus_notes.append(f"LC ({est_lc}) is weaker than RC ({est_rc}); include tricky indirect-response Part 2 items.")
        else:
            focus_notes.append(f"RC ({est_rc}) is weaker than LC ({est_lc}); emphasize high-yield Part 5 grammar and collocations.")
    if avg_p5 and avg_p5 > 20:
        focus_notes.append(f"Average Part 5 solve speed is {avg_p5}s (slower than 20s goal); design clear structural-clue questions for rapid recognition.")
    if top_weak_tags:
        focus_notes.append(f"Prioritize these frequently missed Part 5 grammar/vocab categories: {', '.join(top_weak_tags)}.")
    if weak_vocab:
        focus_notes.append(f"Learner struggled with these words (create related collocations/context sentences): {', '.join(weak_vocab[:10])}.")

    return "\n".join(focus_notes)


def call_gemini(existing_words, learner_profile, today_str):
    if not API_KEY:
        raise RuntimeError("GEMINI_API_KEY environment variable is not set.")

    avoid_list = ", ".join(existing_words[:50]) if existing_words else "implement, reimburse, mandatory"
    prompt = f"""You are an expert Korean TOEIC coach.
Generate a personalized daily TOEIC study pack for {today_str} in valid JSON.

[LEARNER ACCUMULATED DATA]
{learner_profile}

Do NOT duplicate any of these existing vocabulary words: {avoid_list}.

Return ONLY a JSON object with this exact schema:
{{
  "date": "{today_str}",
  "vocab": [
    {{
      "id": "v_{today_str}_1",
      "word": "English word",
      "phonetic": "/IPA/",
      "pos": "동사|명사|형용사|부사",
      "level": "600|800|900",
      "meaning": "Korean meaning",
      "synonyms": "2-3 English synonyms",
      "example": "Realistic TOEIC business sentence.",
      "exampleKo": "Korean translation of example."
    }}
  ],
  "part5": [
    {{
      "id": "p5_{today_str}_1",
      "part": "Part 5",
      "tag": "Grammar or Vocab category in Korean",
      "question": "TOEIC sentence with _______ blank.",
      "xrayHtml": "Sentence using <span class=\"xray-s\">Subject</span>, <span class=\"xray-v\">Verb</span>, <span class=\"xray-clue\">Clue</span>, and <span class=\"xray-ans\">Answer</span>.",
      "options": ["optA", "optB", "optC", "optD"],
      "answer": 0,
      "grammarPoint": "Short Korean grammar/vocab key point",
      "translation": "Korean translation",
      "explanation": "Clear Korean explanation"
    }}
  ],
  "lc": [
    {{
      "id": "lc_{today_str}_1",
      "part": "Part 2",
      "partLabel": "Part 2 질의응답 (맞춤 데일리)",
      "prompt": "질문을 듣고 가장 자연스러운 응답을 고르세요.",
      "keySentence": "The spoken question sentence.",
      "audioText": "Question? A. Option A. B. Option B. C. Option C.",
      "scriptEn": "Q: ...\n(A) ...\n(B) ...\n(C) ...",
      "scriptKo": "질문: ...\n(A) ...\n(B) ...\n(C) ...",
      "options": ["(A)", "(B)", "(C)"],
      "answer": 0,
      "explanation": "Clear Korean explanation"
    }}
  ]
}}

Create exactly 5 vocab items, 3 Part 5 questions tailored to the learner's weak areas, and 2 LC Part 2 questions.
Ensure every answer index (0-3 for Part 5, 0-2 for Part 2) matches the exact correct option.
"""

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent?key={API_KEY}"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.7},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        body = json.loads(resp.read().decode("utf-8"))

    text = body["candidates"][0]["content"]["parts"][0]["text"]
    return json.loads(text)


def main():
    kst = datetime.timezone(datetime.timedelta(hours=9))
    today_str = datetime.datetime.now(kst).strftime("%Y-%m-%d")

    existing = load_json(PACK_FILE, {"date": "", "vocab": [], "part5": [], "lc": []})
    progress = load_json(PROGRESS_FILE, {})
    learner_profile = build_learner_profile(progress)

    existing_words = [v.get("word", "").lower() for v in existing.get("vocab", [])]
    new_pack = call_gemini(existing_words, learner_profile, today_str)

    seen_words = set(existing_words)
    merged_vocab = list(existing.get("vocab", []))
    for v in new_pack.get("vocab", []):
        w = str(v.get("word", "")).strip().lower()
        if w and w not in seen_words:
            merged_vocab.insert(0, v)
            seen_words.add(w)

    seen_p5 = {q.get("question") for q in existing.get("part5", [])}
    merged_p5 = list(existing.get("part5", []))
    for q in new_pack.get("part5", []):
        if q.get("question") and q["question"] not in seen_p5:
            merged_p5.append(q)
            seen_p5.add(q["question"])

    seen_lc = {q.get("audioText") for q in existing.get("lc", [])}
    merged_lc = list(existing.get("lc", []))
    for q in new_pack.get("lc", []):
        if q.get("audioText") and q["audioText"] not in seen_lc:
            merged_lc.append(q)
            seen_lc.add(q["audioText"])

    out = {
        "date": today_str,
        "vocab": merged_vocab[:150],
        "part5": merged_p5[-60:],
        "lc": merged_lc[-30:],
    }

    with open(PACK_FILE, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    print(f"Updated {PACK_FILE} for {today_str} using study_progress.json analytics!")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Error generating daily pack: {exc}", file=sys.stderr)
        sys.exit(1)
