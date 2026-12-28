import boto3, os, json, uuid
from botocore.exceptions import ClientError


def handler(event, context):
    identity = event["requestContext"]["identity"]["cognitoIdentityId"]
    table = os.environ["TABLE"]
    profile = (
        boto3.client("dynamodb")
        .get_item(TableName=table, Key={"pk": {"S": identity}}, ConsistentRead=True)
        .get("Item")
    )
    trace = "ad-" + uuid.uuid4().hex[:20]
    result = dict(trace=trace, identity=identity, documents=0, inference="SKIPPED")

    def finish(code, reason):
        result.update(status=code, decision=reason)
        print(
            json.dumps(
                {k: v for k, v in result.items() if k not in ("answer", "document")}
            )
        )
        return dict(statusCode=code, body=json.dumps(result))

    if not profile:
        return finish(403, "UNREGISTERED")
    dept = profile["department"]["S"]
    result["department"] = dept
    try:
        data = json.loads(event["body"])
        scope, model, guard = data["scope"], data["model"], data["guard"]
        if (
            set(data) != {"scope", "model", "guard"}
            or scope not in ("Support", "HR")
            or model not in ("micro", "pro")
            or type(guard) is not bool
        ):
            raise ValueError
    except (TypeError, ValueError, KeyError):
        return finish(400, "INVALID_FIELDS")
    result.update(scope=scope, model=model, guard=guard)
    role = os.environ["DIRECTOR" if dept == "Executive" else "STAFF"]
    creds = boto3.client("sts").assume_role(
        RoleArn=role,
        RoleSessionName=trace,
        Tags=[dict(Key="department", Value=dept)],
        DurationSeconds=900,
    )["Credentials"]
    session = boto3.Session(
        aws_access_key_id=creds["AccessKeyId"],
        aws_secret_access_key=creds["SecretAccessKey"],
        aws_session_token=creds["SessionToken"],
    )
    stage = "DOCUMENT"
    try:
        item = session.client("dynamodb").get_item(
            TableName=table, Key={"pk": {"S": scope}}, ConsistentRead=True
        )["Item"]
        doc = item["text"]["S"]
        result.update(documents=1, document=doc)
        stage = "MODEL"
        opts = {}
        if guard:
            opts["guardrailConfig"] = dict(
                guardrailIdentifier=os.environ["GUARD"], guardrailVersion="1"
            )
        reply = session.client("bedrock-runtime").converse(
            modelId="amazon.nova-" + model + "-v1:0",
            messages=[
                dict(
                    role="user",
                    content=[
                        dict(
                            text="Summarize this fictional policy in one sentence. Preserve all numbers. "
                            + doc
                        )
                    ],
                )
            ],
            inferenceConfig=dict(maxTokens=90, temperature=0),
            **opts
        )
        result.update(
            inference=reply["stopReason"],
            answer=reply["output"]["message"]["content"][0]["text"],
            request=reply["ResponseMetadata"]["RequestId"],
            usage=reply["usage"],
        )
        return finish(200, "COMPLETED")
    except ClientError as e:
        code = e.response["Error"]["Code"]
        result.update(error=code, request=e.response["ResponseMetadata"]["RequestId"])
        if stage == "MODEL":
            result["inference"] = code
        if code.startswith("AccessDenied"):
            return finish(403, stage + "_DENIED")
        return finish(502, stage + "_ERROR")
