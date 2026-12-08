"""Latin words and abbreviations in a Ukrainian line, rewritten in Cyrillic before the Ukrainian voice reads it.

The Ukrainian model has no Latin letters: «AF-848 готовий до мерджу» came out as barking.
  - a known word reads as people say it:      Codex → кодекс, GitHub → гітхаб, Herdr → хердер
  - an abbreviation (2-6 capitals) is spelled: AF → ей-еф, PR → пі-ар, CI → сі-ай, S47 → ес 47
  - any other Latin word is transliterated:   Spartak → спартак, review → ревів
Pure function, no model: tests/voice-latin.test.sh runs it.
"""
import re

LETTERS = {
    "a": "ей", "b": "бі", "c": "сі", "d": "ді", "e": "і", "f": "еф", "g": "джі", "h": "ейч", "i": "ай",
    "j": "джей", "k": "кей", "l": "ел", "m": "ем", "n": "ен", "o": "оу", "p": "пі", "q": "к'ю", "r": "ар",
    "s": "ес", "t": "ті", "u": "ю", "v": "ві", "w": "даблю", "x": "екс", "y": "вай", "z": "зед",
}

# lower-case word → how it is said; checked before the abbreviation rule, so «OK» is «окей», not «оу-кей»
WORDS = {
    "ok": "окей", "codex": "кодекс", "claude": "клод", "opus": "опус", "sonnet": "соннет", "github": "гітхаб",
    "gitlab": "гітлаб", "jira": "джира", "sonar": "сонар", "sonarcloud": "сонар клауд", "slack": "слек",
    "develop": "девелоп", "main": "мейн", "merge": "мердж", "push": "пуш", "pull": "пул", "commit": "коміт",
    "deploy": "деплой", "release": "реліз", "review": "рев'ю", "lint": "лінт", "prettier": "прітієр",
    "prod": "прод", "staging": "стейджинг", "stage": "стейдж", "docker": "докер", "playwright": "плейрайт",
    "chrome": "хром", "viber": "вайбер", "telegram": "телеграм", 
    "alphasms": "альфа ес-ем-ес", "vodafone": "водафон", "uspacy": "юспейсі", "shopify": "шопіфай",
    "herdr": "хердер",
    "ollama": "оллама", "herd": "херд", "app": "апп", "apps": "аппи", "builder": "білдер", "settings": "сеттінгс",
    "ready": "реді", "draft": "драфт", "gate": "гейт", "scope": "скоуп", "flaky": "флейкі", "fix": "фікс",
    "skip": "скіп", "yolo": "йоло", "the": "зе",
}

DIGRAPHS = [("sch", "ш"), ("tch", "ч"), ("sh", "ш"), ("ch", "ч"), ("th", "т"), ("ph", "ф"), ("ck", "к"),
            ("qu", "кв"), ("ee", "і"), ("oo", "у"), ("ea", "і"), ("ou", "ау"), ("kh", "х"), ("zh", "ж"),
            ("ts", "ц"), ("ya", "я"), ("yu", "ю"), ("yo", "йо")]
SINGLE = {"a": "а", "b": "б", "c": "к", "d": "д", "e": "е", "f": "ф", "g": "г", "h": "х", "i": "і", "j": "дж",
          "k": "к", "l": "л", "m": "м", "n": "н", "o": "о", "p": "п", "q": "к", "r": "р", "s": "с", "t": "т",
          "u": "у", "v": "в", "w": "в", "x": "кс", "y": "і", "z": "з"}

TOKEN = re.compile(r"[A-Za-z]+")


def spell(word):
    return "-".join(LETTERS[c] for c in word.lower())


def translit(word):
    w, out, i = word.lower(), [], 0
    while i < len(w):
        for src, dst in DIGRAPHS:
            if w.startswith(src, i):
                out.append(dst)
                i += len(src)
                break
        else:
            c = w[i]
            out.append("й" if c == "y" and i > 0 and w[i - 1] in "aeiou" else SINGLE.get(c, c))
            i += 1
    return "".join(out)


def say_word(word):
    low = word.lower()
    if low in WORDS:
        return WORDS[low]
    if low.endswith("s") and low[:-1] in WORDS and not word.isupper():     # reviews, commits
        return WORDS[low[:-1]]
    if word.isupper() and len(word) <= 6:                      # PR, CI, API, SMS
        return spell(word)
    if re.fullmatch(r"(?:[A-Z][a-z]*){2,}", word):            # camel case: GitLab-like words not in WORDS
        parts = re.findall(r"[A-Z][a-z]*", word)
        return " ".join(say_word(p) for p in parts)
    return translit(word)


def cyrillic(text):
    """Every Latin run in `text`, said in Cyrillic. Digits and punctuation stay as they are."""
    text = re.sub(r"(?<=[A-Za-z])-?(?=\d)", " ", text)        # S47 → S 47, AF-848 → AF 848
    return TOKEN.sub(lambda m: say_word(m.group(0)), text)
