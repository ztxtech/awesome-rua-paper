---
title: Third-party components
description: Open-source packages and bundled assets used by the Awesome RUA Papers website.
graph: false
hide:
  - toc
---

# Third-party components

The website serves its dependencies locally. The site script in
`docs/javascripts/atlas.js` connects the reading lists, search shortcut and inline
ECharts views to the generated pages and graph data.

| Component | Version | License | Role |
| --- | ---: | --- | --- |
| [MkDocs](https://www.mkdocs.org/) | 1.6.1 | BSD-2-Clause | Static-site builder |
| [Material for MkDocs](https://squidfunk.github.io/mkdocs-material/) | 9.8.2 | MIT | Theme, navigation, search, light/dark mode, content tabs, code blocks |
| [mkdocs-literate-nav](https://github.com/oprypin/mkdocs-literate-nav) | 0.6.3 | MIT | Reads the generated `SUMMARY.md` navigation |
| [PyMdown Extensions](https://facelessuser.github.io/pymdown-extensions/) | 14.0 | MIT | Markdown tabs, icons, and code fences |
| [Obsidian Interactive Graph plugin](https://github.com/daxcore/mkdocs-obsidian-interactive-graph-plugin) | 0.5.0 | MIT | Builds the page graph, injects graph assets, and supplies modal search and navigation |
| [Apache ECharts](https://echarts.apache.org/) | 6.1.0 | Apache-2.0 | Inline and force-directed graph rendering |
| [Source Serif 4](https://github.com/adobe-fonts/source-serif) | Fontsource 5.3.2 | SIL OFL 1.1 | Latin variable fonts for headings and numbers |
| [jQuery](https://jquery.com/) | 3.7.1 | MIT | Compatibility dependency used by the graph plugin |

The footer partial at `docs/templates/site/partials/footer.html` is adapted
from Material for MkDocs 9.8.2 (MIT) so prev/next aria-labels do not escape
data-derived titles twice. The header adapts the same theme's navigation,
palette and search partials. Graph controls use Octicons bundled with Material.
The Latin normal and italic files from
[`@fontsource-variable/source-serif-4`](https://www.npmjs.com/package/@fontsource-variable/source-serif-4/v/5.3.2)
are stored with their license under `docs/assets/fonts/`.

The shared **ztxtech logo** and favicon are project-owner brand assets supplied
for use on this site.

## Maintenance watch

Checked on 2026-12-17 against the installed packages. Material for MkDocs 9.8.2
announces end of life on **2027-05-05** and points to Zensical as its maintained
successor. The MkDocs 1.6.1 build also displays a notice from one of its plugins
recommending ProperDocs, a continuation of the MkDocs 1.x line.

The pinned Material, literate-nav, PyMdown, and graph-plugin stack remains the
current implementation because it is verified as a complete system. Before
2027-05-05, evaluate Zensical and ProperDocs against navigation, search, graph
rendering, and link validation in a separate branch before changing the site
toolchain.

## Bundled browser assets

The files under `docs/javascripts/vendor/` are unmodified upstream distributions.
Their full license texts are stored beside them:

- `LICENSE-echarts.txt` and `NOTICE-echarts.txt`
- `LICENSE-jquery.txt`

Integrity checks:

```text
b66b25aeb4df84e33199dc21694014d336d222cbd9deb0e5a7c14bd6aa0d0fd0  echarts-6.1.0.min.js
fc9a93dd241f6b045cbff0481cf4e1901becd0e12fb45166a8f17f95823f0b1a  jquery-3.7.1.min.js
107e49de3f1467d195bfd9fe6c1f6d0a7223b3267300b0c62c948aa54cc1256c  docs/assets/logo.png
```

The project's own code is MIT licensed. Curated data and documentation are CC0
1.0; see the repository's `LICENSE` and `LICENSES/CC0-1.0.txt`.
