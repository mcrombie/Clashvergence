/* Plain language: Draw the atlas and graph views.
 * Technical role: Build SVG geometry and labels, switch map views and render legends. */
    function polygonPointsText(points) {
      return points.map((point) => `${point[0]},${point[1]}`).join(" ");
    }

    function getAtlasSymbolOffsets(count) {
      if (count <= 1) {
        return [
          [-32, -24],
          [0, -32],
          [32, -24],
          [-34, 0],
          [34, 0],
          [-24, 24],
          [24, 24],
        ];
      }
      if (count === 2) {
        return [
          [-36, -26],
          [0, -34],
          [36, -26],
          [-38, 2],
          [38, 2],
          [-28, 26],
          [0, 32],
          [28, 26],
        ];
      }
      return [
        [-38, -28],
        [-10, -36],
        [20, -34],
        [40, -6],
        [36, 24],
        [8, 34],
        [-22, 32],
        [-40, 6],
      ];
    }

    function getDisplayTerrainTags(tags) {
      const filtered = (tags || []).filter((tag) => tag !== "plains" && tag !== "coast");
      if (filtered.length) {
        return filtered.slice(0, 3);
      }
      return ["plains"];
    }

    function splitPolityLabel(displayName) {
      const words = String(displayName || "").trim().split(/\s+/).filter(Boolean);
      if (words.length <= 1) {
        return [displayName || "Unclaimed"];
      }
      if (words.length === 2) {
        return words;
      }
      return [words.slice(0, -1).join(" "), words.at(-1)];
    }

    function resolvePolityLabelOverlap(labels) {
      const minimumDistance = 58;
      const resolved = labels
        .map((label) => ({ ...label }))
        .sort((left, right) => left.y - right.y);

      for (let index = 0; index < resolved.length; index += 1) {
        for (let compareIndex = 0; compareIndex < index; compareIndex += 1) {
          const current = resolved[index];
          const previous = resolved[compareIndex];
          const dx = current.x - previous.x;
          const dy = current.y - previous.y;
          if (Math.hypot(dx, dy) < minimumDistance) {
            current.y = Math.min(850, previous.y + minimumDistance);
          }
        }
      }

      return resolved;
    }

    function getAtlasPolityLabelData(snapshot) {
      const visited = new Set();
      const clusters = [];

      for (const region of data.atlas_regions) {
        const regionSnapshot = snapshot.regions[region.name];
        if (!regionSnapshot || !regionSnapshot.owner || visited.has(region.name)) {
          continue;
        }

        const owner = regionSnapshot.owner;
        const stack = [region.name];
        const component = [];

        while (stack.length) {
          const currentName = stack.pop();
          if (visited.has(currentName)) {
            continue;
          }

          const currentSnapshot = snapshot.regions[currentName];
          if (!currentSnapshot || currentSnapshot.owner !== owner) {
            continue;
          }

          visited.add(currentName);
          component.push(currentName);

          for (const neighborName of staticRegionByName[currentName]?.neighbors || []) {
            if (!visited.has(neighborName) && snapshot.regions[neighborName]?.owner === owner) {
              stack.push(neighborName);
            }
          }
        }

        const atlasComponent = component
          .map((regionName) => atlasRegionByName[regionName])
          .filter(Boolean);

        if (!atlasComponent.length) {
          continue;
        }

        const centroidX = atlasComponent.reduce((total, item) => total + item.label_x, 0) / atlasComponent.length;
        const centroidY = atlasComponent.reduce((total, item) => total + item.label_y, 0) / atlasComponent.length;
        const displayName = getFactionDisplayName(owner);
        clusters.push({
          owner,
          regionCount: component.length,
          x: centroidX,
          y: centroidY,
          lines: splitPolityLabel(displayName),
        });
      }

      return resolvePolityLabelOverlap(clusters);
    }

    function renderAtlasPolityLabels(snapshot) {
      if (!data.atlas_regions.length) {
        return;
      }

      atlasPolityLabelLayer.replaceChildren();

      for (const cluster of getAtlasPolityLabelData(snapshot)) {
        const group = svgElement("g", {});
        const mainLabelClass = cluster.regionCount >= 4
          ? "atlas-polity-label large"
          : (cluster.regionCount === 1 ? "atlas-polity-label small" : "atlas-polity-label");
        const firstLineY = cluster.lines.length > 1 ? cluster.y - 8 : cluster.y;

        cluster.lines.forEach((line, index) => {
          const text = svgElement("text", {
            x: cluster.x.toFixed(1),
            y: (firstLineY + (index * 18)).toFixed(1),
            class: mainLabelClass,
          });
          text.textContent = line;
          group.appendChild(text);
        });

        if (cluster.regionCount > 1) {
          const subLabel = svgElement("text", {
            x: cluster.x.toFixed(1),
            y: (cluster.lines.length > 1 ? firstLineY + 34 : cluster.y + 18).toFixed(1),
            class: "atlas-polity-label-sub",
          });
          subLabel.textContent = `${cluster.regionCount} regions`;
          group.appendChild(subLabel);
        }

        const title = svgElement("title", {});
        title.textContent = `${getFactionDisplayName(cluster.owner)} controls ${cluster.regionCount} connected region${cluster.regionCount === 1 ? "" : "s"}.`;
        group.appendChild(title);
        atlasPolityLabelLayer.appendChild(group);
      }
    }

    function appendAtlasTerrainSymbol(group, tag, centerX, centerY, size) {
      if (tag === "forest") {
        for (const offset of [-size * 0.62, 0, size * 0.62]) {
          group.appendChild(svgElement("path", {
            d: `M ${(centerX + offset).toFixed(1)} ${(centerY + (size * 0.72)).toFixed(1)} L ${(centerX + offset).toFixed(1)} ${(centerY - (size * 0.2)).toFixed(1)}`,
            class: "atlas-symbol vegetation",
          }));
          group.appendChild(svgElement("path", {
            d: `M ${(centerX + offset - (size * 0.18)).toFixed(1)} ${(centerY - (size * 0.62)).toFixed(1)} L ${(centerX + offset - (size * 0.42)).toFixed(1)} ${(centerY - (size * 0.18)).toFixed(1)} L ${(centerX + offset + (size * 0.08)).toFixed(1)} ${(centerY - (size * 0.18)).toFixed(1)} Z`,
            class: "atlas-symbol vegetation soft-fill",
          }));
          group.appendChild(svgElement("path", {
            d: `M ${(centerX + offset + (size * 0.12)).toFixed(1)} ${(centerY - (size * 0.68)).toFixed(1)} L ${(centerX + offset - (size * 0.22)).toFixed(1)} ${(centerY - (size * 0.1)).toFixed(1)} L ${(centerX + offset + (size * 0.42)).toFixed(1)} ${(centerY - (size * 0.08)).toFixed(1)} Z`,
            class: "atlas-symbol vegetation soft-fill",
          }));
          group.appendChild(svgElement("path", {
            d: `M ${(centerX + offset - (size * 0.46)).toFixed(1)} ${(centerY + (size * 0.1)).toFixed(1)} Q ${(centerX + offset - (size * 0.12)).toFixed(1)} ${(centerY - (size * 0.52)).toFixed(1)} ${(centerX + offset + (size * 0.18)).toFixed(1)} ${(centerY + (size * 0.08)).toFixed(1)}`,
            class: "atlas-symbol vegetation",
          }));
          group.appendChild(svgElement("path", {
            d: `M ${(centerX + offset - (size * 0.36)).toFixed(1)} ${(centerY + (size * 0.28)).toFixed(1)} Q ${(centerX + offset).toFixed(1)} ${(centerY - (size * 0.18)).toFixed(1)} ${(centerX + offset + (size * 0.38)).toFixed(1)} ${(centerY + (size * 0.26)).toFixed(1)}`,
            class: "atlas-symbol vegetation",
          }));
        }
        group.appendChild(svgElement("path", {
          d: `M ${(centerX - (size * 0.95)).toFixed(1)} ${(centerY + (size * 0.62)).toFixed(1)} Q ${centerX.toFixed(1)} ${(centerY + (size * 0.9)).toFixed(1)} ${(centerX + (size * 0.95)).toFixed(1)} ${(centerY + (size * 0.62)).toFixed(1)}`,
          class: "atlas-symbol vegetation",
        }));
        return;
      }

      if (tag === "highland") {
        group.appendChild(svgElement("path", {
          d: `M ${(centerX - size).toFixed(1)} ${(centerY + (size * 0.55)).toFixed(1)} L ${(centerX - (size * 0.32)).toFixed(1)} ${(centerY - (size * 0.5)).toFixed(1)} L ${(centerX + (size * 0.08)).toFixed(1)} ${(centerY + (size * 0.18)).toFixed(1)} L ${(centerX + (size * 0.62)).toFixed(1)} ${(centerY - (size * 0.38)).toFixed(1)} L ${(centerX + size).toFixed(1)} ${(centerY + (size * 0.48)).toFixed(1)}`,
          class: "atlas-symbol earth",
        }));
        group.appendChild(svgElement("path", {
          d: `M ${(centerX - (size * 0.3)).toFixed(1)} ${(centerY + (size * 0.15)).toFixed(1)} L ${(centerX - (size * 0.12)).toFixed(1)} ${(centerY - (size * 0.18)).toFixed(1)}`,
          class: "atlas-symbol earth",
        }));
        group.appendChild(svgElement("path", {
          d: `M ${(centerX - (size * 0.72)).toFixed(1)} ${(centerY + (size * 0.46)).toFixed(1)} L ${(centerX - (size * 0.46)).toFixed(1)} ${(centerY - (size * 0.12)).toFixed(1)} L ${(centerX - (size * 0.18)).toFixed(1)} ${(centerY + (size * 0.34)).toFixed(1)}`,
          class: "atlas-symbol earth",
        }));
        group.appendChild(svgElement("path", {
          d: `M ${(centerX + (size * 0.08)).toFixed(1)} ${(centerY + (size * 0.34)).toFixed(1)} L ${(centerX + (size * 0.34)).toFixed(1)} ${(centerY - (size * 0.16)).toFixed(1)} L ${(centerX + (size * 0.7)).toFixed(1)} ${(centerY + (size * 0.38)).toFixed(1)}`,
          class: "atlas-symbol earth",
        }));
        return;
      }

      if (tag === "riverland") {
        group.appendChild(svgElement("path", {
          d: `M ${(centerX - size).toFixed(1)} ${(centerY - (size * 0.18)).toFixed(1)} C ${(centerX - (size * 0.58)).toFixed(1)} ${(centerY - (size * 0.82)).toFixed(1)}, ${(centerX - (size * 0.18)).toFixed(1)} ${(centerY + (size * 0.42)).toFixed(1)}, ${centerX.toFixed(1)} ${centerY.toFixed(1)} C ${(centerX + (size * 0.2)).toFixed(1)} ${(centerY - (size * 0.42)).toFixed(1)}, ${(centerX + (size * 0.56)).toFixed(1)} ${(centerY + (size * 0.82)).toFixed(1)}, ${(centerX + size).toFixed(1)} ${(centerY + (size * 0.18)).toFixed(1)}`,
          class: "atlas-symbol water",
        }));
        group.appendChild(svgElement("path", {
          d: `M ${(centerX - (size * 0.68)).toFixed(1)} ${(centerY + (size * 0.22)).toFixed(1)} C ${(centerX - (size * 0.3)).toFixed(1)} ${(centerY + (size * 0.04)).toFixed(1)}, ${(centerX - (size * 0.12)).toFixed(1)} ${(centerY + (size * 0.62)).toFixed(1)}, ${(centerX + (size * 0.08)).toFixed(1)} ${(centerY + (size * 0.42)).toFixed(1)}`,
          class: "atlas-symbol water",
        }));
        return;
      }

      if (tag === "coast") {
        group.appendChild(svgElement("path", {
          d: `M ${(centerX - size).toFixed(1)} ${(centerY - (size * 0.12)).toFixed(1)} C ${(centerX - (size * 0.55)).toFixed(1)} ${(centerY - (size * 0.72)).toFixed(1)}, ${(centerX + (size * 0.18)).toFixed(1)} ${(centerY + (size * 0.08)).toFixed(1)}, ${(centerX + size).toFixed(1)} ${(centerY - (size * 0.3)).toFixed(1)}`,
          class: "atlas-symbol water",
        }));
        group.appendChild(svgElement("path", {
          d: `M ${(centerX - (size * 0.74)).toFixed(1)} ${(centerY + (size * 0.34)).toFixed(1)} Q ${(centerX - (size * 0.28)).toFixed(1)} ${(centerY + (size * 0.06)).toFixed(1)} ${centerX.toFixed(1)} ${(centerY + (size * 0.32)).toFixed(1)} Q ${(centerX + (size * 0.28)).toFixed(1)} ${(centerY + (size * 0.58)).toFixed(1)} ${(centerX + (size * 0.74)).toFixed(1)} ${(centerY + (size * 0.28)).toFixed(1)}`,
          class: "atlas-symbol water",
        }));
        return;
      }

      if (tag === "marsh") {
        group.appendChild(svgElement("path", {
          d: `M ${(centerX - size).toFixed(1)} ${(centerY + (size * 0.62)).toFixed(1)} Q ${(centerX - (size * 0.55)).toFixed(1)} ${(centerY + (size * 0.22)).toFixed(1)} ${(centerX - (size * 0.12)).toFixed(1)} ${(centerY + (size * 0.48)).toFixed(1)} T ${(centerX + size).toFixed(1)} ${(centerY + (size * 0.44)).toFixed(1)}`,
          class: "atlas-symbol water",
        }));
        for (const offsetX of [-size * 0.48, 0, size * 0.48]) {
          group.appendChild(svgElement("path", {
            d: `M ${(centerX + offsetX).toFixed(1)} ${(centerY + (size * 0.72)).toFixed(1)} Q ${(centerX + offsetX - (size * 0.08)).toFixed(1)} ${centerY.toFixed(1)} ${(centerX + offsetX).toFixed(1)} ${(centerY - (size * 0.46)).toFixed(1)}`,
            class: "atlas-symbol vegetation",
          }));
        }
        return;
      }

      if (tag === "hills") {
        group.appendChild(svgElement("path", {
          d: `M ${(centerX - size).toFixed(1)} ${(centerY + (size * 0.5)).toFixed(1)} Q ${(centerX - (size * 0.58)).toFixed(1)} ${(centerY - (size * 0.18)).toFixed(1)} ${(centerX - (size * 0.16)).toFixed(1)} ${(centerY + (size * 0.22)).toFixed(1)} Q ${(centerX + (size * 0.16)).toFixed(1)} ${(centerY - (size * 0.22)).toFixed(1)} ${(centerX + size).toFixed(1)} ${(centerY + (size * 0.42)).toFixed(1)}`,
          class: "atlas-symbol earth",
        }));
        group.appendChild(svgElement("path", {
          d: `M ${(centerX - (size * 0.72)).toFixed(1)} ${(centerY + (size * 0.2)).toFixed(1)} Q ${centerX.toFixed(1)} ${(centerY - (size * 0.46)).toFixed(1)} ${(centerX + (size * 0.72)).toFixed(1)} ${(centerY + (size * 0.18)).toFixed(1)}`,
          class: "atlas-symbol earth",
        }));
        group.appendChild(svgElement("path", {
          d: `M ${(centerX - (size * 0.92)).toFixed(1)} ${(centerY + (size * 0.58)).toFixed(1)} Q ${(centerX - (size * 0.54)).toFixed(1)} ${(centerY + (size * 0.1)).toFixed(1)} ${(centerX - (size * 0.2)).toFixed(1)} ${(centerY + (size * 0.42)).toFixed(1)}`,
          class: "atlas-symbol earth",
        }));
        group.appendChild(svgElement("path", {
          d: `M ${(centerX + (size * 0.08)).toFixed(1)} ${(centerY + (size * 0.34)).toFixed(1)} Q ${(centerX + (size * 0.42)).toFixed(1)} ${(centerY - (size * 0.12)).toFixed(1)} ${(centerX + (size * 0.92)).toFixed(1)} ${(centerY + (size * 0.52)).toFixed(1)}`,
          class: "atlas-symbol earth",
        }));
        return;
      }

      if (tag === "steppe") {
        for (const offsetX of [-size * 0.55, 0, size * 0.55]) {
          group.appendChild(svgElement("path", {
            d: `M ${(centerX + offsetX).toFixed(1)} ${(centerY + (size * 0.72)).toFixed(1)} Q ${(centerX + offsetX - (size * 0.18)).toFixed(1)} ${(centerY + (size * 0.18)).toFixed(1)} ${(centerX + offsetX).toFixed(1)} ${(centerY - (size * 0.36)).toFixed(1)} Q ${(centerX + offsetX + (size * 0.22)).toFixed(1)} ${(centerY + (size * 0.06)).toFixed(1)} ${(centerX + offsetX).toFixed(1)} ${(centerY + (size * 0.64)).toFixed(1)}`,
            class: "atlas-symbol vegetation",
          }));
        }
        return;
      }

      group.appendChild(svgElement("path", {
        d: `M ${(centerX - size).toFixed(1)} ${(centerY + (size * 0.42)).toFixed(1)} Q ${(centerX - (size * 0.45)).toFixed(1)} ${(centerY + (size * 0.1)).toFixed(1)} ${centerX.toFixed(1)} ${(centerY + (size * 0.26)).toFixed(1)} Q ${(centerX + (size * 0.45)).toFixed(1)} ${(centerY - (size * 0.04)).toFixed(1)} ${(centerX + size).toFixed(1)} ${(centerY + (size * 0.24)).toFixed(1)}`,
        class: "atlas-symbol earth",
      }));
    }

    function buildStaticMap() {
      function attachTitle(element, id) {
        const title = svgElement("title", { id });
        element.appendChild(title);
      }

      if (data.atlas_regions.length) {
        atlasBackgroundLayer.appendChild(svgElement("rect", {
          x: 0,
          y: 0,
          width: 900,
          height: 900,
          class: "atlas-water",
        }));

        atlasBackgroundLayer.appendChild(svgElement("polygon", {
          points: polygonPointsText(data.atlas_coastline),
          class: "atlas-landmass",
        }));

        for (const scale of [0.88, 0.76]) {
          const reliefPoints = data.atlas_coastline.map((point) => {
            const dx = point[0] - 450;
            const dy = point[1] - 450;
            return [450 + (dx * scale), 450 + (dy * scale)];
          });
          atlasBackgroundLayer.appendChild(svgElement("polygon", {
            points: polygonPointsText(reliefPoints),
            class: "atlas-relief",
          }));
        }

        for (const region of data.atlas_regions) {
          const polygon = svgElement("polygon", {
            points: polygonPointsText(region.polygon),
            class: "atlas-territory",
            id: `atlas-region-${region.name}`,
          });
          attachTitle(polygon, `atlas-title-${region.name}`);
          polygon.addEventListener("click", () => {
            selectRegion(region.name);
          });
          atlasLayer.appendChild(polygon);

          const terrainTags = getDisplayTerrainTags(region.terrain_tags);
          const symbolOffsets = getAtlasSymbolOffsets(terrainTags.length);
          const terrainGroup = svgElement("g", {
            id: `atlas-symbols-${region.name}`,
          });
          symbolOffsets.forEach((offset, index) => {
            const tag = terrainTags[index % terrainTags.length];
            const [offsetX, offsetY] = offset;
            appendAtlasTerrainSymbol(
              terrainGroup,
              tag,
              region.label_x + offsetX,
              region.label_y + offsetY,
              8,
            );
          });
          atlasSymbolLayer.appendChild(terrainGroup);

          atlasLabelLayer.appendChild(svgElement("text", {
            x: region.label_x,
            y: region.label_y - 8,
            "text-anchor": "middle",
            class: "region-label",
            id: `atlas-label-${region.name}`,
          }));

          atlasLabelLayer.appendChild(svgElement("text", {
            x: region.label_x,
            y: region.label_y + 13,
            "text-anchor": "middle",
            class: "region-resource",
            id: `atlas-resource-${region.name}`,
          }));

          atlasTerrainLayer.appendChild(svgElement("text", {
            x: region.label_x,
            y: region.label_y + 28,
            "text-anchor": "middle",
            class: "terrain-overlay",
            id: `atlas-terrain-${region.name}`,
          }));
        }
      }

      for (const [first, second] of data.edges) {
        const firstRegion = data.regions.find((region) => region.name === first);
        const secondRegion = data.regions.find((region) => region.name === second);
        edgeLayer.appendChild(svgElement("line", {
          x1: firstRegion.x,
          y1: firstRegion.y,
          x2: secondRegion.x,
          y2: secondRegion.y,
          class: "edge",
        }));
      }

      for (const region of data.regions) {
        const node = svgElement("circle", {
          cx: region.x,
          cy: region.y,
          r: 25,
          class: "region-node",
          id: `region-node-${region.name}`,
        });
        attachTitle(node, `region-title-${region.name}`);
        node.addEventListener("click", () => {
          selectRegion(region.name);
        });
        regionLayer.appendChild(node);

        labelLayer.appendChild(svgElement("text", {
          x: region.x,
          y: region.y - 8,
          "text-anchor": "middle",
          class: "region-label",
          id: `region-label-${region.name}`,
        }));

        labelLayer.appendChild(svgElement("text", {
          x: region.x,
          y: region.y + 13,
          "text-anchor": "middle",
          class: "region-resource",
          id: `region-resource-${region.name}`,
        }));

        terrainLayer.appendChild(svgElement("text", {
          x: region.x,
          y: region.y + 28,
          "text-anchor": "middle",
          class: "terrain-overlay",
          id: `region-terrain-${region.name}`,
        }));
      }
    }

    function renderViewToggle() {
      const overlayLabel = state.showTerrainOverlay ? "Terrain Labels On" : "Terrain Labels";
      const colorModeLabel = `Colors: ${getColorModeLabel()}`;
      const dataModeLabel = `Map Data: ${getMapDataModeLabel()}`;
      const tradeModeLabel = getTradeOverlayModeLabel();
      const atlasLabelModeLabel = `Labels: ${state.atlasLabelMode === "realms" ? "Realms" : "Regions"}`;
      terrainToggle.innerHTML = `
        <button type="button" class="secondary" data-terrain="overlay">${overlayLabel}</button>
        <button type="button" class="secondary" data-terrain="mode">${colorModeLabel}</button>
        <button type="button" class="secondary" data-terrain="data">${dataModeLabel}</button>
        <button type="button" class="secondary" data-terrain="trade">${tradeModeLabel}</button>
        ${data.atlas_regions.length ? `<button type="button" class="secondary" data-terrain="labels">${atlasLabelModeLabel}</button>` : ""}
      `;

      if (!data.atlas_regions.length) {
        graphLayer.classList.remove("hidden");
        atlasLayer.classList.add("hidden");
        atlasLabelLayer.classList.add("hidden");
        for (const button of terrainToggle.querySelectorAll("[data-terrain]")) {
          const isActive = (
            (button.dataset.terrain === "overlay" && state.showTerrainOverlay)
            || (button.dataset.terrain === "mode" && state.colorMode !== "ownership")
            || (button.dataset.terrain === "data" && state.mapDataMode !== "taxable")
            || (button.dataset.terrain === "trade" && state.tradeOverlayMode !== "off")
            || (button.dataset.terrain === "labels" && state.atlasLabelMode !== "regions")
          );
          button.classList.toggle("active", isActive);
          button.addEventListener("click", () => {
            if (button.dataset.terrain === "overlay") {
              state.showTerrainOverlay = !state.showTerrainOverlay;
            } else if (button.dataset.terrain === "mode") {
              cycleColorMode();
            } else if (button.dataset.terrain === "data") {
              cycleMapDataMode();
            } else if (button.dataset.terrain === "trade") {
              cycleTradeOverlayMode();
            } else if (button.dataset.terrain === "labels") {
              state.atlasLabelMode = state.atlasLabelMode === "regions" ? "realms" : "regions";
            }
            renderViewToggle();
            renderLegend();
            renderTurn(state.currentTurn);
          });
        }
        syncMapView();
        return;
      }

      viewToggle.innerHTML = `
        <button type="button" class="secondary" data-view="atlas">Atlas View</button>
        <button type="button" class="secondary" data-view="graph">Graph View</button>
      `;

      for (const button of viewToggle.querySelectorAll("[data-view]")) {
        button.classList.toggle("active", button.dataset.view === state.mapView);
        button.addEventListener("click", () => {
          state.mapView = button.dataset.view;
          renderViewToggle();
          renderTurn(state.currentTurn);
        });
      }

      for (const button of terrainToggle.querySelectorAll("[data-terrain]")) {
        const isActive = (
          (button.dataset.terrain === "overlay" && state.showTerrainOverlay)
          || (button.dataset.terrain === "mode" && state.colorMode !== "ownership")
          || (button.dataset.terrain === "data" && state.mapDataMode !== "taxable")
          || (button.dataset.terrain === "trade" && state.tradeOverlayMode !== "off")
          || (button.dataset.terrain === "labels" && state.atlasLabelMode !== "regions")
        );
        button.classList.toggle("active", isActive);
        button.addEventListener("click", () => {
          if (button.dataset.terrain === "overlay") {
            state.showTerrainOverlay = !state.showTerrainOverlay;
          } else if (button.dataset.terrain === "mode") {
            cycleColorMode();
          } else if (button.dataset.terrain === "data") {
            cycleMapDataMode();
          } else if (button.dataset.terrain === "trade") {
            cycleTradeOverlayMode();
          } else if (button.dataset.terrain === "labels") {
            state.atlasLabelMode = state.atlasLabelMode === "regions" ? "realms" : "regions";
          }
          renderViewToggle();
          renderLegend();
          renderTurn(state.currentTurn);
        });
      }

      syncMapView();
    }

    function syncMapView() {
      const showAtlas = state.mapView === "atlas" && data.atlas_regions.length;
      atlasBackgroundLayer.classList.toggle("hidden", !showAtlas);
      atlasLayer.classList.toggle("hidden", !showAtlas);
      atlasSymbolLayer.classList.toggle("hidden", !showAtlas);
      atlasLabelLayer.classList.toggle("hidden", !showAtlas || state.atlasLabelMode !== "regions");
      atlasPolityLabelLayer.classList.toggle("hidden", !showAtlas || state.atlasLabelMode !== "realms");
      atlasTerrainLayer.classList.toggle("hidden", !showAtlas || !state.showTerrainOverlay);
      atlasTradeLayer.classList.toggle("hidden", !showAtlas || state.tradeOverlayMode === "off");
      graphLayer.classList.toggle("hidden", showAtlas);
      terrainLayer.classList.toggle("hidden", !state.showTerrainOverlay);
      tradeLayer.classList.toggle("hidden", showAtlas || state.tradeOverlayMode === "off");

      for (const button of viewToggle.querySelectorAll("[data-view]")) {
        button.classList.toggle("active", button.dataset.view === state.mapView);
      }
      for (const button of terrainToggle.querySelectorAll("[data-terrain]")) {
        const isActive = (
          (button.dataset.terrain === "overlay" && state.showTerrainOverlay)
          || (button.dataset.terrain === "mode" && state.colorMode !== "ownership")
          || (button.dataset.terrain === "data" && state.mapDataMode !== "taxable")
          || (button.dataset.terrain === "trade" && state.tradeOverlayMode !== "off")
          || (button.dataset.terrain === "labels" && state.atlasLabelMode !== "regions")
        );
        button.classList.toggle("active", isActive);
      }
    }

    function renderLegend(snapshot = data.snapshots[state.currentTurn]) {
      let items;
      if (state.colorMode === "terrain") {
        const uniqueTerrain = new Map();
        for (const region of data.regions) {
          const key = region.terrain_label;
          if (!uniqueTerrain.has(key)) {
            uniqueTerrain.set(key, region.terrain_tags);
          }
        }
        items = [...uniqueTerrain.entries()].map(([label, tags]) => `
          <span class="legend-item">
            <span class="swatch" style="background:${getTerrainColor(tags)}"></span>
            Terrain: ${escapeHtml(label)}
          </span>
        `);
      } else if (state.colorMode === "climate") {
        const uniqueClimates = new Map();
        for (const region of data.regions) {
          if (!uniqueClimates.has(region.climate)) {
            uniqueClimates.set(region.climate, region.climate_label);
          }
        }
        items = [...uniqueClimates.entries()].map(([climate, label]) => `
          <span class="legend-item">
            <span class="swatch" style="background:${getClimateColor(climate)}"></span>
            Climate: ${escapeHtml(label)}
          </span>
        `);
      } else if (state.colorMode === "unrest") {
        const unrestEntries = [
          ["calm", "Calm"],
          ["watch", "Watch"],
          ["disturbance", "Disturbance"],
          ["crisis", "Crisis"],
          ["secession", "Seceded / Neutral"],
        ];
        items = unrestEntries.map(([tier, label]) => `
          <span class="legend-item">
            <span class="swatch" style="background:${unrestColors[tier]}"></span>
            Unrest: ${escapeHtml(label)}
          </span>
        `);
      } else {
        const ownedFactions = new Set(
          Object.values(snapshot?.regions || {})
            .map((region) => region.owner)
            .filter(Boolean),
        );
        const hasUnclaimedRegions = Object.values(snapshot?.regions || {})
          .some((region) => !region.owner);
        items = [
          ...data.factions
            .filter((faction) => ownedFactions.has(faction.name))
            .map((faction) => `<span class="legend-item"><span class="swatch" style="background:${faction.color}"></span>${escapeHtml(faction.display_name || faction.name)} <span class="subtle">${escapeHtml(faction.doctrine_label)}</span></span>`),
        ];
        if (hasUnclaimedRegions) {
          items.push(`<span class="legend-item"><span class="swatch" style="background:${unclaimedColor}"></span>Unclaimed</span>`);
        }
      }
      if (state.tradeOverlayMode !== "off") {
        if (shouldShowDomesticTrade()) {
          items.push(`<span class="legend-item"><span class="swatch" style="background:rgba(32,78,74,0.72)"></span>Domestic corridors</span>`);
          items.push(`<span class="legend-item"><span class="swatch" style="background:rgba(54,105,150,0.72)"></span>Sea routes</span>`);
        }
        if (shouldShowForeignTrade()) {
          items.push(`<span class="legend-item"><span class="swatch" style="background:rgba(191,138,55,0.78)"></span>Foreign gateways</span>`);
        }
      }
      legend.innerHTML = items.join("");
    }

    function renderTerrainLegend() {
      const uniqueTerrain = new Map();
      for (const region of data.regions) {
        const key = region.terrain_label;
        if (!uniqueTerrain.has(key)) {
          uniqueTerrain.set(key, region.terrain_tags);
        }
      }

      terrainLegend.innerHTML = [...uniqueTerrain.entries()].map(([label, tags]) => `
        <span class="legend-item">
          <span class="terrain-chip" style="background:${getTerrainColor(tags)}"></span>
          ${escapeHtml(label)}
        </span>
      `).join("");
    }
