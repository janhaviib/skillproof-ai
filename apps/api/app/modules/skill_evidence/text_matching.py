"""Find catalogue skills in free text (job descriptions).

Most skills are matched by name and aliases, case-insensitively, at word boundaries. Names
that are also everyday English words get hand-written, case-sensitive patterns instead:
"Go" (go to the office), "React" (react quickly), "REST" (the rest of the team),
"Excel" (excel at), "Express" (express interest), "C" (grade C). Each override is covered
by a test with a true and a false example.
"""

import re

from app.modules.skill_evidence.catalogue import CATALOGUE

# Aliases too short or too common to search for in prose (still fine for canonicalising names).
_NOT_IN_PROSE = {
    "py", "js", "ts", "node", "next", "rest", "spring", "torch", "drf", "mongo", "transformers",
    "cv2", "ipynb", "psql", "postgresql dialect", "ml", "llm", "dsa", "c plus plus", "scrum",
}  # fmt: skip

_B = r"(?<![\w+#.])"  # left boundary that also respects C++, C#, .NET, Node.js
_E = r"(?![\w+#])"  # right boundary

# skill -> (pattern, case_sensitive)
_OVERRIDES: dict[str, tuple[str, bool]] = {
    "Go": (r"(?i:\bgolang\b)|\bGo(?=\s*(?:,|/|\)|or\b|and\b|lang\b|developer|programming))"
           r"|(?<=[,/(] )Go\b(?!\s+(?:to|through|beyond|live)\b)|(?<=[,/(])Go\b"
           r"|(?<=\band )Go\b(?=\s*[.,;)]|\s*$)|(?<=\bor )Go\b(?=\s*[.,;)]|\s*$)", True),
    "C": (r"\bC(?=\s*(?:/|,|or|and|&)\s*C\+\+)|\bC (?:programming|language)\b", True),
    "Java": (r"\bJava\b(?!\s*Script)", False),
    "JavaScript": (r"\bjava\s?script\b|(?<![.\w])JS\b|\bES6\b", False),
    "TypeScript": (r"\btypescript\b|\bTS\b(?=\s*[,/)])", False),
    "Node.js": (r"\bnode\.?js\b|\bNode\b(?=\s*[,/)&]|\s+(?:and|or)\b)", False),
    "React": (r"\bReact(?:\.?js)?\b(?!\s+Native)|\bReactJS\b", True),
    "Express": (r"\bexpress\.?js\b|\bExpress\b(?=\s*[,/)])", False),
    "REST APIs": (r"\bREST(?:ful)?\b|\brestful\b", True),
    "Swift": (r"\bSwift(?:UI)?\b", True),
    "Ruby": (r"\bRuby\b|\bRails\b", True),
    "Git": (r"\bGit\b", True),
    "Shell": (r"\bshell script(?:s|ing)?\b|\bbash\b", False),
    "Excel": (r"\bExcel\b(?!\s+(?:at|in|as)\b)", True),
    "Flask": (r"\bFlask\b", True),
    "Celery": (r"\bCelery\b", True),
    "Jest": (r"\bJest\b", True),
    "Vite": (r"\bVite\b", True),
    "Angular": (r"\bAngular(?:JS)?\b", True),
    "Flutter": (r"\bFlutter\b", True),
    "Snowflake": (r"\bSnowflake\b", True),
    "Dart": (r"\bDart\b", True),
    "Apache Spark": (r"\bapache spark\b|\bpyspark\b|\bSpark\b", True),
    "Google Cloud": (r"\bgoogle cloud\b|\bGCP\b", False),
    "Machine Learning": (r"\bmachine[- ]learning\b|\bML\b", False),
    "LLMs": (r"\bLLMs?\b|\blarge language models?\b", False),
    "Retrieval-Augmented Generation": (r"\bretrieval[- ]augmented generation\b|\bRAG\b", False),
    "Generative AI": (r"\bgenerative ai\b|\bgen ?ai\b", False),
    "Data Structures & Algorithms": (r"\bdata structures\b|\bDSA\b", False),
    "Unit Testing": (r"\bunit[- ]test(?:s|ing)?\b|\bTDD\b|\btest[- ]driven\b", False),
    "CI/CD": (r"\bCI\s?/\s?CD\b|\bcontinuous (?:integration|delivery|deployment)\b", False),
    "Microservices": (r"\bmicro-?services?\b", False),
    "Hugging Face Transformers": (r"\bhugging\s?face\b", False),
    "scikit-learn": (r"\bscikit[- ]learn\b|\bsklearn\b", False),
    "SQL": (r"\bSQL\b", False),
    "C++": (r"(?<![\w])C\+\+(?![\w+])|\bcpp\b", False),
    "C#": (r"(?<![\w])C#(?![\w#])|\bcsharp\b", False),
    "iOS": (r"\biOS\b", True),
    "Android": (r"\bAndroid\b", True),
    "Linux": (r"\blinux\b|\bunix\b", False),
    "Agile": (r"\bagile(?=\s*(?:/|environment|method|development|practice|team|process|framework|"
              r"delivery|ways|software))|\bscrum\b|\bkanban\b", False),
}  # fmt: skip

