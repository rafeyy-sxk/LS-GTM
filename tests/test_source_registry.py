import unittest

from lsgtm.source_registry import dedupe_repositories, extract_github_repositories


class SourceRegistryTests(unittest.TestCase):
    def test_extract_github_repositories_should_ignore_github_site_paths(self):
        readme = """
        - [Lead tool](https://github.com/acme/lead-tool)
        - [GitHub topic](https://github.com/topics/cold-email)
        - [Issue](https://github.com/acme/lead-tool/issues)
        """

        self.assertEqual(
            extract_github_repositories(readme, "listed"),
            [{"repository": "acme/lead-tool", "discovery_origin": "listed"}],
        )

    def test_dedupe_repositories_should_keep_one_repo_and_all_origins(self):
        entries = [
            {"repository": "acme/lead-tool", "discovery_origin": "cold-email"},
            {"repository": "acme/lead-tool", "discovery_origin": "awesome-list"},
            {"repository": "other/prospect-agent", "discovery_origin": "email-enrichment"},
        ]

        self.assertEqual(
            dedupe_repositories(entries),
            [
                {"repository": "acme/lead-tool", "discovery_origins": ["awesome-list", "cold-email"]},
                {"repository": "other/prospect-agent", "discovery_origins": ["email-enrichment"]},
            ],
        )

    def test_extract_github_repositories_should_handle_duplicate_links(self):
        readme = "https://github.com/acme/tool\nhttps://github.com/acme/tool"
        self.assertEqual(len(extract_github_repositories(readme, "topic")), 1)

    def test_dedupe_repositories_should_reject_invalid_repository_names(self):
        with self.assertRaisesRegex(ValueError, "Invalid GitHub repository name"):
            dedupe_repositories(
                [{"repository": "acme/tool/issues", "discovery_origin": "topic"}]
            )

    def test_dedupe_repositories_should_reject_missing_discovery_origin(self):
        with self.assertRaisesRegex(ValueError, "origin"):
            dedupe_repositories([{"repository": "acme/tool", "discovery_origin": ""}])
