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


def pick(language: str, last_said: str) -> Phrases:
    """Hinglish agents switch between languages during a call: go by what they said last."""
    if language == "hi" or (language == "multi" and DEVANAGARI.search(last_said)):
        return HINDI
    return ENGLISH


def to_prepare(language: str) -> list[str]:
    sets = {"hi": (HINDI,), "multi": (HINDI, ENGLISH)}.get(language, (ENGLISH,))
    return [text for phrases in sets for text in astuple(phrases)]
