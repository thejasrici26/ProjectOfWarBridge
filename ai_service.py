import json
import logging
import math
import os
import re
import statistics
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from typing import Any


logger = logging.getLogger("warbridge.ai")

ALLOWED_RESOURCE_CATEGORIES = (
    "food",
    "drinking_water",
    "clothing",
    "hygiene_kit",
    "medicine",
    "medical_supply",
    "emergency_supply",
    "transport",
    "shelter",
    "accommodation",
    "other",
)

INVENTORY_CATEGORY_TO_KEY = {
    "Food": "food",
    "Drinking water": "drinking_water",
    "Clothing": "clothing",
    "Hygiene kits": "hygiene_kit",
    "Medicines": "medicine",
    "Medical supplies": "medical_supply",
    "Emergency supplies": "emergency_supply",
    "Transport / distribution support": "transport",
}

KEY_TO_DISPLAY_CATEGORY = {
    "food": "Food",
    "drinking_water": "Drinking water",
    "clothing": "Clothing",
    "hygiene_kit": "Hygiene kits",
    "medicine": "Medicines",
    "medical_supply": "Medical supplies",
    "emergency_supply": "Emergency supplies",
    "transport": "Transport / distribution support",
    "shelter": "Shelter",
    "accommodation": "Accommodation",
    "other": "Other",
}

ALLOWED_URGENCIES = ("low", "medium", "high", "critical")
URGENCY_RANK = {"critical": 4, "high": 3, "medium": 2, "low": 1}

CATEGORY_KEYWORDS = {
    "food": ("food", "meal", "meals", "ration", "rations", "rice", "bread", "flour", "milk", "baby food", "hungry", "nutrition", "kitchen"),
    "drinking_water": ("water", "drinking water", "hydration", "bottled", "clean water", "thirsty", "ors"),
    "clothing": ("cloth", "clothes", "clothing", "blanket", "blankets", "jacket", "coat", "shoes", "warm", "sweater"),
    "hygiene_kit": ("hygiene", "sanitary", "soap", "pad", "pads", "diaper", "diapers", "toothpaste", "toilet", "sanitation", "kit"),
    "medicine": ("medicine", "medicines", "insulin", "antibiotic", "painkiller", "tablet", "tablets", "fever", "inhaler", "prescription"),
    "medical_supply": ("medical", "first aid", "bandage", "gauze", "oxygen", "stretcher", "hospital", "doctor", "nurse", "clinic", "injury", "wound", "trauma"),
    "emergency_supply": ("torch", "flashlight", "battery", "batteries", "tent", "tarpaulin", "solar", "charger", "powerbank", "fuel", "stove", "generator"),
    "transport": ("transport", "ambulance", "bus", "truck", "van", "evacuation", "evacuate", "pickup", "delivery", "ride", "vehicle"),
    "shelter": ("shelter", "bed", "beds", "camp", "safe space", "refuge"),
    "accommodation": ("accommodation", "room", "rooms", "stay", "host", "apartment", "house", "lodging"),
}

URGENCY_KEYWORDS = {
    "critical": ("sos", "critical", "immediately", "life-threatening", "bleeding", "unconscious", "trapped", "collapsed", "no breathing", "infant", "pregnant", "dying", "severe"),
    "high": ("urgent", "asap", "emergency", "high", "tonight", "today", "injured", "fever", "sick", "no water", "no food", "children", "elderly", "stranded"),
    "medium": ("soon", "needed", "need", "help", "request", "family", "shortage", "running low"),
    "low": ("next week", "later", "whenever", "optional", "general", "inquiry"),
}

KNOWN_UNITS = (
    "liters", "liter", "litres", "litre", "l",
    "kg", "kilograms", "grams", "g",
    "kits", "kit", "packs", "pack", "packets", "packet",
    "boxes", "box", "bottles", "bottle",
    "beds", "bed", "rooms", "room", "people", "persons", "person",
    "tablets", "tablet", "doses", "dose", "blankets", "blanket", "units", "unit",
)

FIRST_AID_KNOWLEDGE_BASE = [
    {
        "id": "severe_bleeding",
        "title": "Severe Bleeding & Open Wounds",
        "injury_category": "Trauma / Bleeding",
        "urgency": "critical",
        "keywords": ("bleed", "bleeding", "blood", "cut", "wound", "laceration", "hemorrhage", "gash"),
        "steps": [
            "Ensure the scene is safe and wear clean gloves or use a clean barrier if available.",
            "Apply firm, direct pressure to the wound using a sterile gauze, clean cloth, or bandage.",
            "Do not remove soaked dressings—place additional clean pads on top and maintain steady pressure.",
            "If bleeding is from an arm or leg and does not slow with direct pressure, keep pressing firmly and seek emergency medical help (112) immediately.",
            "Keep the injured person lying down and warm while waiting for medical care.",
        ],
        "do_not": [
            "Do not probe the wound or remove deeply embedded objects.",
            "Do not apply unverified home substances like ash, oil, or mud to open wounds.",
        ],
        "hi_summary": "गंभीर रक्तस्राव: साफ कपड़े से घाव पर सीधा और मजबूत दबाव बनाए रखें और तुरंत 112 पर आपातकालीन चिकित्सा सहायता लें।",
        "ar_summary": "نزيف حاد: اضغط بشكل مباشر وثابت على الجرح بقطعة قماش نظيفة واطلب المساعدة الطبية الطارئة (112) فوراً.",
    },
    {
        "id": "burns",
        "title": "Thermal Burns & Scalds",
        "injury_category": "Burn Injury",
        "urgency": "high",
        "keywords": ("burn", "burns", "burned", "burnt", "scald", "boiling", "fire", "flame", "blister", "steam"),
        "steps": [
            "Move the person away from the heat source safely.",
            "Cool the burn gently under cool (not ice-cold) running water for at least 15 to 20 minutes.",
            "Carefully remove rings, watches, or loose clothing near the burn before swelling starts, unless stuck to the skin.",
            "Cover the cooled burn loosely with a sterile, non-stick dressing or clean cling film.",
            "Seek medical care urgently for deep burns, large burns, or burns on the face, hands, feet, or joints.",
        ],
        "do_not": [
            "Do not apply ice, butter, toothpaste, oil, or ointments.",
            "Do not burst burn blisters or peel away stuck clothing.",
        ],
        "hi_summary": "जलने पर: जले हुए हिस्से को 15-20 मिनट तक ठंडे (बर्फ नहीं) बहते पानी के नीचे रखें और साफ नॉन-स्टिक पट्टी से ढकें।",
        "ar_summary": "الحروق: برّد المنطقة المصابة بماء جارٍ بارد (وليس مثلجاً) لمدة 15 إلى 20 دقيقة وغطِّها بضمادة نظيفة غير لاصقة.",
    },
    {
        "id": "fractures",
        "title": "Suspected Fractures & Sprains",
        "injury_category": "Musculoskeletal Injury",
        "urgency": "high",
        "keywords": ("fracture", "broken", "bone", "sprain", "dislocation", "swollen", "limb", "ankle", "wrist", "arm", "leg", "fall"),
        "steps": [
            "Keep the injured limb still and supported in the position found.",
            "Apply a cold pack wrapped in cloth for up to 15-20 minutes to reduce swelling.",
            "If safe to immobilize for transport, pad and splint above and below the suspected injury without forcing alignment.",
            "Check for numbness, pale skin, or coldness beyond the injury and seek medical assessment.",
        ],
        "do_not": [
            "Do not try to straighten a deformed bone or push a joint back into place.",
            "Do not move someone with suspected neck, spine, or head injury unless there is immediate danger.",
        ],
        "hi_summary": "हड्डी टूटने या मोच पर: घायल अंग को स्थिर रखें, जबरदस्ती सीधा न करें, और चिकित्सा सहायता की प्रतीक्षा करें।",
        "ar_summary": "الكسور والالتواءات: ثبّت الطرف المصاب في وضعه دون محاولة تقويمه واطلب التقييم الطبي.",
    },
    {
        "id": "dehydration_heat",
        "title": "Dehydration & Heat Exhaustion",
        "injury_category": "Hydration / Heat Illness",
        "urgency": "high",
        "keywords": ("dehydration", "dehydrated", "heat", "heatstroke", "dizzy", "dizziness", "thirst", "diarrhea", "vomiting", "sun", "exhaustion"),
        "steps": [
            "Move the person to a shaded or cool resting area and loosen tight outer clothing.",
            "If alert and able to swallow, give small, frequent sips of Oral Rehydration Solution (ORS) or clean drinking water.",
            "Cool the skin with damp cloths or gentle fanning.",
            "Seek immediate emergency care if the person becomes confused, stops sweating with high fever, vomits repeatedly, or faints.",
        ],
        "do_not": [
            "Do not give liquids to someone who is unconscious, drowsy, or unable to swallow safely.",
        ],
        "hi_summary": "निर्जलीकरण और लू: व्यक्ति को छाया में ले जाएं, यदि होश में है तो थोड़ा-थोड़ा ORS या साफ पानी पिलाएं।",
        "ar_summary": "الجفاف والإجهاد الحراري: انقل الشخص إلى مكان مظلل وبارد وقدّم رشفات صغيرة من محلول الإماهة الفموية أو الماء النظيف إذا كان واعياً.",
    },
    {
        "id": "choking",
        "title": "Airway Obstruction & Choking",
        "injury_category": "Airway Emergency",
        "urgency": "critical",
        "keywords": ("choke", "choking", "airway", "swallowed", "cannot breathe", "can't breathe", "breathing", "coughing", "suffocating"),
        "steps": [
            "Ask 'Are you choking?' If the person can cough forcefully, encourage them to keep coughing.",
            "If the person cannot cough, speak, or breathe, call emergency services (112) immediately.",
            "For adults and children over 1 year: lean them forward and give up to 5 firm back blows between the shoulder blades, followed by up to 5 abdominal thrusts if trained, alternating until cleared.",
            "If the person becomes unresponsive, lower them carefully to the ground and begin CPR if trained.",
        ],
        "do_not": [
            "Do not perform blind finger sweeps inside the mouth.",
            "Do not perform abdominal thrusts on infants under 1 year (use infant back blows and chest thrusts only).",
        ],
        "hi_summary": "दम घुटने पर: यदि व्यक्ति खांस या बोल नहीं पा रहा है, तो तुरंत 112 पर कॉल करें और आगे झुकाकर कंधों के बीच 5 बार पीठ पर थपथपाएं।",
        "ar_summary": "الاختناق: إذا لم يتمكن الشخص من السعال أو التنفس، اتصل بالرقم 112 فوراً وقدّم ضربات ظهر حازمة بين لوحي الكتف.",
    },
    {
        "id": "unresponsive_cpr",
        "title": "Unresponsive Person & Emergency Breathing Check",
        "injury_category": "Cardiac / Neurological Emergency",
        "urgency": "critical",
        "keywords": ("unconscious", "unresponsive", "fainted", "collapsed", "cpr", "heart", "pulse", "not breathing", "seizure"),
        "steps": [
            "Check scene safety, tap the person's shoulders firmly, and shout to check responsiveness.",
            "Call emergency services (112) immediately and put the phone on speaker.",
            "Check for normal breathing for no more than 10 seconds.",
            "If not breathing normally and trained or guided by dispatcher, start hard and fast chest compressions in the center of the chest (100-120 per minute).",
            "If breathing normally but unresponsive, place the person gently in the recovery position on their side and monitor breathing continuously.",
        ],
        "do_not": [
            "Do not leave an unresponsive person alone or give food or water.",
        ],
        "hi_summary": "बेहोश व्यक्ति: तुरंत 112 पर कॉल करें, सांस की जांच करें, और सामान्य सांस न चलने पर प्रशिक्षित निर्देशानुसार सीपीआर शुरू करें।",
        "ar_summary": "شخص فاقد للوعي: اتصل بالرقم 112 فوراً، تحقق من التنفس الطبيعي، وابدأ الإنعاش القلبي الرئوي عند غياب التنفس.",
    },
    {
        "id": "hypothermia",
        "title": "Cold Exposure & Hypothermia",
        "injury_category": "Environmental Exposure",
        "urgency": "high",
        "keywords": ("cold", "hypothermia", "shivering", "freezing", "wet", "exposure", "numb"),
        "steps": [
            "Move the person out of wind and rain into a dry, sheltered area.",
            "Gently remove wet clothing and cover with dry blankets, coats, or insulating layers, including the head.",
            "Warm the center of the body (chest, neck, head) gradually; offer warm sweet drinks only if fully alert.",
            "Seek urgent medical care if shivering stops or the person seems confused or drowsy.",
        ],
        "do_not": [
            "Do not use hot water, direct heat lamps, or vigorous rubbing to warm cold skin.",
        ],
        "hi_summary": "अत्यधिक ठंड (हाइपोथर्मिया): व्यक्ति को सूखी जगह पर ले जाएं, गीले कपड़े हटाकर सूखे कंबल ओढ़ाएं और धीरे-धीरे गर्म करें।",
        "ar_summary": "انخفاض حرارة الجسم: انقل الشخص إلى مكان جاف، انزع الملابس المبللة وغطِّه ببطانيات جافة للتدفئة التدريجية.",
    },
    {
        "id": "shock_panic",
        "title": "Acute Stress, Panic & Shock Support",
        "injury_category": "Psychological / Shock Support",
        "urgency": "medium",
        "keywords": ("panic", "shock", "anxiety", "trauma", "hyperventilating", "scared", "distress", "calm"),
        "steps": [
            "Move the person to a quieter, safe space away from immediate hazards if possible.",
            "Speak slowly and calmly; guide steady breathing (inhale gently for 4 seconds, exhale slowly for 4-6 seconds).",
            "If physical shock is suspected (pale, clammy skin, rapid shallow breathing after injury), lay the person flat, keep them warm, and seek medical help.",
            "Stay with the person or connect them with a trusted companion, shelter volunteer, or helpline.",
        ],
        "do_not": [
            "Do not leave someone showing signs of physical shock unattended.",
        ],
        "hi_summary": "सदमा या घबराहट: शांत और सुरक्षित स्थान पर ले जाएं, धीमी सांस लेने में मदद करें और शारीरिक सदमे के लक्षण होने पर चिकित्सा सहायता लें।",
        "ar_summary": "الصدمة أو نوبة الهلع: انتقل إلى مكان هادئ وآمن، ساعد على التنفس البطيء، واطلب الرعاية الطبية إذا ظهرت علامات صدمة جسدية.",
    },
]


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _redact_pii(text: str) -> str:
    if not text:
        return ""
    redacted = re.sub(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "[REDACTED_EMAIL]", text)
    redacted = re.sub(r"\+?\d[\d\s().-]{6,18}\d", "[REDACTED_PHONE]", redacted)
    return redacted


