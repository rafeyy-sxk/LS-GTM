import json
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

from lsgtm.source_registry import (
    REPOSITORY_NAME_PATTERN,
    dedupe_repositories,
    extract_github_repositories,
)


ROOT = Path(__file__).resolve().parents[1]
CORE_REPOSITORIES = [
    "mcvalosborne/lead-research-agent",
    "siddartha19/OpenSales",
    "eracle/OpenOutreach",
    "Marcelluxx/lead-hunter-ai",
    "perceptcore/ai-client-hunter",
    "AntraTripathi74/AI-SDR",
    "gathnexadmin/Linkedin_Automation_with_Generative_AI",
]
DIRECTORIES = [
    "e2b-dev/awesome-ai-agents",
    "dariubs/awesome-lead-generation",
    "adops-tool/awesome-lead-generation",
    "NipunaRanasinghe/awesome-ai-agents",
    "aloth/awesome-ai-agents",
    "awelist/awesome-ai-agents",
]
TOPICS = ["cold-email", "email-enrichment", "linkedin-automation"]


def gh_api_json(args: list[str]) -> dict[str, object]:
    result = subprocess.run(
        ["gh", "api", *args],
        check=True,
        capture_output=True,
        text=True,
        timeout=120,
    )
    data = json.loads(result.stdout)
    if not isinstance(data, dict):
        raise ValueError("GitHub API response must be a JSON object.")
    return data


def get_repository_metadata(repository: str) -> dict[str, object]:
    metadata = gh_api_json([f"/repos/{repository}"])
    license_data = metadata.get("license")
    if not isinstance(license_data, dict):
        license_data = {}
    return {
        "repository": repository,
        "html_url": metadata.get("html_url"),
        "description": metadata.get("description"),
        "default_branch": metadata.get("default_branch"),
        "language": metadata.get("language"),
        "license": license_data.get("spdx_id"),
        "license_name": license_data.get("name"),
        "archived": metadata.get("archived"),
        "disabled": metadata.get("disabled"),
        "fork": metadata.get("fork"),
        "pushed_at": metadata.get("pushed_at"),
        "size": metadata.get("size"),
        "stargazers_count": metadata.get("stargazers_count"),
    }


def catalog_awesome_readmes(entries: list[dict[str, str]]) -> list[dict[str, str]]:
    readme_paths = list((ROOT / "sources/directories").glob("*/README.md"))
    for readme_path in readme_paths:
        origin = f"awesome:{readme_path.parent.name}"
        entries.extend(
            extract_github_repositories(readme_path.read_text(errors="replace"), origin)
        )
    return entries


def catalog_topics(entries: list[dict[str, str]]) -> list[dict[str, str]]:
    for topic in TOPICS:
        page = 1
        while True:
            query = f"/search/repositories?q=topic:{topic}&per_page=100&page={page}"
            response = gh_api_json([query])
            items = response.get("items", [])
            if not isinstance(items, list):
                raise ValueError(f"GitHub topic search returned an invalid item list: {topic}.")
            for item in items:
                if not isinstance(item, dict):
                    raise ValueError(f"GitHub topic search returned an invalid repository: {topic}.")
                repository = item.get("full_name")
                if (
                    not isinstance(repository, str)
                    or not REPOSITORY_NAME_PATTERN.fullmatch(repository)
                ):
                    raise ValueError(f"GitHub topic search returned an invalid repository: {topic}.")
                entries.append(
                    {
                        "repository": repository,
                        "discovery_origin": f"topic:{topic}",
                    }
                )
            if len(items) < 100:
                break
            page += 1
    return entries


def main() -> int:
    entries: list[dict[str, str]] = []
    for repository in CORE_REPOSITORIES:
        entries.append(
            {"repository": repository, "discovery_origin": "core-listed"}
        )
    for repository in DIRECTORIES:
        entries.append(
            {"repository": repository, "discovery_origin": "directory-listed"}
        )

    catalog_awesome_readmes(entries)
    catalog_topics(entries)
    deduplicated = dedupe_repositories(entries)

    cataloged_at = datetime.now(timezone.utc).isoformat()
    repositories_by_name = {
        str(entry["repository"]): entry["discovery_origins"]
        for entry in deduplicated
    }

    def fetch_metadata(repository: str) -> dict[str, object]:
        try:
            metadata = get_repository_metadata(repository)
        except (
            subprocess.CalledProcessError,
            subprocess.TimeoutExpired,
            OSError,
            ValueError,
        ) as error:
            metadata = {
                "repository": repository,
                "html_url": f"https://github.com/{repository}",
                "description": None,
                "default_branch": None,
                "language": None,
                "license": None,
                "license_name": None,
                "archived": None,
                "disabled": None,
                "fork": None,
                "pushed_at": None,
                "size": None,
                "stargazers_count": None,
                "metadata_error": f"GitHub API metadata unavailable ({type(error).__name__})",
            }
        metadata["discovery_origins"] = repositories_by_name[repository]
        metadata["cataloged_at"] = cataloged_at
        return metadata

    source_registry: list[dict[str, object]] = []
    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = {
            executor.submit(fetch_metadata, repository): repository
            for repository in repositories_by_name
        }
        for future in as_completed(futures):
            source_registry.append(future.result())
    source_registry.sort(key=lambda item: str(item["repository"]).lower())

    output = ROOT / "data/source_registry.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(
            {
                "cataloged_at": cataloged_at,
                "repository_count": len(source_registry),
                "repositories": source_registry,
            },
            indent=2,
        )
        + "\n"
    )
    print(output)
    print(len(source_registry))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
