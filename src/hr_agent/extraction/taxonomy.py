"""Skill, certification, education and location vocabularies.

Canonicalisation lets "k8s", "Kubernetes" and "kubernetes" match the same JD requirement,
which matters for both duplicate-free storage and matching accuracy.
"""

from __future__ import annotations

import re

SKILL_ALIASES: dict[str, list[str]] = {
    "Python": ["python", "python3"],
    "Java": ["java"],
    "C#": ["c#", "csharp", "c sharp"],
    ".NET": [".net", "dotnet", ".net core", "asp.net", "asp.net core"],
    "JavaScript": ["javascript", "js", "ecmascript"],
    "TypeScript": ["typescript", "ts"],
    "React": ["react", "react.js", "reactjs"],
    "Angular": ["angular", "angularjs"],
    "Node.js": ["node.js", "nodejs"],
    "Go": ["golang", "go"],
    "SQL": ["sql", "t-sql", "tsql", "pl/sql"],
    "PostgreSQL": ["postgresql", "postgres"],
    "MongoDB": ["mongodb", "mongo"],
    "Azure": ["azure", "microsoft azure"],
    "AWS": ["aws", "amazon web services"],
    "GCP": ["gcp", "google cloud"],
    "Docker": ["docker"],
    "Kubernetes": ["kubernetes", "k8s", "aks", "eks"],
    "Terraform": ["terraform"],
    "CI/CD": ["ci/cd", "cicd", "continuous integration"],
    "Azure DevOps": ["azure devops", "ado"],
    "GitHub Actions": ["github actions"],
    "Jenkins": ["jenkins"],
    "Linux": ["linux"],
    "Machine Learning": ["machine learning", "ml"],
    "Deep Learning": ["deep learning"],
    "NLP": ["nlp", "natural language processing"],
    "LLM": ["llm", "llms", "large language models", "generative ai", "genai"],
    "PyTorch": ["pytorch"],
    "TensorFlow": ["tensorflow"],
    "scikit-learn": ["scikit-learn", "sklearn"],
    "Pandas": ["pandas"],
    "Spark": ["spark", "pyspark", "apache spark"],
    "Databricks": ["databricks"],
    "Power BI": ["power bi", "powerbi"],
    "Tableau": ["tableau"],
    "Excel": ["excel", "ms excel"],
    "Data Analysis": ["data analysis", "data analytics"],
    "Statistics": ["statistics"],
    "Selenium": ["selenium"],
    "Playwright": ["playwright"],
    "Test Automation": ["test automation", "automation testing"],
    "Manual Testing": ["manual testing"],
    "JIRA": ["jira"],
    "Agile": ["agile", "scrum"],
    "Microservices": ["microservices", "micro-services"],
    "REST APIs": ["rest", "rest api", "rest apis", "restful"],
    "Spring Boot": ["spring boot", "spring"],
    "Kafka": ["kafka", "apache kafka"],
    "Figma": ["figma"],
    "UI/UX Design": ["ui/ux", "ux design", "ui design", "user experience"],
    "Salesforce": ["salesforce"],
    "SAP": ["sap"],
    "Recruitment": ["recruitment", "talent acquisition", "sourcing"],
    "HR Operations": ["hr operations", "hris", "payroll"],
    "Project Management": ["project management"],
    "Stakeholder Management": ["stakeholder management"],
    "Network Security": ["network security"],
    "SIEM": ["siem", "splunk", "sentinel", "microsoft sentinel"],
    "Penetration Testing": ["penetration testing", "pentesting", "pen testing"],
    "Swift": ["swift"],
    "Kotlin": ["kotlin"],
    "Android": ["android"],
    "iOS": ["ios"],
    "Flutter": ["flutter"],
    "Microsoft 365": ["microsoft 365", "m365", "office 365"],
    "SharePoint": ["sharepoint"],
    "Power Automate": ["power automate"],
}

CERTIFICATION_PATTERNS: dict[str, list[str]] = {
    "AZ-900 Azure Fundamentals": ["az-900", "azure fundamentals"],
    "AZ-104 Azure Administrator": ["az-104", "azure administrator"],
    "AZ-204 Azure Developer": ["az-204", "azure developer associate"],
    "AZ-305 Azure Solutions Architect": ["az-305", "azure solutions architect"],
    "AI-102 Azure AI Engineer": ["ai-102", "azure ai engineer"],
    "DP-203 Azure Data Engineer": ["dp-203", "azure data engineer"],
    "AWS Solutions Architect": ["aws certified solutions architect", "aws solutions architect"],
    "AWS Developer": ["aws certified developer"],
    "CKA": ["cka", "certified kubernetes administrator"],
    "PMP": ["pmp", "project management professional"],
    "CSM": ["csm", "certified scrummaster", "certified scrum master"],
    "ISTQB": ["istqb"],
    "CISSP": ["cissp"],
    "CEH": ["ceh", "certified ethical hacker"],
    "PL-300 Power BI Data Analyst": ["pl-300", "power bi data analyst"],
    "Oracle Java SE": ["oracle certified", "ocp java", "java se"],
    "SHRM-CP": ["shrm-cp", "shrm"],
    "Google Data Analytics": ["google data analytics"],
    "Salesforce Administrator": ["salesforce certified administrator", "salesforce administrator"],
}

