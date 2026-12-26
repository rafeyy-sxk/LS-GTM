import { defineBackend } from '@aws-amplify/backend';
import { auth } from './auth/resource';

/**
 * AWS Amplify Gen 2 Backend Definition
 * - Hosting: Static dashboard (`src/lsgtm/static`) via `amplify.yml`
 * - Auth: Amazon Cognito (per-user `owner_id` = JWT `sub`)
 * - API & Safeguards: Python backend deployed behind API Gateway + Lambda with PostgreSQL (`DATABASE_URL`)
 */
defineBackend({
  auth,
});
