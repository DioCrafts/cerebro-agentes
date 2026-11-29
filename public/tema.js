(function () {
  try {
    var saved = localStorage.getItem("haciendagpt_tema");
    var prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
    var dark = saved === "dark" || (!saved && prefersDark);
    var root = document.documentElement;
    if (dark) {
      root.classList.add("dark");
      root.setAttribute("data-color-mode", "dark");
    } else {
      root.classList.remove("dark");
      root.setAttribute("data-color-mode", "light");
    }
  } catch (e) {
    // ignore storage access issues
  }
})();
