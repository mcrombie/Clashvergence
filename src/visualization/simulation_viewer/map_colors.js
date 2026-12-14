/* Plain language: Color the map according to the selected overlay.
 * Technical role: Translate terrain, climate, unrest and ownership into display labels and colors. */
    function getTerrainColor(tags) {
      const [primaryTag = "plains"] = tags || [];
      return terrainBaseColors[primaryTag] || terrainBaseColors.plains;
    }

    function getClimateColor(climate) {
      return climateColors[climate || "Cfb"] || climateColors.Cfb;
    }

    function getUnrestTier(regionSnapshot) {
      const unrest = Number(regionSnapshot.unrest || 0);
      const eventLevel = regionSnapshot.unrest_event_level || "none";
      if (!regionSnapshot.owner) {
        return "secession";
      }
      if (eventLevel === "crisis") {
        return "crisis";
      }
      if (eventLevel === "disturbance") {
        return "disturbance";
      }
      if (unrest >= 7.5) {
        return "crisis";
      }
      if (unrest >= 4.0) {
        return "disturbance";
      }
      if (unrest >= 2.0) {
        return "watch";
      }
      return "calm";
    }

    function getUnrestColor(regionSnapshot) {
      return unrestColors[getUnrestTier(regionSnapshot)] || unrestColors.calm;
    }

    function getUnrestLabel(regionSnapshot) {
      const unrest = Number(regionSnapshot.unrest || 0);
      const eventLevel = regionSnapshot.unrest_event_level || "none";
      if (!regionSnapshot.owner) {
        return "Seceded / Neutral";
      }
      if (eventLevel === "crisis") {
        return `Crisis (${unrest.toFixed(1)})`;
      }
      if (eventLevel === "disturbance") {
        return `Disturbance (${unrest.toFixed(1)})`;
      }
      if (unrest >= 7.5) {
        return `Critical (${unrest.toFixed(1)})`;
      }
      if (unrest >= 4.0) {
        return `Moderate (${unrest.toFixed(1)})`;
      }
      if (unrest >= 2.0) {
        return `Watch (${unrest.toFixed(1)})`;
      }
      return `Calm (${unrest.toFixed(1)})`;
    }

    function getTerrainAbbreviation(tags) {
      const visibleTags = (tags || []).filter((tag) => tag !== "coast");
      return visibleTags.map((tag) => tag.slice(0, 2).toUpperCase()).join("/");
    }

    function getRegionFill(regionSnapshot, staticRegion) {
      if (state.colorMode === "terrain") {
        return getTerrainColor(regionSnapshot.terrain_tags || staticRegion.terrain_tags);
      }
      if (state.colorMode === "climate") {
        return getClimateColor(regionSnapshot.climate || staticRegion.climate);
      }
      if (state.colorMode === "unrest") {
        return getUnrestColor(regionSnapshot);
      }
      return colorByFaction[regionSnapshot.owner] || unclaimedColor;
    }

    function getColorModeLabel() {
      if (state.colorMode === "terrain") {
        return "Terrain";
      }
      if (state.colorMode === "climate") {
        return "Climate";
      }
      if (state.colorMode === "unrest") {
        return "Unrest";
      }
      return "Ownership";
    }

    function cycleColorMode() {
      if (state.colorMode === "ownership") {
        state.colorMode = "terrain";
      } else if (state.colorMode === "terrain") {
        state.colorMode = "climate";
      } else if (state.colorMode === "climate") {
        state.colorMode = "unrest";
      } else {
        state.colorMode = "ownership";
      }
    }
