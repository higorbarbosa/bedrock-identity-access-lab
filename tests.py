"""No AWS account or third-party packages required."""

import unittest, json, re
from pathlib import Path
from stack import build

resources = build("accessdesk-test")["Resources"]


def rules(name):
    return resources[name]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"]


class Tests(unittest.TestCase):
    def test_entry(self):
        self.assertEqual(
            resources["Method"]["Properties"]["AuthorizationType"], "AWS_IAM"
        )
        self.assertFalse(
            resources["Broker"]["Properties"]["AllowUnauthenticatedIdentities"]
        )
        self.assertEqual([p["Action"] for p in rules("Caller")], ["execute-api:Invoke"])

    def test_boundary(self):
        self.assertEqual(
            rules("Staff")[0]["Condition"]["ForAllValues:StringEquals"][
                "dynamodb:LeadingKeys"
            ],
            ["${aws:PrincipalTag/department}"],
        )
        self.assertEqual(
            rules("Director")[0]["Condition"]["ForAllValues:StringEquals"][
                "dynamodb:LeadingKeys"
            ],
            ["Support", "HR"],
        )

    def test_guard(self):
        for role, count in [("Director", 2), ("Staff", 1)]:
            invoke = rules(role)[1]
            self.assertEqual(len(invoke["Resource"]), count)
            self.assertIn(
                "bedrock:GuardrailIdentifier", invoke["Condition"]["StringEquals"]
            )

    def test_evidence(self):
        rows = json.loads(Path("sample.json").read_text())
        self.assertEqual(
            [r["status"] for r in rows],
            [403, 200, 403, 200, 403, 403, 403, 400, 200, 200],
        )
        self.assertEqual(sum("audit" in r for r in rows), 6)
        for r in rows:
            if r.get("documents") == 0:
                self.assertNotIn("answer", r)
                self.assertNotIn("document", r)

    def test_report(self):
        import subprocess, sys, tempfile, shutil

        with tempfile.TemporaryDirectory() as d:
            for f in ["sample.json", "viewer.html", "dashboard.py"]:
                shutil.copy(f, d)
            subprocess.run(
                [sys.executable, "dashboard.py", "sample.json"], cwd=d, check=True
            )
            self.assertEqual(
                (Path(d) / "accessdesk.html").read_text().count("<article hidden>"), 22
            )


if __name__ == "__main__":
    unittest.main()
