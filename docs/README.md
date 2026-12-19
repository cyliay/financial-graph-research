# Financial Graph Lab (website)

A static, interactive presentation of this repository's results. It uses plain HTML, CSS and JavaScript, with no framework and no backend.

| File | Role |
|---|---|
| `index.html`, `styles.css`, `app.js` | The page |
| `data/site-data.json` | All figures the page shows, exported from `results/` and `benchmarks/` |
| `data/site-data.js` | The same data as `window.FGL_DATA`, so the page also opens straight from disk |
| `data/plan-facts.json` | Execution-plan figures transcribed from `results/query_plan_analysis/reports/`, each with its source file |
| `tools/export_site_data.py` | Rebuilds both `site-data` files |

## Rebuild the data

Run this after any change in `results/`, in the queries, or in `plan-facts.json`. It only reads the repository and writes to `docs/data/`.

```
.venv/Scripts/python.exe docs/tools/export_site_data.py
```

## Preview

Open `docs/index.html` in a browser, or serve the folder:

```
.venv/Scripts/python.exe -m http.server -d docs 8000
```

## Publish on GitHub Pages

The workflow `.github/workflows/deploy-website.yml` publishes the site on every push to `master` that changes `docs/`, `results/` or the benchmark script. One-time setup: in the repository settings, go to **Pages** and set the source to **GitHub Actions**. The evidence links point to `https://github.com/cyliay/financial-graph-research`, which is set in `REPO` at the top of `app.js`.
