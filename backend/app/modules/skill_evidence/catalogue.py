"""Canonical skill names, so "fastapi", "FastAPI" and "fast-api" become one skill.

Deterministic mappings (package name -> skill) live here too. They are the cheapest and most
reliable evidence there is: if `pyproject.toml` lists `fastapi`, the repo uses FastAPI.
Skills the catalogue doesn't know are still accepted from the LLM; they are normalized by
case and spacing, and tagged with the category the LLM gave.
"""

import re

# canonical name -> (category, aliases)
CATALOGUE: dict[str, tuple[str, tuple[str, ...]]] = {
    # languages
    "Python": ("language", ("python3", "py")),
    "JavaScript": ("language", ("js",)),
    "Node.js": ("framework", ("node", "nodejs", "node js")),
    "TypeScript": ("language", ("ts",)),
    "Java": ("language", ()),
    "Go": ("language", ("golang",)),
    "Rust": ("language", ()),
    "C++": ("language", ("cpp", "c plus plus")),
    "C": ("language", ()),
    "C#": ("language", ("csharp", "c sharp")),
    "Kotlin": ("language", ()),
    "Swift": ("language", ()),
    "Ruby": ("language", ()),
    "PHP": ("language", ()),
    "Dart": ("language", ()),
    "SQL": ("language", ("postgresql dialect",)),
    "HTML": ("language", ("html5",)),
    "CSS": ("language", ("css3",)),
    "Shell": ("language", ("bash", "shell scripting")),
    # backend frameworks and libraries
    "FastAPI": ("framework", ("fast-api", "fast api")),
    "Django": ("framework", ("django rest framework", "drf")),
    "Flask": ("framework", ()),
    "Express": ("framework", ("express.js", "expressjs")),
    "NestJS": ("framework", ("nest.js",)),
    "Spring Boot": ("framework", ("spring", "springboot")),
    "Pydantic": ("library", ()),
    "SQLAlchemy": ("library", ()),
    "Alembic": ("library", ()),
    "Celery": ("library", ()),
    "GraphQL": ("library", ()),
    "REST APIs": ("concept", ("rest", "rest api", "restful api", "restful apis")),
    # frontend
    "React": ("framework", ("react.js", "reactjs")),
    "Next.js": ("framework", ("nextjs", "next")),
    "Vue": ("framework", ("vue.js", "vuejs")),
    "Angular": ("framework", ()),
    "Svelte": ("framework", ("sveltekit",)),
    "Tailwind CSS": ("library", ("tailwind", "tailwindcss")),
    "Vite": ("tool", ()),
    "React Native": ("framework", ()),
    "Flutter": ("framework", ()),
    # data stores
    "PostgreSQL": ("database", ("postgres", "psql")),
    "MySQL": ("database", ()),
    "SQLite": ("database", ()),
    "MongoDB": ("database", ("mongo",)),
    "Redis": ("database", ()),
    "pgvector": ("database", ()),
    "Elasticsearch": ("database", ()),
    "Firebase": ("cloud", ()),
    "Supabase": ("cloud", ()),
    # AI / ML / data
    "PyTorch": ("ai_ml", ("torch",)),
    "TensorFlow": ("ai_ml", ("keras",)),
    "scikit-learn": ("ai_ml", ("sklearn", "scikit learn")),
    "pandas": ("ai_ml", ()),
    "NumPy": ("ai_ml", ()),
    "Hugging Face Transformers": ("ai_ml", ("transformers", "huggingface")),
    "LangChain": ("ai_ml", ()),
    "LangGraph": ("ai_ml", ()),
    "LLMs": (
        "ai_ml",
        ("llm", "llm apis", "large language models", "openai api", "anthropic api", "claude api"),
    ),
    "Embeddings": ("ai_ml", ("vector embeddings", "text embeddings")),
    "Retrieval-Augmented Generation": ("ai_ml", ("rag",)),
    "OpenCV": ("ai_ml", ("cv2",)),
    "Jupyter": ("tool", ("jupyter notebook", "ipynb")),
    # devops / cloud / testing
    "Docker": ("devops", ("dockerfile",)),
    "Docker Compose": ("devops", ("docker-compose",)),
    "Kubernetes": ("devops", ("k8s",)),
    "GitHub Actions": ("devops", ()),
    "CI/CD": (
        "devops",
        ("ci cd", "continuous integration", "continuous delivery", "continuous deployment"),
    ),
    "Terraform": ("devops", ()),
    "AWS": ("cloud", ("amazon web services", "boto3")),
    "Google Cloud": ("cloud", ("gcp",)),
    "Azure": ("cloud", ()),
    "pytest": ("testing", ()),
    "Jest": ("testing", ()),
    "Vitest": ("testing", ()),
    "Playwright": ("testing", ()),
    "Git": ("tool", ()),
    "Selenium": ("testing", ()),
    "Unit Testing": ("testing", ("unit tests", "tdd", "test-driven development")),
    # concepts and broader areas that job posts ask for
    "Machine Learning": ("ai_ml", ("ml",)),
    "Deep Learning": ("ai_ml", ()),
    "NLP": ("ai_ml", ("natural language processing",)),
    "Computer Vision": ("ai_ml", ()),
    "Generative AI": ("ai_ml", ("genai", "gen ai")),
    "Data Structures & Algorithms": (
        "concept",
        ("dsa", "data structures", "data structures and algorithms"),
    ),
    "System Design": ("concept", ()),
    "Microservices": ("concept", ("micro-services",)),
    "Distributed Systems": ("concept", ()),
    "Agile": ("concept", ("scrum",)),
    "Linux": ("tool", ()),
    "Kafka": ("tool", ("apache kafka",)),
    "Apache Spark": ("tool", ("spark", "pyspark")),
    "Airflow": ("tool", ("apache airflow",)),
    "Snowflake": ("database", ()),
    "BigQuery": ("database", ()),
    "DynamoDB": ("database", ()),
    "Scala": ("language", ()),
    "Android": ("framework", ()),
    "iOS": ("framework", ()),
    "Tableau": ("tool", ()),
    "Power BI": ("tool", ("powerbi",)),
    "Excel": ("tool", ("microsoft excel",)),
    "Figma": ("tool", ()),
    "Jenkins": ("devops", ()),
}

