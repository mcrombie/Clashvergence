/* Plain language: Show the overall history and the current year.
 * Technical role: Render the run summary and turn context using the current playback position. */
    function renderRunSummary() {
      const strategic = data.narrative_summary.strategic || [];
      const victor = data.narrative_summary.victor || [];
      const finalLines = data.narrative_summary.final || [];

      runSummary.innerHTML = `
        <article class="summary-card">
          <strong>Phase Arc</strong>
          <ul class="summary-list">
            ${data.phase_summaries.map((phase) => `<li><strong>${escapeHtml(phase.name)}:</strong> ${escapeHtml(phase.summary)}</li>`).join("")}
          </ul>
        </article>
        <article class="summary-card">
          <strong>Strategic Read</strong>
          <p class="summary-copy">${escapeHtml(strategic[0] || "No strategic interpretation available.")}</p>
        </article>
        <article class="summary-card">
          <strong>Winner's Story</strong>
          <p class="summary-copy">${escapeHtml(victor[0] || "No victor summary available.")}</p>
        </article>
        <article class="summary-card">
          <strong>Final Order</strong>
          <ul class="summary-list">
            ${finalLines.map((line) => `<li>${escapeHtml(line)}</li>`).join("")}
          </ul>
        </article>
      `;
    }

    function syncRunSummaryVisibility(turn) {
      runSummaryPanel.classList.toggle("panel-hidden", turn < data.turns);
    }

    function renderTurnContext(turn, snapshot) {
      const eventCount = snapshot.events.length;
      const contestedCount = snapshot.contested_regions.length;
      const changedCount = snapshot.changed_regions.length;
      const unstableCount = Object.values(snapshot.regions).filter((region) =>
        Number(region.unrest || 0) >= 4 || ((region.unrest_event_level || "none") !== "none")
      ).length;
      const leader = snapshot.standings[0];
      const leaderText = leader
        ? `${getFactionDisplayName(leader.faction)} leads on $${leader.treasury} with ${leader.owned_regions} region${leader.owned_regions === 1 ? "" : "s"}.`
        : "No leader yet.";
      const contextText = turn === 0
        ? "Initial setup before any faction has acted."
        : leaderText;

      turnContext.innerHTML = `
        <div class="card-header">
          <strong>${turn === 0 ? "Initial State" : snapshot.turn_label}</strong>
          <span class="pill">Palette: ${escapeHtml(getColorModeLabel())}</span>
        </div>
        <p class="summary-copy">${escapeHtml(contextText)}</p>
        <div class="stat-grid">
          <div class="stat-chip">
            <div class="stat-label">Events</div>
            <div class="stat-value">${eventCount}</div>
          </div>
          <div class="stat-chip">
            <div class="stat-label">Changed Regions</div>
            <div class="stat-value">${changedCount}</div>
          </div>
          <div class="stat-chip">
            <div class="stat-label">Contested</div>
            <div class="stat-value">${contestedCount}</div>
          </div>
          <div class="stat-chip">
            <div class="stat-label">Unstable</div>
            <div class="stat-value">${unstableCount}</div>
          </div>
          <div class="stat-chip">
            <div class="stat-label">Leading Faction</div>
            <div class="stat-value">${escapeHtml(leader ? getFactionDisplayName(leader.faction) : "None")}</div>
          </div>
          <div class="stat-chip">
            <div class="stat-label">Leading Treasury</div>
            <div class="stat-value">${leader ? `$${leader.treasury}` : "-"}</div>
          </div>
        </div>
      `;
    }
