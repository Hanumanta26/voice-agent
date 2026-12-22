"""What the agent says when something goes wrong or the caller goes quiet, in the language it is speaking."""

import re
from dataclasses import astuple, dataclass

DEVANAGARI = re.compile(r"[\u0900-\u097F]")


@dataclass(frozen=True)
class Phrases:
    one_moment: str  # a reply is taking long
    trouble: str  # a reply failed: ask again
    trouble_goodbye: str  # it keeps failing
    still_there: str  # the caller is quiet
    hear_me: str  # still quiet
    silence_goodbye: str


ENGLISH = Phrases(
    one_moment="One moment, please.",
    trouble="Sorry, there was a small technical problem. Could you say that again?",
    trouble_goodbye="Sorry, because of a technical problem I can't continue this call. Thank you for your time.",
    still_there="Hello, are you still there?",
    hear_me="Hello, can you hear me?",
    silence_goodbye="I can't hear you, so I will end the call here. Thank you.",
)
HINDI = Phrases(
    one_moment="जी, एक सेकंड।",
    trouble="माफ़ कीजिए, थोड़ी तकनीकी दिक्कत आ गई थी। क्या आप फिर से बोलेंगे?",
    trouble_goodbye="माफ़ कीजिए, तकनीकी दिक्कत की वजह से यह कॉल आगे नहीं चल पाएगी। आपके समय के लिए धन्यवाद।",
    still_there="हैलो, क्या आप लाइन पर हैं?",
    hear_me="हैलो, क्या आपको मेरी आवाज़ आ रही है?",
    silence_goodbye="आपकी आवाज़ नहीं आ रही है, इसलिए कॉल यहीं समाप्त होती है। धन्यवाद।",
)


# For Hinglish agents, added to each request to the LLM: told only once in the prompt, it drifts back to English.
SPEAK = {
    "hi": "The caller is speaking Hindi. Reply in Hindi, in Devanagari script; common English words may stay.",
    "en": "The caller is speaking English. Reply in English.",
}
ASKS_FOR = re.compile(r"\b(hindi|english)\b|(हिंदी|हिन्दी)|(अंग्रेज़ी|अंग्रेजी|इंग्लिश)", re.IGNORECASE)


def caller_language(text: str, before: str | None) -> str | None:
    """ "hi" or "en" from what the caller just said. A word or two ("yes", "ok") says nothing: keep what it was. So
    does naming a language in passing: only a short sentence naming exactly one counts as asking for it."""
    named = {"hi" if m[2] or (m[1] or "").lower() == "hindi" else "en" for m in ASKS_FOR.finditer(text)}
    words = text.split()
    if len(named) == 1 and len(words) <= 8:
        return named.pop()
    if DEVANAGARI.search(text):
        return "hi"
    return "en" if len(words) >= 3 else before


# Words that make a whole answer by themselves, in the spellings speech-to-text uses.
SHORT_ANSWER = set(
    [
        "yes",
        "yeah",
        "yep",
        "yup",
        "no",
        "nope",
        "ok",
        "okay",
        "sure",
        "right",
        "correct",
        "speaking",
        "hello",
        "hi",
        "fine",
        "thanks",
        "haan",
        "han",
        "ha",
        "ji",
        "nahi",
        "nahin",
        "theek",
        "thik",
        "hai",
        "bilkul",
        "boliye",
        "bolo",
        "sahi",
        "हां",
        "हाँ",
        "हा",
        "जी",
        "नहीं",
        "नही",
        "ठीक",
        "है",
        "ओके",
        "यस",
        "येस",
        "नो",
        "बोलिए",
        "बोलिये",
        "बोलो",
        "हैलो",
        "हेलो",
        "हलो",
        "बिल्कुल",
        "बिलकुल",
        "सही",
    ]
)


def is_short_answer(text: str) -> bool:
    """ "Yes.", "हां जी", "ठीक है": nothing more needs to follow, so the reply need not wait for it."""
    words = re.sub(r"[.,!?।]", " ", text.lower()).split()
    return 0 < len(words) <= 4 and all(w in SHORT_ANSWER for w in words)


def pick(language: str, last_said: str) -> Phrases:
    """Hinglish agents switch between languages during a call: go by what they said last."""
    if language == "hi" or (language == "multi" and DEVANAGARI.search(last_said)):
        return HINDI
    return ENGLISH


def to_prepare(language: str) -> list[str]:
    sets = {"hi": (HINDI,), "multi": (HINDI, ENGLISH)}.get(language, (ENGLISH,))
    return [text for phrases in sets for text in astuple(phrases)]