def _tokenize(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]{2,}", (text or "").lower()))


def _text_similarity(a: str, b: str) -> float:
    a_norm = (a or "").strip().lower()
    b_norm = (b or "").strip().lower()
    if not a_norm or not b_norm:
        return 0.0
    tokens_a = _tokenize(a_norm)
    tokens_b = _tokenize(b_norm)
    jaccard = len(tokens_a & tokens_b) / len(tokens_a | tokens_b) if (tokens_a or tokens_b) else 0.0
    seq = SequenceMatcher(None, a_norm, b_norm).ratio()
    return round(0.6 * jaccard + 0.4 * seq, 3)


def active_ai_provider_name() -> str:
    configured = os.getenv("WARBRIDGE_AI_PROVIDER", "auto").strip().lower()
    if configured == "local":
        return "local"
    if configured == "gemini":
        return "gemini" if (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")) else "local"
    if configured == "openai":
        return "openai" if os.getenv("OPENAI_API_KEY") else "local"
    if configured == "auto":
        if os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"):
            return "gemini"
        if os.getenv("OPENAI_API_KEY"):
            return "openai"
        return "local"
    return "local"


def _call_external_llm_json(system_prompt: str, user_prompt: str, timeout_seconds: float = 8.0) -> tuple[dict[str, Any] | None, str]:
    provider = active_ai_provider_name()
    if provider == "local":
        return None, "local-nlp-statistical"

    safe_user_prompt = _redact_pii(user_prompt)

    if provider == "gemini":
        api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or ""
        model = os.getenv("WARBRIDGE_AI_MODEL", "gemini-2.5-flash").strip()
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": safe_user_prompt}]}],
            "generationConfig": {
                "temperature": 0.1,
                "responseMimeType": "application/json",
            },
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            text = body["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(text), f"gemini:{model}"
        except Exception as error:
            logger.warning("Gemini request fell back to local engine", extra={"error_type": type(error).__name__})
            return None, "local-nlp-statistical"

    if provider == "openai":
        api_key = os.getenv("OPENAI_API_KEY") or ""
        model = os.getenv("WARBRIDGE_AI_MODEL", "gpt-4o-mini").strip()
        base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        payload = {
            "model": model,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": safe_user_prompt},
            ],
        }
        req = urllib.request.Request(
            f"{base_url}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            text = body["choices"][0]["message"]["content"]
            return json.loads(text), f"openai:{model}"
        except Exception as error:
            logger.warning("OpenAI request fell back to local engine", extra={"error_type": type(error).__name__})
            return None, "local-nlp-statistical"

    return None, "local-nlp-statistical"


def _extract_quantity_and_unit(text: str) -> tuple[int | None, str | None]:
    if not text:
        return None, None
    unit_pattern = "|".join(re.escape(u) for u in KNOWN_UNITS)
    match = re.search(rf"\b(\d{{1,5}})\s*({unit_pattern})\b", text, re.IGNORECASE)
    if match:
        qty = int(match.group(1))
        unit = match.group(2).lower()
        return qty, unit
    # Also handle SMS codes like "SHELTER 04" or "FOOD 12"
    code_match = re.search(r"\b(?:shelter|food|water|medicine|medical|hygiene|clothing|beds?|rooms?)\s*[:#-]?\s*(\d{1,4})\b", text, re.IGNORECASE)
    if code_match:
        return int(code_match.group(1)), "units"
    plain_num = re.search(r"\b(\d{1,4})\b", text)
    if plain_num:
        val = int(plain_num.group(1))
        if 1 <= val <= 5000:
            return val, "units"
    return None, None


def _extract_location(text: str, known_places: list[str] | None = None) -> tuple[str | None, str | None]:
    if not text:
        return None, None
    lowered = text.lower()
    if known_places:
        for place in sorted(set(filter(None, known_places)), key=len, reverse=True):
            if place.lower() in lowered:
                return place, None
    loc_match = re.search(
        r"\b(?:in|at|near|around|from|ward|sector|district)\s+([A-Za-z][A-Za-z0-9\s-]{1,35}?)(?=\s+(?:for|with|need|urgent|asap|today|now|because)\b|[.,;!?]|$)",
        text,
        re.IGNORECASE,
    )
    if loc_match:
        place = loc_match.group(1).strip(" ,.-")
        return place.title(), None
    return None, None


def _classify_category_and_urgency(text: str, default_category: str = "other") -> tuple[str, str, list[str], float]:
    lowered = (text or "").lower()
    scores: dict[str, int] = {}
    for category, keywords in CATEGORY_KEYWORDS.items():
        hits = sum(1 for kw in keywords if re.search(rf"\b{re.escape(kw)}\b", lowered))
        if hits:
            scores[category] = hits

    if scores:
        category = max(scores.items(), key=lambda item: item[1])[0]
        confidence = min(0.95, 0.58 + 0.12 * scores[category])
    else:
        category = default_category if default_category in ALLOWED_RESOURCE_CATEGORIES else "other"
        confidence = 0.45

    urgency = "medium"
    matched_indicators: list[str] = []
    for level in ("critical", "high", "medium", "low"):
        hits = [kw for kw in URGENCY_KEYWORDS[level] if re.search(rf"\b{re.escape(kw)}\b", lowered)]
        if hits:
            if not matched_indicators:
                urgency = level
            matched_indicators.extend(hits)
            if level in ("critical", "high"):
                break

    return category, urgency, matched_indicators[:5], round(confidence, 2)


def analyze_resource_request(
    request_text: str,
    existing_requests: list[dict[str, Any]] | None = None,
    known_places: list[str] | None = None,
    default_category: str = "other",
) -> dict[str, Any]:
    """Extract structured category, quantity, location, urgency, and duplicate risk from a request."""
    text = (request_text or "").strip()
    if not text:
        return {
            "category": default_category if default_category in ALLOWED_RESOURCE_CATEGORIES else "other",
            "resource_name": None,
            "quantity": None,
            "unit": None,
            "city": None,
            "area": None,
            "urgency": "medium",
            "urgency_indicators": [],
            "confidence": 0.3,
            "duplicate_candidate": False,
            "duplicate_of_id": None,
            "duplicate_reason": None,
            "mode": "local-nlp-statistical",
        }

    llm_data, mode = _call_external_llm_json(
        (
            "You extract structured information from WarBridge humanitarian requests. "
            "Return JSON only with keys: category, resource_name, quantity, unit, city, area, "
            "urgency, urgency_indicators, confidence. "
            f"Allowed category: {list(ALLOWED_RESOURCE_CATEGORIES)}. "
            f"Allowed urgency: {list(ALLOWED_URGENCIES)}. Never approve or allocate resources."
        ),
        f"Request text: {text}",
    )

    local_category, local_urgency, indicators, local_conf = _classify_category_and_urgency(text, default_category)
    local_qty, local_unit = _extract_quantity_and_unit(text)
    local_city, local_area = _extract_location(text, known_places)

    if isinstance(llm_data, dict):
        category = llm_data.get("category")
        if category not in ALLOWED_RESOURCE_CATEGORIES:
            category = local_category
        urgency = llm_data.get("urgency")
        if urgency not in ALLOWED_URGENCIES:
            urgency = local_urgency
        raw_qty = llm_data.get("quantity")
        try:
            quantity = int(round(float(raw_qty))) if raw_qty is not None else local_qty
            if quantity is not None and quantity < 0:
                quantity = local_qty
        except (TypeError, ValueError):
            quantity = local_qty
        unit = str(llm_data.get("unit") or local_unit or "").strip() or None
        city = str(llm_data.get("city") or local_city or "").strip() or None
        area = str(llm_data.get("area") or local_area or "").strip() or None
        resource_name = str(llm_data.get("resource_name") or "").strip() or KEY_TO_DISPLAY_CATEGORY.get(category, "Support")
        llm_indicators = llm_data.get("urgency_indicators")
        if isinstance(llm_indicators, list) and llm_indicators:
            indicators = [str(item)[:40] for item in llm_indicators[:5]]
        try:
            confidence = max(0.0, min(1.0, float(llm_data.get("confidence", local_conf))))
        except (TypeError, ValueError):
            confidence = local_conf
    else:
        category = local_category
        urgency = local_urgency
        quantity = local_qty
        unit = local_unit
        city = local_city
        area = local_area
        resource_name = KEY_TO_DISPLAY_CATEGORY.get(category, "Support")
        confidence = local_conf

    duplicate_candidate = False
    duplicate_of_id = None
    duplicate_reason = None
    if existing_requests:
        best_score = 0.0
        best_match = None
        for other in existing_requests:
            other_text = str(other.get("raw_text") or other.get("message") or "").strip()
            if not other_text:
                continue
            sim = _text_similarity(text, other_text)
            same_cat = (other.get("category") or "").lower() == category
            same_city = bool(city and other.get("city") and str(other.get("city")).strip().lower() == city.lower())
            combined = sim + (0.12 if same_cat else 0.0) + (0.12 if same_city else 0.0)
            if combined > best_score:
                best_score = combined
                best_match = other
        if best_match and best_score >= 0.72:
            duplicate_candidate = True
            duplicate_of_id = best_match.get("id")
            duplicate_reason = (
                f"Similar {category.replace('_', ' ')} request #{duplicate_of_id} "
                f"(similarity {min(0.99, round(best_score, 2))})"
            )

    return {
        "category": category,
        "resource_name": resource_name,
        "quantity": quantity,
        "unit": unit,
        "city": city,
        "area": area,
        "urgency": urgency,
        "urgency_indicators": indicators,
        "confidence": round(confidence, 2),
        "duplicate_candidate": duplicate_candidate,
        "duplicate_of_id": duplicate_of_id,
        "duplicate_reason": duplicate_reason,
        "mode": mode,
    }


def analyze_sos_request(message: str, location_text: str, recent_sos: list[dict[str, Any]]) -> dict[str, Any]:
    """Categorise SOS request and detect potential duplicate SOS reports without exposing PII."""
    combined = f"{message or ''} {location_text or ''}".strip()
    lowered = combined.lower()
    if any(word in lowered for word in ("bleed", "unconscious", "injury", "injured", "heart", "ambulance", "medical", "pregnant", "burn")):
        category = "Medical Emergency"
        urgency = "critical"
    elif any(word in lowered for word in ("trapped", "collapse", "fire", "flood", "rescue", "stuck")):
        category = "Rescue / Evacuation"
        urgency = "critical"
    elif any(word in lowered for word in ("violence", "unsafe", "threat", "harass", "missing", "child")):
        category = "Safety / Protection"
        urgency = "critical"
    elif any(word in lowered for word in ("shelter", "bed", "homeless", "stranding", "stranded")):
        category = "Shelter Emergency"
        urgency = "high"
    elif any(word in lowered for word in ("water", "food", "hungry", "thirsty")):
        category = "Food & Water Crisis"
        urgency = "high"
    else:
        category = "General Emergency"
        urgency = "high"

    duplicate_of_id = None
    duplicate_reason = None
    best_sim = 0.0
    for other in recent_sos:
        other_loc = str(other.get("location_text") or "")
        other_msg = str(other.get("message") or "")
        loc_sim = _text_similarity(location_text, other_loc) if (location_text and other_loc and "unavailable" not in location_text.lower()) else 0.0
        msg_sim = _text_similarity(message, other_msg) if (message and other_msg) else 0.0
        score = max(loc_sim, msg_sim, 0.5 * loc_sim + 0.5 * msg_sim)
        if score >= 0.72 and score > best_sim:
            best_sim = score
            duplicate_of_id = other.get("id")
            duplicate_reason = f"Matches active SOS #{duplicate_of_id} in similar area/description ({round(score * 100)}% overlap)"

    return {
        "category": category,
        "urgency": urgency,
        "duplicate_candidate": duplicate_of_id is not None,
        "duplicate_of_id": duplicate_of_id,
        "duplicate_reason": duplicate_reason,
    }


def recommend_resources(
    query: str,
    shelters: list[dict[str, Any]],
    accommodations: list[dict[str, Any]],
    services: list[dict[str, Any]],
) -> dict[str, Any]:
    """Natural-language resource finder that ranks verified shelters, stays, and services."""
    q = (query or "").strip()
    if not q:
        return {
            "query": "",
            "intent": "all",
            "extracted": {"category": None, "city": None, "women_safe": False, "family_friendly": False},
            "recommendations": [],
            "summary": "Enter what you need (for example: 'women-safe shelter in Jaipur' or 'medical clinic').",
            "mode": "local-nlp-statistical",
        }

    known_places = [
        *[str(s.get("city") or "") for s in shelters],
        *[str(s.get("area") or "") for s in shelters],
        *[str(a.get("city") or "") for a in accommodations],
        *[str(a.get("area") or "") for a in accommodations],
        *[str(sv.get("city") or "") for sv in services],
    ]
    analysis = analyze_resource_request(q, known_places=known_places, default_category="other")
    lowered = q.lower()
    wants_women = any(w in lowered for w in ("women", "woman", "female", "mother", "girl", "ladies", "safe"))
    wants_family = any(w in lowered for w in ("family", "children", "kids", "baby", "parents"))
    tokens = _tokenize(q)

    recommendations: list[dict[str, Any]] = []

    for s in shelters:
        score = 1.0
        reasons: list[str] = []
        haystack = f"{s.get('name', '')} {s.get('city', '')} {s.get('area', '')}".lower()
        overlap = tokens & _tokenize(haystack)
        if overlap:
            score += 2.0 * len(overlap)
            reasons.append(f"Matches {', '.join(sorted(overlap)[:3])}")
        if analysis["category"] == "shelter" or any(w in lowered for w in ("shelter", "bed", "sleep", "stay", "camp")):
            score += 2.0
            reasons.append("Verified shelter")
        if wants_women and s.get("women_safe"):
            score += 2.5
            reasons.append("Women-safe shelter")
        elif wants_women and not s.get("women_safe"):
            score -= 1.0
        if wants_family and s.get("family_friendly"):
            score += 2.0
            reasons.append("Family-friendly")
        beds = int(s.get("beds_available") or 0)
        if beds > 0:
            score += min(1.5, beds * 0.2)
            reasons.append(f"{beds} beds available")
        if score > 1.2 or not tokens:
            recommendations.append({
                "listing_type": "shelter",
                "id": s["id"],
                "title": s["name"],
                "city": s["city"],
                "area": s["area"],
                "availability": f"{beds} beds available",
                "score": round(score, 2),
                "reasons": reasons or ["Verified shelter listing"],
            })

    for a in accommodations:
        score = 1.0
        reasons = []
        haystack = f"{a.get('city', '')} {a.get('area', '')} {a.get('description') or ''}".lower()
        overlap = tokens & _tokenize(haystack)
        if overlap:
            score += 2.0 * len(overlap)
            reasons.append(f"Matches {', '.join(sorted(overlap)[:3])}")
        if analysis["category"] == "accommodation" or any(w in lowered for w in ("room", "host", "stay", "accommodation", "house")):
            score += 2.0
            reasons.append("Verified host stay")
        if wants_women and a.get("women_only"):
            score += 2.5
            reasons.append("Women-only stay")
        rooms = int(a.get("rooms_available") or 0)
        if rooms > 0:
            score += min(1.5, rooms * 0.3)
            reasons.append(f"{rooms} rooms available")
        if score > 1.2:
            recommendations.append({
                "listing_type": "accommodation",
                "id": a["id"],
                "title": f"{a['area']}, {a['city']}",
                "city": a["city"],
                "area": a["area"],
                "availability": f"{rooms} rooms available",
                "score": round(score, 2),
                "reasons": reasons or ["Verified host accommodation"],
            })

    cat_map = {
        "food": "Food",
        "drinking_water": "Food",
        "medicine": "Medical",
        "medical_supply": "Healthcare",
        "transport": "Transport",
    }
    target_service_cat = cat_map.get(analysis["category"])
    for sv in services:
        score = 1.0
        reasons = []
        haystack = f"{sv.get('name', '')} {sv.get('category', '')} {sv.get('city', '')}".lower()
        overlap = tokens & _tokenize(haystack)
        if overlap:
            score += 2.0 * len(overlap)
            reasons.append(f"Matches {', '.join(sorted(overlap)[:3])}")
        if target_service_cat and str(sv.get("category", "")).lower() in (target_service_cat.lower(), "healthcare", "medical"):
            if target_service_cat.lower() == str(sv.get("category", "")).lower() or (
                target_service_cat in ("Medical", "Healthcare") and str(sv.get("category", "")).lower() in ("medical", "healthcare")
            ):
                score += 2.5
                reasons.append(f"Category: {sv.get('category')}")
        if score > 1.2:
            recommendations.append({
                "listing_type": "service",
                "id": sv["id"],
                "title": sv["name"],
                "city": sv["city"],
                "area": sv.get("category") or "",
                "availability": sv.get("opening_hours") or "Hours not listed",
                "score": round(score, 2),
                "reasons": reasons or ["Verified community service"],
            })

    recommendations.sort(key=lambda item: item["score"], reverse=True)
    top = recommendations[:8]

    summary = (
        f"Found {len(top)} relevant verified resource(s) matching '{q}'."
        if top
        else f"No verified listings closely matched '{q}'. Try searching by city name or calling 112/181/1098 in urgent situations."
    )

    llm_data, mode = _call_external_llm_json(
        (
            "You summarize search matches for a humanitarian resource finder. "
            "Return JSON with key 'summary' (1-2 clear sentences referencing only the provided listings). "
            "Never invent shelters or medical guarantees."
        ),
        json.dumps({"query": q, "top_matches": top[:5]}),
    )
    if isinstance(llm_data, dict) and isinstance(llm_data.get("summary"), str) and llm_data["summary"].strip():
        summary = llm_data["summary"].strip()[:400]

    return {
        "query": q,
        "intent": analysis["category"],
        "extracted": {
            "category": analysis["category"],
            "city": analysis["city"],
            "quantity": analysis["quantity"],
            "urgency": analysis["urgency"],
            "women_safe": wants_women,
            "family_friendly": wants_family,
        },
        "recommendations": top,
        "summary": summary,
        "mode": mode,
    }


def parse_sms_command(
    sms_text: str,
    shelters: list[dict[str, Any]],
    services: list[dict[str, Any]],
    alerts: list[dict[str, Any]],
) -> dict[str, Any]:
    """Understand structured SMS commands (e.g. SHELTER 04, FOOD 04) and free-text SMS requests."""
    raw = (sms_text or "").strip()
    if not raw:
        raise ValueError("SMS text is required")

    upper = raw.upper()
    code_match = re.match(r"^(SHELTER|FOOD|WATER|MEDICAL|MEDICINE|HYGIENE|CLOTHING|ALERT|ALERTS|SOS|HELP|FIRSTAID)\b(?:\s+(.+))?$", upper)
    known_places = [str(s.get("city") or "") for s in shelters] + [str(sv.get("city") or "") for sv in services]
    extracted = analyze_resource_request(raw, known_places=known_places)

    if code_match:
        command = code_match.group(1)
        arg = (code_match.group(2) or "").strip()
        if command == "SOS":
            intent = "sos_alert"
        elif command in ("ALERT", "ALERTS"):
            intent = "alerts"
        elif command == "FIRSTAID":
            intent = "first_aid"
        elif command == "HELP":
            intent = "help"
        else:
            intent = "resource_request"
            cmd_map = {
                "SHELTER": "shelter",
                "FOOD": "food",
                "WATER": "drinking_water",
                "MEDICAL": "medical_supply",
                "MEDICINE": "medicine",
                "HYGIENE": "hygiene_kit",
                "CLOTHING": "clothing",
            }
            extracted["category"] = cmd_map.get(command, extracted["category"])
            if arg.isdigit():
                extracted["quantity"] = int(arg)
                extracted["unit"] = "beds" if command == "SHELTER" else "units"
    elif "first aid" in raw.lower() or "bleed" in raw.lower() or "burn" in raw.lower():
        intent = "first_aid"
    elif extracted["urgency"] == "critical" and ("sos" in raw.lower() or "trapped" in raw.lower() or "emergency" in raw.lower()):
        intent = "sos_alert"
    else:
        intent = "resource_request"

    # Build concise SMS-ready reply (< 300 chars)
    if intent == "help":
        sms_reply = (
            "WarBridge SMS: Send SHELTER <qty>, FOOD <qty>, WATER <qty>, MEDICAL <city>, "
            "ALERTS, FIRSTAID <injury>, or describe your need & city. Emergency: call 112."
        )
    elif intent == "alerts":
        if alerts:
            top_a = alerts[0]
            sms_reply = f"WarBridge Alert [{top_a.get('type')}]: {top_a.get('title')} - {str(top_a.get('message', ''))[:140]}"
        else:
            sms_reply = "WarBridge: No active crisis alerts right now. Call 112 in emergencies."
    elif intent == "first_aid":
        guide = get_first_aid_guidance(raw, language="en")
        first_step = guide["matched_guides"][0]["steps"][0] if guide["matched_guides"] else "Call 112 immediately."
        title = guide["matched_guides"][0]["title"] if guide["matched_guides"] else "First Aid"
        sms_reply = f"WarBridge FirstAid ({title}): {first_step} Call 112 for urgent care."[:300]
    elif intent == "sos_alert":
        sms_reply = (
            f"WarBridge SOS logged ({extracted['urgency']}). Keep phone reachable. "
            "WarBridge is NOT emergency services—call 112 immediately if in danger."
        )
    else:
        city_filter = (extracted.get("city") or "").lower()
        if extracted["category"] == "shelter":
            matches = [s for s in shelters if not city_filter or city_filter in f"{s.get('city', '')} {s.get('area', '')}".lower()]
            if matches:
                s = matches[0]
                sms_reply = f"WarBridge Shelter: {s['name']} ({s['area']}, {s['city']}) - {s['beds_available']} beds. Request logged."[:300]
            else:
                sms_reply = f"WarBridge: Shelter request logged ({extracted['category']}, qty={extracted['quantity'] or 'N/A'}). Verified NGOs notified."
        else:
            matches = [sv for sv in services if not city_filter or city_filter in str(sv.get("city", "")).lower()]
            if matches:
                sv = matches[0]
                sms_reply = f"WarBridge Service: {sv['name']} ({sv['category']}, {sv['city']}) {sv.get('opening_hours') or ''}. Request logged."[:300]
            else:
                sms_reply = f"WarBridge: Request logged for {KEY_TO_DISPLAY_CATEGORY.get(extracted['category'], 'support')} ({extracted['urgency']} priority)."

    return {
        "raw_text": raw,
        "intent": intent,
        "extracted": extracted,
        "sms_reply": sms_reply,
        "transport": "TextBee / Android SMS Gateway compatible",
    }


def get_first_aid_guidance(situation: str, language: str = "en") -> dict[str, Any]:
    """Match reported situation to medically reviewed first-aid instructions only."""
    text = (situation or "").strip()
    lowered = text.lower()
    scored: list[tuple[int, dict[str, Any]]] = []
    for entry in FIRST_AID_KNOWLEDGE_BASE:
        hits = sum(1 for kw in entry["keywords"] if kw in lowered)
        if hits:
            scored.append((hits, entry))

    llm_pick = None
    mode = "local-nlp-statistical"
    if text:
        guide_ids = [g["id"] for g in FIRST_AID_KNOWLEDGE_BASE]
        llm_data, mode = _call_external_llm_json(
            (
                "You classify a first-aid situation strictly into one of the medically reviewed guide IDs. "
                f"Allowed guide_ids: {guide_ids}. Return JSON: {{\"guide_id\": \"...\", \"summary\": \"...\"}}. "
                "Do not invent medical advice outside selecting the guide."
            ),
            f"Situation: {text}",
        )
        if isinstance(llm_data, dict) and llm_data.get("guide_id") in guide_ids:
            llm_pick = llm_data.get("guide_id")

    scored.sort(key=lambda pair: pair[0], reverse=True)
    selected: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    if llm_pick:
        for entry in FIRST_AID_KNOWLEDGE_BASE:
            if entry["id"] == llm_pick:
                selected.append(entry)
                seen_ids.add(entry["id"])
                break

    for _score, entry in scored:
        if entry["id"] not in seen_ids:
            selected.append(entry)
            seen_ids.add(entry["id"])

    if not selected:
        selected = FIRST_AID_KNOWLEDGE_BASE[:3]

    guides_out = []
    for entry in selected[:3]:
        localized_note = entry["hi_summary"] if language == "hi" else entry["ar_summary"] if language == "ar" else None
        guides_out.append({
            "id": entry["id"],
            "title": entry["title"],
            "injury_category": entry["injury_category"],
            "urgency": entry["urgency"],
            "steps": entry["steps"],
            "do_not": entry["do_not"],
            "localized_summary": localized_note,
            "medically_reviewed": True,
        })

    return {
        "situation": text,
        "language": language,
        "matched_guides": guides_out,
        "disclaimer": (
            "Medically reviewed reference instructions only. AI assists with understanding your description "
            "and retrieving approved guidance; it does not make medical decisions. Call 112 in emergencies."
        ),
        "mode": mode,
    }


def summarize_alerts(alerts: list[dict[str, Any]], language: str = "en") -> dict[str, Any]:
    """Categorise, prioritise, and summarise verified crisis alerts."""
    if not alerts:
        return {
            "summary": "There are no active crisis alerts at this time.",
            "categorised": [],
            "counts_by_type": {},
            "mode": "local-nlp-statistical",
        }

    counts = Counter(str(a.get("type") or "Warning") for a in alerts)
    prioritized = sorted(
        alerts,
        key=lambda a: (0 if a.get("type") == "Warning" else 1 if a.get("type") == "Medical" else 2, str(a.get("created_at") or "")),
    )

    categorised = []
    for a in prioritized:
        msg = str(a.get("message") or "").strip()
        short = msg if len(msg) <= 140 else msg[:137].rstrip() + "..."
        categorised.append({
            "id": a.get("id"),
            "title": a.get("title"),
            "type": a.get("type"),
            "priority": "High" if a.get("type") in ("Warning", "Medical") else "Standard",
            "partner_name": a.get("partner_name"),
            "simplified_message": short,
        })

    bullets = [f"{item['type']}: {item['title']} — {item['simplified_message']}" for item in categorised[:3]]
    summary = f"{len(alerts)} active alert(s): " + " | ".join(bullets)

    llm_data, mode = _call_external_llm_json(
        (
            "Summarize these verified crisis alerts into plain, calm, easy-to-read language "
            f"(target language code: {language}). Return JSON with key 'summary'."
        ),
        json.dumps(categorised),
    )
    if isinstance(llm_data, dict) and isinstance(llm_data.get("summary"), str) and llm_data["summary"].strip():
        summary = llm_data["summary"].strip()[:600]

    return {
        "summary": summary,
        "categorised": categorised,
        "counts_by_type": dict(counts),
        "mode": mode,
    }


def simplify_and_translate_text(text: str, target_language: str = "en") -> dict[str, Any]:
    """Simplify cached offline information and translate when an LLM is available or via structured key summary."""
    cleaned = " ".join((text or "").split())
    if not cleaned:
        raise ValueError("Text is required")

    # Plain-language simplification fallback
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", cleaned) if s.strip()]
    simplified = " ".join(sentences[:3])[:500]
    translated = simplified
    note = "Simplified for quick offline reading."

    if target_language in ("hi", "ar"):
        note = "Simplified locally. Connect an AI provider key for full live translation."

    llm_data, mode = _call_external_llm_json(
        (
            "Simplify this humanitarian information into short, clear plain language and translate it to "
            f"language code '{target_language}'. Return JSON with keys: 'simplified', 'translated'."
        ),
        cleaned[:2000],
    )
    if isinstance(llm_data, dict):
        if isinstance(llm_data.get("simplified"), str) and llm_data["simplified"].strip():
            simplified = llm_data["simplified"].strip()[:600]
        if isinstance(llm_data.get("translated"), str) and llm_data["translated"].strip():
            translated = llm_data["translated"].strip()[:600]
            note = f"Simplified and translated ({target_language})."

    return {
        "simplified": simplified,
        "translated": translated,
        "target_language": target_language,
        "note": note,
        "mode": mode,
    }


def analyze_inventory(items: list[dict[str, Any]], movements: list[dict[str, Any]]) -> dict[str, Any]:
    """Statistical stock-level and burn-rate analysis for Resource Providers."""
    now = datetime.now(timezone.utc)
    movements_by_item: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for m in movements:
        movements_by_item[int(m["item_id"])].append(m)

    low_stock_risks: list[dict[str, Any]] = []
    replenishment_needs: list[dict[str, Any]] = []
    total_consumed_7d = 0

    for item in items:
        item_id = int(item["id"])
        avail = int(item.get("available_quantity") or 0)
        threshold = int(item.get("low_stock_threshold") or 10)
        consumed_total = int(item.get("consumed_quantity") or 0)

        recent_outflow = 0
        for mv in movements_by_item.get(item_id, []):
            if mv.get("movement_type") in ("consume", "allocate"):
                try:
                    ts = datetime.fromisoformat(str(mv["created_at"]).replace("Z", "+00:00"))
                    if (now - ts).total_seconds() <= 7 * 86400:
                        recent_outflow += int(mv.get("quantity") or 0)
                except ValueError:
                    recent_outflow += int(mv.get("quantity") or 0)

        total_consumed_7d += recent_outflow
        daily_rate = recent_outflow / 7.0 if recent_outflow > 0 else (consumed_total / 14.0 if consumed_total > 0 else 0.0)
        days_remaining = round(avail / daily_rate, 1) if daily_rate > 0 else None

        is_low = avail <= threshold
        runs_out_soon = days_remaining is not None and days_remaining <= 5.0
        if is_low or runs_out_soon:
            severity = "Critical" if avail == 0 or (days_remaining is not None and days_remaining <= 2.0) else "Warning"
            reason = (
                "Out of stock" if avail == 0
                else f"Estimated {days_remaining} days left at {round(daily_rate, 1)} {item.get('unit', 'units')}/day"
                if runs_out_soon
                else f"At or below threshold ({avail} <= {threshold})"
            )
            low_stock_risks.append({
                "item_id": item_id,
                "name": item["name"],
                "category": item["category"],
                "available_quantity": avail,
                "threshold": threshold,
                "days_remaining": days_remaining,
                "severity": severity,
                "reason": reason,
            })
            target_stock = max(threshold * 3, int(math.ceil(daily_rate * 14)) if daily_rate > 0 else threshold * 2)
            recommended_add = max(1, target_stock - avail)
            replenishment_needs.append({
                "item_id": item_id,
                "name": item["name"],
                "unit": item.get("unit") or "units",
                "recommended_quantity": recommended_add,
                "reason": f"Replenish to cover ~14-day buffer ({target_stock} {item.get('unit', 'units')})",
            })

    summary = (
        f"Tracked {len(items)} inventory item(s); {len(low_stock_risks)} item(s) flagged for low stock or rapid depletion; "
        f"{total_consumed_7d} units consumed/allocated over the last 7 days."
        if items
        else "No inventory items recorded yet. Add stock items to run statistical depletion analysis."
    )

    return {
        "analyzed_at": utcnow_iso(),
        "total_items": len(items),
        "low_stock_risks": low_stock_risks,
        "replenishment_needs": replenishment_needs,
        "recent_consumption_summary": summary,
        "total_consumed_7d": total_consumed_7d,
        "mode": "local-nlp-statistical",
    }


def optimize_resource_allocations(
    pending_requests: list[dict[str, Any]],
    inventory_items: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Priority-weighted constrained allocation recommender (capacity-safe, coordinator reviews)."""
    remaining_by_item = {int(item["id"]): int(item.get("available_quantity") or 0) for item in inventory_items}
    sorted_requests = sorted(
        pending_requests,
        key=lambda req: (
            -URGENCY_RANK.get(str(req.get("urgency") or "medium").lower(), 2),
            str(req.get("created_at") or ""),
        ),
    )

    suggestions: list[dict[str, Any]] = []
    for req in sorted_requests:
        req_cat = str(req.get("category") or "other").lower()
        req_city = str(req.get("city") or "").strip().lower()
        req_area = str(req.get("area") or "").strip().lower()
        requested_qty = int(req.get("quantity") or 1)
        if requested_qty < 1:
            requested_qty = 1

        candidates: list[tuple[float, dict[str, Any], list[str]]] = []
        for item in inventory_items:
            item_id = int(item["id"])
            avail = remaining_by_item.get(item_id, 0)
            if avail <= 0:
                continue
            item_cat_key = INVENTORY_CATEGORY_TO_KEY.get(item.get("category") or "", "other")
            cat_match = item_cat_key == req_cat or (req_cat in ("medicine", "medical_supply") and item_cat_key in ("medicine", "medical_supply"))
            name_overlap = bool(_tokenize(str(req.get("raw_text") or req.get("resource_name") or "")) & _tokenize(str(item.get("name") or "")))
            if not cat_match and not name_overlap:
                continue

            score = 50.0 if cat_match else 25.0
            reasons = [f"Category match ({item.get('category')})"] if cat_match else ["Keyword match on item name"]
            item_city = str(item.get("city") or "").strip().lower()
            item_area = str(item.get("area") or "").strip().lower()
            if req_city and item_city and req_city == item_city:
                score += 25.0
                reasons.append(f"Same city ({item.get('city')})")
                if req_area and item_area and req_area == item_area:
                    score += 15.0
                    reasons.append(f"Same area ({item.get('area')})")
            elif not req_city or not item_city:
                score += 5.0
            score += URGENCY_RANK.get(str(req.get("urgency") or "medium").lower(), 2) * 5.0
            if avail >= requested_qty:
                score += 10.0
                reasons.append("Full requested quantity available")
            else:
                reasons.append("Partial stock available")
            candidates.append((score, item, reasons))

        if not candidates:
            continue

        candidates.sort(key=lambda entry: entry[0], reverse=True)
        best_score, best_item, reasons = candidates[0]
        best_id = int(best_item["id"])
        avail = remaining_by_item[best_id]
        alloc_qty = min(avail, requested_qty)
        if alloc_qty <= 0:
            continue
        remaining_by_item[best_id] = avail - alloc_qty

        suggestions.append({
            "request_id": int(req["id"]),
            "item_id": best_id,
            "item_name": best_item["name"],
            "item_category": best_item["category"],
            "unit": best_item.get("unit") or "units",
            "provider_id": int(best_item["provider_id"]),
            "location": ", ".join(filter(None, [best_item.get("area"), best_item.get("city")])) or "Warehouse",
            "available_quantity": avail,
            "requested_quantity": requested_qty,
            "suggested_quantity": alloc_qty,
            "remaining_after_allocation": avail - alloc_qty,
            "score": round(best_score, 1),
            "rationale": "; ".join(reasons),
        })

    return suggestions


def analyze_provider_capacity(
    shelters: list[dict[str, Any]],
    accommodations: list[dict[str, Any]],
    services: list[dict[str, Any]],
    pending_requests: list[dict[str, Any]],
) -> dict[str, Any]:
    """Analyse Service & Capacity trends and suggest inter-facility referrals."""
    alerts: list[dict[str, Any]] = []
    for s in shelters:
        beds = int(s.get("beds_available") or 0)
        if not s.get("closed") and beds <= 2:
            alerts.append({
                "facility_type": "shelter",
                "id": s["id"],
                "name": s["name"],
                "city": s["city"],
                "status": "Critical" if beds == 0 else "Near capacity",
                "detail": f"Only {beds} bed(s) remaining.",
            })
    for a in accommodations:
        total = max(1, int(a.get("rooms") or 1))
        avail = int(a.get("rooms_available") or 0)
        util = round(((total - avail) / total) * 100)
        if not a.get("closed") and (avail <= 1 or util >= 80):
            alerts.append({
                "facility_type": "accommodation",
                "id": a["id"],
                "name": f"{a['area']}, {a['city']}",
                "city": a["city"],
                "status": "Full" if avail == 0 else "High occupancy",
                "detail": f"{avail}/{total} room(s) available ({util}% occupied).",
            })

    return {
        "total_shelters": len(shelters),
        "total_accommodations": len(accommodations),
        "total_services": len(services),
        "pending_demand": len(pending_requests),
        "capacity_warnings": alerts,
        "summary": (
            f"Monitoring {len(shelters)} shelter(s), {len(accommodations)} host stay(s), and {len(services)} service(s). "
            f"{len(alerts)} facility capacity warning(s) detected."
        ),
    }


def refer_civilian_to_facilities(
    intake_text: str,
    shelters: list[dict[str, Any]],
    accommodations: list[dict[str, Any]],
    services: list[dict[str, Any]],
) -> dict[str, Any]:
    """Service Provider intake & inter-facility referral assistant."""
    rec = recommend_resources(intake_text, shelters, accommodations, services)
    alternatives = [
        item for item in rec["recommendations"]
        if item["listing_type"] in ("shelter", "accommodation", "service")
    ]
    return {
        "intake_text": intake_text,
        "extracted": rec["extracted"],
        "recommended_facilities": alternatives[:5],
        "inter_facility_alternatives": alternatives[1:5],
        "summary": rec["summary"],
        "mode": rec["mode"],
    }


def analyze_verification_documents(
    partner: dict[str, Any],
    documents: list[dict[str, Any]],
) -> dict[str, Any]:
    """Extract org name, registration number, address from documents & compare with registration details."""
    if not documents:
        return {
            "has_documents": False,
            "uploaded_documents": [],
            "extracted_org_name": None,
            "extracted_registration_number": None,
            "extracted_address": None,
            "address_comparison": "No documents uploaded to compare.",
            "missing_document_warnings": [
                "No registration certificate or supporting document text has been submitted yet."
            ],
            "inconsistency_warnings": [],
            "verification_summary": (
                "Awaiting partner document submission. Administrators must confirm registration, "
                "references, and contact details manually before approving."
            ),
            "mode": "local-nlp-statistical",
        }

    combined_text = "\n".join(str(d.get("document_text") or "") for d in documents)
    submitted_reg = next((d.get("submitted_reg_number") for d in documents if d.get("submitted_reg_number")), None)
    submitted_addr = next((d.get("submitted_address") for d in documents if d.get("submitted_address")), None)

    reg_match = re.search(
        r"(?:reg(?:istration)?(?:\s*no\.?|\s*number|\s*id)?|ngo\s*id|license)\s*[:#-]?\s*([A-Z0-9/-]{4,30})",
        combined_text,
        re.IGNORECASE,
    )
    name_match = re.search(
        r"(?:organisation|organization|entity|name)\s*[:#-]\s*([A-Za-z0-9 &.,'-]{3,80})",
        combined_text,
        re.IGNORECASE,
    )
    addr_match = re.search(
        r"(?:address|location|office)\s*[:#-]\s*([^\n]{5,140})",
        combined_text,
        re.IGNORECASE,
    )

    extracted_reg = reg_match.group(1).strip() if reg_match else submitted_reg
    extracted_name = name_match.group(1).strip() if name_match else None
    extracted_addr = addr_match.group(1).strip() if addr_match else submitted_addr

    llm_data, mode = _call_external_llm_json(
        (
            "Extract organisation verification details from document text and compare with form details. "
            "Return JSON keys: extracted_org_name, extracted_registration_number, extracted_address, "
            "verification_summary. Never claim an organisation is verified or genuine."
        ),
        json.dumps({
            "registered_name": partner.get("name"),
            "registered_role": partner.get("role"),
            "submitted_reg_number": submitted_reg,
            "submitted_address": submitted_addr,
            "document_text": combined_text[:2500],
        }),
    )
    if isinstance(llm_data, dict):
        extracted_name = llm_data.get("extracted_org_name") or extracted_name
        extracted_reg = llm_data.get("extracted_registration_number") or extracted_reg
        extracted_addr = llm_data.get("extracted_address") or extracted_addr

    if not extracted_name and partner.get("name"):
        if str(partner["name"]).lower() in combined_text.lower():
            extracted_name = partner["name"]

    missing_warnings: list[str] = []
    inconsistency_warnings: list[str] = []
    doc_types = {str(d.get("document_type") or "").lower() for d in documents}
    if not any("registration" in t or "license" in t or "certificate" in t for t in doc_types):
        missing_warnings.append("Registration certificate not explicitly labeled among uploaded documents.")
    if not extracted_reg:
        missing_warnings.append("Could not detect an official registration number in the document text.")
    if not extracted_addr:
        missing_warnings.append("No street or office address detected in the submitted documents.")

    if extracted_name and partner.get("name"):
        sim = _text_similarity(extracted_name, str(partner["name"]))
        if sim < 0.55:
            inconsistency_warnings.append(
                f"Document organisation name ('{extracted_name}') differs from registered account name ('{partner['name']}')."
            )
    if submitted_reg and extracted_reg and submitted_reg.strip().upper() != extracted_reg.strip().upper():
        inconsistency_warnings.append(
            f"Submitted registration number ('{submitted_reg}') does not match extracted number ('{extracted_reg}')."
        )

    if submitted_addr and extracted_addr:
        addr_sim = _text_similarity(submitted_addr, extracted_addr)
        if addr_sim >= 0.7:
            address_comparison = f"Matches submitted address ({round(addr_sim * 100)}% similarity)."
        else:
            address_comparison = f"Partial or mismatched address ({round(addr_sim * 100)}% similarity)."
            inconsistency_warnings.append("Document address differs from the registration form address.")
    elif extracted_addr:
        address_comparison = f"Extracted '{extracted_addr}' (no separate form address provided to compare)."
    else:
        address_comparison = "No address available for comparison."

    if isinstance(llm_data, dict) and isinstance(llm_data.get("verification_summary"), str) and llm_data["verification_summary"].strip():
        summary = llm_data["verification_summary"].strip()[:500]
    else:
        issue_count = len(missing_warnings) + len(inconsistency_warnings)
        summary = (
            f"Reviewed {len(documents)} document(s) for {partner.get('name')}. "
            + (
                f"Flagged {issue_count} warning(s) requiring manual verification."
                if issue_count
                else "Extracted fields align with submitted registration details. Final approval remains a manual admin decision."
            )
        )

    return {
        "has_documents": True,
        "uploaded_documents": [
            {
                "id": d["id"],
                "document_type": d["document_type"],
                "document_name": d["document_name"],
                "created_at": d["created_at"],
            }
            for d in documents
        ],
        "extracted_org_name": extracted_name,
        "extracted_registration_number": extracted_reg,
        "extracted_address": extracted_addr,
        "address_comparison": address_comparison,
        "missing_document_warnings": missing_warnings,
        "inconsistency_warnings": inconsistency_warnings,
        "verification_summary": summary,
        "mode": mode,
    }


def build_request_intelligence(
    help_requests: list[dict[str, Any]],
    resource_requests: list[dict[str, Any]],
    inventory_items: list[dict[str, Any]],
) -> dict[str, Any]:
    """Group requests by area & category, highlight urgent & duplicate clusters, compute gaps."""
    by_category: Counter[str] = Counter()
    by_area: Counter[str] = Counter()
    by_urgency: Counter[str] = Counter()
    duplicate_clusters: list[dict[str, Any]] = []
    urgent_items: list[dict[str, Any]] = []

    all_items: list[dict[str, Any]] = []
    for hr in help_requests:
        if hr.get("status") in ("Cancelled", "Rejected"):
            continue
        cat = "sos" if hr.get("is_sos") else (hr.get("ai_category") or hr.get("type") or "shelter")
        urg = hr.get("ai_urgency") or ("critical" if hr.get("is_sos") else "medium")
        loc = hr.get("location_text") or "Unspecified area"
        all_items.append({"source": "help_request", "id": hr["id"], "category": cat, "urgency": urg, "area": loc, "status": hr["status"], "duplicate_of": hr.get("ai_duplicate_of")})

    for rr in resource_requests:
        if rr.get("status") in ("Cancelled", "Rejected"):
            continue
        cat = rr.get("category") or "other"
        urg = rr.get("urgency") or "medium"
        loc = rr.get("city") or rr.get("area") or "Unspecified area"
        all_items.append({"source": "resource_request", "id": rr["id"], "category": cat, "urgency": urg, "area": loc, "status": rr["status"], "duplicate_of": rr.get("duplicate_of_id"), "quantity": rr.get("quantity")})

    for item in all_items:
        by_category[item["category"]] += 1
        by_area[item["area"]] += 1
        by_urgency[item["urgency"]] += 1
        if item["urgency"] in ("critical", "high") and item["status"] in ("Pending", "Escalated"):
            urgent_items.append(item)
        if item.get("duplicate_of"):
            duplicate_clusters.append(item)

    supply_by_cat: Counter[str] = Counter()
    for inv in inventory_items:
        key = INVENTORY_CATEGORY_TO_KEY.get(inv.get("category") or "", "other")
        supply_by_cat[key] += int(inv.get("available_quantity") or 0)

    demand_by_cat: Counter[str] = Counter()
    for rr in resource_requests:
        if rr.get("status") == "Pending":
            demand_by_cat[rr.get("category") or "other"] += int(rr.get("quantity") or 1)

    supply_demand_gaps = []
    for cat in sorted(set(demand_by_cat) | set(supply_by_cat)):
        dem = demand_by_cat.get(cat, 0)
        sup = supply_by_cat.get(cat, 0)
        if dem > sup or dem > 0:
            supply_demand_gaps.append({
                "category": KEY_TO_DISPLAY_CATEGORY.get(cat, cat),
                "pending_demand_units": dem,
                "available_supply_units": sup,
                "gap": max(0, dem - sup),
            })

    return {
        "total_active_requests": len(all_items),
        "by_category": dict(by_category),
        "by_area": [{"area": area, "count": count} for area, count in by_area.most_common(8)],
        "by_urgency": dict(by_urgency),
        "urgent_requests": urgent_items[:10],
        "duplicate_candidates": duplicate_clusters[:10],
        "supply_demand_gaps": supply_demand_gaps,
    }


def detect_anomalies(
    sos_rows: list[dict[str, Any]],
    resource_requests: list[dict[str, Any]],
    shelters: list[dict[str, Any]],
    accommodations: list[dict[str, Any]],
    partners: list[dict[str, Any]],
    inventory_items: list[dict[str, Any]],
) -> dict[str, Any]:
    """Rule-based and statistical anomaly detection across SOS, demand, capacity, and partner staleness."""
    now = datetime.now(timezone.utc)
    anomalies: list[dict[str, Any]] = []

    # 1. Unusual SOS spikes by area or 24h volume
    recent_sos_24h = 0
    sos_by_area: Counter[str] = Counter()
    for sos in sos_rows:
        if sos.get("status") in ("Pending", "Accepted", "Escalated"):
            loc = (sos.get("location_text") or "Unspecified").strip()
            if "unavailable" not in loc.lower():
                sos_by_area[loc] += 1
        try:
            created = datetime.fromisoformat(str(sos["created_at"]).replace("Z", "+00:00"))
            if (now - created).total_seconds() <= 86400:
                recent_sos_24h += 1
        except ValueError:
            pass

    if recent_sos_24h >= 3:
        anomalies.append({
            "type": "sos_volume_spike",
            "severity": "critical",
            "title": "Elevated 24-hour SOS volume",
            "detail": f"{recent_sos_24h} SOS request(s) submitted in the last 24 hours.",
        })
    if sos_by_area:
        area_counts = list(sos_by_area.values())
        mean_sos = statistics.mean(area_counts)
        stdev_sos = statistics.pstdev(area_counts) if len(area_counts) > 1 else 0.0
        for area, cnt in sos_by_area.items():
            if cnt >= 2 and (len(area_counts) == 1 or cnt >= mean_sos + max(1.0, stdev_sos)):
                anomalies.append({
                    "type": "sos_area_cluster",
                    "severity": "high",
                    "title": f"SOS cluster in {area}",
                    "detail": f"{cnt} unresolved SOS request(s) concentrated around {area}.",
                })

    # 2. Sudden demand surge in food or medical supplies
    cat_24h: Counter[str] = Counter()
    for rr in resource_requests:
        try:
            created = datetime.fromisoformat(str(rr["created_at"]).replace("Z", "+00:00"))
            if (now - created).total_seconds() <= 86400:
                cat_24h[rr.get("category") or "other"] += 1
        except ValueError:
            pass
    for cat in ("food", "drinking_water", "medicine", "medical_supply"):
        if cat_24h[cat] >= 3:
            anomalies.append({
                "type": "demand_spike",
                "severity": "high",
                "title": f"Demand surge: {KEY_TO_DISPLAY_CATEGORY.get(cat, cat)}",
                "detail": f"{cat_24h[cat]} incoming requests in the last 24 hours.",
            })

    # 3. Shelter / accommodation near or at zero capacity
    for s in shelters:
        if not s.get("closed") and not s.get("blocked") and s.get("verified") and int(s.get("beds_available") or 0) <= 2:
            anomalies.append({
                "type": "shelter_capacity_warning",
                "severity": "high" if int(s.get("beds_available") or 0) == 0 else "medium",
                "title": f"Shelter nearing full capacity: {s['name']}",
                "detail": f"{s['beds_available']} bed(s) left in {s['city']}.",
            })
    for a in accommodations:
        total = max(1, int(a.get("rooms") or 1))
        avail = int(a.get("rooms_available") or 0)
        if not a.get("closed") and not a.get("blocked") and a.get("verified") and (avail == 0 or avail / total <= 0.25):
            anomalies.append({
                "type": "accommodation_capacity_warning",
                "severity": "medium",
                "title": f"Host stay nearing capacity: {a['area']}, {a['city']}",
                "detail": f"{avail} of {total} room(s) remaining.",
            })

    # 4. Stale partner availability (>7 days since last listing/inventory update)
    inv_latest_by_partner: dict[int, str] = {}
    for inv in inventory_items:
        pid = int(inv["provider_id"])
        ts = str(inv.get("updated_at") or "")
        if ts > inv_latest_by_partner.get(pid, ""):
            inv_latest_by_partner[pid] = ts
        if int(inv.get("available_quantity") or 0) <= int(inv.get("low_stock_threshold") or 10):
            anomalies.append({
                "type": "inventory_low_stock",
                "severity": "medium",
                "title": f"Low inventory stock: {inv['name']}",
                "detail": f"Only {inv['available_quantity']} {inv.get('unit', 'units')} available.",
            })

    for partner in partners:
        if not partner.get("verified") or partner.get("blocked"):
            continue
        pid = int(partner["id"])
        last_update = inv_latest_by_partner.get(pid) or str(partner.get("created_at") or "")
        try:
            dt = datetime.fromisoformat(last_update.replace("Z", "+00:00"))
            days_old = (now - dt).days
            if days_old >= 7:
                anomalies.append({
                    "type": "stale_partner_update",
                    "severity": "low",
                    "title": f"Stale partner availability: {partner['name']}",
                    "detail": f"No inventory update recorded in {days_old} day(s).",
                })
        except ValueError:
            pass

    return {
        "checked_at": utcnow_iso(),
        "anomaly_count": len(anomalies),
        "anomalies": anomalies,
        "summary": (
            f"Detected {len(anomalies)} operational anomaly signal(s) across SOS, demand, capacity, and partner freshness."
            if anomalies
            else "All monitored SOS, demand, capacity, and partner freshness thresholds are within normal bounds."
        ),
        "mode": "local-nlp-statistical",
    }


def answer_admin_question(
    question: str,
    context: dict[str, Any],
) -> dict[str, Any]:
    """Read-only database-grounded Admin Assistant answering operational questions."""
    q = (question or "").strip()
    if not q:
        raise ValueError("Question is required")

    lowered = q.lower()
    shelters = context.get("shelters", [])
    sos_rows = context.get("sos_rows", [])
    resource_requests = context.get("resource_requests", [])
    help_requests = context.get("help_requests", [])
    partners = context.get("partners", [])
    inventory_items = context.get("inventory_items", [])

    evidence: list[dict[str, Any]] = []
    answer = ""

    if "food" in lowered or ("demand" in lowered and ("area" in lowered or "highest" in lowered)):
        area_counts: Counter[str] = Counter()
        for rr in resource_requests:
            if rr.get("status") in ("Pending", "Allocated"):
                if "food" not in lowered or rr.get("category") == "food":
                    area = rr.get("city") or rr.get("area") or "Unspecified area"
                    area_counts[area] += int(rr.get("quantity") or 1)
        for hr in help_requests:
            if not hr.get("is_sos") and hr.get("status") == "Pending" and "food" not in lowered:
                area_counts[hr.get("location_text") or "Unspecified area"] += 1
        top = area_counts.most_common(5)
        evidence = [{"area": area, "demand_units": count} for area, count in top]
        if top:
            formatted = ", ".join(f"{area} ({count})" for area, count in top)
            answer = f"Highest demand areas{' for food' if 'food' in lowered else ''}: {formatted}."
        else:
            answer = f"No pending{' food' if 'food' in lowered else ''} demand requests are currently recorded."

    elif "sos" in lowered:
        pending_sos = [s for s in sos_rows if s.get("status") in ("Pending", "Escalated", "Accepted")]
        evidence = [
            {
                "id": s["id"],
                "status": s["status"],
                "category": s.get("ai_category") or "Emergency",
                "created_at": s["created_at"],
                "location": s.get("location_text") if s.get("status") == "Escalated" else "Private until escalated/claimed",
            }
            for s in pending_sos[:10]
        ]
        answer = (
            f"There are {len(pending_sos)} unresolved SOS request(s) "
            f"({sum(1 for s in pending_sos if s['status'] == 'Pending')} Pending, "
            f"{sum(1 for s in pending_sos if s['status'] == 'Escalated')} Escalated, "
            f"{sum(1 for s in pending_sos if s['status'] == 'Accepted')} Accepted/Claimed)."
        )

    elif "shelter" in lowered or "capacity" in lowered or "full" in lowered:
        near_full = [
            {
                "id": s["id"],
                "name": s["name"],
                "city": s["city"],
                "beds_available": s["beds_available"],
            }
            for s in shelters
            if not s.get("closed") and not s.get("blocked") and int(s.get("beds_available") or 0) <= 3
        ]
        evidence = near_full[:10]
        if near_full:
            names = ", ".join(f"{s['name']} ({s['beds_available']} beds)" for s in near_full[:5])
            answer = f"{len(near_full)} shelter(s) are nearing capacity (<=3 beds available): {names}."
        else:
            answer = f"All {len(shelters)} active shelter(s) currently have more than 3 beds available."

    elif "ngo" in lowered or "inventory" in lowered or "updated" in lowered:
        now = datetime.now(timezone.utc)
        inv_by_ngo: dict[int, str] = {}
        for inv in inventory_items:
            pid = int(inv["provider_id"])
            ts = str(inv.get("updated_at") or "")
            if ts > inv_by_ngo.get(pid, ""):
                inv_by_ngo[pid] = ts
        stale = []
        for p in partners:
            if p.get("role") != "NGO" or not p.get("verified"):
                continue
            last_inv = inv_by_ngo.get(int(p["id"]))
            if not last_inv:
                stale.append({"id": p["id"], "name": p["name"], "status": "No inventory recorded yet"})
            else:
                try:
                    days = (now - datetime.fromisoformat(last_inv.replace("Z", "+00:00"))).days
                    if days >= 3:
                        stale.append({"id": p["id"], "name": p["name"], "last_updated": last_inv, "days_ago": days})
                except ValueError:
                    pass
        evidence = stale[:10]
        if stale:
            answer = f"{len(stale)} verified NGO(s) have missing or outdated inventory updates: {', '.join(s['name'] for s in stale[:5])}."
        else:
            answer = "All verified NGOs have recently updated their inventory."

    else:
        # Today's unfulfilled requests & general operational summary
        today_prefix = datetime.now(timezone.utc).date().isoformat()
        unfulfilled_hr = [hr for hr in help_requests if not hr.get("is_sos") and hr.get("status") == "Pending"]
        unfulfilled_rr = [rr for rr in resource_requests if rr.get("status") == "Pending"]
        today_hr = [hr for hr in unfulfilled_hr if str(hr.get("created_at") or "").startswith(today_prefix)]
        today_rr = [rr for rr in unfulfilled_rr if str(rr.get("created_at") or "").startswith(today_prefix)]
        evidence = [
            {"metric": "Pending help requests (all)", "value": len(unfulfilled_hr)},
            {"metric": "Pending resource requests (all)", "value": len(unfulfilled_rr)},
            {"metric": "Created today (unfulfilled)", "value": len(today_hr) + len(today_rr)},
            {"metric": "Unresolved SOS", "value": sum(1 for s in sos_rows if s.get("status") in ("Pending", "Accepted", "Escalated"))},
            {"metric": "Active shelters", "value": len(shelters)},
        ]
        answer = (
            f"Summary: {len(unfulfilled_hr)} pending shelter/stay request(s) and {len(unfulfilled_rr)} pending resource request(s) "
            f"({len(today_hr) + len(today_rr)} created today), plus {evidence[3]['value']} unresolved SOS request(s)."
        )

    llm_data, mode = _call_external_llm_json(
        (
            "You are WarBridge's read-only Admin Database Assistant. Answer the administrator's question "
            "concisely using ONLY the provided database evidence JSON. Never invent rows or numbers. "
            "Return JSON with key 'answer'."
        ),
        json.dumps({"question": q, "baseline_answer": answer, "evidence": evidence}),
    )
    if isinstance(llm_data, dict) and isinstance(llm_data.get("answer"), str) and llm_data["answer"].strip():
        answer = llm_data["answer"].strip()[:800]

    return {
        "question": q,
        "answer": answer,
        "evidence": evidence,
        "read_only": True,
        "mode": mode,
    }


def generate_admin_report(
    date_range: str,
    report_type: str,
    start_date: str | None,
    end_date: str | None,
    snapshot: dict[str, Any],
) -> dict[str, Any]:
    """Generate structured, downloadable administrative summary reports."""
    now = datetime.now(timezone.utc)
    if date_range == "weekly":
        cutoff = (now - timedelta(days=7)).isoformat()
    elif date_range == "custom" and start_date:
        cutoff = f"{start_date}T00:00:00+00:00"
    else:
        cutoff = (now - timedelta(days=1)).isoformat()
    upper_cutoff = f"{end_date}T23:59:59+00:00" if (date_range == "custom" and end_date) else now.isoformat()

    def in_window(ts: str | None) -> bool:
        if not ts:
            return False
        return cutoff <= ts <= upper_cutoff

    help_requests = [r for r in snapshot.get("help_requests", []) if in_window(r.get("created_at"))]
    resource_requests = [r for r in snapshot.get("resource_requests", []) if in_window(r.get("created_at"))]
    sos_list = [r for r in help_requests if r.get("is_sos")]
    non_sos = [r for r in help_requests if not r.get("is_sos")]
    allocations = [a for a in snapshot.get("allocations", []) if in_window(a.get("created_at"))]
    inventory = snapshot.get("inventory_items", [])
    intelligence = build_request_intelligence(snapshot.get("help_requests", []), snapshot.get("resource_requests", []), inventory)

    metrics = {
        "window_start": cutoff[:10],
        "window_end": upper_cutoff[:10],
        "report_type": report_type or "Summary",
        "shelter_and_stay_requests": len(non_sos),
        "resource_requests": len(resource_requests),
        "sos_requests": len(sos_list),
        "allocations_created": len(allocations),
        "allocations_approved": sum(1 for a in allocations if a.get("status") in ("Approved", "Dispatched")),
        "unresolved_requests": sum(1 for r in snapshot.get("help_requests", []) if r.get("status") == "Pending")
        + sum(1 for r in snapshot.get("resource_requests", []) if r.get("status") == "Pending"),
        "supply_demand_gaps": intelligence["supply_demand_gaps"],
    }

    summary = (
        f"WarBridge {report_type or 'Activity'} Report ({metrics['window_start']} to {metrics['window_end']}): "
        f"{metrics['shelter_and_stay_requests']} shelter/stay request(s), {metrics['resource_requests']} resource request(s), "
        f"{metrics['sos_requests']} SOS submission(s), and {metrics['allocations_approved']} approved allocation(s). "
        f"Currently {metrics['unresolved_requests']} total unresolved request(s)."
    )

    llm_data, mode = _call_external_llm_json(
        (
            "Turn these WarBridge operational statistics into a concise executive summary paragraph for administrators. "
            "Return JSON with key 'summary'. Only cite numbers present in the input."
        ),
        json.dumps(metrics),
    )
    if isinstance(llm_data, dict) and isinstance(llm_data.get("summary"), str) and llm_data["summary"].strip():
        summary = llm_data["summary"].strip()[:1000]

    gap_lines = "\n".join(
        f"- {g['category']}: demand {g['pending_demand_units']} vs supply {g['available_supply_units']} (gap: {g['gap']})"
        for g in metrics["supply_demand_gaps"]
    ) or "- No pending supply-demand gaps detected."

    markdown = (
        f"# WarBridge {metrics['report_type']} Report\n"
        f"**Period:** {metrics['window_start']} to {metrics['window_end']}\n"
        f"**Generated at:** {utcnow_iso()}\n\n"
        f"## Executive Summary\n{summary}\n\n"
        f"## Key Metrics\n"
        f"- Shelter & Stay Requests: {metrics['shelter_and_stay_requests']}\n"
        f"- Civilian Resource Requests: {metrics['resource_requests']}\n"
        f"- SOS Submissions: {metrics['sos_requests']}\n"
        f"- Allocations Created / Approved: {metrics['allocations_created']} / {metrics['allocations_approved']}\n"
        f"- Total Unresolved Requests: {metrics['unresolved_requests']}\n\n"
        f"## Supply-Demand Gaps\n{gap_lines}\n"
    )

    return {
        "generated_at": utcnow_iso(),
        "date_range": date_range,
        "report_type": metrics["report_type"],
        "metrics": metrics,
        "summary": summary,
        "markdown": markdown,
        "mode": mode,
    }
