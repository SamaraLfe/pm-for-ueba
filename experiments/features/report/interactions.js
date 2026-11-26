const options = models
  .map(
    (model) =>
      `<option value="${model}"${model === "mean_frame_bytes" ? " selected" : ""}>${modelNames[model]}</option>`,
  )
  .join("");
for (const id of ["network-method", "trace-method", "score-method"]) fill(id, options);

byId("network-method").addEventListener("change", showNetwork);
byId("zoom").addEventListener("change", showNetwork);
new ResizeObserver(drawCurve).observe(byId("detection-curve"));
for (const id of ["score-method", "score-search", "score-filter"]) {
  byId(id).addEventListener(id === "score-search" ? "input" : "change", () => {
    scorePage = 0;
    showTraceScores();
  });
}
for (const [id, change] of [
  ["score-prev", -1],
  ["score-next", 1],
]) {
  byId(id).addEventListener("click", () => {
    scorePage += change;
    showTraceScores();
  });
}
byId("score-table").addEventListener("click", (event) => {
  const button = event.target.closest("[data-trace]");
  if (!button) return;
  byId("trace-method").value = byId("score-method").value;
  byId("trace-mode").value = "calibration";
  showExplanationTables();
  refreshTraceCases(button.dataset.trace);
  byId("diagnostics").scrollIntoView();
  byId("trace-id").focus({ preventScroll: true });
});

byId("trace-method").addEventListener("change", () => refreshTraceCases());
byId("trace-mode").addEventListener("change", () => {
  showExplanationTables();
  refreshTraceCases();
});
byId("trace-id").addEventListener("change", showTrace);

showDataset();
showThresholds();
showNetwork();
showDetection();
showTraceScores();
showExplanationTables();
refreshTraceCases();
showConclusions();