# Knowing the left skill implies at least some of the right ones (FastAPI is Python; Next.js is
# React). Matching gives implied skills partial credit and always says which skill implied them.
IMPLIES: dict[str, tuple[str, ...]] = {
    "FastAPI": ("Python", "REST APIs"),
    "Django": ("Python", "REST APIs"),
    "Flask": ("Python",),
    "Pydantic": ("Python",),
    "SQLAlchemy": ("Python", "SQL"),
    "Alembic": ("SQL",),
    "Celery": ("Python",),
    "pandas": ("Python",),
    "NumPy": ("Python",),
    "pytest": ("Python", "Unit Testing"),
    "Jest": ("JavaScript", "Unit Testing"),
    "Vitest": ("JavaScript", "Unit Testing"),
    "PostgreSQL": ("SQL",),
    "MySQL": ("SQL",),
    "SQLite": ("SQL",),
    "pgvector": ("PostgreSQL", "SQL"),
    "Express": ("Node.js", "JavaScript", "REST APIs"),
    "NestJS": ("Node.js", "TypeScript", "JavaScript"),
    "Node.js": ("JavaScript",),
    "TypeScript": ("JavaScript",),
    "React": ("JavaScript",),
    "Vue": ("JavaScript",),
    "Angular": ("TypeScript", "JavaScript"),
    "Svelte": ("JavaScript",),
    "Next.js": ("React", "JavaScript"),
    "React Native": ("React", "JavaScript"),
    "PyTorch": ("Python", "Machine Learning", "Deep Learning"),
    "TensorFlow": ("Python", "Machine Learning", "Deep Learning"),
    "scikit-learn": ("Python", "Machine Learning"),
    "Hugging Face Transformers": ("Python", "NLP", "Deep Learning", "Machine Learning"),
    "LangChain": ("LLMs",),
    "LangGraph": ("LLMs",),
    "Retrieval-Augmented Generation": ("LLMs", "Embeddings"),
    "OpenCV": ("Computer Vision",),
    "Docker Compose": ("Docker",),
    "GitHub Actions": ("CI/CD",),
    "Jenkins": ("CI/CD",),
    "Spring Boot": ("Java",),
    "Flutter": ("Dart",),
    "Apache Spark": ("Python",),
}

