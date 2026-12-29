# Hands-on | Federated access to Amazon Bedrock with Amazon Cognito, IAM session tags and CloudTrail

[Português (Brasil)](README.pt-BR.md) · **AccessDesk** · AIP-C01 · Task 2.3 · Skill 2.3.3

Internal assistants often start with a simple job. Someone needs a short answer from a long policy before replying to a colleague. Once several departments share the assistant, the same question can have a different answer depending on who signs in.

## Meet AccessDesk

AccessDesk is an internal assistant that answers employee questions using company documents. Two people can sign in to the same application and have access to different collections.

Carlos needs the deadline for escalating a priority ticket. Ana looks up the training reimbursement limit. Lia oversees both teams. What should happen if Carlos selects the HR collection?

We’ll run ten requests and follow one from sign-in to the answer. Two requests return HTTP 403, but only one reaches Bedrock. The audit trail will show where each request stopped.

#### Explore the project

📂 **bedrock-identity-access-lab/**<br>
├─ 📄 [`tests.py`](tests.py) — local checks<br>
├─ 📄 [`stack.py`](stack.py) — defines roles and pools<br>
└─ 📄 [`worker.py`](worker.py) — resolves caller identity

☁️ **What will we create on AWS?**

Deployment starts with `lab.py deploy`. Cognito pools and IAM roles issue scoped credentials. API Gateway authenticates requests and Lambda checks access using DynamoDB.

**30–45 minutes · us-east-1 · standalone.** The Python client runs live in CloudShell. The interactive HTML viewer replays your results offline. For a free walkthrough, download the repository and run `python3 dashboard.py sample.json` in its root. Open `accessdesk.html`.

![The ten checks include four summaries and six expected refusals.](images/shot1.png)

*The ten checks include four summaries and six expected refusals.*

## Architecture · Federated API access and retrieval with session tags

![AccessDesk request path in Northern Virginia. Numbers refer to the steps below.](architecture/flow-en.png)

*AccessDesk request path in Northern Virginia. Numbers refer to the steps below.*

1. **Sign in.** [lab.py](lab.py) authenticates a synthetic user in a Cognito User Pool. The [Identity Pool](https://docs.aws.amazon.com/cognito/latest/developerguide/amazon-cognito-integrating-user-pools-with-identity-pools.html) exchanges the ID token for temporary AWS credentials. Guest access is off.
2. **Sign the request.** CloudShell runs the client. Its federated Caller role can invoke only the deployed POST route. API Gateway validates the SigV4 signature with `AWS_IAM`.
3. **Resolve identity.** [Lambda](worker.py) looks up the Cognito identity ID from API Gateway in DynamoDB. An administrator seeded the mapping during deployment. The client may select a collection but cannot set its own department.
4. **Choose permissions.** Lambda assumes Staff or Director via AWS STS for 15 minutes. The role controls the model list (RBAC). The department session tag carries an attribute for data access (ABAC).
5. **Retrieve.** The assumed session reads one document by exact partition key. Staff must match the tag. Director can read either collection. An unsuccessful read stops the workflow here.
6. **Summarize.** Lambda sends the selected document to Nova through Converse. The role permits `bedrock:InvokeModel` only with the specified guardrail version.
7. **Audit.** Lambda writes decision metadata to CloudWatch Logs. CloudTrail records the Bedrock API event. Join them by session name and request ID.

<details><summary>Text diagram</summary>

```mermaid
flowchart LR
 C[CloudShell] <-->|1| P[Cognito]
 C -->|2 SigV4| A[API Gateway]
 A -->|3| L[Lambda]
 L -->|4| S[STS]
 L -->|5| D[DynamoDB]
 L -->|6| B[Bedrock]
 B -->|7| T[CloudTrail]
 L --> W[CloudWatch Logs]
```
</details>

## Prerequisites

- [ ] Sign in to a sandbox account and select **US East (N. Virginia)**. Open standard **CloudShell** from the console toolbar. Keep one session in this Region. Git, Python 3, boto3, jq and the AWS CLI are preinstalled.
- [ ] In **Amazon Bedrock → Model catalog**, check regional access to Nova Micro and Nova Pro. Review the [template generator](stack.py) with your administrator. You need permission to deploy and remove the pictured services, create and pass scoped IAM roles, administer the test users, seed the table, read logs and run `cloudtrail:LookupEvents`.
- [ ] Use fictional content only. No external identity tenant or previous lab is needed.

**Cost · December 2026, us-east-1.** Budget under US$1 for one short run at this volume, excluding unrelated resources and taxes. Four summaries used 158 input and 108 output tokens. [Models and guardrails](https://aws.amazon.com/bedrock/pricing/), [Cognito](https://aws.amazon.com/cognito/pricing/), API calls, compute, storage and logs can incur charges. This estimate is not a spending limit. Delete the stack even after failures.

## Hands-on

### 1. Deploy the sandbox

```bash
git clone https://github.com/higorbarbosa/bedrock-identity-access-lab.git ad233
cd ad233
ls -1
```

Check that the listing includes `tests.py`. If it’s missing, check your directory with `pwd` before continuing.

```bash
python3 tests.py -v
python3 -u lab.py deploy
```

Expect five local checks. The script submits a CloudFormation stack named `accessdesk-xxxxxxxx`. In **CloudFormation → Stacks → Events**, wait for `CREATE_COMPLETE` and three identity IDs in CloudShell. The named IAM capability lets CloudFormation create the two named roles. Passwords are randomly generated and stored in `.passwords` with restricted permissions. Keep that file and `.accessdesk` private.

![Each test user receives a distinct Cognito identity ID.](images/aws2.png)

*Each test user receives a distinct Cognito identity ID.*

### 2. Run the authorization matrix

```bash
python3 -u lab.py run
```

Wait for `10 of 10 passed`. A PASS means the observed result matched the expected outcome, including denials. The script overwrites `results.json` on a new run. Save your evidence first.

![CloudShell reports the status and decision for each call.](images/aws3.png)

*CloudShell reports the status and decision for each call.*

```bash
python3 lab.py audit
python3 dashboard.py
realpath accessdesk.html
```

CloudTrail may take several minutes. If fewer than six events match, repeat these three commands later. In CloudShell choose **Actions → Download file**, paste the absolute HTML path and open the download. Select a row or click **Next**. The panel contains the combined results of all three users, so only the lab operator should see it.

### 3. Follow Carlos from sign-in to the first summary

![The unsigned control returns HTTP 403 at API Gateway. No Lambda trace is present.](images/shot2.png)

*The unsigned control returns HTTP 403 at API Gateway. No Lambda trace is present.*

Select **Support summary**. Carlos asks for the Support policy using Nova Micro and guardrail version 1. Check the two deadlines. Swapping them would change the escalation procedure even if every access check passed.

![Acknowledge within 15 minutes and escalate after 30 minutes.](images/shot3.png)

*Acknowledge within 15 minutes and escalate after 30 minutes.*

```bash
jq '.[1] | {identity,department,payload,document,answer}' results.json
```

![The client selected a collection. The trusted department came from the server.](images/aws4.png)

*The client selected a collection. The trusted department came from the server.*

### 4. Change only the document collection

Open **Cross-department read**. Keep the caller and model fixed. The [DynamoDB condition](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/specifying-conditions.html) compares the partition key with `${aws:PrincipalTag/department}`. Carlos still has Support in his session.

```bash
STACK=$(cut -d/ -f2 .accessdesk)
aws iam get-role-policy --role-name "$STACK-Staff" --policy-name AccessDesk --query 'PolicyDocument.Statement[0].Condition'
```

![Null checks that LeadingKeys is present. Every key must match the department.](images/aws15.png)

*Null checks that LeadingKeys is present. Every key must match the department.*

![Carlos asks for HR. DynamoDB denies the read before inference.](images/shot4.png)

*Carlos asks for HR. DynamoDB denies the read before inference.*

![Ana can retrieve the HR policy on the same route.](images/shot5.png)

*Ana can retrieve the HR policy on the same route.*

![Ana cannot retrieve the Support procedure.](images/shot6.png)

*Ana cannot retrieve the Support procedure.*

```bash
jq '.[2,4] | {department,scope,documents,inference,decision}' results.json
```

![Both denied reads show zero documents and SKIPPED.](images/aws5.png)

*Both denied reads show zero documents and SKIPPED.*

![Compare requested key and department across sessions.](images/shot12.png)

*Compare requested key and department across sessions.*

### 5. Separate model access from guardrail enforcement

Return to Carlos’s successful request. Switch from Micro to Pro by selecting **Restricted model**. Then compare Ana’s successful request with **Missing guardrail**. Here the model stays the same. The [guardrail condition](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-permissions-id.html) requires version 1 on the invocation. The role has no other allow for that action.

![Carlos retrieved the procedure but Staff cannot invoke Nova Pro.](images/shot7.png)

*Carlos retrieved the procedure but Staff cannot invoke Nova Pro.*

![Ana selected an allowed model and omitted the required guardrail.](images/shot8.png)

*Ana selected an allowed model and omitted the required guardrail.*

```bash
jq '.[5,6] | {user,payload,documents,error}' results.json
```

![Both calls retrieved one document and returned AccessDeniedException.](images/aws6.png)

*Both calls retrieved one document and returned AccessDeniedException.*

The test verifies IAM enforcement. The HATE filter is configured at HIGH on input and output. These benign documents do not measure detection quality. Review other policies before relying on a conditional allow in production.

![Read the model and guardrail columns together to explain each result.](images/shot13.png)

*Read the model and guardrail columns together to explain each result.*

### 6. Check the identity boundary and executive access

Open **Forged department**. The client included an extra department attribute. Lambda accepts only scope, model and guard. The response is HTTP 400 because the payload is invalid. The application created a trace but never assumed a data role for this request.

![The server rejects the extra field before reading a policy.](images/shot9.png)

*The server rejects the extra field before reading a policy.*

```bash
jq '.[7] | {department,payload,status,decision}' results.json
```

![Compare Support in the profile with HR in the submitted payload.](images/aws7.png)

*Compare Support in the profile with HR in the submitted payload.*

Lia belongs to Executive. Director explicitly permits the two document keys and both models. Its trust policy checks the Executive tag. In this implementation Lambda remains a trusted intermediary. It can read the entire table and choose a role. A compromised worker could abuse that authority. In production, separate the identity mapping store and constrain how sessions inherit attributes.

![Lia summarizes the Support document with Nova Pro.](images/shot10.png)

*Lia summarizes the Support document with Nova Pro.*

![The same executive profile can read the HR collection.](images/shot11.png)

*The same executive profile can read the HR collection.*

![Both summaries preserve the two Support deadlines.](images/shot14.png)

*Both summaries preserve the two Support deadlines.*

![Both preserve USD 750 per year and the 45-day receipt deadline. Two samples cannot establish model quality.](images/shot15.png)

*Both preserve USD 750 per year and the 45-day receipt deadline. Two samples cannot establish model quality.*

### 7. Trace an inference across services

```bash
python3 lab.py audit
TRACE=$(jq -r '.[1].trace' results.json)
aws logs tail "/aws/lambda/$STACK" --since 1h --format short | grep "$TRACE"
```

![CloudTrail matched four successful Converse calls and two denied attempts.](images/aws16.png)

*CloudTrail matched four successful Converse calls and two denied attempts.*

![The Lambda log ties the Cognito identity to the role session and request ID.](images/aws17.png)

*The Lambda log ties the Cognito identity to the role session and request ID.*

In **CloudTrail → Event history**, filter by **Event name → Converse** in us-east-1. Open an event and compare `requestID` and the suffix of `userIdentity.arn` with the log. The event ID identifies the audit record itself. The username in the dashboard comes from the test client. CloudTrail sees an assumed role.

![Six calls reached Bedrock. The other four stopped earlier.](images/shot16.png)

*Six calls reached Bedrock. The other four stopped earlier.*

![Start with the session for Carlos’s authorized request.](images/shot17.png)

*Start with the session for Carlos’s authorized request.*

![Ana’s HR request has its own request ID and session.](images/shot18.png)

*Ana’s HR request has its own request ID and session.*

![A restricted model still leaves an audit event.](images/shot19.png)

*A restricted model still leaves an audit event.*

![The missing guardrail produces a distinct event for Ana.](images/shot20.png)

*The missing guardrail produces a distinct event for Ana.*

![Follow Lia’s first role session to the Support response.](images/shot21.png)

*Follow Lia’s first role session to the Support response.*

![The second request uses the same Cognito identity and a new STS session.](images/shot22.png)

*The second request uses the same Cognito identity and a new STS session.*

The [Bedrock management events](https://docs.aws.amazon.com/bedrock/latest/userguide/logging-using-cloudtrail.html) remain in regional event history for 90 days. The script checks up to 200 Bedrock events over two hours. This lab creates no trail or immutable archive. To retain evidence longer, evaluate a dedicated trail, S3 Object Lock and restricted log access.

### Optional local interface

On a private workstation with Python 3.9 or later, run `python3 app.py` at the repository root. Open [AccessDesk](http://127.0.0.1:8765/). Choose **carlos → Support → micro**, enable **Guardrail v1** and click **Run scenario**. Change only the collection to **HR**. Offline mode looks up [sample.json](sample.json) and flags combinations that were never recorded.

For billable custom requests, run the entire procedure from step 1 **locally** instead of in CloudShell. Install [AWS CLI v2](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html), Git, jq and Python 3.11. Set up [temporary access](https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-sso.html) with `aws configure sso`, select your profile with `export AWS_PROFILE=your-profile` and run `aws sso login`. Check `aws --version` and `aws sts get-caller-identity`, then set `export AWS_DEFAULT_REGION=us-east-1`. On macOS or Linux, before deployment run `python3 -m venv .venv`, `source .venv/bin/activate` and `python3 -m pip install -U boto3`.

After local deployment run `python3 app.py --live`. The server uses all three synthetic accounts on the operator’s workstation. Each submission signs in with Cognito and signs an API request. The server allows ten submissions per process. Keep the port and files private. Stop with Ctrl+C before cleanup. Custom requests are separate from the ten-case report.

### 8. Remove the environment

```bash
python3 -u lab.py destroy
test ! -e .passwords && test ! -e .accessdesk && echo "Local credentials and stack pointer removed"
```

![Wait for DELETE_COMPLETE before closing CloudShell.](images/aws19.png)

*Wait for DELETE_COMPLETE before closing CloudShell.*

![Check that both local state files are gone.](images/aws20.png)

*Check that both local state files are gone.*

Verify deletion in **CloudFormation → Stacks → Deleted**. The stack owns the log group, users, API, roles, table, guardrail and Lambda. Delete your local HTML and results when finished. If the state file is lost, verify the exact stack name and Region before selecting **Delete** in the console.

## Troubleshooting

- **Stack rollback.** Run `python3 lab.py events` and inspect the first failed logical resource in CloudFormation. Resolve missing permissions with your administrator and run destroy before redeploying.
- **Unexpected 403.** Check the unsigned control separately. For a signed request, check the role, regional model availability, guardrail ARN and version. A 403 alone cannot identify a policy.
- **No audit match.** Allow for delivery, check the time window and verify the CloudTrail lookup permission. Rerun audit and regenerate the HTML without repeating inference.

## Exam tips · Skill 2.3.3

- Workforce access across AWS accounts usually points to IAM Identity Center. Here Cognito handles application users. A corporate IdP could federate through SAML or OIDC. This lab uses local User Pool users and federates their ID tokens into temporary AWS sessions.
- A request for document isolation calls for authorization during retrieval. The exact-key lookup here is a minimal retrieval-augmented generation pattern. It uses no embeddings or vector store.
- For audit questions, distinguish API activity from prompt and response logging. Review existing model invocation logging settings before using sensitive data.

## Summary

Carlos and Ana could summarize their own policies. Lia could read both. The most useful evidence came from two failed requests. A denied read returned zero documents. A denied model call left a Converse event and no generated answer.
