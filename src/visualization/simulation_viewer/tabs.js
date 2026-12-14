/* Plain language: Keep the playback tabs and map selection in sync.
 * Technical role: Update the selected region and faction, tab state and event labels. */
    function updateSelectedRegionHighlight() {
      for (const region of data.regions) {
        const isSelected = state.focusRegionName === region.name;
        const node = document.getElementById(`region-node-${region.name}`);
        if (node) {
          node.classList.toggle("selected", isSelected);
        }
      }
      for (const region of data.atlas_regions) {
        const isSelected = state.focusRegionName === region.name;
        const polygon = document.getElementById(`atlas-region-${region.name}`);
        if (polygon) {
          polygon.classList.toggle("selected", isSelected);
        }
      }
    }

    function syncPlaybackPanels() {
      const showMapView = state.playbackTab === "map";
      mapPlaybackPanel.classList.toggle("hidden", !showMapView);
      regionPlaybackPanel.classList.toggle("hidden", state.playbackTab !== "region");
      factionPlaybackPanel.classList.toggle("hidden", state.playbackTab !== "faction");
      doctrineTimelinePanel.classList.toggle("hidden", state.playbackTab !== "doctrine");
      standings.classList.toggle("panel-hidden", !showMapView);
    }

    function renderPlaybackTabs() {
      const selectedRegionLabel = state.focusRegionName
        ? `Selected Region: ${escapeHtml(state.focusRegionName)}`
        : "Selected Region";
      const selectedFactionLabel = state.focusFactionName
        ? `Selected Faction: ${escapeHtml(getFactionDisplayName(state.focusFactionName))}`
        : "Selected Faction";
      playbackTabs.innerHTML = `
        <button type="button" class="${state.playbackTab === "map" ? "secondary active" : "secondary"}" id="playback-tab-map">Map View</button>
        <button type="button" class="${state.playbackTab === "region" ? "secondary active" : "secondary"}" id="playback-tab-region" ${state.focusRegionName ? "" : "disabled"}>${selectedRegionLabel}</button>
        <button type="button" class="${state.playbackTab === "faction" ? "secondary active" : "secondary"}" id="playback-tab-faction" ${state.focusFactionName ? "" : "disabled"}>${selectedFactionLabel}</button>
        <button type="button" class="${state.playbackTab === "doctrine" ? "secondary active" : "secondary"}" id="playback-tab-doctrine">Doctrine Timeline</button>
      `;
      document.getElementById("playback-tab-map")?.addEventListener("click", () => {
        state.playbackTab = "map";
        syncPlaybackPanels();
        renderPlaybackTabs();
      });
      document.getElementById("playback-tab-region")?.addEventListener("click", () => {
        if (!state.focusRegionName) {
          return;
        }
        state.playbackTab = "region";
        syncPlaybackPanels();
        renderPlaybackTabs();
      });
      document.getElementById("playback-tab-faction")?.addEventListener("click", () => {
        if (!state.focusFactionName) {
          return;
        }
        state.playbackTab = "faction";
        syncPlaybackPanels();
        renderPlaybackTabs();
      });
      document.getElementById("playback-tab-doctrine")?.addEventListener("click", () => {
        state.playbackTab = "doctrine";
        syncPlaybackPanels();
        renderPlaybackTabs();
      });
    }

    function syncSelectedFactionToRegionOwner(snapshot) {
      if (!state.focusRegionName) {
        return;
      }
      const regionSnapshot = snapshot?.regions?.[state.focusRegionName];
      state.focusFactionName = regionSnapshot?.owner || null;
    }

    function selectRegion(regionName) {
      state.focusRegionName = regionName;
      const snapshot = data.snapshots[state.currentTurn];
      syncSelectedFactionToRegionOwner(snapshot);
      updateSelectedRegionHighlight();
      renderPlaybackTabs();
      renderSelectedRegionView(snapshot);
      renderSelectedFactionView(snapshot);
      syncPlaybackPanels();
    }

    function selectFaction(factionName, openTab = false) {
      if (!factionName) {
        return;
      }
      state.focusFactionName = factionName;
      if (openTab) {
        state.playbackTab = "faction";
      }
      const snapshot = data.snapshots[state.currentTurn];
      renderPlaybackTabs();
      renderSelectedFactionView(snapshot);
      syncPlaybackPanels();
    }

    function colorizeFactionNames(text) {
      let highlighted = escapeHtml(text ?? "");
      const factionsByLength = [...data.factions]
        .sort((left, right) => (right.display_name || right.name).length - (left.display_name || left.name).length);

      for (const faction of factionsByLength) {
        const safeName = escapeHtml(faction.display_name || faction.name);
        highlighted = highlighted.split(safeName).join(
          `<span class="faction-inline" style="color:${faction.color};">${safeName}</span>`,
        );
      }

      return highlighted;
    }

    function getEventIconData(type) {
      if (type === "expand") {
        return { symbol: "◌", className: "event-icon-expand", label: "Expansion" };
      }
      if (type === "explore") {
        return { symbol: "S", className: "event-icon-expand", label: "Exploration" };
      }
      if (type === "band_migration") {
        return { symbol: "M", className: "event-icon-expand", label: "Band Migration" };
      }
      if (type === "social_form_transition") {
        return { symbol: "T", className: "event-icon-develop", label: "Social Form" };
      }
      if (type === "develop" || type === "invest") {
        return { symbol: "▲", className: "event-icon-develop", label: "Development" };
      }
      if (type === "attack") {
        return { symbol: "⚔", className: "event-icon-attack", label: "Attack" };
      }
      if (type && type.startsWith("shock_")) {
        return { symbol: "!", className: "event-icon-unrest", label: "Shock" };
      }
      return { symbol: "•", className: "", label: "Event" };
    }