# package name (lower-case) -> canonical skill, for deterministic manifest parsing
PACKAGE_SKILLS: dict[str, str] = {
    # Python
    "fastapi": "FastAPI", "django": "Django", "djangorestframework": "Django", "flask": "Flask",
    "pydantic": "Pydantic", "sqlalchemy": "SQLAlchemy", "alembic": "Alembic", "celery": "Celery",
    "psycopg": "PostgreSQL", "psycopg2": "PostgreSQL", "psycopg2-binary": "PostgreSQL",
    "asyncpg": "PostgreSQL", "pymongo": "MongoDB", "motor": "MongoDB", "redis": "Redis",
    "pgvector": "pgvector", "elasticsearch": "Elasticsearch",
    "torch": "PyTorch", "tensorflow": "TensorFlow", "keras": "TensorFlow",
    "scikit-learn": "scikit-learn", "sklearn": "scikit-learn", "pandas": "pandas",
    "numpy": "NumPy", "transformers": "Hugging Face Transformers", "langchain": "LangChain",
    "langgraph": "LangGraph", "openai": "LLMs", "anthropic": "LLMs",
    "sentence-transformers": "Embeddings", "fastembed": "Embeddings",
    "opencv-python": "OpenCV", "boto3": "AWS", "pytest": "pytest", "graphene": "GraphQL",
    "strawberry-graphql": "GraphQL", "jupyter": "Jupyter",
    # JavaScript / TypeScript
    "react": "React", "next": "Next.js", "vue": "Vue", "@angular/core": "Angular",
    "svelte": "Svelte", "express": "Express", "@nestjs/core": "NestJS",
    "tailwindcss": "Tailwind CSS", "vite": "Vite", "typescript": "TypeScript",
    "react-native": "React Native", "mongoose": "MongoDB", "pg": "PostgreSQL",
    "mysql2": "MySQL", "prisma": "PostgreSQL", "graphql": "GraphQL", "jest": "Jest",
    "vitest": "Vitest", "@playwright/test": "Playwright", "firebase": "Firebase",
    "selenium": "Selenium",
    "@supabase/supabase-js": "Supabase", "@anthropic-ai/sdk": "LLMs",
    "@langchain/core": "LangChain",
}  # fmt: skip

# file extension -> language (used for the language mix of a repository)
EXTENSION_LANGUAGES: dict[str, str] = {
    ".py": "Python", ".ipynb": "Python", ".js": "JavaScript", ".jsx": "JavaScript",
    ".mjs": "JavaScript", ".ts": "TypeScript", ".tsx": "TypeScript", ".java": "Java",
    ".go": "Go", ".rs": "Rust", ".cpp": "C++", ".cc": "C++", ".hpp": "C++", ".c": "C",
    ".h": "C", ".cs": "C#", ".kt": "Kotlin", ".swift": "Swift", ".rb": "Ruby", ".php": "PHP",
    ".dart": "Dart", ".sql": "SQL", ".html": "HTML", ".css": "CSS", ".scss": "CSS",
    ".sh": "Shell",
}  # fmt: skip

_ALIAS_INDEX: dict[str, str] = {}
for _name, (_cat, _aliases) in CATALOGUE.items():
    for _key in (_name, *_aliases):
        _ALIAS_INDEX[re.sub(r"[\s_]+", " ", _key.strip().lower())] = _name


def canonical_skill(name: str) -> str:
    """Map any spelling to the catalogue name; unknown skills keep a tidy version of their name."""
    key = re.sub(r"[\s_]+", " ", name.strip().lower())
    return _ALIAS_INDEX.get(key, " ".join(name.split())[:100])


def skill_category(name: str, fallback: str = "other") -> str:
    entry = CATALOGUE.get(name)
    return entry[0] if entry else fallback


def implied_skills(name: str) -> set[str]:
    """Everything `name` implies, followed transitively (pgvector -> PostgreSQL -> SQL)."""
    seen: set[str] = set()
    stack = list(IMPLIES.get(name, ()))
    while stack:
        skill = stack.pop()
        if skill not in seen and skill != name:
            seen.add(skill)
            stack.extend(IMPLIES.get(skill, ()))
    return seen
