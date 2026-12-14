/* Plain language: Generate a preview from the current settings.
 * Technical role: Use seeded JavaScript generation for map geometry, terrain and starting positions. */
    const controls = ["style","seed","factions","regions","landmasses","water","rivers","mountains","climate","richness","chokepoints","diversity","starts"];
    const colors = ["#d1495b","#edae49","#00798c","#30638e","#6a4c93","#2b9348","#ff7f51","#8d99ae","#8f5d2e","#417b5a"];
    let latestWorld = null;

    function hashString(value) {
      let h = 2166136261;
      for (let i = 0; i < value.length; i++) {
        h ^= value.charCodeAt(i);
        h = Math.imul(h, 16777619);
      }
      return h >>> 0;
    }

    function mulberry32(seed) {
      return function() {
        let t = seed += 0x6D2B79F5;
        t = Math.imul(t ^ t >>> 15, t | 1);
        t ^= t + Math.imul(t ^ t >>> 7, t | 61);
        return ((t ^ t >>> 14) >>> 0) / 4294967296;
      };
    }

    function val(id) {
      const el = document.getElementById(id);
      return el.type === "range" ? Number(el.value) : el.value;
    }

    function config() {
      return {
        style: val("style"),
        seed: val("seed") || "world",
        factions: val("factions"),
        regions: val("regions"),
        landmasses: val("landmasses"),
        water: val("water"),
        rivers: val("rivers"),
        mountains: val("mountains"),
        climate: val("climate"),
        richness: val("richness"),
        chokepoints: val("chokepoints"),
        diversity: val("diversity"),
        starts: val("starts")
      };
    }

    function distance(a, b) {
      return Math.hypot(a.x - b.x, a.y - b.y);
    }

    function addEdge(nodes, a, b, kind = "land") {
      if (a === b) return;
      const key = [a, b].sort((x, y) => x - y).join("-");
      if (nodes.edges.has(key)) return;
      nodes.edges.set(key, {a, b, kind});
      nodes.items[a].neighbors.push(b);
      nodes.items[b].neighbors.push(a);
    }

    function makeWorld(cfg) {
      const rng = mulberry32(hashString(JSON.stringify(cfg)));
      const landmasses = Math.max(1, Math.min(cfg.landmasses, Math.floor(cfg.regions / 8)));
      const sizes = Array.from({length: landmasses}, (_, i) => Math.max(4, Math.round(cfg.regions / landmasses * (0.82 + rng() * 0.36 + (i === 0 && cfg.style !== "archipelago" ? 0.28 : 0)))));
      while (sizes.reduce((a, b) => a + b, 0) > cfg.regions) sizes[sizes.indexOf(Math.max(...sizes))]--;
      while (sizes.reduce((a, b) => a + b, 0) < cfg.regions) sizes[sizes.indexOf(Math.min(...sizes))]++;
      const centers = [];
      for (let i = 0; i < landmasses; i++) {
        const angle = Math.PI * 2 * i / landmasses - Math.PI / 2;
        const radius = cfg.style === "archipelago" ? 0.29 : 0.21;
        centers.push({x: 0.5 + Math.cos(angle) * radius, y: 0.52 + Math.sin(angle) * radius * 0.78});
      }
      const nodes = {items: [], edges: new Map(), rivers: []};
      sizes.forEach((size, landmass) => {
        const center = centers[landmass];
        const scale = Math.sqrt(size / cfg.regions);
        for (let i = 0; i < size; i++) {
          const angle = Math.PI * 2 * i / size + (rng() - 0.5) * 0.35;
          const ring = Math.sqrt((i + 0.7) / size);
          const rx = (cfg.style === "archipelago" ? 0.19 : 0.35) * scale + 0.045;
          const ry = (cfg.style === "archipelago" ? 0.15 : 0.27) * scale + 0.04;
          const x = Math.min(0.95, Math.max(0.05, center.x + Math.cos(angle) * rx * ring * (0.86 + rng() * 0.32)));
          const y = Math.min(0.95, Math.max(0.05, center.y + Math.sin(angle) * ry * ring * (0.86 + rng() * 0.32)));
          nodes.items.push({id: nodes.items.length, name: `W${nodes.items.length + 1}`, x, y, landmass, neighbors: [], tags: [], climate: "Cfb", resources: 2, owner: null});
        }
      });
      for (let landmass = 0; landmass < landmasses; landmass++) {
        const local = nodes.items.filter(n => n.landmass === landmass);
        for (const node of local) {
          const nearest = local.filter(n => n !== node).sort((a, b) => distance(node, a) - distance(node, b));
          nearest.slice(0, 2 + Math.round((1 - cfg.chokepoints) * 2)).forEach(n => addEdge(nodes, node.id, n.id));
        }
      }
      if (landmasses > 1) {
        for (let landmass = 0; landmass < landmasses; landmass++) {
          const next = (landmass + 1) % landmasses;
          const a = nodes.items.filter(n => n.landmass === landmass);
          const b = nodes.items.filter(n => n.landmass === next);
          let best = [a[0], b[0], Infinity];
          for (const first of a) for (const second of b) {
            const d = distance(first, second);
            if (d < best[2]) best = [first, second, d];
          }
          addEdge(nodes, best[0].id, best[1].id, "sea");
        }
      }
      const spines = Array.from({length: cfg.mountains}, () => {
        const angle = rng() * Math.PI * 2;
        const cx = 0.25 + rng() * 0.5;
        const cy = 0.25 + rng() * 0.5;
        const len = 0.25 + rng() * 0.5;
        return {x1: cx - Math.cos(angle) * len / 2, y1: cy - Math.sin(angle) * len / 2, x2: cx + Math.cos(angle) * len / 2, y2: cy + Math.sin(angle) * len / 2};
      });
      const elevation = (n) => {
        let best = 1;
        for (const s of spines) best = Math.min(best, pointLineDistance(n, s));
        return Math.max(0, 1 - best / 0.18);
      };
      const riverSources = [...nodes.items].sort((a, b) => elevation(b) - elevation(a)).slice(0, cfg.rivers);
      for (const source of riverSources) {
        const path = [source];
        let current = source;
        for (let i = 0; i < 9; i++) {
          const candidates = current.neighbors.map(id => nodes.items[id]).filter(n => !path.includes(n));
          if (!candidates.length) break;
          candidates.sort((a, b) => elevation(a) - elevation(b));
          current = candidates[0];
          path.push(current);
          if (current.x < 0.1 || current.y < 0.1 || current.x > 0.9 || current.y > 0.9) break;
        }
        if (path.length > 2) nodes.rivers.push(path.map(n => n.id));
      }
      const riverSet = new Set(nodes.rivers.flat());
      for (const n of nodes.items) {
        const coastal = n.x < 0.08 + cfg.water * 0.08 || n.y < 0.08 + cfg.water * 0.08 || n.x > 0.92 - cfg.water * 0.08 || n.y > 0.92 - cfg.water * 0.08 || cfg.style === "archipelago";
        const elev = elevation(n);
        const tags = [];
        if (coastal && rng() < 0.45 + cfg.water * 0.45) tags.push("coast");
        if (riverSet.has(n.id)) tags.push("riverland");
        if (elev > 0.75) tags.push("highland"); else if (elev > 0.5) tags.push("hills");
        const moist = (riverSet.has(n.id) ? 0.35 : 0) + (coastal ? 0.22 : 0) + rng() * cfg.diversity;
        if (moist > 0.78 && elev < 0.45) tags.push("marsh");
        else if (moist > 0.48 && elev < 0.68) tags.push("forest");
        else if (moist < 0.24) tags.push("steppe");
        else tags.push("plains");
        n.tags = [...new Set(tags)];
        n.resources = Math.max(1, Math.min(5, Math.round((2 + (n.tags.includes("riverland") ? 1 : 0) + (n.tags.includes("coast") ? 0.4 : 0) + (n.tags.includes("hills") ? 0.3 : 0)) * cfg.richness + rng() - 0.5)));
        n.climate = chooseClimate(n, cfg);
      }
      const starts = [];
      for (let i = 0; i < cfg.factions; i++) {
        const available = nodes.items.filter(n => !starts.includes(n));
        available.sort((a, b) => startScore(b, starts, cfg.starts) - startScore(a, starts, cfg.starts));
        const pick = available[0];
        pick.owner = i + 1;
        pick.resources = Math.max(3, pick.resources);
        starts.push(pick);
      }
      return nodes;
    }

    function chooseClimate(n, cfg) {
      const latitude = Math.abs(n.y - 0.5) * 2;
      if (cfg.climate !== "varied") {
        if (cfg.climate === "temperate") return n.tags.includes("coast") ? "Cfb" : "Cfa";
        if (cfg.climate === "arid") return n.tags.includes("riverland") || n.tags.includes("steppe") ? "BSk" : "BWh";
        if (cfg.climate === "steppe") return latitude < 0.42 ? "BSh" : "BSk";
        if (cfg.climate === "cold") return n.tags.includes("highland") || latitude > 0.72 ? "Dfc" : "Dfb";
        if (cfg.climate === "tropical") return n.tags.includes("forest") || n.tags.includes("marsh") ? "Af" : "Aw";
        if (cfg.climate === "mediterranean") return latitude < 0.52 ? "Csa" : "Csb";
        if (cfg.climate === "continental") return latitude < 0.58 ? "Dfa" : "Dfb";
        if (cfg.climate === "polar") return n.tags.includes("highland") ? "EF" : "ET";
        return cfg.climate;
      }
      if (latitude < 0.22 && (n.tags.includes("marsh") || n.tags.includes("forest"))) return "Af";
      if (n.tags.includes("steppe")) return latitude < 0.42 ? "BSh" : "BSk";
      if (n.tags.includes("highland") && latitude > 0.35) return "Dfc";
      if (latitude > 0.78) return "Dfc";
      if (n.tags.includes("coast")) return n.x < 0.45 && latitude > 0.28 ? "Csb" : "Cfb";
      return latitude > 0.48 ? "Dfb" : "Cfa";
    }

    function pointLineDistance(p, s) {
      const dx = s.x2 - s.x1, dy = s.y2 - s.y1;
      const t = Math.max(0, Math.min(1, ((p.x - s.x1) * dx + (p.y - s.y1) * dy) / (dx * dx + dy * dy || 1)));
      return Math.hypot(p.x - (s.x1 + t * dx), p.y - (s.y1 + t * dy));
    }

    function startScore(n, starts, strategy) {
      let score = n.resources + n.neighbors.length * 0.2 + (n.tags.includes("riverland") ? 0.8 : 0);
      if (strategy === "coastal" && n.tags.includes("coast")) score += 2;
      if (strategy === "heartland" && !n.tags.includes("coast")) score += 1.3;
      if (strategy === "frontier" && n.neighbors.length <= 3) score += 1.3;
      if (starts.length) score += Math.min(...starts.map(s => distance(n, s))) * 12;
      return score;
    }

    function terrainColor(tags) {
      if (tags.includes("riverland")) return "#8ec9a6";
      if (tags.includes("marsh")) return "#80a887";
      if (tags.includes("highland")) return "#9b9b94";
      if (tags.includes("hills")) return "#b69c71";
      if (tags.includes("steppe")) return "#d6c270";
      if (tags.includes("forest")) return "#6aa06f";
      if (tags.includes("coast")) return "#d8c98e";
      return "#c8d37b";
    }