# Lowercase words that every match of an override contains. A line without any of them is
# skipped without running the regex. Required for each override (checked at import).
_OVERRIDE_NEEDLES: dict[str, tuple[str, ...]] = {
    "Go": ("go",), "C": ("c++", "c programming", "c language"), "Java": ("java",),
    "JavaScript": ("java", "js", "es6"), "TypeScript": ("typescript", "ts"), "Node.js": ("node",),
    "React": ("react",), "Express": ("express",), "REST APIs": ("rest",), "Swift": ("swift",),
    "Ruby": ("ruby", "rails"), "Git": ("git",), "Shell": ("shell script", "bash"),
    "Excel": ("excel",), "Flask": ("flask",), "Celery": ("celery",), "Jest": ("jest",),
    "Vite": ("vite",), "Angular": ("angular",), "Flutter": ("flutter",),
    "Snowflake": ("snowflake",), "Dart": ("dart",), "Apache Spark": ("spark",),
    "Google Cloud": ("google cloud", "gcp"), "Machine Learning": ("machine", "ml"),
    "LLMs": ("llm", "large language model"), "Retrieval-Augmented Generation": ("retrieval", "rag"),
    "Generative AI": ("generative ai", "gen"),
    "Data Structures & Algorithms": ("data structures", "dsa"),
    "Unit Testing": ("unit", "tdd", "test"), "CI/CD": ("ci", "continuous"),
    "Microservices": ("micro",), "Hugging Face Transformers": ("hugging",),
    "scikit-learn": ("scikit", "sklearn"), "SQL": ("sql",), "C++": ("c++", "cpp"),
    "C#": ("c#", "csharp"), "iOS": ("ios",), "Android": ("android",), "Linux": ("linux", "unix"),
    "Agile": ("agile", "scrum", "kanban"),
}  # fmt: skip


def _default_terms(name: str, aliases: tuple[str, ...]) -> list[str]:
    return [name, *(a for a in aliases if a not in _NOT_IN_PROSE)]


def _default_pattern(name: str, aliases: tuple[str, ...]) -> str:
    terms = _default_terms(name, aliases)
    escaped = sorted(
        {re.escape(t.lower()).replace(r"\ ", r"[\s-]") for t in terms}, key=len, reverse=True
    )
    return _B + "(?:" + "|".join(escaped) + ")" + _E


PATTERNS: dict[str, re.Pattern[str]] = {}
# Python's regex engine can't skip ahead to a literal when a pattern starts with a lookbehind,
# so 100+ patterns over every line of 5,000 job posts is slow. A plain substring test (C speed)
# rules out almost every pattern first; the regex then only confirms the few candidates.
NEEDLES: dict[str, tuple[str, ...]] = {}
for _name, (_cat, _aliases) in CATALOGUE.items():
    if _name in _OVERRIDES:
        _pattern, _case = _OVERRIDES[_name]
        NEEDLES[_name] = _OVERRIDE_NEEDLES[_name]  # KeyError here: add needles for the override
    else:
        _pattern, _case = _default_pattern(_name, _aliases), False
        # The first word of a term is contiguous in every match (spaces may become hyphens).
        NEEDLES[_name] = tuple({t.lower().split(" ")[0] for t in _default_terms(_name, _aliases)})
    PATTERNS[_name] = re.compile(_pattern, 0 if _case else re.IGNORECASE)


def skills_in(text: str) -> dict[str, re.Match[str]]:
    """Catalogue skills mentioned in `text`, with the first match of each."""
    found: dict[str, re.Match[str]] = {}
    lower = text.lower()
    for name, pattern in PATTERNS.items():
        if not any(needle in lower for needle in NEEDLES[name]):
            continue
        m = pattern.search(text)
        if m:
            found[name] = m
    return found
