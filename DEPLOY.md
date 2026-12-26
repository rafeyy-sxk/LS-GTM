# Deploy LS-GTM on AWS Amplify

This project is meant to be deployed by connecting the GitHub repository in the Amplify console. AWS access keys are not required on a developer laptop.

PostgreSQL is the hosted database. SQLite stays local-only because Lambda filesystems are ephemeral. Relational CRM data, sequences, and suppression lists fit Postgres better than DynamoDB for this MVP.

## 1. Create the Amplify app

1. Open the [Amplify console](https://console.aws.amazon.com/amplify/).
2. Choose **Create new app** → **GitHub**.
3. Authorize GitHub and select `rafeyy-sxk/LS-GTM`.
4. Select branch `cursor/finish-lsgtm-mvp-8cce` for the first deploy, or the default branch after merge (`feat/initial-lsgtm-publication`).
5. Amplify should detect `amplify.yml`. Keep the default app name or set `LS-GTM`.
6. Enable **fullstack** / Gen 2 backend builds if the console asks. The backend phase runs `npx ampx pipeline-deploy`.

## 2. Provision PostgreSQL

Create an RDS or Aurora PostgreSQL database that Lambda can reach.

- Prefer Aurora Serverless v2 in the same VPC as the Lambda functions if you lock the database down.
- For a first private deploy, a publicly reachable RDS instance with `sslmode=require` and a strong password is acceptable if you restrict the security group as tightly as you can.
- Create database `lsgtm`.

Set:

```text
DATABASE_URL=postgresql://USER:PASSWORD@HOST:5432/lsgtm?sslmode=require
```

## 3. Required Amplify environment variables

Add these in **App settings → Environment variables** (and mark secrets as secrets):

| Name | Required | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | yes | PostgreSQL URL for Lambda |
| `WEBHOOK_SECRET` | yes | Authenticates `POST /api/webhooks/reply` |
| `AWS_REGION` | yes | Usually `us-east-1` |
| `DAILY_API_BUDGET_USD` | no | Default `5.00` |
| `REAUDIT_COOLDOWN_DAYS` | no | Default `75` |
| `MAX_BOUNCE_RATE` | no | Default `0.03` |
| `GMAIL_ADDRESS` | for live mail | Owner Gmail address |
| `GMAIL_APP_PASSWORD` | for live mail | Google app password, never commit |
| `LSGTM_ALLOW_REAL_SEND` | no | Keep `0` until you are ready to send real mail |
| `OUTREACH_PHYSICAL_ADDRESS` | for live mail | CAN-SPAM physical address |
| `OUTREACH_FROM_NAME` | no | Default `Abdul Rafey` |
| `PUBLIC_BASE_URL` | for live mail | Amplify site URL, used in unsubscribe links |
| `UPWORK_CLIENT_ID` | optional | Official Upwork OAuth |
| `UPWORK_CLIENT_SECRET` | optional | Official Upwork OAuth |
| `UPWORK_REDIRECT_URI` | optional | `https://<api-or-site>/api/integrations/upwork/callback` |
| `GEMINI_API_KEY` / `GROQ_API_KEY` / `OPENROUTER_API_KEY` | optional | LLM audit and drafting |
| `GEMINI_MODEL` / `GROQ_MODEL` / `OPENROUTER_MODEL` | optional | Model names for the AI router |
| `EMAIL_VERIFIER_URL` | optional | Pluggable email verifier |
| `EMAIL_VERIFIER_API_KEY` | optional | Verifier credential |
| `REDDIT_USER_AGENT` | optional | Descriptive Reddit API user agent |

Cognito IDs are created by the Amplify backend and written into `amplify_outputs.json`. The frontend build script copies them into `config.js`.

## 4. Cognito users

After the first successful backend deploy:

1. Open the Cognito user pool created by Amplify.
2. Create a user for the owner with a verified email.
3. Enable `USER_PASSWORD_AUTH` on the app client if the console left it off. The sign-in page uses that flow.
4. Open the Amplify site `/login` and sign in.

Every CRM API route except `/api/health`, the reply webhook, and unsubscribe links requires the Cognito JWT. `owner_id` is taken from the token `sub` claim.

## 5. Reply webhook

Point any external reply forwarder at:

```text
POST https://<http-api-id>.execute-api.<region>.amazonaws.com/api/webhooks/reply
Header: X-LSGTM-Webhook-Secret: <WEBHOOK_SECRET>
```

or send `X-LSGTM-Signature: sha256=<hmac of the raw body>`.

## 6. Gmail

1. Turn on 2-Step Verification for the Gmail account.
2. Create an app password.
3. Store `GMAIL_ADDRESS` and `GMAIL_APP_PASSWORD` in Amplify secrets.
4. Leave `LSGTM_ALLOW_REAL_SEND=0` until you have reviewed drafts and set `OUTREACH_PHYSICAL_ADDRESS`.
5. Gmail is the first provider. The send path is isolated in `lsgtm.outreach` so a later domain/SMTP provider can replace it.

## 7. Schedulers

The Amplify backend creates:

- hourly EventBridge rule → discovery, enrichment, send queue, reply poll
- daily EventBridge rule → domain health and budget check

## 8. Build notes

`amplify.yml`:

- installs Node backend dependencies
- packages Python Lambda code into `lambda_dist/`
- runs `npx ampx pipeline-deploy --branch $AWS_BRANCH --app-id $AWS_APP_ID`
- writes hosted `config.js`
- publishes `src/lsgtm/static`

If the first backend build fails because `lambda_dist` is missing, confirm the backend phase ran `pip install ... -t lambda_dist`.

## 9. What you should see

- Amplify hosting URL for the dashboard
- HTTP API URL in `amplify_outputs.json` / stack outputs
- Cognito sign-in on `/login`
- Draft-only outreach until you change controls and approve each send
