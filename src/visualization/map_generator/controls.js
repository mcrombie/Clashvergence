/* Plain language: Update the preview and export controls.
 * Technical role: Read form values, draw the preview, and handle command copying and JSON downloads. */
    function render() {
      const cfg = config();
      for (const id of controls) {
        const valueEl = document.getElementById(`${id}-value`);
        if (valueEl) valueEl.textContent = document.getElementById(id).value;
      }
      latestWorld = makeWorld(cfg);
      const width = 1000, height = 720;
      const lines = [`<svg viewBox="0 0 ${width} ${height}" role="img" aria-label="Generated map preview">`];
      lines.push(`<rect width="${width}" height="${height}" fill="#d7ecf2"></rect>`);
      for (const edge of latestWorld.edges.values()) {
        const a = latestWorld.items[edge.a], b = latestWorld.items[edge.b];
        lines.push(`<line class="${edge.kind === "sea" ? "sea" : "edge"}" x1="${a.x * width}" y1="${a.y * height}" x2="${b.x * width}" y2="${b.y * height}"></line>`);
      }
      for (const path of latestWorld.rivers) {
        const points = path.map(id => `${latestWorld.items[id].x * width},${latestWorld.items[id].y * height}`).join(" ");
        lines.push(`<polyline class="river" points="${points}" fill="none"></polyline>`);
      }
      for (const n of latestWorld.items) {
        lines.push(`<circle class="region ${n.owner ? "start" : ""}" cx="${n.x * width}" cy="${n.y * height}" r="${n.owner ? 12 : 9}" fill="${n.owner ? colors[n.owner - 1] : terrainColor(n.tags)}"><title>${n.name}: ${n.tags.join(", ")} / ${n.climate} / R${n.resources}</title></circle>`);
        if (n.owner) lines.push(`<text class="label" x="${n.x * width}" y="${n.y * height - 16}" text-anchor="middle">F${n.owner}</text>`);
      }
      lines.push(`</svg>`);
      document.getElementById("preview").innerHTML = lines.join("");
      document.getElementById("title").textContent = `${cfg.style[0].toUpperCase() + cfg.style.slice(1)} World`;
      document.getElementById("subtitle").textContent = `${cfg.regions} regions, ${cfg.landmasses} landmass(es), ${cfg.factions} factions, seed ${cfg.seed}`;
      const command = `python main.py --map generated_world --num-factions ${cfg.factions} --turns 20 --map-style ${cfg.style} --map-seed "${cfg.seed}" --map-regions ${cfg.regions} --map-landmasses ${cfg.landmasses} --map-water ${cfg.water} --map-rivers ${cfg.rivers} --map-mountains ${cfg.mountains} --map-climate ${cfg.climate} --map-richness ${cfg.richness} --map-chokepoints ${cfg.chokepoints} --map-diversity ${cfg.diversity} --map-starts ${cfg.starts}`;
      document.getElementById("command").textContent = command;
      const coast = latestWorld.items.filter(n => n.tags.includes("coast")).length;
      const high = latestWorld.items.filter(n => n.tags.includes("highland") || n.tags.includes("hills")).length;
      const rivers = latestWorld.rivers.length;
      const avgDegree = latestWorld.items.reduce((sum, n) => sum + n.neighbors.length, 0) / latestWorld.items.length;
      document.getElementById("stats").innerHTML = [
        ["Coast", coast],
        ["Uplands", high],
        ["Rivers", rivers],
        ["Avg Degree", avgDegree.toFixed(1)]
      ].map(([label, value]) => `<div class="stat"><strong>${value}</strong><span>${label}</span></div>`).join("");
    }

    for (const id of controls) document.getElementById(id).addEventListener("input", render);
    document.getElementById("reroll").addEventListener("click", () => {
      document.getElementById("seed").value = `world-${Math.random().toString(36).slice(2, 8)}`;
      render();
    });
    document.getElementById("copy").addEventListener("click", async () => {
      await navigator.clipboard.writeText(document.getElementById("command").textContent);
    });
    document.getElementById("export").addEventListener("click", () => {
      const payload = JSON.stringify({config: config(), preview: latestWorld}, null, 2);
      const blob = new Blob([payload], {type: "application/json"});
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "generated-map-preview.json";
      link.click();
      URL.revokeObjectURL(url);
    });
    render();
