// Runs in <head> before the page paints, so dark mode does not flash.
(function () {
  document.documentElement.classList.add("js");
  try {
    var saved = localStorage.getItem("aia-theme");
    var dark = saved ? saved === "dark" : window.matchMedia("(prefers-color-scheme: dark)").matches;
    if (dark) document.documentElement.classList.add("dark");
  } catch (e) { /* storage blocked: use the light theme */ }
})();
