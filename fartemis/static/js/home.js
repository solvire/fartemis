(function () {
  "use strict";

  var board = document.querySelector("[data-approach-board]");
  if (!board) {
    return;
  }

  var steps = board.querySelectorAll("[data-approach-step]");
  var graphItems = board.querySelectorAll("[data-graph-step]");

  function setActiveStep(step) {
    board.setAttribute("data-active-step", step);

    steps.forEach(function (item) {
      item.classList.toggle("is-active", item.getAttribute("data-approach-step") === step);
    });

    graphItems.forEach(function (item) {
      item.classList.toggle("is-active", item.getAttribute("data-graph-step") === step);
    });
  }

  steps.forEach(function (step) {
    var id = step.getAttribute("data-approach-step");
    step.classList.remove("is-active");

    step.addEventListener("mouseenter", function () {
      setActiveStep(id);
    });

    step.addEventListener("focusin", function () {
      setActiveStep(id);
    });

    step.addEventListener("click", function () {
      setActiveStep(id);
    });
  });

  setActiveStep("1");

  var reduceMotion =
    window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  if (reduceMotion) {
    document.querySelectorAll("video[data-ambient-video]").forEach(function (video) {
      video.removeAttribute("autoplay");
      video.pause();
    });
  }
})();
