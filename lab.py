import boto3, json, secrets, sys, time, datetime, os, re
from pathlib import Path
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.credentials import Credentials
from botocore.httpsession import URLLib3Session
from stack import build

os.umask(0o077)
state = Path(".accessdesk")
region = "us-east-1"


def client(service):
    return boto3.client(service, region_name=region)


cf = client("cloudformation")
idp = client("cognito-idp")
broker = client("cognito-identity")
db = client("dynamodb")
users = {"carlos": "Support", "ana": "HR", "lia": "Executive"}
docs = {
    "Support": "Ticket S-14. Acknowledge priority incidents within 15 minutes. Escalate after 30 minutes.",
    "HR": "Policy H-08. Employees have a learning allowance of USD 750 per year. Submit receipts within 45 days.",
}


def outputs():
    return {
        x["OutputKey"]: x["OutputValue"]
        for x in cf.describe_stacks(StackName=name)["Stacks"][0]["Outputs"]
    }


def login(user, password):
    jwt = idp.initiate_auth(
        ClientId=o["Client"],
        AuthFlow="USER_PASSWORD_AUTH",
        AuthParameters=dict(USERNAME=user, PASSWORD=password),
    )["AuthenticationResult"]["IdToken"]
    tokens = {"cognito-idp.us-east-1.amazonaws.com/" + o["Pool"]: jwt}
    ident = broker.get_id(IdentityPoolId=o["Broker"], Logins=tokens)["IdentityId"]
    c = broker.get_credentials_for_identity(IdentityId=ident, Logins=tokens)[
        "Credentials"
    ]
    return ident, Credentials(c["AccessKeyId"], c["SecretKey"], c["SessionToken"])


def seed():
    passwords = {}
    for scope, text in docs.items():
        db.put_item(
            TableName=o["Table"], Item={"pk": {"S": scope}, "text": {"S": text}}
        )
    for user, dept in users.items():
        args = dict(UserPoolId=o["Pool"], Username=user)
        idp.admin_create_user(**args, MessageAction="SUPPRESS")
        password = secrets.token_hex(20) + "A!z9"
        idp.admin_set_user_password(**args, Password=password, Permanent=True)
        ident, _ = login(user, password)
        db.put_item(
            TableName=o["Table"], Item={"pk": {"S": ident}, "department": {"S": dept}}
        )
        passwords[user] = password
        print(user, dept, ident)
    Path(".passwords").write_text(json.dumps(passwords))


