(() => {
  const root = new URL("../", document.currentScript.src);
  const search = document.querySelector(".md-search__input");
  document.querySelector(".rua-search")?.addEventListener("click", () => {
    const toggle = document.getElementById("__search");
    if (!toggle.checked) toggle.click();
    search.focus();
  });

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

  // 独立图谱、首页预览与文章侧栏共用一份数据和渲染代码。
  const explorer = document.querySelector(".rua-explorer");
  const sidebar = document.querySelector(".md-sidebar--secondary:not([hidden]) .md-sidebar__inner");
  let map = document.querySelector(".rua-map");
  const compact = !map && sidebar && typeof echarts !== "undefined";
  if (compact) {
    map = document.createElement("div");
    map.className = "rua-nearby";
    sidebar.append(map);
  }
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
    return { nodes, links, neighbours };
  }

  function pagePath(node) {
    return node.value.match(/(?:^|\/)((?:entries|tags|sources)\/[^/]+)\/?$/)?.[1];
  }

  function draw({ nodes, links, neighbours }) {
    const chart = echarts.init(map, null, { renderer: "svg" });
    const byId = new Map(nodes.map(node => [node.id, node]));
    const filter = document.querySelector("#rua-filter");
    const status = document.querySelector("#rua-match");
    const results = document.querySelector("#rua-results");
    const back = document.querySelector("#rua-back");
    const selection = document.querySelector(".rua-selection");
    const open = document.querySelector("#rua-open");
    const stats = document.querySelector("#rua-stats");
    const degree = node => neighbours.get(node.id).size;
    const pageUrl = node => new URL(pagePath(node) + "/", root);
    const current = new URL(location.href);
    let focus = compact ? nodes.find(n => pageUrl(n).pathname === current.pathname)
      : explorer && nodes.find(n => pagePath(n) === current.searchParams.get("node"));
    if (compact && !focus) {
      chart.dispose();
      map.remove();
      return;
    }
    if (compact) {
      const link = document.createElement("a");
      const url = new URL("graph/", root);
      url.searchParams.set("node", pagePath(focus));
      link.href = url;
      link.textContent = "Explore connections";
      link.className = "rua-nearby-link";
      sidebar.append(link);
    } else {
      const tools = document.getElementById("rua-map-controls").content.cloneNode(true);
      (explorer?.querySelector(".rua-plot-bar") || map.parentElement).append(tools);
    }

    // 选中节点后仅展示直接相连的边，避免无关连接掩盖阅读路径。
    function render() {
      const term = filter?.value.trim().toLowerCase() || "";
      const matches = nodes.filter(node =>
        (!focus || neighbours.get(focus.id).has(node.id)) &&
        node.name.toLowerCase().includes(term)
      );
      const visible = focus ? [focus, ...matches] : matches;
      const ids = new Set(visible.map(n => n.id));
      const edges = links.filter(({ source, target }) =>
        ids.has(source) && ids.has(target) &&
        (!focus || source === focus.id || target === focus.id)
      );
      if (explorer) {
        stats.textContent = visible.length + (visible.length === 1 ? " node" : " nodes") +
          " · " + edges.length + (edges.length === 1 ? " connection" : " connections");
        selection.hidden = !focus;
        if (focus) {
          document.querySelector("#rua-title").textContent = focus.name;
          open.href = pageUrl(focus);
          open.textContent = "Open " + (focus.value.includes("/tags/") ? "topic" :
            focus.value.includes("/sources/") ? "source" : "entry") + " ↗";
        }
        filter.placeholder = focus ? "Filter connections" : "Find a paper, topic or source";
        status.textContent = matches.length ? (term ? "Matches" : focus ? "Connections" : "All nodes") +
          " · " + matches.length : "No matches. Try another title.";
        const list = document.createDocumentFragment();
        const ranked = [...matches].sort((a, b) =>
          Number(b.name.toLowerCase() === term) - Number(a.name.toLowerCase() === term) ||
          degree(b) - degree(a) || a.name.localeCompare(b.name)
        );
        for (const node of ranked) {
          const item = document.createElement("button");
          item.type = "button";
          item.dataset.node = node.id;
          item.style.setProperty("--node-color", node.color);
          const title = document.createElement("span");
          title.textContent = node.name;
          const count = document.createElement("span");
          count.textContent = degree(node);
          count.title = "Direct connections";
          item.append(title, count);
          list.append(item);
        }
        results.replaceChildren(list);
        results.scrollTop = 0;
      }

      const width = chart.getWidth();
      const height = chart.getHeight();
      const narrow = width < 460;
      const style = getComputedStyle(document.body);
      const background = style.getPropertyValue("--rua-surface").trim();
      const ink = style.getPropertyValue("--rua-ink").trim();
      // 小结果集和邻域使用同心圆，大图保持主题分组。坐标以像素计，避免节点被拉伸。
      const radial = focus || visible.length <= 12;
      const positions = visible.map((node, index) => {
        if (!radial) return [node.x, node.y];
        if (visible.length === 2) return index ? [1, 1] : [-1, -1];
        if (node === focus || visible.length === 1) return [0, 0];
        const i = focus ? index - 1 : index;
        const angle = matches.length > 16 ? i * 2.39996 : 2 * Math.PI * i / matches.length + Math.PI / 8;
        const radius = matches.length > 16 ? Math.sqrt((i + 5) / (matches.length + 4)) : 1;
        return [Math.cos(angle) * radius, Math.sin(angle) * radius];
      });
      // ECharts 会把数据边界拉满绘图区。单点使用正方形，双点留出可见的两轴间距。
      const plotWidth = Math.max(1, width - (compact ? 32 : narrow ? 108 : 190));
      const plotHeight = Math.max(1, height - (compact ? 32 : 82));
      const side = Math.min(plotWidth, plotHeight);
      const size = visible.length === 1 ? [side, side] : visible.length === 2
        ? [plotWidth * 0.7, plotHeight * 0.45] : [plotWidth, plotHeight];
      const scales = size.map((length, axis) => {
        const values = positions.map(point => point[axis]);
        return values.length > 1 ? length / (Math.max(...values) - Math.min(...values)) : 1;
      });
      const data = visible.map((node, index) => {
        const [x, y] = positions[index];
        const selected = node === focus;
        const major = selected || (!radial && node.hub);
        const showLabel = !compact && (major || visible.length <= (narrow ? 5 : 10) ||
          (term && index < (narrow ? 3 : 5)));
        return {
          ...node,
          x: x * scales[0],
          y: y * scales[1],
          symbolSize: major ? (narrow ? 15 : 21) : radial ? (compact ? 6 : 12) :
            Math.max(narrow ? 5 : 7, (node.symbolSize - 4) * (narrow ? 0.51 : 0.67)),
          itemStyle: {
            color: node.color, opacity: major ? 1 : 0.86,
            borderColor: major ? node.color + "30" : background,
            borderWidth: major ? 5 : 0.8,
          },
          label: {
            show: showLabel,
            position: y < (radial ? 0 : 0.4) ? "top" : "bottom",
            color: ink, fontWeight: 550, fontSize: narrow ? 11 : 13,
            backgroundColor: background, padding: [2, 3], borderRadius: 3,
            formatter: p => narrow && p.data.hub
              ? p.name.replace(" & ", " &\n").replace("Foundation ", "Foundation\n") : p.name,
            width: node.hub ? undefined : (narrow ? 94 : 174), overflow: "truncate",
          },
        };
      });
      chart.setOption({
        animation: false,
        tooltip: {
          renderMode: "richText", confine: true, hideDelay: 0,
          formatter: p => p.dataType === "node"
            ? p.name.match(narrow ? /.{1,22}(?:\s|$)|.{1,22}/gu : /.{1,38}(?:\s|$)|.{1,38}/gu).join("\n") : "",
        },
        series: [{
          type: "graph", layout: "none", roam: explorer ? true : "move",
          left: "center", top: "middle", width: size[0], height: size[1],
          scaleLimit: { min: 0.7, max: 5 },
          data, links: focus ? edges.map(({ source, target }) => ({ source, target })) : edges,
          lineStyle: { color: focus?.color, opacity: 0.45, width: 1.25 },
          labelLayout: { hideOverlap: true },
          emphasis: { focus: "adjacency", scale: 1.45, lineStyle: { opacity: 0.9, width: 1.8 } },
          blur: { itemStyle: { opacity: 0.25 }, lineStyle: { opacity: 0.02 } },
        }],
      }, true);
    }

    function select(node) {
      focus = node;
      filter.value = "";
      if (node) current.searchParams.set("node", pagePath(node));
      else current.searchParams.delete("node");
      history.replaceState(history.state, "", current);
      render();
      // 返回全图时避免在手机上弹出软键盘。
      if (node) open.focus({ preventScroll: true });
      else results.querySelector("button")?.focus({ preventScroll: true });
      if (window.innerWidth <= 760) explorer.scrollIntoView({ block: "start" });
    }
    chart.on("click", { dataType: "node" }, ({ data }) => {
      const node = byId.get(data.id);
      if (explorer && node !== focus) select(node);
      else location.assign(pageUrl(node));
    });
    if (explorer) {
      results.addEventListener("click", event => {
        const item = event.target.closest("button[data-node]");
        if (item) select(byId.get(item.dataset.node));
      });
      back.addEventListener("click", () => select(null));
      filter.addEventListener("input", render);
      filter.addEventListener("keydown", event => {
        if (event.key === "Enter") results.querySelector("button")?.click();
      });
      document.addEventListener("keydown", event => {
        if (event.key !== "Escape" || document.getElementById("__search").checked) return;
        if (filter.value) {
          event.preventDefault();
          filter.value = "";
          render();
        } else if (focus) select(null);
      });
    }
    document.querySelectorAll("[data-view]").forEach(button => {
      button.addEventListener("click", () => {
        const view = button.dataset.view;
        if (view === "reset") return render();
        chart.dispatchAction({
          type: "graphRoam", seriesIndex: 0, zoom: view === "in" ? 1.3 : 1 / 1.3,
          originX: chart.getWidth() / 2, originY: chart.getHeight() / 2,
        });
      });
    });
    new MutationObserver(render).observe(document.body, { attributeFilter: ["data-md-color-scheme"] });
    new ResizeObserver(() => {
      if (!map.clientWidth || !map.clientHeight) return;
      chart.resize();
      render();
    }).observe(map);
    render();
  }

  fetch(new URL("assets/javascripts/graph.json", root))
    .then(response => response.json())
    .then(layout)
    .then(draw)
    .catch(() => {
      const message = document.querySelector("#rua-stats") || map;
      message.textContent = "Graph unavailable. Browse the library or reload this page.";
      if (explorer) document.querySelector("#rua-filter").disabled = true;
    });
})();
