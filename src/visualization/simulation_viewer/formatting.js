/* Plain language: Format the names and attributes shown alongside the map.
 * Technical role: Look up faction and region metadata and format doctrine, cycle and display values. */
    function formatPosture(value) {
      if (value >= 0.72) {
        return "High";
      }
      if (value >= 0.46) {
        return "Medium";
      }
      return "Low";
    }

    function getRegionDataByName(regionName) {
      return data.regions.find((region) => region.name === regionName)
        || data.atlas_regions.find((region) => region.name === regionName)
        || null;
    }

    function getFactionDataByName(factionName) {
      return data.factions.find((faction) => faction.name === factionName) || null;
    }

    function getFactionDisplayName(factionName) {
      if (!factionName) {
        return "Unclaimed";
      }
      const faction = getFactionDataByName(factionName);
      return faction ? (faction.display_name || faction.name) : factionName;
    }

    function formatSocialForm(value) {
      return String(value || "unknown")
        .replaceAll("_", " ")
        .replace(/\b\w/g, (letter) => letter.toUpperCase());
    }

    function formatDoctrineLabel(label) {
      return escapeHtml(label || "Forming");
    }

    function getCivilizationalStage(phase) {
      return CIVI_STAGES[phase] || CIVI_STAGES.pioneers;
    }

    function getCivilizationalStageShortLabel(phase) {
      return getCivilizationalStage(phase).label.replace(/^Age of\s+/, "");
    }

    function renderCycleMeter(label, value, color) {
      const bounded = Math.max(0, Math.min(1, Number(value || 0)));
      return `
        <div class="cycle-meter">
          <div class="cycle-meter-head">
            <span>${escapeHtml(label)}</span>
            <strong>${bounded.toFixed(2)}</strong>
          </div>
          <div class="cycle-meter-track">
            <div class="cycle-meter-fill" style="width:${(bounded * 100).toFixed(0)}%; background:${color};"></div>
          </div>
        </div>
      `;
    }

    function svgElement(name, attrs) {
      const element = document.createElementNS("http://www.w3.org/2000/svg", name);
      for (const [key, value] of Object.entries(attrs)) {
        element.setAttribute(key, value);
      }
      return element;
    }

    function escapeHtml(value) {
      return String(value)
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;");
    }

    function sumResourceMap(resourceMap) {
      return Object.values(resourceMap || {})
        .reduce((total, value) => total + Number(value || 0), 0);
    }

    function hexToRgba(hex, alpha) {
      const normalized = String(hex || "").replace("#", "");
      if (normalized.length !== 6) {
        return `rgba(32, 78, 74, ${alpha})`;
      }
      const red = Number.parseInt(normalized.slice(0, 2), 16);
      const green = Number.parseInt(normalized.slice(2, 4), 16);
      const blue = Number.parseInt(normalized.slice(4, 6), 16);
      return `rgba(${red}, ${green}, ${blue}, ${alpha})`;
    }
