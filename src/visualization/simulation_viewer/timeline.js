/* Plain language: Step through history and refresh the visible map and panels.
 * Technical role: Render standings and events, update SVG styles and bind playback controls. */
    function renderStandings(snapshot) {
      standings.innerHTML = snapshot.standings.map((entry, index) => {
        const factionMetrics = snapshot.metrics?.factions?.[entry.faction] || {};
        const factionData = getFactionDataByName(entry.faction) || {};
        const phase = factionMetrics.civilizational_phase
          || entry.civilizational_phase
          || factionData.civilizational_phase
          || "pioneers";
        const stage = getCivilizationalStage(phase);
        const stageLabel = getCivilizationalStageShortLabel(phase);
        return `
        <article class="standing-item bar selectable" data-faction="${escapeHtml(entry.faction)}" role="button" tabindex="0" aria-label="Inspect ${escapeHtml(getFactionDisplayName(entry.faction))}">
          <div class="card-header">
            <strong>
              #${index + 1} ${escapeHtml(getFactionDisplayName(entry.faction))}
              <span class="standing-stage-line">
                <span class="stage-indicator">
                  <span class="stage-dot" style="background-color:${stage.color};"></span>
                  ${escapeHtml(stageLabel)}
                </span>
              </span>
            </strong>
            <span class="pill" style="background:${colorByFaction[entry.faction]}22; color:${colorByFaction[entry.faction]};">${escapeHtml(snapshot.metrics?.factions?.[entry.faction]?.doctrine_label || getFactionDataByName(entry.faction)?.doctrine_label || "Forming")}</span>
          </div>
          <div class="stat-grid compact">
            <div class="stat-chip">
              <div class="stat-label">Treasury</div>
              <div class="stat-value">$${entry.treasury}</div>
            </div>
            <div class="stat-chip">
              <div class="stat-label">Regions</div>
              <div class="stat-value">${entry.owned_regions}</div>
            </div>
            <div class="stat-chip">
              <div class="stat-label">Population</div>
              <div class="stat-value">${Number((snapshot.metrics && snapshot.metrics.factions[entry.faction] && snapshot.metrics.factions[entry.faction].population) || 0).toLocaleString()}</div>
            </div>
          </div>
          <div class="standing-cta">Open Faction View</div>
        </article>
      `;
      }).join("");
      for (const item of standings.querySelectorAll("[data-faction]")) {
        item.addEventListener("click", () => {
          selectFaction(item.dataset.faction, true);
        });
        item.addEventListener("keydown", (event) => {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            selectFaction(item.dataset.faction, true);
          }
        });
      }
    }

    function renderTurnEvents(snapshot) {
        if (!snapshot.events.length) {
        turnEvents.innerHTML = `<article class="event-item"><strong>Initial State</strong><div class="event-meta">No turn events yet.</div></article>`;
        return;
      }

      turnEvents.innerHTML = snapshot.events.map((event) => renderEventCardMarkup(event)).join("");
    }

    function applyUnrestStyling(element, regionSnapshot, isGraphView) {
      const tier = getUnrestTier(regionSnapshot);
      if (tier === "disturbance" || tier === "crisis" || tier === "secession") {
        element.setAttribute("stroke", getUnrestColor(regionSnapshot));
        element.setAttribute("stroke-width", isGraphView ? (tier === "crisis" ? 4 : 3) : (tier === "crisis" ? 5 : 4));
      } else {
        element.removeAttribute("stroke");
        element.removeAttribute("stroke-width");
      }
    }

    function updateMap(snapshot) {
      const changed = new Set(snapshot.changed_regions);
      const contested = new Set(snapshot.contested_regions);
      renderAtlasPolityLabels(snapshot);

      for (const region of data.regions) {
        const regionSnapshot = snapshot.regions[region.name];
        const fill = getRegionFill(regionSnapshot, region);
        const node = document.getElementById(`region-node-${region.name}`);
        const label = document.getElementById(`region-label-${region.name}`);
        const resource = document.getElementById(`region-resource-${region.name}`);

        node.setAttribute("fill", fill);
        applyUnrestStyling(node, regionSnapshot, true);
        node.classList.toggle("changed", changed.has(region.name));
        node.classList.toggle("contested", contested.has(region.name));
        label.textContent = regionSnapshot.display_name || region.display_name || region.name;
        resource.textContent = getMapDataText(regionSnapshot, region);
        resource.setAttribute("fill", getMapDataColor(regionSnapshot, region));
        const title = document.getElementById(`region-title-${region.name}`);
        const terrainOverlay = document.getElementById(`region-terrain-${region.name}`);
        if (title) {
          const ownerText = getFactionDisplayName(regionSnapshot.owner);
          const terrainText = regionSnapshot.terrain_label || region.terrain_label || "Plains";
          const climateText = regionSnapshot.climate_label || region.climate_label || "Temperate";
          const unrestText = getUnrestLabel(regionSnapshot);
          const tradeText = `Trade: ${regionSnapshot.trade_route_role || "local"} / throughput ${Number(regionSnapshot.trade_throughput || 0).toFixed(1)} / gateway ${regionSnapshot.trade_gateway_role || "none"}`;
          title.textContent = `${regionSnapshot.display_name || region.display_name || region.name} (${region.name}) - ${ownerText} - ${terrainText} - ${climateText} - Unrest: ${unrestText} - ${tradeText}`;
        }
        if (terrainOverlay) {
          terrainOverlay.textContent = getTerrainAbbreviation(regionSnapshot.terrain_tags || region.terrain_tags);
          terrainOverlay.setAttribute("fill", getTerrainColor(regionSnapshot.terrain_tags || region.terrain_tags));
        }
      }

      for (const region of data.atlas_regions) {
        const regionSnapshot = snapshot.regions[region.name];
        const fill = getRegionFill(regionSnapshot, region);
        const polygon = document.getElementById(`atlas-region-${region.name}`);
        const label = document.getElementById(`atlas-label-${region.name}`);
        const resource = document.getElementById(`atlas-resource-${region.name}`);

        if (!polygon || !label || !resource) {
          continue;
        }

        polygon.setAttribute("fill", fill);
        applyUnrestStyling(polygon, regionSnapshot, false);
        polygon.classList.toggle("changed", changed.has(region.name));
        polygon.classList.toggle("contested", contested.has(region.name));
        label.textContent = regionSnapshot.display_name || region.display_name || region.name;
        resource.textContent = getMapDataText(regionSnapshot, region);
        resource.setAttribute("fill", getMapDataColor(regionSnapshot, region));
        const title = document.getElementById(`atlas-title-${region.name}`);
        const terrainOverlay = document.getElementById(`atlas-terrain-${region.name}`);
        if (title) {
          const ownerText = getFactionDisplayName(regionSnapshot.owner);
          const terrainText = regionSnapshot.terrain_label || region.terrain_label || "Plains";
          const climateText = regionSnapshot.climate_label || region.climate_label || "Temperate";
          const unrestText = getUnrestLabel(regionSnapshot);
          const tradeText = `Trade: ${regionSnapshot.trade_route_role || "local"} / throughput ${Number(regionSnapshot.trade_throughput || 0).toFixed(1)} / gateway ${regionSnapshot.trade_gateway_role || "none"}`;
          title.textContent = `${regionSnapshot.display_name || region.display_name || region.name} (${region.name}) - ${ownerText} - ${terrainText} - ${climateText} - Unrest: ${unrestText} - ${tradeText}`;
        }
        if (terrainOverlay) {
          terrainOverlay.textContent = getTerrainAbbreviation(regionSnapshot.terrain_tags || region.terrain_tags);
          terrainOverlay.setAttribute("fill", getTerrainColor(regionSnapshot.terrain_tags || region.terrain_tags));
        }
      }
      renderTradeOverlay(snapshot);
      updateSelectedRegionHighlight();
    }

    function renderTurn(turn) {
      state.currentTurn = turn;
      const snapshot = data.snapshots[turn];
      syncSelectedFactionToRegionOwner(snapshot);
      slider.value = String(turn);
      readout.textContent = turn === 0
        ? "Initial State"
        : `Turn ${turn} of ${data.turns} - ${snapshot.date_label}`;
      syncRunSummaryVisibility(turn);
      updateMap(snapshot);
      renderLegend(snapshot);
      renderStandings(snapshot);
      renderTurnContext(turn, snapshot);
      renderTurnEvents(snapshot);
      renderDoctrinePanel(snapshot);
      renderPlaybackTabs();
      renderSelectedRegionView(snapshot);
      renderSelectedFactionView(snapshot);
      syncPlaybackPanels();
    }

    function stopPlayback() {
      state.playing = false;
      playToggle.textContent = "Play";
      if (state.timer) {
        window.clearInterval(state.timer);
        state.timer = null;
      }
    }

    function startPlayback() {
      stopPlayback();
      state.playing = true;
      playToggle.textContent = "Pause";
      state.timer = window.setInterval(() => {
        if (state.currentTurn >= data.turns) {
          stopPlayback();
          return;
        }
        renderTurn(state.currentTurn + 1);
      }, 1100);
    }

    slider.max = String(data.turns);
    slider.addEventListener("input", () => {
      stopPlayback();
      renderTurn(Number(slider.value));
    });

    playToggle.addEventListener("click", () => {
      if (state.playing) {
        stopPlayback();
      } else {
        startPlayback();
      }
    });

    prevButton.addEventListener("click", () => {
      stopPlayback();
      renderTurn(Math.max(0, state.currentTurn - 1));
    });

    nextButton.addEventListener("click", () => {
      stopPlayback();
      renderTurn(Math.min(data.turns, state.currentTurn + 1));
    });

    buildStaticMap();
    renderLegend();
    renderTerrainLegend();
    renderViewToggle();
    renderPlaybackTabs();
    syncPlaybackPanels();
    renderRunSummary();
    renderTurn(0);
