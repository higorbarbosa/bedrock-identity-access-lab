from pathlib import Path


def build(name):
    resources = {}

    def add(key, kind, **props):
        resources[key] = dict(Type="AWS::" + kind, Properties=props)

    def ref(k):
        return {"Ref": k}

    def sub(s):
        return {"Fn::Sub": s}

    def attr(k, v="Arn"):
        return {"Fn::GetAtt": [k, v]}

    def policy(*rules):
        return dict(Version="2012-10-17", Statement=list(rules))

    def allow(action, resource, **options):
        return dict(Effect="Allow", Action=action, Resource=resource, **options)

    def role(key, trust, *rules):
        add(
            key,
            "IAM::Role",
            AssumeRolePolicyDocument=policy(trust),
            Policies=[dict(PolicyName="AccessDesk", PolicyDocument=policy(*rules))],
        )

    def trust(principal, actions="sts:AssumeRole", **extra):
        return dict(Effect="Allow", Principal=principal, Action=actions, **extra)

    add(
        "Pool",
        "Cognito::UserPool",
        UserPoolName=name,
        AdminCreateUserConfig={"AllowAdminCreateUserOnly": True},
        UserPoolTier="LITE",
    )
    add(
        "Client",
        "Cognito::UserPoolClient",
        UserPoolId=ref("Pool"),
        GenerateSecret=False,
        ExplicitAuthFlows=["ALLOW_USER_PASSWORD_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"],
    )
    add(
        "Broker",
        "Cognito::IdentityPool",
        AllowUnauthenticatedIdentities=False,
        CognitoIdentityProviders=[
            dict(ClientId=ref("Client"), ProviderName=attr("Pool", "ProviderName"))
        ],
    )
    add(
        "Table",
        "DynamoDB::Table",
        BillingMode="PAY_PER_REQUEST",
        AttributeDefinitions=[dict(AttributeName="pk", AttributeType="S")],
        KeySchema=[dict(AttributeName="pk", KeyType="HASH")],
    )
    add(
        "Guard",
        "Bedrock::Guardrail",
        Name=name,
        BlockedInputMessaging="Input blocked",
        BlockedOutputsMessaging="Output blocked",
        ContentPolicyConfig=dict(
            FiltersConfig=[
                dict(Type="HATE", InputStrength="HIGH", OutputStrength="HIGH")
            ]
        ),
    )
    add(
        "Version",
        "Bedrock::GuardrailVersion",
        GuardrailIdentifier=attr("Guard", "GuardrailArn"),
    )
    add("Logs", "Logs::LogGroup", LogGroupName="/aws/lambda/" + name, RetentionInDays=1)
    role(
        "Worker",
        trust({"Service": "lambda.amazonaws.com"}),
        allow(["logs:CreateLogStream", "logs:PutLogEvents"], attr("Logs")),
        allow("dynamodb:GetItem", attr("Table")),
        allow(
            ["sts:AssumeRole", "sts:TagSession"],
            sub("arn:aws:iam::${AWS::AccountId}:role/" + name + "-*"),
        ),
    )
    for key, departments, models in [
        ("Staff", ["Support", "HR"], ["micro"]),
        ("Director", ["Executive"], ["micro", "pro"]),
    ]:
        keys = (
            ["Support", "HR"]
            if key == "Director"
            else ["${aws:PrincipalTag/department}"]
        )
        role(
            key,
            trust(
                {"AWS": attr("Worker")},
                ["sts:AssumeRole", "sts:TagSession"],
                Condition={
                    "StringEquals": {"aws:RequestTag/department": departments},
                    "ForAllValues:StringEquals": {"aws:TagKeys": ["department"]},
                },
            ),
            allow(
                "dynamodb:GetItem",
                attr("Table"),
                Condition={
                    "ForAllValues:StringEquals": {"dynamodb:LeadingKeys": keys},
                    "Null": {"dynamodb:LeadingKeys": "false"},
                },
            ),
            allow(
                "bedrock:InvokeModel",
                [
                    "arn:aws:bedrock:us-east-1::foundation-model/amazon.nova-"
                    + m
                    + "-v1:0"
                    for m in models
                ],
                Condition={
                    "StringEquals": {
                        "bedrock:GuardrailIdentifier": sub("${Guard.GuardrailArn}:1")
                    }
                },
            ),
            allow("bedrock:ApplyGuardrail", attr("Guard", "GuardrailArn")),
        )
        resources[key]["Properties"]["RoleName"] = name + "-" + key
    add(
        "Function",
        "Lambda::Function",
        FunctionName=name,
        Runtime="python3.13",
        Handler="index.handler",
        Code={"ZipFile": Path("worker.py").read_text()},
        Role=attr("Worker"),
        Timeout=27,
        MemorySize=256,
        Environment={
            "Variables": dict(
                TABLE=ref("Table"),
                STAFF=attr("Staff"),
                DIRECTOR=attr("Director"),
                GUARD=attr("Guard", "GuardrailArn"),
            )
        },
    )
    add(
        "Api",
        "ApiGateway::RestApi",
        Name=name,
        EndpointConfiguration={"Types": ["REGIONAL"]},
    )
    path = sub("arn:aws:execute-api:us-east-1:${AWS::AccountId}:${Api}/lab/POST/")
    add(
        "Permit",
        "Lambda::Permission",
        Action="lambda:InvokeFunction",
        FunctionName=ref("Function"),
        Principal="apigateway.amazonaws.com",
        SourceArn=path,
    )
    add(
        "Method",
        "ApiGateway::Method",
        RestApiId=ref("Api"),
        ResourceId=attr("Api", "RootResourceId"),
        HttpMethod="POST",
        AuthorizationType="AWS_IAM",
        Integration=dict(
            Type="AWS_PROXY",
            IntegrationHttpMethod="POST",
            Uri=sub(
                "arn:aws:apigateway:us-east-1:lambda:path/2015-03-31/functions/${Function.Arn}/invocations"
            ),
        ),
    )
    add("Deployment", "ApiGateway::Deployment", RestApiId=ref("Api"), StageName="lab")
    resources["Deployment"]["DependsOn"] = "Method"
    role(
        "Caller",
        trust(
            {"Federated": "cognito-identity.amazonaws.com"},
            "sts:AssumeRoleWithWebIdentity",
            Condition={
                "StringEquals": {"cognito-identity.amazonaws.com:aud": ref("Broker")},
                "ForAnyValue:StringLike": {
                    "cognito-identity.amazonaws.com:amr": "authenticated"
                },
            },
        ),
        allow("execute-api:Invoke", path),
    )
    add(
        "Binding",
        "Cognito::IdentityPoolRoleAttachment",
        IdentityPoolId=ref("Broker"),
        Roles={"authenticated": attr("Caller")},
    )
    return dict(
        Resources=resources,
        Outputs={
            k: {"Value": ref(k)}
            for k in ["Pool", "Client", "Broker", "Table", "Api", "Logs", "Guard"]
        },
    )
