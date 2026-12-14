/* Plain language: Keep the reader in place across reloads.
 * Technical role: Store scroll position in sessionStorage and restore it on load. */
    const scrollKey = "clashvergence-live-lore-scroll";
    window.addEventListener("load", () => {
      const saved = sessionStorage.getItem(scrollKey);
      if (saved !== null) {
        requestAnimationFrame(() => window.scrollTo(0, Number(saved) || 0));
      }
    });
    setInterval(() => {
      sessionStorage.setItem(scrollKey, String(window.scrollY));
    }, 250);
