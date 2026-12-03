(function () {
  function mountLoadingState(button) {
    if (button.classList.contains("is-loading")) return;

    const text = (button.dataset.loadingLabel || button.textContent || "").trim();
    const spinner = document.createElement("span");
    spinner.className = "ui-loader";
    spinner.setAttribute("aria-hidden", "true");
    const label = document.createElement("span");
    label.className = "btn-loading-text";
    label.textContent = text;

    button.dataset.loadingLabel = text;
    button.replaceChildren(spinner, label);
    button.classList.add("is-loading");
    button.setAttribute("aria-busy", "true");
    button.disabled = true;
  }

  document.addEventListener("submit", function (event) {
    const form = event.target;
    if (!(form instanceof HTMLFormElement) || !form.matches("[data-loading-form]")) return;
    if (event.defaultPrevented) return;

    const submitter =
      event.submitter ||
      form.querySelector("[data-loading-button]") ||
      form.querySelector('button[type="submit"], input[type="submit"]');
    if (!submitter || submitter.hasAttribute("data-no-loading")) return;

    window.requestAnimationFrame(function () {
      mountLoadingState(submitter);
    });
  });
})();
