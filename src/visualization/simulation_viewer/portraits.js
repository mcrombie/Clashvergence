/* Plain language: Draw small maps in the detail panels.
 * Technical role: Transform atlas polygons to local SVG coordinates and draw settlement and terrain symbols. */
    function fitPolygonPointsToFrame(points, frameX, frameY, frameWidth, frameHeight) {
      if (!Array.isArray(points) || !points.length) {
        return "";
      }
      const xs = points.map((point) => Number(point[0]));
      const ys = points.map((point) => Number(point[1]));
      const minX = Math.min(...xs);
      const maxX = Math.max(...xs);
      const minY = Math.min(...ys);
      const maxY = Math.max(...ys);
      const width = Math.max(1, maxX - minX);
      const height = Math.max(1, maxY - minY);
      const scale = Math.min(frameWidth / width, frameHeight / height);
      const offsetX = frameX + ((frameWidth - (width * scale)) / 2) - (minX * scale);
      const offsetY = frameY + ((frameHeight - (height * scale)) / 2) - (minY * scale);
      return points
        .map((point) => `${(Number(point[0]) * scale + offsetX).toFixed(1)},${(Number(point[1]) * scale + offsetY).toFixed(1)}`)
        .join(" ");
    }

    function getPointBounds(points) {
      if (!Array.isArray(points) || !points.length) {
        return { minX: 0, maxX: 1, minY: 0, maxY: 1 };
      }
      const xs = points.map((point) => Number(point[0]));
      const ys = points.map((point) => Number(point[1]));
      return {
        minX: Math.min(...xs),
        maxX: Math.max(...xs),
        minY: Math.min(...ys),
        maxY: Math.max(...ys),
      };
    }

    function transformPointsWithBounds(points, bounds, frameX, frameY, frameWidth, frameHeight) {
      if (!Array.isArray(points) || !points.length) {
        return "";
      }
      const width = Math.max(1, Number(bounds.maxX) - Number(bounds.minX));
      const height = Math.max(1, Number(bounds.maxY) - Number(bounds.minY));
      const scale = Math.min(frameWidth / width, frameHeight / height);
      const offsetX = frameX + ((frameWidth - (width * scale)) / 2) - (Number(bounds.minX) * scale);
      const offsetY = frameY + ((frameHeight - (height * scale)) / 2) - (Number(bounds.minY) * scale);
      return points
        .map((point) => `${(Number(point[0]) * scale + offsetX).toFixed(1)},${(Number(point[1]) * scale + offsetY).toFixed(1)}`)
        .join(" ");
    }

    function getMiniTerrainSymbolMarkup(tag, centerX, centerY, size) {
      if (tag === "forest") {
        return `
          <path d="M ${centerX - size} ${centerY + (size * 0.9)} L ${centerX} ${centerY - size} L ${centerX + size} ${centerY + (size * 0.9)} Z" fill="rgba(61, 122, 72, 0.18)" stroke="rgba(55, 98, 60, 0.72)" stroke-width="1.8" stroke-linejoin="round" />
          <path d="M ${centerX - (size * 0.5)} ${centerY + size} L ${centerX - (size * 0.5)} ${centerY + (size * 1.45)}" stroke="rgba(74, 59, 43, 0.58)" stroke-width="1.8" stroke-linecap="round" />
          <path d="M ${centerX + (size * 0.24)} ${centerY + (size * 0.7)} L ${centerX + (size * 0.24)} ${centerY + (size * 1.38)}" stroke="rgba(74, 59, 43, 0.58)" stroke-width="1.8" stroke-linecap="round" />
        `;
      }
      if (tag === "riverland" || tag === "coast") {
        return `
          <path d="M ${centerX - (size * 1.2)} ${centerY - (size * 0.2)} C ${centerX - (size * 0.6)} ${centerY - (size * 1.1)}, ${centerX - (size * 0.1)} ${centerY + (size * 0.9)}, ${centerX + (size * 0.3)} ${centerY + (size * 0.1)} C ${centerX + (size * 0.62)} ${centerY - (size * 0.55)}, ${centerX + (size * 0.96)} ${centerY + (size * 0.8)}, ${centerX + (size * 1.3)} ${centerY + (size * 0.2)}" fill="none" stroke="rgba(54, 105, 150, 0.76)" stroke-width="2.2" stroke-linecap="round" />
        `;
      }
      if (tag === "marsh") {
        return `
          <path d="M ${centerX - (size * 1.15)} ${centerY + (size * 0.65)} Q ${centerX - (size * 0.48)} ${centerY + (size * 0.12)} ${centerX} ${centerY + (size * 0.5)} T ${centerX + (size * 1.12)} ${centerY + (size * 0.52)}" fill="none" stroke="rgba(76, 122, 110, 0.72)" stroke-width="2" stroke-linecap="round" />
          <path d="M ${centerX - (size * 0.65)} ${centerY + size} Q ${centerX - (size * 0.7)} ${centerY + (size * 0.1)} ${centerX - (size * 0.5)} ${centerY - (size * 0.6)}" fill="none" stroke="rgba(55, 98, 60, 0.68)" stroke-width="1.8" stroke-linecap="round" />
          <path d="M ${centerX + (size * 0.55)} ${centerY + size} Q ${centerX + (size * 0.52)} ${centerY + (size * 0.16)} ${centerX + (size * 0.68)} ${centerY - (size * 0.52)}" fill="none" stroke="rgba(55, 98, 60, 0.68)" stroke-width="1.8" stroke-linecap="round" />
        `;
      }
      if (tag === "highland" || tag === "hills") {
        return `
          <path d="M ${centerX - (size * 1.25)} ${centerY + (size * 0.95)} L ${centerX - (size * 0.48)} ${centerY - (size * 0.7)} L ${centerX + (size * 0.08)} ${centerY + (size * 0.24)} L ${centerX + (size * 0.78)} ${centerY - (size * 0.44)} L ${centerX + (size * 1.25)} ${centerY + (size * 0.95)}" fill="rgba(133, 104, 76, 0.12)" stroke="rgba(104, 81, 56, 0.74)" stroke-width="2" stroke-linejoin="round" />
        `;
      }
      if (tag === "steppe" || tag === "plains") {
        return `
          <path d="M ${centerX - (size * 1.2)} ${centerY + (size * 0.7)} Q ${centerX - (size * 0.5)} ${centerY - (size * 0.18)} ${centerX} ${centerY + (size * 0.34)} T ${centerX + (size * 1.2)} ${centerY + (size * 0.3)}" fill="none" stroke="rgba(118, 125, 76, 0.74)" stroke-width="2" stroke-linecap="round" />
        `;
      }
      return `
        <circle cx="${centerX}" cy="${centerY}" r="${size * 0.68}" fill="rgba(255,255,255,0.3)" stroke="rgba(63, 74, 89, 0.3)" stroke-width="1.6" />
      `;
    }

    function buildRegionPortraitSvg(regionName, regionSnapshot, staticRegion, ownerColor) {
      const terrainTags = getDisplayTerrainTags(regionSnapshot.terrain_tags || staticRegion.terrain_tags).slice(0, 3);
      const terrainColor = getTerrainColor(regionSnapshot.terrain_tags || staticRegion.terrain_tags);
      const climateColor = getClimateColor(regionSnapshot.climate || staticRegion.climate);
      const atlasRegion = atlasRegionByName[regionName];
      const polygonPoints = atlasRegion && Array.isArray(atlasRegion.polygon) && atlasRegion.polygon.length
        ? fitPolygonPointsToFrame(atlasRegion.polygon, 34, 34, 152, 132)
        : "";
      const shapeMarkup = polygonPoints
        ? `
            <polygon points="${polygonPoints}" fill="${hexToRgba(ownerColor, 0.15)}" stroke="${hexToRgba(ownerColor, 0.82)}" stroke-width="2.4" stroke-linejoin="round" />
            <polygon points="${polygonPoints}" fill="url(#terrain-wash-${regionName})" opacity="0.86" />
          `
        : `
            <path d="M 42 132 L 82 54 L 162 44 L 186 114 L 140 176 L 62 170 Z" fill="${hexToRgba(ownerColor, 0.14)}" stroke="${hexToRgba(ownerColor, 0.84)}" stroke-width="2.4" stroke-linejoin="round" />
            <path d="M 42 132 L 82 54 L 162 44 L 186 114 L 140 176 L 62 170 Z" fill="url(#terrain-wash-${regionName})" opacity="0.86" />
          `;
      const symbolCenters = [
        [74, 88],
        [112, 112],
        [148, 82],
      ];
      const symbolMarkup = terrainTags
        .map((tag, index) => getMiniTerrainSymbolMarkup(tag, symbolCenters[index][0], symbolCenters[index][1], 16))
        .join("");
      const settlementText = String(regionSnapshot.settlement_level || staticRegion.settlement_level || "wild")
        .replaceAll("_", " ")
        .replace(/(^|\s)\S/g, (match) => match.toUpperCase());

      return `
        <svg class="region-portrait-svg" viewBox="0 0 220 220" role="img" aria-label="Portrait of ${escapeHtml(regionSnapshot.display_name || staticRegion.display_name || regionName)}">
          <defs>
            <linearGradient id="sky-wash-${regionName}" x1="0%" y1="0%" x2="100%" y2="100%">
              <stop offset="0%" stop-color="${hexToRgba(climateColor, 0.44)}" />
              <stop offset="100%" stop-color="${hexToRgba(terrainColor, 0.38)}" />
            </linearGradient>
            <linearGradient id="terrain-wash-${regionName}" x1="0%" y1="0%" x2="100%" y2="100%">
              <stop offset="0%" stop-color="${hexToRgba(terrainColor, 0.62)}" />
              <stop offset="100%" stop-color="${hexToRgba(climateColor, 0.5)}" />
            </linearGradient>
          </defs>
          <rect x="0" y="0" width="220" height="220" rx="24" fill="url(#sky-wash-${regionName})" />
          <circle cx="44" cy="42" r="34" fill="rgba(255,255,255,0.32)" />
          <circle cx="184" cy="176" r="54" fill="${hexToRgba(ownerColor, 0.12)}" />
          <rect x="16" y="16" width="188" height="188" rx="22" fill="rgba(255,255,255,0.16)" stroke="rgba(255,255,255,0.4)" />
          <g filter="drop-shadow(0 10px 18px rgba(24, 32, 43, 0.12))">
            ${shapeMarkup}
          </g>
          <g>
            ${symbolMarkup}
          </g>
          <rect x="16" y="16" width="58" height="24" rx="12" fill="rgba(255,255,255,0.72)" />
          <text x="45" y="32" text-anchor="middle" font-size="10" font-weight="700" fill="#173040" letter-spacing="1.2">${escapeHtml(regionName)}</text>
          <rect x="124" y="178" width="80" height="24" rx="12" fill="${hexToRgba(ownerColor, 0.18)}" />
          <text x="164" y="194" text-anchor="middle" font-size="10" font-weight="700" fill="#173040" letter-spacing="1">${escapeHtml(settlementText)}</text>
        </svg>
      `;
    }

    function buildFactionRealmMiniMapSvg(factionName, snapshot) {
      const factionColor = colorByFaction[factionName] || "#204e4a";
      const ownedRegions = Object.entries(snapshot.regions || {})
        .filter(([, region]) => region.owner === factionName)
        .map(([regionName]) => regionName);
      const selectedOwnedRegion = ownedRegions.includes(state.focusRegionName) ? state.focusRegionName : null;

      if (data.atlas_regions.length) {
        const atlasPoints = data.atlas_regions.flatMap((region) => region.polygon || []);
        const coastlinePoints = Array.isArray(data.atlas_coastline) ? data.atlas_coastline : [];
        const bounds = getPointBounds([
          ...atlasPoints,
          ...coastlinePoints,
        ]);
        const coastMarkup = coastlinePoints.length
          ? `<polygon points="${transformPointsWithBounds(coastlinePoints, bounds, 18, 18, 184, 184)}" fill="rgba(41, 94, 140, 0.12)" stroke="rgba(41, 94, 140, 0.2)" stroke-width="1.6" />`
          : "";
        const regionMarkup = data.atlas_regions.map((region) => {
          const regionSnapshot = snapshot.regions[region.name];
          const polygonPoints = transformPointsWithBounds(region.polygon || [], bounds, 18, 18, 184, 184);
          const isOwned = regionSnapshot?.owner === factionName;
          const isSelected = selectedOwnedRegion === region.name;
          const fill = isOwned ? hexToRgba(factionColor, 0.72) : "rgba(232, 228, 218, 0.62)";
          const stroke = isOwned ? hexToRgba(factionColor, isSelected ? 1 : 0.9) : "rgba(111, 102, 86, 0.18)";
          const strokeWidth = isSelected ? 3.6 : (isOwned ? 2.2 : 1.2);
          return `<polygon points="${polygonPoints}" fill="${fill}" stroke="${stroke}" stroke-width="${strokeWidth}" stroke-linejoin="round" />`;
        }).join("");

        return `
          <svg class="region-portrait-svg" viewBox="0 0 220 220" role="img" aria-label="Territorial realm map for ${escapeHtml(getFactionDisplayName(factionName))}">
            <rect x="0" y="0" width="220" height="220" rx="24" fill="rgba(241, 246, 248, 0.96)" />
            <rect x="16" y="16" width="188" height="188" rx="22" fill="rgba(255,255,255,0.56)" stroke="rgba(255,255,255,0.42)" />
            ${coastMarkup}
            <g filter="drop-shadow(0 8px 16px rgba(24, 32, 43, 0.08))">
              ${regionMarkup}
            </g>
            <rect x="16" y="16" width="76" height="24" rx="12" fill="rgba(255,255,255,0.78)" />
            <text x="54" y="32" text-anchor="middle" font-size="10" font-weight="700" fill="#173040" letter-spacing="1">${ownedRegions.length} Regions</text>
            <rect x="126" y="178" width="78" height="24" rx="12" fill="${hexToRgba(factionColor, 0.18)}" />
            <text x="165" y="194" text-anchor="middle" font-size="10" font-weight="700" fill="#173040" letter-spacing="1">${escapeHtml(getFactionDisplayName(factionName)).slice(0, 12)}</text>
          </svg>
        `;
      }

      const graphPoints = data.regions.map((region) => [Number(region.x), Number(region.y)]);
      const bounds = getPointBounds(graphPoints);
      const edgeMarkup = data.edges.map(([fromName, toName]) => {
        const fromRegion = getRegionDataByName(fromName);
        const toRegion = getRegionDataByName(toName);
        if (!fromRegion || !toRegion) {
          return "";
        }
        const transformed = transformPointsWithBounds([[fromRegion.x, fromRegion.y], [toRegion.x, toRegion.y]], bounds, 24, 24, 172, 172).split(" ");
        const [fromPoint, toPoint] = transformed;
        if (!fromPoint || !toPoint) {
          return "";
        }
        const [x1, y1] = fromPoint.split(",");
        const [x2, y2] = toPoint.split(",");
        return `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="rgba(99, 105, 114, 0.22)" stroke-width="1.2" />`;
      }).join("");
      const nodeMarkup = data.regions.map((region) => {
        const regionSnapshot = snapshot.regions[region.name];
        const transformed = transformPointsWithBounds([[region.x, region.y]], bounds, 24, 24, 172, 172);
        const [point] = transformed.split(" ");
        const [x, y] = point.split(",");
        const isOwned = regionSnapshot?.owner === factionName;
        const isSelected = selectedOwnedRegion === region.name;
        return `<circle cx="${x}" cy="${y}" r="${isSelected ? 6.2 : 4.8}" fill="${isOwned ? factionColor : "rgba(205, 201, 192, 0.88)"}" stroke="${isOwned ? hexToRgba(factionColor, 0.95) : "rgba(79, 89, 102, 0.22)"}" stroke-width="${isSelected ? 2.4 : 1.2}" />`;
      }).join("");

      return `
        <svg class="region-portrait-svg" viewBox="0 0 220 220" role="img" aria-label="Territorial realm map for ${escapeHtml(getFactionDisplayName(factionName))}">
          <rect x="0" y="0" width="220" height="220" rx="24" fill="rgba(243, 246, 240, 0.96)" />
          <rect x="16" y="16" width="188" height="188" rx="22" fill="rgba(255,255,255,0.58)" stroke="rgba(255,255,255,0.42)" />
          ${edgeMarkup}
          ${nodeMarkup}
          <rect x="16" y="16" width="76" height="24" rx="12" fill="rgba(255,255,255,0.78)" />
          <text x="54" y="32" text-anchor="middle" font-size="10" font-weight="700" fill="#173040" letter-spacing="1">${ownedRegions.length} Regions</text>
        </svg>
      `;
    }
