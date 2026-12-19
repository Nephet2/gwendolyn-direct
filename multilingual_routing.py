"""Multilingual routing for Gwendolyn Direct (starting with Bulgarian / Cyrillic).

Provides Unicode-safe normalization, read-only / prohibition detection,
conversational vs. control intent classification, deterministic fast-path
Vector command parsing, and minimal tool-subset selection for non-English
utterances (including mixed-script utterances that combine Bulgarian verbs
with English Vector profile names like "Превключи на Prostate Focus").
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

CYRILLIC_RE = re.compile(r"[\u0400-\u04FF]")


def has_cyrillic(text: str) -> bool:
    return bool(text and CYRILLIC_RE.search(text))


def norm_unicode(text: str) -> str:
    """Lowercase and normalize text while preserving Unicode letters and digits."""
    return re.sub(r"[^\w]+", " ", (text or "").lower(), flags=re.UNICODE).replace("_", " ").strip()


# ---------------------------------------------------------------------------
# Bulgarian Read-Only / Diagnostic / Prohibition Detection
# ---------------------------------------------------------------------------
BG_READ_ONLY_RE = re.compile(
    r"(?:"
    # Explicit prohibitions ("do not change/execute/propose/touch...")
    r"\b(?:не\s+(?:променяй|пипай|изпълнявай|прилагай|предлагай|прави\s+промени|задавай|превключвай|включвай|изключвай|спирай|пускай|увеличавай|намалявай|регулирай))\b"
    r"|\b(?:без\s+(?:промени|действия|команди|да\s+(?:променяш|правиш|изпълняваш|прилагаш|предлагаш|пипаш)))\b"
    r"|\b(?:само\s+за\s+четене|само\s+(?:провери|докладвай|кажи|покажи))\b"
    r"|\b(?:остави\s+(?:всичко|настройките|състоянието|вектора|vector|го)\s*(?:както\s+е|непроменено|така|на\s+мира)?)\b"
    r"|\b(?:запази\s+(?:всичко|настройките|текущото\s+състояние)\s*(?:както\s+е|непроменено)?)\b"
    # Diagnostic / status queries
    r"|\b(?:докладвай|провери|потвърди|изброй|опиши|покажи\s+ми|кажи\s+ми)\s+(?:дали|какво|какъв|каква|какви|кой|коя|кои|текущото|текущия|текущата|състоянието|статуса|наличните|профилите|връзката)\b"
    r"|^(?:какво|какъв|каква|какви|кой|коя|кое|кои)\s+(?:е|са|беше|бяха|профили|текстура|вариация|фокус|състояние|статус|темпо|настройки)\b"
    r"|\b(?:какво\s+е|какви\s+са)\s+(?:текущото\s+|активното\s+|наличните\s+)?(?:състояние|статус|текстура|вариация|фокус|горен\s+фокус|долен\s+фокус|профили|темпо|силата|интензивността)\b"
    r"|\b(?:работи\s+ли|спрян\s+ли\s+е|спряно\s+ли\s+е|включен\s+ли\s+е|включено\s+ли\s+е|активен\s+ли\s+е|активно\s+ли\s+е|свързан\s+ли\s+е|свързано\s+ли\s+е)\b"
    r"|\b(?:в\s+неутрално\s+ли|в\s+неутрален\s+режим\s+ли)\b"
    r"|\b(?:дали\s+(?:vector|вектор|векторът|restim|простат|първичн|вторичн|изходът|rolling\s+variety|depth\s+spread|moving\s+focus))\b"
    # Retrospective verification ("did you actually execute/change...?")
    r"|\b(?:наистина\s+ли|изпълни\s+ли|промени\s+ли|превключи\s+ли|увеличи\s+ли|намали\s+ли|приложи\s+ли|направи\s+ли)\b"
    r"|\b(?:по\s+рано\s+(?:каза|спомена|твърдеше)|преди\s+малко\s+(?:каза|спомена))\b"
    r"|\b(?:записи(?:те)?\s+за\s+изпълнение|история(?:та)?\s+на\s+командите|потвърди\s+срещу)\b"
    r")",
    re.I | re.UNICODE,
)


def is_read_only_or_prohibited(text: str) -> bool:
    if not has_cyrillic(text):
        return False
    t = norm_unicode(text)
    return bool(t and BG_READ_ONLY_RE.search(t))


def diagnostic_intents(text: str) -> Dict[str, bool]:
    """Detect which factual diagnostic sections a Bulgarian read-only query asks for."""
    if not has_cyrillic(text):
        return {"asks_status": False, "asks_profiles": False, "asks_history": False}
    t = norm_unicode(text)
    asks_profiles = bool(re.search(
        r"\b(?:профил|профили|профилите|текстур|вариаци|symphony|налични|наличните|записани)\b.*\b(?:налични|наличните|достъпни|записани|в\s+момента|какви|кои)\b"
        r"|\b(?:какви|кои|изброй|покажи)\b.*\b(?:профил|профили|текстур|вариаци|symphony)\b",
        t,
        re.UNICODE,
    ))
    asks_history = bool(re.search(
        r"\b(?:промени\s+ли\s+нещо|какво\s+(?:точно\s+)?изпълни|наистина\s+ли\s+изпълни|"
        r"изпълни\s+ли|записи(?:те)?\s+за\s+изпълнение|история(?:та)?\s+на\s+командите|"
        r"остава\s+(?:само\s+)?предложение)\b",
        t,
        re.UNICODE,
    ))
    asks_status = bool(re.search(
        r"\b(?:състояние|състоянието|статус|статуса|работи\s+ли|спрян\s+ли|включен\s+ли|"
        r"свързан\s+ли|връзка|връзката|изходът|restim|vector|вектор)\b",
        t,
        re.UNICODE,
    ))
    return {
        "asks_status": asks_status,
        "asks_profiles": asks_profiles,
        "asks_history": asks_history,
    }


# ---------------------------------------------------------------------------
# Bulgarian Presence, Approvals & Control Intent
# ---------------------------------------------------------------------------
BG_PRESENCE_RE = re.compile(
    r"^(?:(?:гуендолин|gwendolyn|наташа|natasha)\s+)?(?:тук\s+ли\s+си|още\s+ли\s+си\s+тук|чуваш\s+ли\s+ме|слушаш\s+ли\s+ме)$",
    re.I | re.UNICODE,
)

BG_APPROVAL_RE = re.compile(
    r"^(?:да|да\s+моля|давай|направи\s+го|приложи\s+го|продължи|съгласен\s+съм|добре\s+направи\s+го|може\s+ли\s+да\s+го\s+направиш|хайде)$",
    re.I | re.UNICODE,
)

BG_CONVERSATION_ONLY_RE = re.compile(
    r"\b(?:разкажи|опиши|история|приказка|поговорим|разговор|тема|обясни|представи\s+си|помниш\s+ли|защо)\b",
    re.I | re.UNICODE,
)

BG_CONTROL_VERB_RE = re.compile(
    r"\b(?:превключ\w*|смен\w*|слож\w*|зада\w*|мин\w*\s+на|насоч\w*|премест\w*|настро\w*|промен\w*|"
    r"увелич\w*|повиш\w*|вдигн\w*|намал\w*|пониж\w*|свал\w*|възстанов\w*|нулир\w*|върн\w*|"
    r"прилож\w*|включ\w*|изключ\w*|активир\w*|деактивир\w*|пусн\w*|стартир\w*|спр\w*|паузир\w*|продълж\w*|"
    r"стесн\w*|скъс\w*|разшир\w*|удълж\w*|удво\w*|наполовина|използва\w*|направ\w*|дай)\b",
    re.I | re.UNICODE,
)

BG_CONTROL_DIM_RE = re.compile(
    r"\b(?:vector|вектор\w*|импулс\w*|пулс\w*|ширина\w*|честота\w*|текстур\w*|"
    r"гладк\w*|груб\w*|вариац\w*|разнообраз\w*|сила\w*|интензивност\w*|ниво\w*|"
    r"фокус\w*|темпо\w*|скорост\w*|ритъм\w*|ход\w*|обхват\w*|"
    r"главичка\w*|ствол\w*|основа\w*|корен\w*|простат\w*|перинеум\w*|анал\w*|анус\w*|"
    r"горн\w*|долн\w*|вторичн\w*|първичн\w*|отгоре|отдолу|"
    r"по\s+(?:силно|слабо|нежно|меко|бързо|бавно)|"
    r"symphony|mix|glans|shaft|root|prostate|perineum|anal|top|bottom|smooth|rough|subtle|lively|wild|still|"
    r"depth\s+spread|moving\s+focus|rolling\s+variety|neutral|неутралн\w*)\b",
    re.I | re.UNICODE,
)

BG_STOP_RESUME_SHORT_RE = re.compile(
    r"^(?:моля\s+)?(?:спри|стоп|пауза|пусни|стартирай|продължи|неутрално|неутрален\s+режим)(?:\s+(?:vector|вектор|вектора|изхода|всичко|сега|веднага|моля)){0,3}$",
    re.I | re.UNICODE,
)

BG_RELATIVE_SHORT_RE = re.compile(
    r"^(?:малко\s+|леко\s+|доста\s+)?(?:по\s+нежно|по\s+меко|по\s+силно|по\s+слабо|по\s+бързо|по\s+бавно)(?:\s+моля)?$",
    re.I | re.UNICODE,
)


def is_presence_check(text: str) -> bool:
    if not has_cyrillic(text):
        return False
    return bool(BG_PRESENCE_RE.fullmatch(norm_unicode(text)))


def is_approval(text: str) -> bool:
    if not has_cyrillic(text):
        return False
    return bool(BG_APPROVAL_RE.fullmatch(norm_unicode(text)))


def control_intent(text: str) -> Optional[bool]:
    """Return True/False for Bulgarian text, or None if text has no Cyrillic."""
    if not has_cyrillic(text):
        return None
    t = norm_unicode(text)
    if not t:
        return False
    if is_read_only_or_prohibited(text) or is_presence_check(text):
        return False
    if BG_CONVERSATION_ONLY_RE.search(t) and not BG_CONTROL_VERB_RE.search(t):
        return False
    if re.match(r"^(?:чувствам|усещам|усеща\s+се|харесва\s+ми|обичам|предпочитам|мисля)\b", t, re.UNICODE):
        if not BG_CONTROL_VERB_RE.search(t):
            return False
    if BG_STOP_RESUME_SHORT_RE.fullmatch(t):
        return True
    if BG_CONTROL_VERB_RE.search(t) and BG_CONTROL_DIM_RE.search(t):
        return True
    if BG_RELATIVE_SHORT_RE.fullmatch(t):
        return True
    return False


# ---------------------------------------------------------------------------
# Bulgarian Deterministic Fast-Path Commands
# ---------------------------------------------------------------------------
def _bg_top_focus(t: str) -> Optional[str]:
    if re.search(r"\b(?:glans(?:\s+focus)?|главичка|главичката|върха)\b", t, re.UNICODE):
        return "Glans Focus"
    if re.search(r"\b(?:lower\s+shaft(?:\s+focus)?|долната\s+част\s+на\s+ствола|долен\s+ствол)\b", t, re.UNICODE):
        return "Lower Shaft Focus"
    if re.search(r"\b(?:shaft(?:\s+focus)?|ствола|ствол)\b", t, re.UNICODE):
        return "Shaft Focus"
    if re.search(r"\b(?:root(?:\s+focus)?|основата|корена)\b", t, re.UNICODE):
        return "Root Focus"
    if re.search(r"\b(?:top\s+sweep|горно\s+обхождане)\b", t, re.UNICODE):
        return "Top Sweep"
    if re.search(r"\b(?:top\s+full|пълен\s+горен)\b", t, re.UNICODE):
        return "Top Full"
    return None


def _bg_bottom_focus(t: str) -> Optional[str]:
    if re.search(r"\b(?:prostate(?:\s+focus)?|простата|простатата)\b", t, re.UNICODE):
        return "Prostate Focus"
    if re.search(r"\b(?:perineum(?:\s+focus)?|перинеум|перинеума)\b", t, re.UNICODE):
        return "Perineum Focus"
    if re.search(r"\b(?:anal(?:\s+focus)?|анал|анално|аналния|ануса)\b", t, re.UNICODE):
        return "Anal Focus"
    if re.search(r"\b(?:bottom\s+sweep|долно\s+обхождане)\b", t, re.UNICODE):
        return "Bottom Sweep"
    if re.search(r"\b(?:bottom\s+full|пълен\s+долен)\b", t, re.UNICODE):
        return "Bottom Full"
    return None


def direct_vector_action(text: str, vector_stopped: bool = False) -> Optional[Tuple[str, Dict[str, Any]]]:
    """Deterministic fast-path for clear Bulgarian (or mixed BG/EN) Vector commands."""
    if not has_cyrillic(text):
        return None
    t = norm_unicode(text)
    if not t or is_read_only_or_prohibited(text):
        return None

    explicit_intent = bool(BG_CONTROL_VERB_RE.search(t) or re.search(
        r"\b(?:моля|искам|може\s+ли|хайде|нека|предлагам)\b", t, re.UNICODE
    ))

    # Stop Vector
    if re.search(
        r"\b(?:спри|изключи|стоп)\s+(?:vector|вектор|вектора)\b"
        r"|\b(?:vector|вектор|вектора)\s+(?:стоп|спри|изключи)\b",
        t,
        re.UNICODE,
    ):
        return "vector_stop", {}
    if not vector_stopped and re.search(r"\b(?:спри\s+го|изключи\s+го)\b", t, re.UNICODE):
        return "vector_stop", {}

    # Resume / Start Vector
    if re.search(
        r"\b(?:пусни|стартирай|включи|продължи|възобнови)\s+(?:vector|вектор|вектора)\b"
        r"|\b(?:vector|вектор|вектора)\s+(?:старт|пусни|включи|продължи)\b"
        r"|\b(?:пусни\s+го\s+отново|включи\s+го\s+обратно)\b",
        t,
        re.UNICODE,
    ):
        return "vector_resume", {}
    if vector_stopped and re.fullmatch(r"(?:пусни|стартирай|продължи|давай|започвай|отново|хайде)", t, re.UNICODE):
        return "vector_resume", {}

    # Neutral
    if re.search(r"\b(?:неутрално|неутрален\s+режим|neutral)\b", t, re.UNICODE):
        return "vector_neutral", {}

    # Explicit named focus (wins over spatial gain)
    if explicit_intent and re.search(r"\b(?:фокус\w*|focus|превключ\w*|смен\w*|мин\w*\s+на|насоч\w*|слож\w*|зада\w*)\b", t, re.UNICODE):
        top_f = _bg_top_focus(t)
        if top_f and re.search(r"\b(?:focus|фокус\w*|главичка\w*|ствол\w*|основа\w*|корен\w*|top\s+(?:sweep|full)|горн\w*|горен)\b", t, re.UNICODE):
            return "vector_set_top_focus", {"top_focus": top_f}
        bot_f = _bg_bottom_focus(t)
        if bot_f and re.search(r"\b(?:focus|фокус\w*|простат\w*|перинеум\w*|анал\w*|анус\w*|bottom\s+(?:sweep|full)|долн\w*|долен)\b", t, re.UNICODE):
            return "vector_set_bottom_focus", {"bottom_focus": bot_f}

    # Spatial gain (top / bottom)
    gain_inc = r"(?:увеличи|повиши|вдигни|по\s+силно|нагоре)"
    gain_dec = r"(?:намали|понижи|свали|по\s+слабо|надолу)"
    gain_rst = r"(?:възстанови|нулирай|върни\s+нормално)"
    gain_any = f"(?:{gain_inc}|{gain_dec}|{gain_rst})"

    if re.search(rf"\b(?:горн\w*|отгоре|top|upper)\b.*\b{gain_any}\b|\b{gain_any}\b.*\b(?:горн\w*|отгоре|top|upper)\b", t, re.UNICODE):
        if re.search(rf"\b{gain_rst}\b", t, re.UNICODE):
            return "vector_top_spatial_gain", {"action": "restore"}
        if re.search(rf"\b{gain_dec}\b", t, re.UNICODE):
            return "vector_top_spatial_gain", {"action": "decrease"}
        if re.search(rf"\b{gain_inc}\b", t, re.UNICODE):
            return "vector_top_spatial_gain", {"action": "increase"}

    if re.search(rf"\b(?:долн\w*|отдолу|вторичн\w*|bottom|secondary)\b.*\b{gain_any}\b|\b{gain_any}\b.*\b(?:долн\w*|отдолу|вторичн\w*|bottom|secondary)\b", t, re.UNICODE):
        if re.search(rf"\b{gain_rst}\b", t, re.UNICODE):
            return "vector_bottom_spatial_gain", {"action": "restore"}
        if re.search(rf"\b{gain_dec}\b", t, re.UNICODE):
            return "vector_bottom_spatial_gain", {"action": "decrease"}
        if re.search(rf"\b{gain_inc}\b", t, re.UNICODE):
            return "vector_bottom_spatial_gain", {"action": "increase"}

    # Stroke range
    if re.search(r"\b(?:хода|обхвата|обхват\s+на\s+хода|stroke(?:\s+range)?)\b", t, re.UNICODE):
        if re.search(r"\b(?:възстанови|нулирай|оригиналн\w*)\b", t, re.UNICODE):
            return "vector_adjust_stroke_range", {"action": "restore"}
        if re.search(r"\b(?:стесни|намали|скъси|по\s+тесен|по\s+къс)\b", t, re.UNICODE):
            return "vector_adjust_stroke_range", {"action": "narrower"}
        if re.search(r"\b(?:разшири|увеличи|удължи|по\s+широк|по\s+дълъг)\b", t, re.UNICODE):
            return "vector_adjust_stroke_range", {"action": "wider"}

    # Tempo window
    tempo_scale: Optional[float] = None
    if re.search(r"\b(?:удвои|двойно|2x|2\s+x|два\s+пъти\s+по\s+бързо)\b.*\b(?:темпо|темпото|скорост|скоростта|ритъм|ритъма)\b|\b(?:темпо|темпото|скорост|скоростта)\b.*\b(?:удвои|двойно|2x|2\s+x)\b", t, re.UNICODE):
        tempo_scale = 2.0
    elif re.search(r"\b(?:наполовина|половин|0\s+5x|два\s+пъти\s+по\s+бавно)\b.*\b(?:темпо|темпото|скорост|скоростта|ритъм|ритъма)\b|\b(?:темпо|темпото|скорост|скоростта)\b.*\b(?:наполовина|половин)\b", t, re.UNICODE):
        tempo_scale = 0.5
    if tempo_scale is None and explicit_intent and re.search(r"\b(?:темпо|темпото|скорост|скоростта)\b", t, re.UNICODE) and re.search(r"\b(?:нормално|оригинално|1x)\b", t, re.UNICODE):
        return "vector_tempo_window", {"scale": 1.0, "duration_seconds": 15}
    if tempo_scale is not None:
        duration: Optional[int] = None
        m = re.search(r"\b(10|15|30|60|90|120)\s*(?:секунди|секунда|сек|с|seconds?|secs?|s)\b", t, re.UNICODE)
        if m:
            duration = int(m.group(1))
        else:
            m = re.search(r"\b(1|2)\s*(?:минути|минута|мин|minutes?|mins?)\b", t, re.UNICODE)
            if m:
                duration = int(m.group(1)) * 60
        if duration is not None:
            return "vector_tempo_window", {"scale": tempo_scale, "duration_seconds": duration}

    # Rolling variety
    if re.search(r"\b(?:rolling\s+variety|плавно\s+разнообразие)\b", t, re.UNICODE):
        if re.search(r"\b(?:изключи|спри|деактивирай|off)\b", t, re.UNICODE):
            return "vector_set_rolling_variety", {"enabled": False}
        if re.search(r"\b(?:включи|пусни|активирай|on)\b", t, re.UNICODE):
            return "vector_set_rolling_variety", {"enabled": True}

    # Primary spatial
    if re.search(r"\b(?:depth\s+spread|дълбочинно\s+разпределение)\b", t, re.UNICODE):
        return "vector_set_primary_spatial", {"primary_spatial": "top_depth_spread"}
    if re.search(r"\b(?:moving\s+focus|движещ\s+се\s+фокус)\b", t, re.UNICODE):
        return "vector_set_primary_spatial", {"primary_spatial": "top_moving_focus"}

    # Texture
    if explicit_intent or re.search(r"\b(?:текстура|текстурата|texture)\b", t, re.UNICODE):
        for pat, label in (
            (r"\b(?:smoothest|най\s+гладк\w*)\b", "Smoothest"),
            (r"\b(?:roughest|най\s+груб\w*)\b", "Roughest"),
            (r"\b(?:smooth|гладк\w*)\b", "Smooth"),
            (r"\b(?:rough|груб\w*)\b", "Rough"),
        ):
            if re.search(pat, t, re.UNICODE):
                return "vector_set_texture", {"texture": label}
        if re.search(r"\bнормалн\w*\s+текстур\w*\b", t, re.UNICODE):
            return "vector_set_texture", {"texture": "Normal"}

    # Variation
    if explicit_intent or re.search(r"\b(?:вариация|вариацията|разнообразие|variation)\b", t, re.UNICODE):
        for pat, label in (
            (r"\b(?:still|неподвижн\w*|спокойн\w*)\b", "Still"),
            (r"\b(?:subtle|фин\w*|лека)\b", "Subtle"),
            (r"\b(?:lively|жив\w*|оживен\w*)\b", "Lively"),
            (r"\b(?:wild|див\w*)\b", "Wild"),
        ):
            if re.search(pat, t, re.UNICODE) and re.search(r"\b(?:вариац|разнообраз|variation|задай|смени|превключи|сложи)\b", t, re.UNICODE):
                return "vector_set_variation", {"variation": label}

    # Symphony mix
    if explicit_intent or re.search(r"\b(?:symphony|микс|mix)\b", t, re.UNICODE):
        for pat, label in (
            (r"\bbalanced\s+classic\b", "Balanced Classic"),
            (r"\bcontrary\s+motion\b", "Contrary Motion"),
            (r"\bcall\s+(?:and\s+)?response\b", "Call & Response"),
            (r"\banchored\s+groove\b", "Anchored Groove"),
            (r"\bvelvet\s+drift\b", "Velvet Drift"),
            (r"\bkinetic\s+pulse\b", "Kinetic Pulse"),
        ):
            if re.search(pat, t, re.UNICODE):
                return "vector_set_symphony_mix", {"symphony_mix": label}

    return None


# ---------------------------------------------------------------------------
# Minimal Tool-Subset Selection for Ambiguous Bulgarian Control Turns
# ---------------------------------------------------------------------------
def select_tool_names(text: str, pending_proposal: str = "") -> List[str]:
    """Return minimal Vector tool names for Bulgarian/mixed turns, or [] if none apply."""
    if not has_cyrillic(text) and not has_cyrillic(pending_proposal):
        return []
    if is_presence_check(text) or is_read_only_or_prohibited(text):
        return []

    t = norm_unicode(f"{pending_proposal} {text}")
    groups: List[str] = []

    def add(*names: str) -> None:
        for n in names:
            if n not in groups:
                groups.append(n)

    if re.search(r"\b(?:темпо|темпото|скорост|скоростта|ритъм|удвои|наполовина|по\s+бързо|по\s+бавно)\b", t, re.UNICODE):
        add("vector_tempo_window", "vector_restore_modifiers")
    if re.search(r"\b(?:ефект|събитие|вълна|дразнене|пулсиране|успокояване|tease|throb|calm|breath|caress)\b", t, re.UNICODE):
        add("vector_trigger_event", "vector_cancel_events")
    if re.search(r"\b(?:хода|обхвата|стесни|разшири|скъси|удължи|stroke)\b", t, re.UNICODE):
        add("vector_adjust_stroke_range", "vector_set_targeting", "vector_restore_modifiers")
    if re.search(r"\b(?:текстур\w*|гладк\w*|груб\w*|smooth|rough)\b", t, re.UNICODE):
        add("vector_set_texture")
    if re.search(r"\b(?:вариац\w*|разнообраз\w*|rolling\s+variety|subtle|lively|wild)\b", t, re.UNICODE):
        add("vector_set_variation", "vector_set_rolling_variety")
    if re.search(r"\b(?:symphony|микс|velvet\s+drift|kinetic\s+pulse|anchored\s+groove|contrary\s+motion)\b", t, re.UNICODE):
        add("vector_set_symphony_mix")
    if re.search(r"\b(?:depth\s+spread|moving\s+focus|дълбочинно\s+разпределение|движещ\s+се\s+фокус)\b", t, re.UNICODE):
        add("vector_set_primary_spatial")
    if re.search(r"\b(?:главичка\w*|ствол\w*|основа\w*|корен\w*|горн\w*|отгоре|glans|shaft|root|top)\b", t, re.UNICODE):
        add("vector_set_top_focus", "vector_top_spatial_gain")
    if re.search(r"\b(?:простат\w*|перинеум\w*|анал\w*|анус\w*|долн\w*|отдолу|вторичн\w*|prostate|perineum|anal|bottom)\b", t, re.UNICODE):
        add("vector_set_bottom_focus", "vector_bottom_spatial_gain")
    if re.search(r"\b(?:интензивност\w*|силата|по\s+силно|по\s+слабо|по\s+нежно|увеличи|намали)\b", t, re.UNICODE):
        add("vector_top_spatial_gain", "vector_bottom_spatial_gain")
    if re.search(r"\b(?:спри|стоп|пусни|стартирай|неутралн\w*)\b", t, re.UNICODE):
        add("vector_stop", "vector_resume", "vector_neutral")

    if not groups and re.search(r"\b(?:изненадай\s+ме|направи\s+нещо\s+интересно|разнообрази|промени\s+нещо)\b", t, re.UNICODE):
        add(
            "vector_set_texture", "vector_set_variation",
            "vector_set_primary_spatial", "vector_set_targeting",
            "vector_tempo_window", "vector_trigger_event",
        )

    return groups[:6]
