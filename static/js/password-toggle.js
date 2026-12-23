document.querySelectorAll("[data-password-toggle]").forEach((button) => {
  const password = document.getElementById(button.getAttribute("aria-controls"));
  const showIcon = button.querySelector("[data-eye-show]");
  const hideIcon = button.querySelector("[data-eye-hide]");

  if (!password || !showIcon || !hideIcon) {
    return;
  }

  button.addEventListener("click", () => {
    const isVisible = password.type === "password";
    password.type = isVisible ? "text" : "password";
    button.setAttribute("aria-label", isVisible ? "Hide password" : "Show password");
    button.setAttribute("aria-pressed", String(isVisible));
    showIcon.hidden = isVisible;
    hideIcon.hidden = !isVisible;
  });
});
