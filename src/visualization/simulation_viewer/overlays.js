/* Plain language: Switch between resource, development and trade overlays.
 * Technical role: Compute overlay labels, visible routes and SVG line and marker layers for a snapshot. */
    function getResourceOverlayEntries(regionSnapshot, staticRegion) {
      const resourceMap = regionSnapshot.resource_effective_output
        || staticRegion.resource_effective_output
        || regionSnapshot.resource_output
        || staticRegion.resource_output
        || {};
      return Object.entries(resourceMap)
        .filter(([, value]) => Number(value || 0) > 0.1)
        .sort((left, right) => Number(right[1]) - Number(left[1]));
    }

    function formatMapResourceOverlay(regionSnapshot, staticRegion) {
      const entries = getResourceOverlayEntries(regionSnapshot, staticRegion).slice(0, 2);
      if (!entries.length) {
        return "None";
      }
      return entries
        .map(([resourceName, value]) => `${resourceMapAbbreviations[resourceName] || resourceName.slice(0, 2)}${Number(value).toFixed(1)}`)
        .join("/");
    }

    function getDevelopmentOverlayEntries(regionSnapshot, staticRegion) {
      return developmentMapEntries
        .map(([fieldName, label]) => [label, Number(regionSnapshot[fieldName] ?? staticRegion[fieldName] ?? 0)])
        .filter(([, value]) => value > 0.05)
        .sort((left, right) => right[1] - left[1]);
    }

    function formatMapDevelopmentOverlay(regionSnapshot, staticRegion) {
      const entries = getDevelopmentOverlayEntries(regionSnapshot, staticRegion).slice(0, 2);
      if (!entries.length) {
        return "Dv0";
      }
      return entries
        .map(([label, value]) => `${label}${value.toFixed(1)}`)
        .join("/");
    }

    function getMapDataModeLabel() {
      if (state.mapDataMode === "resources") {
        return "Resources";
      }
      if (state.mapDataMode === "development") {
        return "Development";
      }
      return "Taxable";
    }

    function getTradeOverlayModeLabel() {
      if (state.tradeOverlayMode === "domestic") {
        return "Trade: Domestic";
      }
      if (state.tradeOverlayMode === "foreign") {
        return "Trade: Foreign";
      }
      if (state.tradeOverlayMode === "all") {
        return "Trade: All";
      }
      return "Trade: Off";
    }

    function cycleMapDataMode() {
      if (state.mapDataMode === "taxable") {
        state.mapDataMode = "resources";
      } else if (state.mapDataMode === "resources") {
        state.mapDataMode = "development";
      } else {
        state.mapDataMode = "taxable";
      }
    }

    function cycleTradeOverlayMode() {
      if (state.tradeOverlayMode === "off") {
        state.tradeOverlayMode = "domestic";
      } else if (state.tradeOverlayMode === "domestic") {
        state.tradeOverlayMode = "foreign";
      } else if (state.tradeOverlayMode === "foreign") {
        state.tradeOverlayMode = "all";
      } else {
        state.tradeOverlayMode = "off";
      }
    }

    function getMapDataText(regionSnapshot, staticRegion) {
      const alertSuffix = (regionSnapshot.unrest_event_level || "none") === "crisis"
        ? " !!"
        : (Number(regionSnapshot.unrest || 0) >= 4 ? " !" : "");
      if (state.mapDataMode === "resources") {
        return `${formatMapResourceOverlay(regionSnapshot, staticRegion)}${alertSuffix}`;
      }
      if (state.mapDataMode === "development") {
        return `${formatMapDevelopmentOverlay(regionSnapshot, staticRegion)}${alertSuffix}`;
      }
      return `T${Number(regionSnapshot.taxable_value || 0).toFixed(1)}${alertSuffix}`;
    }

    function getMapDataColor(regionSnapshot, staticRegion) {
      if (state.mapDataMode === "resources") {
        const topEntry = getResourceOverlayEntries(regionSnapshot, staticRegion)[0];
        return resourceMapColors[topEntry?.[0]] || "#35566b";
      }
      if (state.mapDataMode === "development") {
        return "#204e4a";
      }
      return getUnrestColor(regionSnapshot);
    }

    function shouldShowDomesticTrade() {
      return state.tradeOverlayMode === "domestic" || state.tradeOverlayMode === "all";
    }

    function shouldShowForeignTrade() {
      return state.tradeOverlayMode === "foreign" || state.tradeOverlayMode === "all";
    }

    function clearSvgChildren(layer) {
      while (layer.firstChild) {
        layer.removeChild(layer.firstChild);
      }
    }

    function getTradePoint(regionName, atlas = false) {
      const atlasRegion = atlasRegionByName[regionName];
      const graphRegion = staticRegionByName[regionName];
      if (atlas && atlasRegion) {
        return {
          x: Number(atlasRegion.label_x),
          y: Number(atlasRegion.label_y),
        };
      }
      if (graphRegion) {
        return {
          x: Number(graphRegion.x),
          y: Number(graphRegion.y),
        };
      }
      if (atlasRegion) {
        return {
          x: Number(atlasRegion.label_x),
          y: Number(atlasRegion.label_y),
        };
      }
      return null;
    }

    function getTradeNodeRadius(atlas = false) {
      return atlas ? 12 : 25;
    }

    function getTradeLineEndpoints(link, atlas = false) {
      const fromPoint = getTradePoint(link.fromName, atlas);
      const toPoint = getTradePoint(link.toName, atlas);
      if (!fromPoint || !toPoint) {
        return null;
      }
      const dx = toPoint.x - fromPoint.x;
      const dy = toPoint.y - fromPoint.y;
      const distance = Math.hypot(dx, dy);
      if (distance < 1) {
        return null;
      }
      const ux = dx / distance;
      const uy = dy / distance;
      const radius = getTradeNodeRadius(atlas);
      const padding = atlas ? 3 : 5;
      return {
        fromX: fromPoint.x + (ux * (radius - padding)),
        fromY: fromPoint.y + (uy * (radius - padding)),
        toX: toPoint.x - (ux * (radius - padding)),
        toY: toPoint.y - (uy * (radius - padding)),
      };
    }

    function buildTradeLinkTitle(link) {
      const parts = [
        `${link.fromName} -> ${link.toName}`,
        link.kind === "foreign" ? "foreign trade" : "domestic corridor",
        `mode: ${link.mode}`,
        `flow: ${link.flow.toFixed(2)}`,
      ];
      if (link.partnerName) {
        parts.push(`partner: ${link.partnerName}`);
      }
      if (link.risk > 0.01) {
        parts.push(`risk: ${Math.round(link.risk * 100)}%`);
      }
      return parts.join(" | ");
    }

    function appendTradeLink(layer, link, atlas = false) {
      const endpoints = getTradeLineEndpoints(link, atlas);
      if (!endpoints) {
        return;
      }
      const strokeWidth = Math.max(1.6, Math.min(6.4, 1.2 + (Math.sqrt(Math.max(0.0, link.flow || 0.0)) * 0.9)));
      const color = link.color || "rgba(87, 99, 117, 0.82)";
      const group = svgElement("g", {});
      const halo = svgElement("line", {
        x1: endpoints.fromX.toFixed(1),
        y1: endpoints.fromY.toFixed(1),
        x2: endpoints.toX.toFixed(1),
        y2: endpoints.toY.toFixed(1),
        stroke: "rgba(255, 250, 240, 0.9)",
        "stroke-width": (strokeWidth + 2.4).toFixed(2),
        class: `trade-link halo ${link.kind} ${link.mode === "sea" || link.mode === "sea_gateway" ? "sea" : link.mode === "river" || link.mode === "river_gateway" ? "river" : ""} ${link.disrupted ? "disrupted" : ""}`.trim(),
      });
      const path = svgElement("line", {
        x1: endpoints.fromX.toFixed(1),
        y1: endpoints.fromY.toFixed(1),
        x2: endpoints.toX.toFixed(1),
        y2: endpoints.toY.toFixed(1),
        stroke: color,
        "stroke-width": strokeWidth.toFixed(2),
        class: `trade-link core ${link.kind} ${link.mode === "sea" || link.mode === "sea_gateway" ? "sea" : link.mode === "river" || link.mode === "river_gateway" ? "river" : ""} ${link.disrupted ? "disrupted" : ""}`.trim(),
      });
      const endcapRadius = Math.max(2.2, Math.min(4.4, strokeWidth * 0.55));
      const fromCap = svgElement("circle", {
        cx: endpoints.fromX.toFixed(1),
        cy: endpoints.fromY.toFixed(1),
        r: endcapRadius.toFixed(1),
        stroke: color,
        class: "trade-endcap",
      });
      const toCap = svgElement("circle", {
        cx: endpoints.toX.toFixed(1),
        cy: endpoints.toY.toFixed(1),
        r: endcapRadius.toFixed(1),
        stroke: color,
        class: "trade-endcap",
      });
      const title = svgElement("title", {});
      title.textContent = buildTradeLinkTitle(link);
      group.appendChild(title);
      group.appendChild(halo);
      group.appendChild(path);
      group.appendChild(fromCap);
      group.appendChild(toCap);
      layer.appendChild(group);
    }

    function appendTradeMarker(layer, marker, atlas = false) {
      const point = getTradePoint(marker.regionName, atlas);
      if (!point) {
        return;
      }
      const circle = svgElement("circle", {
        cx: point.x.toFixed(1),
        cy: point.y.toFixed(1),
        r: marker.radius.toFixed(1),
        stroke: marker.color,
        "stroke-width": marker.strokeWidth.toFixed(2),
        class: `trade-marker ${marker.className}`,
      });
      const title = svgElement("title", {});
      title.textContent = marker.title;
      circle.appendChild(title);
      layer.appendChild(circle);
    }

    function renderTradeOverlay(snapshot) {
      clearSvgChildren(tradeLayer);
      clearSvgChildren(atlasTradeLayer);
      if (state.tradeOverlayMode === "off") {
        return;
      }

      const domesticLinks = [];
      const foreignLinks = [];
      const markers = [];
      const seenForeignLinks = new Set();

      for (const region of data.regions) {
        const regionSnapshot = snapshot.regions[region.name];
        const ownerColor = colorByFaction[regionSnapshot.owner] || "#5f6b7a";
        const throughput = Number(regionSnapshot.trade_throughput || 0);
        const disruptionRisk = Number(regionSnapshot.trade_disruption_risk || 0);
        const routeParent = regionSnapshot.trade_route_parent;
        const routeRole = regionSnapshot.trade_route_role || "local";
        const routeMode = regionSnapshot.resource_route_mode || "land";
        const gatewayRole = regionSnapshot.trade_gateway_role || "none";
        const foreignPartnerRegion = regionSnapshot.trade_foreign_partner_region;
        const foreignFlow = Number(regionSnapshot.trade_foreign_flow || 0);
        const warfarePressure = Number(regionSnapshot.trade_warfare_pressure || 0);
        const blockadeStrength = Number(regionSnapshot.trade_blockade_strength || 0);
        const activelyBlockaded = blockadeStrength >= 0.42;

        if (shouldShowDomesticTrade() && routeParent && throughput > 0.05) {
          domesticLinks.push({
            fromName: region.name,
            toName: routeParent,
            kind: "domestic",
            mode: routeMode,
            flow: throughput,
            risk: disruptionRisk,
            disrupted: disruptionRisk >= 0.4 || warfarePressure >= 0.35,
            color: activelyBlockaded
              ? "rgba(182, 67, 46, 0.9)"
              : routeMode === "sea"
                ? "rgba(54, 105, 150, 0.82)"
                : routeMode === "river"
                  ? "rgba(67, 118, 162, 0.84)"
                : hexToRgba(ownerColor, Math.max(0.42, 0.86 - (disruptionRisk * 0.35))),
          });
        }

        if (shouldShowForeignTrade() && foreignPartnerRegion && foreignFlow > 0.05) {
          const key = [region.name, foreignPartnerRegion].sort().join("::");
          if (!seenForeignLinks.has(key)) {
            seenForeignLinks.add(key);
            foreignLinks.push({
              fromName: region.name,
              toName: foreignPartnerRegion,
              kind: "foreign",
              mode: gatewayRole,
              flow: foreignFlow,
              risk: disruptionRisk,
              disrupted: disruptionRisk >= 0.45 || activelyBlockaded,
              partnerName: regionSnapshot.trade_foreign_partner || "",
              color: activelyBlockaded
                ? "rgba(182, 67, 46, 0.92)"
                : gatewayRole === "sea_gateway"
                  ? "rgba(46, 128, 182, 0.88)"
                  : gatewayRole === "river_gateway"
                    ? "rgba(72, 122, 168, 0.9)"
                  : "rgba(191, 138, 55, 0.92)",
            });
          }
        }

        if ((shouldShowDomesticTrade() && (routeRole === "hub" || routeRole === "corridor"))
            || (shouldShowForeignTrade() && gatewayRole !== "none")) {
          const className = gatewayRole !== "none"
            ? (gatewayRole === "sea_gateway" ? "foreign" : gatewayRole === "river_gateway" ? "river" : "gateway")
            : "hub";
          const markerColor = gatewayRole !== "none"
            ? (
                gatewayRole === "sea_gateway"
                  ? "rgba(46, 128, 182, 0.94)"
                  : gatewayRole === "river_gateway"
                    ? "rgba(72, 122, 168, 0.94)"
                    : "rgba(191, 138, 55, 0.94)"
              )
            : hexToRgba(ownerColor, 0.88);
          const titleBits = [
            `${regionSnapshot.display_name || region.display_name || region.name}`,
            `role: ${routeRole}`,
            `throughput: ${throughput.toFixed(2)}`,
          ];
          if (gatewayRole !== "none") {
            titleBits.push(`gateway: ${gatewayRole}`);
          }
          if (warfarePressure > 0.01) {
            titleBits.push(`trade warfare: ${warfarePressure.toFixed(2)}`);
          }
          if (blockadeStrength > 0.01) {
            titleBits.push(`blockade: ${blockadeStrength.toFixed(2)}`);
          }
          if (regionSnapshot.trade_foreign_partner) {
            titleBits.push(`partner: ${regionSnapshot.trade_foreign_partner}`);
          }
          markers.push({
            regionName: region.name,
            radius: gatewayRole !== "none" ? 12 : 9,
            strokeWidth: gatewayRole !== "none" ? 2.8 : 2.2,
            color: activelyBlockaded ? "rgba(182, 67, 46, 0.96)" : markerColor,
            className,
            title: titleBits.join(" | "),
          });
        }
      }

      for (const link of domesticLinks) {
        appendTradeLink(tradeLayer, link, false);
        appendTradeLink(atlasTradeLayer, link, true);
      }
      for (const link of foreignLinks) {
        appendTradeLink(tradeLayer, link, false);
        appendTradeLink(atlasTradeLayer, link, true);
      }
      for (const marker of markers) {
        appendTradeMarker(tradeLayer, marker, false);
        appendTradeMarker(atlasTradeLayer, marker, true);
      }
    }
