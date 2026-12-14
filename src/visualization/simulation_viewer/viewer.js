/* Plain language: Remember the selected turn and visible panels.
 * Technical role: Bind DOM controls, map geometry, palette lookups and the initial playback state. */
    const state = {
      currentTurn: 0,
      playing: false,
      timer: null,
      mapView: data.atlas_regions.length ? "atlas" : "graph",
      atlasLabelMode: "regions",
      showTerrainOverlay: false,
      colorMode: "ownership",
      mapDataMode: "taxable",
      tradeOverlayMode: "off",
      playbackTab: "map",
      focusRegionName: null,
      focusFactionName: null,
    };

    const slider = document.getElementById("turn-slider");
    const readout = document.getElementById("turn-readout");
    const playToggle = document.getElementById("play-toggle");
    const prevButton = document.getElementById("prev-turn");
    const nextButton = document.getElementById("next-turn");
    const playbackTabs = document.getElementById("playback-tabs");
    const mapPlaybackPanel = document.getElementById("map-playback-panel");
    const regionPlaybackPanel = document.getElementById("region-playback-panel");
    const factionPlaybackPanel = document.getElementById("faction-playback-panel");
    const doctrineTimelinePanel = document.getElementById("doctrine-timeline");
    const doctrinePanel = document.getElementById("doctrine-panel");
    const viewToggle = document.getElementById("view-toggle");
    const terrainToggle = document.getElementById("terrain-toggle");
    const atlasBackgroundLayer = document.getElementById("atlas-background-layer");
    const atlasLayer = document.getElementById("atlas-layer");
    const atlasTradeLayer = document.getElementById("atlas-trade-layer");
    const atlasSymbolLayer = document.getElementById("atlas-symbol-layer");
    const atlasLabelLayer = document.getElementById("atlas-label-layer");
    const atlasPolityLabelLayer = document.getElementById("atlas-polity-label-layer");
    const atlasTerrainLayer = document.getElementById("atlas-terrain-layer");
    const graphLayer = document.getElementById("graph-layer");
    const regionLayer = document.getElementById("region-layer");
    const edgeLayer = document.getElementById("edge-layer");
    const tradeLayer = document.getElementById("trade-layer");
    const labelLayer = document.getElementById("label-layer");
    const terrainLayer = document.getElementById("terrain-layer");
    const legend = document.getElementById("legend");
    const terrainLegend = document.getElementById("terrain-legend");
    const standings = document.getElementById("standings");
    const turnContext = document.getElementById("turn-context");
    const turnEvents = document.getElementById("turn-events");
    const selectedRegionView = document.getElementById("selected-region-view");
    const selectedFactionView = document.getElementById("selected-faction-view");
    const runSummaryPanel = document.getElementById("run-summary-panel");
    const runSummary = document.getElementById("run-summary");

    const colorByFaction = Object.fromEntries(data.factions.map((faction) => [faction.name, faction.color]));
    const staticRegionByName = Object.fromEntries(data.regions.map((region) => [region.name, region]));
    const atlasRegionByName = Object.fromEntries(data.atlas_regions.map((region) => [region.name, region]));
    const resourceMapAbbreviations = {
      grain: "Gr",
      livestock: "Lv",
      wild_food: "Fd",
      timber: "Tm",
      horses: "Hs",
      copper: "Cu",
      iron: "Fe",
      gold: "Au",
      stone: "St",
      salt: "Sa",
      textiles: "Tx",
    };
    const resourceMapColors = {
      grain: "#3d7a48",
      livestock: "#7a6a3d",
      wild_food: "#6d7e4a",
      timber: "#5d6b36",
      horses: "#8b6a4f",
      copper: "#b3672b",
      iron: "#7f8f96",
      gold: "#c7962b",
      stone: "#6b7280",
      salt: "#4d8aa8",
      textiles: "#a3537d",
    };
    const CIVI_STAGES = {
      pioneers: {
        label: "Age of Pioneers",
        color: "#c0392b",
        summary: "A fierce, desperate people burst from obscurity on martial and spiritual energy."
      },
      conquests: {
        label: "Age of Conquests",
        color: "#e67e22",
        summary: "Military success becomes systematic; expansion and dominion define the generation."
      },
      commerce: {
        label: "Age of Commerce",
        color: "#d4ac0d",
        summary: "Conquest yields to trade; wealth grows and merchants displace warriors in prestige."
      },
      affluence: {
        label: "Age of Affluence",
        color: "#27ae60",
        summary: "Accumulated wealth fosters luxury, grandeur, and the arts while softening martial spirit."
      },
      intellect: {
        label: "Age of Intellect",
        color: "#2980b9",
        summary: "Surplus and stability breed scholars and critics who question faith and order."
      },
      decadence: {
        label: "Age of Decadence",
        color: "#8e44ad",
        summary: "Cynicism and pleasure-seeking replace civic virtue; the state buys loyalty it can no longer inspire."
      },
      decline: {
        label: "Age of Decline",
        color: "#7f8c8d",
        summary: "Vital energy is exhausted; the realm fractures under its own weight or endures long enough to revive."
      },
    };
    const developmentMapEntries = [
      ["granary_level", "Gy"],
      ["storehouse_level", "Sh"],
      ["market_level", "Mk"],
      ["road_level", "Rd"],
      ["irrigation_level", "Ir"],
      ["pasture_level", "Ps"],
      ["logging_camp_level", "Lg"],
      ["copper_mine_level", "Mn"],
      ["iron_mine_level", "Fe"],
      ["gold_mine_level", "Au"],
      ["stone_quarry_level", "Qr"],
      ["infrastructure_level", "If"],
    ];
    const terrainBaseColors = {
      coast: "#5a88c7",
      riverland: "#43b38f",
      highland: "#8b6a4f",
      hills: "#c49a63",
      marsh: "#6d7e4a",
      forest: "#3d7a48",
      steppe: "#d4bf63",
      plains: "#b8d879",
    };
    const climateColors = {
      Af: "#2f7d4f",
      Am: "#3f9460",
      Aw: "#66ad68",
      BWh: "#d7a54d",
      BWk: "#c4a15d",
      BSh: "#d6c55f",
      BSk: "#c7bc70",
      Csa: "#b9c765",
      Csb: "#a9c978",
      Csc: "#9ec48d",
      Cwa: "#72b86f",
      Cwb: "#76b78e",
      Cwc: "#7fb6a5",
      Cfa: "#68b47a",
      Cfb: "#5b90cc",
      Cfc: "#7daed0",
      Dsa: "#b8a26b",
      Dsb: "#a9a978",
      Dsc: "#9aa98e",
      Dsd: "#8c9aa4",
      Dwa: "#8fb66b",
      Dwb: "#82ad80",
      Dwc: "#7da7a1",
      Dwd: "#8193b8",
      Dfa: "#91b45f",
      Dfb: "#9dc3d9",
      Dfc: "#8db7d4",
      Dfd: "#7f9fc4",
      ET: "#b7cbd2",
      EF: "#d7e3ea",
      temperate: "#5b90cc",
      oceanic: "#5b90cc",
      cold: "#9dc3d9",
      arid: "#d7a54d",
      steppe: "#c7bc70",
      tropical: "#66ad68",
    };
    const unrestColors = {
      calm: "#9fb4a5",
      watch: "#d8c46a",
      disturbance: "#d88b4a",
      crisis: "#b24c37",
      secession: "#6e2a4a",
    };
    const doctrineLineColors = {
      expansion_posture: "#2d6a4f",
      war_posture: "#b24c37",
      development_posture: "#3c78a8",
      insularity: "#7b5ea7",
    };
