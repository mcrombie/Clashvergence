/* Plain language: Redraw the local game after a response or selection.
 * Technical role: Update map, actions, region details and events, then bind controls and load initial state. */
    function render() {
      const payload = state.payload;
      if (!payload) {
        return;
      }
      const view = payload.state;
      const faction = view.player_faction;
      document.getElementById("faction-title").textContent = faction.display_name;
      document.getElementById("turn-label").textContent = view.turn_label;
      document.getElementById("visibility-pill").textContent =
        `${view.visibility.visible_region_count} visible / ${view.visibility.total_region_count} total`;
      document.getElementById("run-dir-pill").textContent = payload.run_dir;
      document.getElementById("treasury").textContent = faction.treasury;
      document.getElementById("regions").textContent = faction.owned_region_count;
      document.getElementById("population").textContent = faction.population.toLocaleString();
      document.getElementById("doctrine").textContent = faction.doctrine_label;
      renderMap(view);
      renderActions(view);
      renderRegionDetail(view);
      renderEvents(view);
    }

    function renderMap(view) {
      const regionsByName = Object.fromEntries(view.known_regions.map((region) => [region.name, region]));
      const mapRegions = view.map?.regions || [];
      const edges = view.map?.edges || [];
      svg.setAttribute("viewBox", `0 0 ${view.map?.width || 900} ${view.map?.height || 900}`);
      svg.replaceChildren();

      for (const edge of edges) {
        const source = mapRegions.find((region) => region.name === edge.source);
        const target = mapRegions.find((region) => region.name === edge.target);
        if (!source || !target) {
          continue;
        }
        svg.appendChild(svgElement("line", {
          x1: source.x,
          y1: source.y,
          x2: target.x,
          y2: target.y,
          class: "edge",
        }));
      }

      for (const point of mapRegions) {
        const region = regionsByName[point.name];
        if (!region) {
          continue;
        }
        const group = svgElement("g", {});
        const selected = state.selectedRegion === region.name;
        const circle = svgElement("circle", {
          cx: point.x,
          cy: point.y,
          r: region.visibility === "controlled" ? 31 : 27,
          fill: colors[region.visibility] || colors.known,
          class: selected ? "region-node selected" : "region-node",
        });
        circle.addEventListener("click", () => {
          state.selectedRegion = region.name;
          render();
        });
        group.appendChild(circle);
        group.appendChild(svgElement("text", {
          x: point.x,
          y: point.y,
          class: "region-label",
        }, region.name));
        svg.appendChild(group);
      }
    }

    function renderActions(view) {
      actionsEl.replaceChildren();
      for (const action of view.available_actions || []) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = action.action_id === state.selectedActionId
          ? "action-button selected"
          : "action-button";
        button.addEventListener("click", () => {
          state.selectedActionId = action.action_id;
          renderActions(view);
        });
        const label = document.createElement("span");
        label.className = "action-label";
        label.textContent = action.label + (action.known_cost ? ` (${action.known_cost} treasury)` : "");
        const reason = document.createElement("span");
        reason.className = "action-reason";
        reason.textContent = action.visible_reason;
        button.append(label, reason);
        actionsEl.appendChild(button);
      }
    }

    function renderRegionDetail(view) {
      const detail = document.getElementById("region-detail");
      const region = view.known_regions.find((item) => item.name === state.selectedRegion);
      if (!region) {
        detail.innerHTML = "<div class='detail-value'>No known region selected.</div>";
        return;
      }
      const rows = [
        ["Name", `${region.display_name} (${region.name})`],
        ["Visibility", region.visibility],
        ["Owner", region.owner || "unknown"],
        ["Terrain", (region.terrain_tags || []).join(", ") || "unknown"],
        ["Climate", region.climate || "unknown"],
        ["Resources", region.resources ?? region.resource_estimate ?? "unknown"],
        ["Population", region.population ?? region.population_estimate ?? "unknown"],
        ["Unrest", region.unrest ?? region.unrest_estimate ?? "unknown"],
        ["Neighbors", (region.neighbors || []).join(", ") || "none known"],
      ];
      detail.replaceChildren(...rows.flatMap(([key, value]) => {
        const keyEl = document.createElement("div");
        keyEl.className = "detail-key";
        keyEl.textContent = key;
        const valueEl = document.createElement("div");
        valueEl.className = "detail-value";
        valueEl.textContent = escapeText(value);
        return [keyEl, valueEl];
      }));
    }

    function renderEvents(view) {
      const events = document.getElementById("events");
      const items = view.recent_visible_events || [];
      if (!items.length) {
        events.innerHTML = "<div class='map-note'>No visible events yet.</div>";
        return;
      }
      events.replaceChildren(...items.map((event) => {
        const item = document.createElement("div");
        item.className = "event-item";
        item.textContent = `${event.type} | faction ${event.faction || "unknown"} | region ${event.region || "unknown"} | turn ${event.turn}`;
        return item;
      }));
    }

    function svgElement(name, attrs, text = null) {
      const element = document.createElementNS("http://www.w3.org/2000/svg", name);
      for (const [key, value] of Object.entries(attrs)) {
        element.setAttribute(key, value);
      }
      if (text !== null) {
        element.textContent = text;
      }
      return element;
    }

    document.getElementById("submit-action").addEventListener("click", submitAction);
    document.getElementById("fit-map").addEventListener("click", render);
    loadState().catch((error) => {
      errorEl.textContent = error.message;
    });
