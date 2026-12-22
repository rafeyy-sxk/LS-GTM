import unittest
from unittest.mock import patch

from scripts.catalog_sources import catalog_topics, gh_api_json


class CatalogSourceTests(unittest.TestCase):
    @patch("scripts.catalog_sources.subprocess.run")
    def test_github_api_helper_should_reject_non_object_json(self, mock_run):
        mock_run.return_value.stdout = "[]"

        with self.assertRaisesRegex(ValueError, "JSON object"):
            gh_api_json(["/repos/example/repository"])

    @patch("scripts.catalog_sources.gh_api_json")
    def test_topic_catalog_should_reject_malformed_repository_entry(self, mock_api):
        mock_api.return_value = {"items": [{"full_name": "bad/name/issues"}]}

        with self.assertRaisesRegex(ValueError, "invalid repository"):
            catalog_topics([])

    @patch("scripts.catalog_sources.gh_api_json")
    def test_topic_catalog_should_reject_non_list_items(self, mock_api):
        mock_api.return_value = {"items": "not-a-list"}

        with self.assertRaisesRegex(ValueError, "invalid item list"):
            catalog_topics([])


if __name__ == "__main__":
    unittest.main()
