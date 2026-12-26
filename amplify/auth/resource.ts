import { defineAuth } from '@aws-amplify/backend';

/**
 * AWS Amplify Gen 2 Auth (Amazon Cognito)
 * Email sign-in for multi-user access (you + your friend).
 * Every backend API request scopes data by the verified JWT `sub` claim (`owner_id`).
 */
export const auth = defineAuth({
  loginWith: {
    email: true,
  },
});
