import re
from collections.abc import Iterable

GITHUB_REPOSITORY_PATTERN = re.compile(
    r"https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)"
)
REPOSITORY_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
NON_REPOSITORY_PATHS = {
    "topics",
    "orgs",
    "users",
    "search",
    "settings",
    "features",
    "collections",
    "marketplace",
}


def extract_github_repositories(text: str, discovery_origin: str) -> list[dict[str, str]]:
    repositories: dict[str, dict[str, str]] = {}
    for owner, name in GITHUB_REPOSITORY_PATTERN.findall(text):
        if owner.lower() in NON_REPOSITORY_PATHS:
            continue
        repository = f"{owner}/{name}".rstrip(".")
        repositories.setdefault(
            repository,
            {"repository": repository, "discovery_origin": discovery_origin},
        )
    return list(repositories.values())


def dedupe_repositories(entries: Iterable[dict[str, str]]) -> list[dict[str, object]]:
    origins: dict[str, set[str]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Repository catalog entries must be objects.")
        repository = entry.get("repository")
        origin = entry.get("discovery_origin")
        if not isinstance(repository, str) or not REPOSITORY_NAME_PATTERN.fullmatch(repository):
            raise ValueError(f"Invalid GitHub repository name: {repository!r}.")
        if not isinstance(origin, str) or not origin.strip():
            raise ValueError("Repository discovery origin must be a non-empty string.")
        origins.setdefault(repository, set()).add(origin)

    return [
        {
            "repository": repository,
            "discovery_origins": sorted(origins[repository]),
        }
        for repository in sorted(origins)
    ]
