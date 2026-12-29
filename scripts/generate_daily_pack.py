#!/usr/bin/env python3
"""
Fast & Resilient Adaptive Daily TOEIC Pack Generator.
"""
import datetime
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

PACK_FILE = "daily_pack.json"
PROGRESS_FILE = "study_progress.json"
API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
CANDIDATE_MODELS = [    
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
]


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

    notes = [f"Target TOEIC score: {target_score}."]
    if est_lc and est_rc:
        notes.append(f"Current estimated LC: {est_lc}, RC: {est_rc}.")
    if avg_p5 and avg_p5 > 20:
        notes.append(f"Part 5 speed is {avg_p5}s (needs faster clue recognition).")
    if missed_tags:
        top_tags = [k for k, _ in sorted(missed_tags.items(), key=lambda x: x[1], reverse=True)[:3]]
        notes.append(f"Weak Part 5 tags: {', '.join(top_tags)}.")
    if weak_vocab:
        notes.append(f"Struggled words: {', '.join(weak_vocab[:8])}.")
    return " ".join(notes)


def extract_json_object(text):
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if not match:
        raise ValueError("No JSON object found in model response.")
    return json.loads(match.group(0))


def call_gemini(existing_words, learner_profile, today_str):
    if not API_KEY:
        raise RuntimeError("GEMINI_API_KEY environment variable is not set.")

    avoid_list = ", ".join(existing_words[:30]) if existing_words else "implement, reimburse, mandatory"
    prompt = f"""Create a daily TOEIC study pack for {today_str}.
Learner profile: {learner_profile}
Avoid these words: {avoid_list}

Return ONLY valid JSON (no markdown, no extra text) with:
- "date": "{today_str}"
- "vocab": array of 5 TOEIC 800-level items, each with keys: id, word, phonetic, pos (동사/명사/형용사/부사), level ("600"/"800"/"900"), meaning (Korean), synonyms, example, exampleKo
- "part5": array of 3 TOEIC Part 5 items, each with keys: id, part ("Part 5"), tag (Korean), question (with _______), xrayHtml (plain text or simple span tags), options (4 strings), answer (0-3 int), grammarPoint (Korean), translation (Korean), explanation (Korean)
- "lc": array of 2 TOEIC Part 2 items, each with keys: id, part ("Part 2"), partLabel ("Part 2 질의응답 (맞춤 데일리)"), prompt ("질문을 듣고 가장 자연스러운 응답을 고르세요."), keySentence, audioText, scriptEn, scriptKo, options (["(A)", "(B)", "(C)"]), answer (0-2 int), explanation (Korean)
"""

    last_err = None
    for model in CANDIDATE_MODELS:
        url = f"[https://generativelanguage.googleapis.com/v1beta/models/](https://generativelanguage.googleapis.com/v1beta/models/){model}:generateContent?key={API_KEY}"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.7,
                "maxOutputTokens": 4096,
                "thinkingConfig": {"thinkingLevel": "low"},
            },
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        t0 = time.time()
        print(f"Trying model: {model} ...", flush=True)
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            text = body["candidates"][0]["content"]["parts"][0]["text"]
            parsed = extract_json_object(text)
            print(f"Success with {model} in {time.time() - t0:.1f}s!", flush=True)
            return parsed
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="ignore")[:300]
            print(f"Model {model} HTTP {e.code}: {err_body}", file=sys.stderr, flush=True)
            last_err = f"HTTP {e.code}: {err_body}"
        except Exception as e:
            print(f"Model {model} failed ({time.time() - t0:.1f}s): {e}", file=sys.stderr, flush=True)
            last_err = str(e)

    raise RuntimeError(f"All models failed. Last error: {last_err}")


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

    print(f"Updated {PACK_FILE}: vocab={len(out['vocab'])}, part5={len(out['part5'])}, lc={len(out['lc'])}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Error generating daily pack: {exc}", file=sys.stderr)
        sys.exit(1)
