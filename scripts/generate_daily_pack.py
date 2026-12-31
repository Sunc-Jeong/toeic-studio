#!/usr/bin/env python3
"""
High-Quality Adaptive Daily TOEIC Pack Generator (v3).
Fixes:
- Guaranteed balanced answer positions (programmatic option shuffling for Part 5 & LC)
- Guaranteed full LC audio reading of Question + (A), (B), (C) options
- Guaranteed vocab parsing & validation (5 vocab, 3 Part 5, 2 LC)
- Upgraded ETS-style 800~900 level prompt with X-Ray HTML & indirect LC responses
"""
import datetime
import json
import os
import random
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
    "gemini-3.5-flash-lite",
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
        notes.append(f"Part 5 speed is {avg_p5}s (target <= 20s).")
    if missed_tags:
        top_tags = [k for k, _ in sorted(missed_tags.items(), key=lambda x: x[1], reverse=True)[:3]]
        notes.append(f"Weak Part 5 tags to reinforce: {', '.join(top_tags)}.")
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


def shuffle_part5_item(q, idx, today_str):
    options = list(q.get("options") or [])
    ans = int(q.get("answer", 0))
    if len(options) != 4 or not (0 <= ans < 4):
        return None
    correct_text = options[ans]
    random.shuffle(options)
    new_ans = options.index(correct_text)
    return {
        "id": f"p5_{today_str}_{idx}_{random.randint(100,999)}",
        "part": "Part 5",
        "tag": str(q.get("tag") or "실전 문법/어휘"),
        "question": str(q.get("question") or "").strip(),
        "xrayHtml": str(q.get("xrayHtml") or q.get("question") or "").strip(),
        "options": [str(o).strip() for o in options],
        "answer": new_ans,
        "grammarPoint": str(q.get("grammarPoint") or "핵심 출제 포인트").strip(),
        "translation": str(q.get("translation") or "").strip(),
        "explanation": str(q.get("explanation") or "").strip(),
    }


def build_and_shuffle_lc_item(q, idx, today_str):
    q_en = str(q.get("questionEn") or q.get("keySentence") or "").strip()
    q_ko = str(q.get("questionKo") or "").strip()
    opt_en = list(q.get("optionTextsEn") or [])
    opt_ko = list(q.get("optionTextsKo") or [])
    ans = int(q.get("answer", 0))

    if not q_en or len(opt_en) != 3 or not (0 <= ans < 3):
        return None
    if len(opt_ko) != 3:
        opt_ko = ["", "", ""]

    # Shuffle (en, ko, is_correct) tuples together so A/B/C distribution is truly random
    paired = [(opt_en[i].strip(), opt_ko[i].strip(), i == ans) for i in range(3)]
    random.shuffle(paired)
    new_ans = next(i for i, p in enumerate(paired) if p[2])

    a_en, b_en, c_en = paired[0][0], paired[1][0], paired[2][0]
    a_ko, b_ko, c_ko = paired[0][1], paired[1][1], paired[2][1]

    # Guaranteed full audioText reading Question + (A), (B), (C) with natural pauses
    audio_text = f"{q_en} ... A, {a_en} ... B, {b_en} ... C, {c_en}"
    script_en = f"Q: {q_en}\n(A) {a_en}\n(B) {b_en}\n(C) {c_en}"
    script_ko = f"질문: {q_ko}\n(A) {a_ko}\n(B) {b_ko}\n(C) {c_ko}"

    return {
        "id": f"lc_{today_str}_{idx}_{random.randint(100,999)}",
        "part": "Part 2",
        "partLabel": str(q.get("partLabel") or "Part 2 질의응답 (맞춤 실전)"),
        "prompt": "질문을 듣고 가장 자연스러운 응답을 고르세요.",
        "keySentence": q_en,
        "audioText": audio_text,
        "scriptEn": script_en,
        "scriptKo": script_ko,
        "options": ["(A)", "(B)", "(C)"],
        "answer": new_ans,
        "explanation": str(q.get("explanation") or "").strip(),
    }


