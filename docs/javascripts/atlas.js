(() => {
  const root = new URL("../", document.currentScript.src);
  const search = document.querySelector(".md-search__input");
  document.querySelector(".rua-search")?.addEventListener("click", () => {
    const toggle = document.getElementById("__search");
    if (!toggle.checked) toggle.click();
    search.focus();
  });

  // 插件提供的图谱入口只有鼠标事件，补上键盘操作。
  const trigger = document.getElementById("graph_button");
  if (trigger) {
    trigger.title = "Open full graph";
    trigger.setAttribute("aria-label", trigger.title);
    trigger.setAttribute("role", "button");
    trigger.tabIndex = 0;
    trigger.addEventListener("keydown", event => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        trigger.click();
      }
    });
    trigger.addEventListener("click", () => document.getElementById("graph_search")?.focus());
    document.addEventListener("keydown", event => {
      const modal = document.getElementById("modal_background");
      if (modal && event.key === "Escape") {
        modal.click();
        trigger.focus();
      }
    });
  }

  // 保留服务端生成的标题和文章，无脚本时三个分组均可阅读。
  const reading = document.querySelector(".rua-reading");
  if (reading) {
    const bar = document.createElement("div");
    bar.className = "rua-switch";
    bar.setAttribute("role", "group");
    bar.setAttribute("aria-label", "Reading lists");
    const headings = [...reading.querySelectorAll("h2")];
    const buttons = headings.map(heading => {
      const button = document.createElement("button");
      button.textContent = heading.firstChild.textContent;
      button.type = "button";
      button.setAttribute("aria-controls", heading.id + "-entries");
      heading.nextElementSibling.id = heading.id + "-entries";
      heading.hidden = true;
      bar.append(button);
      return button;
    });
    function select(index) {
      buttons.forEach((button, i) => {
        button.setAttribute("aria-pressed", i === index);
        headings[i].nextElementSibling.hidden = i !== index;
      });
    }
    buttons.forEach((button, i) => button.addEventListener("click", () => select(i)));
    function showAnchor() {
      const target = document.getElementById(location.hash.slice(1));
      const index = headings.findIndex(h => h === target || h.nextElementSibling.contains(target));
      if (index >= 0) {
        select(index);
        (target.hidden ? bar : target).scrollIntoView();
      }
    }
    reading.prepend(bar);
    select(0);
    showAnchor();
    window.addEventListener("hashchange", showAnchor);
  }

  const map = document.querySelector(".rua-map");
  if (!map) return;

  // 用主题作为位置锚点，稳定每次访问的布局。连线全部取自插件生成的无向图。
  const topics = [
    ["foundation-models", 0.22, 0.36, "#4277d8"],
    ["agent-harness", 0.62, 0.20, "#198c8a"],
    ["evaluation", 0.81, 0.59, "#d18943"],
    ["agentic-robotics", 0.36, 0.81, "#9c5bb6"],
    ["robot-use-agents", 0.50, 0.48, "#564ed0"],
  ];

  function layout({ nodes, links }) {
    const neighbours = new Map(nodes.map(n => [n.id, new Set()]));
    for (const { source, target } of links) {
      neighbours.get(source).add(target);
      neighbours.get(target).add(source);
    }
    const anchors = topics.map(([slug, x, y, color]) => ({
      id: nodes.find(n => n.value.endsWith('/topic--' + slug + '/'))?.id,
      x, y, color, members: [],
    }));
    const groups = new Map();
    for (const node of nodes) {
      const hub = anchors.find(a => a.id === node.id);
      const group = hub || anchors.find(a => neighbours.get(node.id).has(a.id));
      if (group) groups.set(node.id, group);
    }
    for (const node of nodes) {
      let group = groups.get(node.id);
      if (!group) {
        const scores = anchors.map(a =>
          [...neighbours.get(node.id)].filter(id => groups.get(id) === a).length);
        group = anchors[scores.indexOf(Math.max(...scores))];
      }
      if (group.id !== node.id) group.members.push(node);
      Object.assign(node, { x: group.x, y: group.y, hub: group.id === node.id, color: group.color });
    }
    // 黄金角错开相邻节点，按组大小调整半径。
    for (const { members } of anchors) {
      members.forEach((node, i) => {
        const angle = i * 2.39996 + Math.sin(i) * 0.26;
        const radius = Math.sqrt((i + 4) / (members.length + 3)) * (1 + 0.17 * Math.cos(i * 1.7));
        node.x += Math.cos(angle) * radius * 0.19;
        node.y += Math.sin(angle) * radius * 0.22;
      });
    }
    const colors = new Map(nodes.map(node => [node.id, node.color]));
    for (const edge of links) {
      const local = colors.get(edge.source) === colors.get(edge.target);
      edge.lineStyle = {
        color: colors.get(edge.target), opacity: local ? 0.28 : 0.085,
        width: local ? 1 : 0.75, curveness: local ? 0.075 : 0.14,
      };
    }
    return { nodes, links };
  }

  function draw(graph) {
    const chart = echarts.init(map, null, { renderer: "svg" });
    const figure = map.parentElement;
    const filter = document.querySelector("#rua-filter");
    const status = document.querySelector("#rua-match");
    const tools = document.getElementById("rua-map-controls").content.cloneNode(true);
    figure.append(tools);
    function render() {
      const term = filter?.value.trim().toLowerCase() || "";
      const matches = graph.nodes.filter(node => node.name.toLowerCase().includes(term));
      const ids = new Set(matches.map(n => n.id));
      const narrow = map.clientWidth < 460;
      const style = getComputedStyle(document.body);
      const background = style.getPropertyValue("--rua-surface").trim();
      const ink = style.getPropertyValue("--rua-ink").trim();
      // 图坐标和容器保持相同比例，避免非正方形视窗把圆点拉伸。
      const xs = matches.map(node => node.x);
      const ys = matches.map(node => node.y);
      const horizontal = narrow ? 0.78 : 0.84;
      const scaleX = map.clientWidth * horizontal / (Math.max(...xs) - Math.min(...xs) || 1);
      const scaleY = map.clientHeight * 0.83 / (Math.max(...ys) - Math.min(...ys) || 1);
      const nodes = matches.map(node => ({
        ...node, x: node.x * scaleX, y: node.y * scaleY,
        symbolSize: node.hub ? (narrow ? 14 : 20) : Math.max(4, (node.symbolSize - 4) * (narrow ? 0.51 : 0.67)),
        itemStyle: {
          color: node.color, opacity: node.hub ? 1 : 0.82,
          borderColor: node.hub ? node.color + "27" : background,
          borderWidth: node.hub ? 6 : 0.7,
        },
        label: {
          show: node.hub || matches.length <= 10,
          position: node.y < 0.4 ? "top" : "bottom",
          color: ink, fontWeight: 550, fontSize: narrow ? 11 : 12,
          backgroundColor: background, padding: [2, 4], borderRadius: 3,
          formatter: p => {
            if (!narrow || !p.data.hub) return p.name;
            return p.name.replace(" & ", " &\n").replace("Foundation ", "Foundation\n");
          },
          width: node.hub ? undefined : (narrow ? 106 : 164), overflow: "truncate",
        },
      }));
      const links = graph.links.filter(l => ids.has(l.source) && ids.has(l.target));
      if (status) status.textContent = nodes.length ? nodes.length + " / " + graph.nodes.length : "No matches";
      chart.setOption({
        animation: false,
        tooltip: {
          renderMode: "richText", confine: true, hideDelay: 0,
          formatter: p => p.dataType === "node" ? p.name.match(/.{1,38}(?:\s|$)|.{1,38}/gu).join("\n") : "",
        },
        series: [{
          type: "graph", layout: "none", roam: filter ? true : "move",
          left: narrow ? "11%" : "8%", right: narrow ? "11%" : "8%",
          top: "7%", bottom: "10%", scaleLimit: { min: 0.7, max: 5 },
          data: nodes, links, labelLayout: { hideOverlap: true },
          emphasis: { focus: "adjacency", scale: 1.45, lineStyle: { opacity: 0.85, width: 1.6 } },
          blur: { itemStyle: { opacity: 0.18 }, lineStyle: { opacity: 0.02 } },
        }],
      }, true);
    }
    chart.on("click", { dataType: "node" }, ({ value }) => {
      const path = value.match(/\/(entries|tags|sources)\/[^/]+\/$/);
      if (path) location.assign(new URL(path[0].slice(1), root));
    });
    figure.querySelectorAll("[data-view]").forEach(button => {
      button.addEventListener("click", () => {
        const view = button.dataset.view;
        if (view === "reset") return render();
        chart.dispatchAction({
          type: "graphRoam", seriesIndex: 0, zoom: view === "in" ? 1.3 : 1 / 1.3,
          originX: chart.getWidth() / 2, originY: chart.getHeight() / 2,
        });
      });
    });
    filter?.addEventListener("input", render);
    new MutationObserver(render).observe(document.body, { attributeFilter: ["data-md-color-scheme"] });
    new ResizeObserver(() => { chart.resize(); render(); }).observe(map);
    render();
  }

  fetch(new URL("assets/javascripts/graph.json", root))
    .then(response => response.json())
    .then(layout)
    .then(draw)
    .catch(() => {
      map.textContent = "The graph could not load. Browse the library or try again.";
    });
})();