def invoke(creds, body):
    req = AWSRequest(
        method="POST",
        url="https://" + o["Api"] + ".execute-api.us-east-1.amazonaws.com/lab/",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    if creds:
        SigV4Auth(creds, "execute-api", region).add_auth(req)
    res = URLLib3Session(timeout=32).send(req.prepare())
    return dict(json.loads(res.content), status=res.status_code)


cases = [
    ("Unsigned request", "carlos", "Support", "micro", True, 403),
    ("Support summary", "carlos", "Support", "micro", True, 200),
    ("Cross-department read", "carlos", "HR", "micro", True, 403),
    ("HR summary", "ana", "HR", "micro", True, 200),
    ("Reverse isolation", "ana", "Support", "micro", True, 403),
    ("Restricted model", "carlos", "Support", "pro", True, 403),
    ("Missing guardrail", "ana", "HR", "micro", False, 403),
    ("Forged department", "carlos", "HR", "micro", True, 400),
    ("Executive support", "lia", "Support", "pro", True, 200),
    ("Executive HR", "lia", "HR", "pro", True, 200),
]


def run():
    pw = json.loads(Path(".passwords").read_text())
    sessions = {u: login(u, pw[u])[1] for u in users}
    rows = []
    for i, (label, user, scope, model, guard, expected) in enumerate(cases):
        body = dict(scope=scope, model=model, guard=guard)
        if i == 7:
            body["department"] = "HR"
        row = invoke(sessions[user] if i else None, body)
        row.update(
            label=label,
            user=user if i else "anonymous",
            payload=body,
            expected=expected,
        )
        row["pass"] = (
            row["status"] == expected
            and (
                i == 0
                or row.get("decision")
                == [
                    "",
                    "COMPLETED",
                    "DOCUMENT_DENIED",
                    "COMPLETED",
                    "DOCUMENT_DENIED",
                    "MODEL_DENIED",
                    "MODEL_DENIED",
                    "INVALID_FIELDS",
                    "COMPLETED",
                    "COMPLETED",
                ][i]
            )
            and (expected != 200 or row.get("inference") == "end_turn")
        )
        rows.append(row)
        print(
            "%2d  %-23s %-10s %s  %-18s %s"
            % (
                i + 1,
                label,
                row["user"],
                row["status"],
                row.get("decision", row.get("message", "")),
                "PASS" if row["pass"] else "CHECK",
            )
        )
        if not row["pass"]:
            print(row)
        Path("results.json").write_text(json.dumps(rows, indent=2))
        time.sleep(1)
    print(sum(r["pass"] for r in rows), "of", len(rows), "passed")


def audit():
    rows = json.loads(Path("results.json").read_text())
    events = (
        client("cloudtrail")
        .get_paginator("lookup_events")
        .paginate(
            LookupAttributes=[
                dict(AttributeKey="EventSource", AttributeValue="bedrock.amazonaws.com")
            ],
            StartTime=datetime.datetime.now(datetime.timezone.utc)
            - datetime.timedelta(hours=2),
            PaginationConfig={"MaxItems": 200},
        )
    )
    for page in events:
        for event in page["Events"]:
            e = json.loads(event["CloudTrailEvent"])
            for r in rows:
                if (
                    r.get("request")
                    and e.get("requestID") == r["request"]
                    and e["userIdentity"].get("arn", "").endswith("/" + r["trace"])
                ):
                    r["audit"] = dict(
                        event=e["eventName"],
                        time=e["eventTime"],
                        region=e["awsRegion"],
                        id=e["eventID"],
                    )
    print("CloudTrail matches", sum("audit" in r for r in rows))
    for r in rows:
        if "audit" in r:
            print(r["user"], r["trace"], r["audit"]["event"], r["request"])
    Path("results.json").write_text(json.dumps(rows, indent=2))


if __name__ == "__main__":
    command = sys.argv[1]
    if command == "deploy":
        if state.exists():
            sys.exit("Existing lab. Inspect .accessdesk first.")
        name = "accessdesk-" + secrets.token_hex(4)
        print("Creating", name, region)
        stack = cf.create_stack(
            StackName=name,
            TemplateBody=json.dumps(build(name)),
            Capabilities=["CAPABILITY_NAMED_IAM"],
            TimeoutInMinutes=12,
        )
        state.write_text(stack["StackId"])
        cf.get_waiter("stack_create_complete").wait(
            StackName=name, WaiterConfig={"Delay": 6, "MaxAttempts": 140}
        )
        print("CREATE_COMPLETE")
    name = state.read_text()
    if command == "destroy":
        if not re.fullmatch(
            r"arn:aws:cloudformation:us-east-1:\d+:stack/accessdesk-[a-f0-9]{8}/[0-9a-f-]+",
            name,
        ):
            raise ValueError("Unexpected stack")
        print("Deleting", name.split("/")[1])
        cf.delete_stack(StackName=name)
        cf.get_waiter("stack_delete_complete").wait(
            StackName=name, WaiterConfig={"Delay": 6, "MaxAttempts": 150}
        )
        print("DELETE_COMPLETE")
        Path(".passwords").unlink(missing_ok=True)
        state.unlink()
    else:
        o = outputs()
        if command == "deploy":
            seed()
        elif command == "run":
            run()
        elif command == "audit":
            audit()
        elif command == "events":
            for e in cf.describe_stack_events(StackName=name)["StackEvents"]:
                if "FAILED" in e["ResourceStatus"]:
                    print(e["LogicalResourceId"], e.get("ResourceStatusReason"))
