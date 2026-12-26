import { defineBackend } from "@aws-amplify/backend";
import { Duration, Stack } from "aws-cdk-lib";
import {
  CorsHttpMethod,
  HttpApi,
  HttpMethod,
} from "aws-cdk-lib/aws-apigatewayv2";
import { HttpJwtAuthorizer } from "aws-cdk-lib/aws-apigatewayv2-authorizers";
import { HttpLambdaIntegration } from "aws-cdk-lib/aws-apigatewayv2-integrations";
import { Rule, Schedule } from "aws-cdk-lib/aws-events";
import { LambdaFunction } from "aws-cdk-lib/aws-events-targets";
import { PolicyStatement } from "aws-cdk-lib/aws-iam";
import { Code, Function, Runtime } from "aws-cdk-lib/aws-lambda";
import { auth } from "./auth/resource";

const backend = defineBackend({ auth });

const apiStack = backend.createStack("LsgtmApi");
const userPool = backend.auth.resources.userPool;
const userPoolClient = backend.auth.resources.userPoolClient;

const sharedEnv = {
  DATABASE_URL: process.env.DATABASE_URL ?? "",
  WEBHOOK_SECRET: process.env.WEBHOOK_SECRET ?? "",
  DAILY_API_BUDGET_USD: process.env.DAILY_API_BUDGET_USD ?? "5.00",
  REAUDIT_COOLDOWN_DAYS: process.env.REAUDIT_COOLDOWN_DAYS ?? "75",
  MAX_BOUNCE_RATE: process.env.MAX_BOUNCE_RATE ?? "0.03",
  GMAIL_ADDRESS: process.env.GMAIL_ADDRESS ?? "",
  GMAIL_APP_PASSWORD: process.env.GMAIL_APP_PASSWORD ?? "",
  LSGTM_ALLOW_REAL_SEND: process.env.LSGTM_ALLOW_REAL_SEND ?? "0",
  OUTREACH_PHYSICAL_ADDRESS: process.env.OUTREACH_PHYSICAL_ADDRESS ?? "",
  OUTREACH_FROM_NAME: process.env.OUTREACH_FROM_NAME ?? "Abdul Rafey",
  PUBLIC_BASE_URL: process.env.PUBLIC_BASE_URL ?? "",
  UPWORK_CLIENT_ID: process.env.UPWORK_CLIENT_ID ?? "",
  UPWORK_CLIENT_SECRET: process.env.UPWORK_CLIENT_SECRET ?? "",
  UPWORK_REDIRECT_URI: process.env.UPWORK_REDIRECT_URI ?? "",
  LSGTM_SECRET_BACKEND: "aws",
  COGNITO_USER_POOL_ID: userPool.userPoolId,
  COGNITO_APP_CLIENT_ID: userPoolClient.userPoolClientId,
};

const apiFn = new Function(apiStack, "LsgtmApiFn", {
  runtime: Runtime.PYTHON_3_12,
  handler: "lsgtm.lambda_handler.handler",
  code: Code.fromAsset("lambda_dist"),
  timeout: Duration.seconds(29),
  memorySize: 512,
  environment: sharedEnv,
});

const schedulerFn = new Function(apiStack, "LsgtmSchedulerFn", {
  runtime: Runtime.PYTHON_3_12,
  handler: "lsgtm.lambda_scheduler.handler",
  code: Code.fromAsset("lambda_dist"),
  timeout: Duration.minutes(5),
  memorySize: 512,
  environment: sharedEnv,
});

for (const fn of [apiFn, schedulerFn]) {
  fn.addToRolePolicy(
    new PolicyStatement({
      actions: [
        "secretsmanager:GetSecretValue",
        "secretsmanager:PutSecretValue",
        "secretsmanager:CreateSecret",
        "secretsmanager:DeleteSecret",
        "ssm:GetParameter",
      ],
      resources: ["*"],
    }),
  );
}

const jwtAuthorizer = new HttpJwtAuthorizer(
  "CognitoJwt",
  `https://cognito-idp.${Stack.of(userPool).region}.amazonaws.com/${userPool.userPoolId}`,
  { jwtAudience: [userPoolClient.userPoolClientId] },
);

const httpApi = new HttpApi(apiStack, "LsgtmHttpApi", {
  corsPreflight: {
    allowHeaders: ["authorization", "content-type", "x-lsgtm-webhook-secret", "x-lsgtm-signature"],
    allowMethods: [CorsHttpMethod.GET, CorsHttpMethod.POST, CorsHttpMethod.PATCH, CorsHttpMethod.DELETE],
    allowOrigins: ["*"],
  },
});

const integration = new HttpLambdaIntegration("LsgtmApiIntegration", apiFn);
httpApi.addRoutes({
  path: "/api/health",
  methods: [HttpMethod.GET],
  integration,
});
httpApi.addRoutes({
  path: "/api/webhooks/reply",
  methods: [HttpMethod.POST],
  integration,
});
httpApi.addRoutes({
  path: "/unsubscribe/{token}",
  methods: [HttpMethod.GET],
  integration,
});
httpApi.addRoutes({
  path: "/api/{proxy+}",
  methods: [HttpMethod.ANY],
  integration,
  authorizer: jwtAuthorizer,
});

new Rule(apiStack, "HourlyDiscovery", {
  schedule: Schedule.rate(Duration.hours(1)),
  targets: [new LambdaFunction(schedulerFn, { event: undefined })],
});
new Rule(apiStack, "DailyHealth", {
  schedule: Schedule.cron({ minute: "15", hour: "6" }),
  targets: [new LambdaFunction(schedulerFn)],
});

backend.addOutput({
  custom: {
    apiUrl: httpApi.apiEndpoint,
    userPoolId: userPool.userPoolId,
    userPoolClientId: userPoolClient.userPoolClientId,
  },
});
