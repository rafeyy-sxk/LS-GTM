const form = document.querySelector("#login-form");
const message = document.querySelector("#auth-message");
const subtitle = document.querySelector("#auth-subtitle");
const config = window.LSGTM_CONFIG || {};

function setMessage(text, isError = false) {
  message.textContent = text;
  message.classList.toggle("error", isError);
}

function cognitoEnabled() {
  return Boolean(config.cognitoClientId && config.cognitoRegion);
}

if (cognitoEnabled()) {
  subtitle.textContent = "Sign in with your Amazon Cognito account. Each user only sees their own CRM data.";
} else {
  subtitle.textContent = "This local dashboard stays on 127.0.0.1. Continue to open the workspace on this device.";
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const email = document.querySelector("#email").value.trim().toLowerCase();
  const password = document.querySelector("#password").value;
  if (!email || !password) {
    setMessage("Enter your email and password to continue.", true);
    return;
  }
  if (!cognitoEnabled()) {
    sessionStorage.setItem("lsgtm.localEmail", email);
    window.location.href = "/";
    return;
  }
  try {
    const response = await fetch(`https://cognito-idp.${config.cognitoRegion}.amazonaws.com/`, {
      method: "POST",
      headers: {
        "Content-Type": "application/x-amz-json-1.1",
        "X-Amz-Target": "AWSCognitoIdentityProviderService.InitiateAuth",
      },
      body: JSON.stringify({
        AuthFlow: "USER_PASSWORD_AUTH",
        ClientId: config.cognitoClientId,
        AuthParameters: { USERNAME: email, PASSWORD: password },
      }),
    });
    const payload = await response.json();
    if (!response.ok || !payload.AuthenticationResult?.IdToken) {
      throw new Error(payload.message || "Cognito sign-in failed.");
    }
    sessionStorage.setItem("lsgtm.idToken", payload.AuthenticationResult.IdToken);
    sessionStorage.setItem("lsgtm.localEmail", email);
    window.location.href = "/";
  } catch (error) {
    setMessage(error.message, true);
  }
});