DEGREE_LEVELS: list[tuple[int, list[str]]] = [
    (4, ["ph.d", "phd", "doctorate", "doctor of philosophy"]),
    (3, ["m.tech", "mtech", "m.e.", "m.sc", "msc", "m.s.", "master", "mba", "mca", "m.com"]),
    (2, ["b.tech", "btech", "b.e.", "b.sc", "bsc", "b.s.", "bachelor", "bca", "b.com", "ba ", "b.a."]),
    (1, ["diploma", "associate degree"]),
]

KNOWN_LOCATIONS = [
    "Bangalore", "Bengaluru", "Hyderabad", "Chennai", "Pune", "Mumbai", "Delhi", "New Delhi", "Noida",
    "Gurgaon", "Gurugram", "Kolkata", "Ahmedabad", "Kochi", "Coimbatore", "London", "Manchester", "Dublin",
    "Berlin", "Amsterdam", "Paris", "Seattle", "Redmond", "New York", "San Francisco", "Austin", "Toronto",
    "Singapore", "Sydney", "Dubai", "Remote",
]

LOCATION_SYNONYMS = {"bengaluru": "Bangalore", "gurugram": "Gurgaon", "new delhi": "Delhi"}

# Attributes that must never be used to filter, rank or describe candidates (fairness guardrail).
PROTECTED_ATTRIBUTE_TERMS = [
    "age", "years old", "young", "older", "gender", "male", "female", "man", "woman", "women", "men",
    "religion", "religious", "hindu", "muslim", "christian", "caste", "race", "ethnicity", "nationality",
    "married", "unmarried", "divorced", "widowed", "marital", "maternity", "children", "pregnant", "pregnancy", "disability", "disabled", "sexual orientation", "gay",
    "lesbian", "photo", "attractive", "date of birth", "dob",
]


def _compile(aliases: dict[str, list[str]]) -> list[tuple[str, re.Pattern[str]]]:
    compiled = []
    for canon, alts in aliases.items():
        parts = sorted({re.escape(a) for a in alts + [canon.lower()]}, key=len, reverse=True)
        compiled.append((canon, re.compile(r"(?<![\w.#+/-])(?:" + "|".join(parts) + r")(?![\w#+/-])", re.I)))
    return compiled


_SKILL_PATTERNS = _compile(SKILL_ALIASES)
_CERT_PATTERNS = _compile(CERTIFICATION_PATTERNS)
# Short aliases that are ordinary words in lower case: only accept the listed spellings.
_CASE_SENSITIVE = {
    "go": {"Go", "GO"}, "ts": {"TS"}, "js": {"JS"}, "ml": {"ML"}, "ado": {"ADO"}, "sap": {"SAP"},
    "rest": {"REST"}, "spring": {"Spring"}, "excel": {"Excel"}, "ios": {"iOS", "IOS"}, "react": {"React", "REACT"},
}


_LENIENT_CASE_SENSITIVE = {"go", "ts", "js", "ado", "sap"}


def find_skills(text: str, strict: bool = True) -> list[str]:
    """Find canonical skills. ``strict`` (documents) applies case rules to ambiguous words;
    lenient mode (typed search queries) only applies them to the most ambiguous ones."""
    found = []
    for canon, pattern in _SKILL_PATTERNS:
        for m in pattern.finditer(text):
            token = m.group(0)
            allowed = _CASE_SENSITIVE.get(token.lower())
            if not strict and token.lower() not in _LENIENT_CASE_SENSITIVE:
                allowed = None
            if allowed is not None and token not in allowed:
                continue
            found.append(canon)
            break
    return found


def canonical_skill(name: str) -> str:
    """Map one skill name to its canonical form. Exact names win, then the longest alias match
    (so "Azure DevOps" stays "Azure DevOps" instead of collapsing to "Azure")."""
    clean = name.strip()
    for canon, aliases in SKILL_ALIASES.items():
        if clean.lower() == canon.lower() or clean.lower() in aliases:
            return canon
    hits = find_skills(clean, strict=False)
    return max(hits, key=len) if hits else clean


def find_certifications(text: str) -> list[str]:
    return [canon for canon, pattern in _CERT_PATTERNS if pattern.search(text)]


def degree_level(text: str) -> int:
    low = " " + text.lower() + " "
    for level, keys in DEGREE_LEVELS:
        if any(re.search(r"(?<![a-z])" + re.escape(k.strip()) + r"(?![a-z])", low) for k in keys):
            return level
    return 0


def canonical_location(text: str | None) -> str | None:
    if not text:
        return None
    low = text.lower()
    for loc in sorted(KNOWN_LOCATIONS, key=len, reverse=True):
        if re.search(r"\b" + re.escape(loc.lower()) + r"\b", low):
            return LOCATION_SYNONYMS.get(loc.lower(), loc)
    return text.strip().split(",")[0].strip() or None
