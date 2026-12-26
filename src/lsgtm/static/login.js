const form = document.querySelector("#login-form");
const message = document.querySelector("#auth-message");

function setMessage(text, isError = false) {
  message.textContent = text;
  message.classList.toggle("error", isError);
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const email = document.querySelector("#email").value.trim().toLowerCase();
  if (!email) {
    setMessage("Enter your email address to continue.", true);
    return;
  }
  setMessage(
    "Sign-in is wired for Amazon Cognito. Deploy with amplify.yml and connect the Cognito User Pool client ID to complete live login."
  );
});
