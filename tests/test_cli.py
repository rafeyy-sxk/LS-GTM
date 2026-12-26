import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from lsgtm.cli import main


class CLITests(unittest.TestCase):
    def test_cli_should_create_company_and_lead_in_local_database(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            db_path = Path(temporary_directory) / "crm.sqlite3"

            company_output = io.StringIO()
            with contextlib.redirect_stdout(company_output):
                company_result = main(
                    [
                        "--db",
                        str(db_path),
                        "company",
                        "add",
                        "--name",
                        "Example Co",
                        "--domain",
                        "example.test",
                    ]
                )
            company_id = json.loads(company_output.getvalue())["company_id"]

            lead_output = io.StringIO()
            with contextlib.redirect_stdout(lead_output):
                lead_result = main(
                    [
                        "--db",
                        str(db_path),
                        "lead",
                        "add",
                        "--company-id",
                        str(company_id),
                        "--contact-name",
                        "Alex Example",
                        "--service",
                        "Voice AI",
                    ]
                )

            self.assertEqual(company_result, 0)
            self.assertEqual(lead_result, 0)
            self.assertEqual(json.loads(lead_output.getvalue())["lead_id"], 1)

    def test_cli_should_move_a_lead_to_an_approved_draft_without_sending(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            db_path = str(Path(temporary_directory) / "crm.sqlite3")

            def invoke(*arguments):
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    exit_code = main(["--db", db_path, *arguments])
                self.assertEqual(exit_code, 0)
                return json.loads(output.getvalue())

            company_id = invoke(
                "company", "add", "--name", "Example Co", "--domain", "example.test"
            )["company_id"]
            lead_id = invoke(
                "lead",
                "add",
                "--company-id",
                str(company_id),
                "--contact-name",
                "Alex Example",
                "--service",
                "SMS AI",
            )["lead_id"]
            invoke(
                "lead",
                "evidence",
                "--id",
                str(lead_id),
                "--claim",
                "Hiring an operations manager",
                "--source-url",
                "https://example.test/careers",
                "--observed-at",
                "2026-12-22",
                "--verified",
            )
            invoke("lead", "stage", "--id", str(lead_id), "--stage", "researching")
            invoke(
                "lead",
                "qualify",
                "--id",
                str(lead_id),
                "--result",
                "qualified",
                "--reason",
                "Verified role and service fit",
            )
            draft = invoke(
                "draft",
                "create",
                "--lead-id",
                str(lead_id),
                "--channel",
                "email",
            )
            reviewed = invoke(
                "draft",
                "review",
                "--id",
                str(draft["id"]),
                "--decision",
                "approved",
                "--note",
                "Approved for later manual use",
            )

            self.assertEqual(reviewed["status"], "approved")
            self.assertIn("Hiring an operations manager", reviewed["body"])

    def test_cli_should_not_expose_a_send_command(self):
        help_output = io.StringIO()
        with contextlib.redirect_stdout(help_output), self.assertRaises(SystemExit) as exit_context:
            main(["--help"])

        self.assertEqual(exit_context.exception.code, 0)
        self.assertIn("worker", help_output.getvalue().lower())
        self.assertNotIn("send-now", help_output.getvalue().lower())


if __name__ == "__main__":
    unittest.main()
