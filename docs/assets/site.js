(() => {
  const panels = [...document.querySelectorAll("[data-panel]")];
  const links = [...document.querySelectorAll(".nav a[data-nav]")];
  const toggle = document.querySelector(".menu-toggle");
  const titleMap = {
    overview: "Overview · Evalastra",
    why: "Why Evalastra · Evalastra",
    architecture: "Architecture · Evalastra",
    floorplan: "Floorplan · Evalastra",
  };

  function show(id, { push = true } = {}) {
    const target = id && document.querySelector(`[data-panel="${id}"]`) ? id : "overview";
    panels.forEach((panel) => {
      panel.classList.toggle("active", panel.dataset.panel === target);
    });
    links.forEach((link) => {
      link.classList.toggle("active", link.dataset.nav === target);
    });
    document.title = titleMap[target] || "Evalastra";
    document.body.classList.remove("nav-open");
    if (push) {
      const url = new URL(window.location.href);
      url.hash = target;
      history.replaceState(null, "", url);
    }
    window.scrollTo({ top: 0, behavior: "smooth" });
    if (window.mermaid && target === "architecture") {
      window.mermaid.run({ querySelector: ".panel.active .mermaid" }).catch(() => {});
    }
  }

  links.forEach((link) => {
    link.addEventListener("click", (event) => {
      event.preventDefault();
      show(link.dataset.nav);
    });
  });

  toggle?.addEventListener("click", () => {
    document.body.classList.toggle("nav-open");
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") document.body.classList.remove("nav-open");
  });

  const initial = (location.hash || "#overview").replace(/^#/, "");
  show(initial, { push: false });
})();