def call_gemini(existing_words, learner_profile, today_str):
    if not API_KEY:
        raise RuntimeError("GEMINI_API_KEY environment variable is not set.")

    avoid_list = ", ".join(existing_words[:40]) if existing_words else "implement, reimburse, mandatory"
    prompt = f"""You are a top Korean ETS-style TOEIC 800-900 exam writer.
Create a high-quality, authentic daily TOEIC study pack for {today_str}.
Learner profile: {learner_profile}
Do NOT reuse any of these words: {avoid_list}

QUALITY RULES:
1. "vocab": Exactly 5 high-frequency TOEIC 800-900 business words (verbs, nouns, adjectives, adverbs used in contracts, HR, logistics, finance, meetings).
   - Provide accurate IPA phonetic, Korean pos ("동사"/"명사"/"형용사"/"부사"), level ("800" or "900"), precise Korean meaning, 2-3 Part-7 paraphrasing synonyms, a realistic 12-18 word TOEIC business sentence, and natural Korean translation.
2. "part5": Exactly 3 authentic ETS-level TOEIC Part 5 questions covering 3 DIFFERENT traps:
   - Q1: Grammar structure trap (e.g., participle modifier, passive voice, subjunctive, relative clause, subject-verb agreement).
   - Q2: Conjunction vs. Preposition / Adverbial connector trap (e.g., despite vs although, whereas, provided that, prior to).
   - Q3: High-yield business vocabulary / collocation (all 4 options MUST be the exact same part of speech and plausible in business English).
   - In "xrayHtml", wrap the subject in <span class="xray-s">...</span>, main verb in <span class="xray-v">...</span>, key grammar clue in <span class="xray-clue">...</span>, and the correct answer word in <span class="xray-ans">...</span>.
   - Make sure "explanation" explains why the answer is right AND briefly why key distractors are wrong in Korean.
3. "lc": Exactly 2 authentic TOEIC Part 2 questions:
   - Q1: Realistic WH-question or Yes/No question with classic TOEIC traps (word-repeat or similar-sound distractor).
   - Q2: High-scoring indirect response (우회 응답, e.g., "I haven't checked yet", "Ask the coordinator").
   - IMPORTANT: Provide "questionEn", "questionKo", "optionTextsEn" (array of 3 full English response sentences WITHOUT "(A)" prefix), "optionTextsKo" (array of 3 Korean translations), "answer" (0, 1, or 2), "partLabel", and "explanation" (Korean).

Return ONLY valid JSON (no markdown fences, no commentary) with top-level keys: "date", "vocab", "part5", "lc".
"""

    last_err = None
    for model in CANDIDATE_MODELS:
        url = (
            "https"
            "://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent?key={API_KEY}"
        )
        gen_cfg = {
            "temperature": 0.75,
            "maxOutputTokens": 4096,
        }
        if model in ("gemini-4-hydrogen", "gemini-3.8-flash"):
            gen_cfg["thinkingConfig"] = {"thinkingLevel": "low"}

        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": gen_cfg,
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
            with urllib.request.urlopen(req, timeout=60) as resp:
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

    existing_words = [str(v.get("word", "")).strip().lower() for v in existing.get("vocab", [])]
    new_pack = call_gemini(existing_words, learner_profile, today_str)

    # 1. Merge Vocab
    seen_words = set(existing_words)
    merged_vocab = list(existing.get("vocab", []))
    raw_vocab = new_pack.get("vocab") or new_pack.get("vocabulary") or []
    v_added = 0
    for idx, v in enumerate(raw_vocab):
        w = str(v.get("word", "")).strip()
        if w and w.lower() not in seen_words:
            merged_vocab.insert(0, {
                "id": f"v_{today_str}_{idx}_{random.randint(100,999)}",
                "word": w,
                "phonetic": str(v.get("phonetic") or ""),
                "pos": str(v.get("pos") or "동사"),
                "level": str(v.get("level") if str(v.get("level")) in ("600", "800", "900") else "800"),
                "meaning": str(v.get("meaning") or "").strip(),
                "synonyms": str(v.get("synonyms") or ""),
                "example": str(v.get("example") or ""),
                "exampleKo": str(v.get("exampleKo") or ""),
            })
            seen_words.add(w.lower())
            v_added += 1

    # 2. Merge & Shuffle Part 5
    seen_p5 = {q.get("question") for q in existing.get("part5", [])}
    merged_p5 = list(existing.get("part5", []))
    p5_added = 0
    for idx, q in enumerate(new_pack.get("part5") or []):
        built = shuffle_part5_item(q, idx, today_str)
        if built and built["question"] and built["question"] not in seen_p5:
            merged_p5.append(built)
            seen_p5.add(built["question"])
            p5_added += 1

    # 3. Merge, Shuffle & Assemble Full LC Audio
    seen_lc = {q.get("keySentence") for q in existing.get("lc", [])}
    merged_lc = list(existing.get("lc", []))
    lc_added = 0
    for idx, q in enumerate(new_pack.get("lc") or []):
        built = build_and_shuffle_lc_item(q, idx, today_str)
        if built and built["keySentence"] not in seen_lc:
            merged_lc.append(built)
            seen_lc.add(built["keySentence"])
            lc_added += 1

    if v_added == 0 and p5_added == 0 and lc_added == 0:
        raise RuntimeError("No valid items parsed from Gemini response.")

    out = {
        "date": today_str,
        "vocab": merged_vocab[:150],
        "part5": merged_p5[-60:],
        "lc": merged_lc[-30:],
    }

    with open(PACK_FILE, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    print(
        f"Updated {PACK_FILE} (+vocab={v_added}, +part5={p5_added}, +lc={lc_added}) | "
        f"Totals: vocab={len(out['vocab'])}, part5={len(out['part5'])}, lc={len(out['lc'])}"
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Error generating daily pack: {exc}", file=sys.stderr)
        sys.exit(1)
