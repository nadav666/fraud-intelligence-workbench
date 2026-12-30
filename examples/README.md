# Examples

Run these from the project root in PowerShell after `.\scripts\setup.ps1`.

`--accept-proposal` is a demo shortcut that auto-accepts the proposed mapping. For a reviewed mapping, omit that flag, answer `questions.md`, set `approved: true` on `schema_map.yaml`, then onboard again with `--schema-map`.

Dataset 1 sample:

```powershell
uv run --frozen python -m fraud_workbench onboard --path data/samples/transactions_sample.csv --output output/dataset1_sample --accept-proposal
uv run --frozen python -m fraud_workbench integrity --db output/dataset1_sample/warehouse.duckdb --schema-map output/dataset1_sample/schema_map.yaml --output output/dataset1_sample
```

Dataset 2:

```powershell
uv run --frozen python -m fraud_workbench generate-dataset2 --output data/generated/b2b_payments
uv run --frozen python -m fraud_workbench onboard --path data/generated/b2b_payments --output output/dataset2 --accept-proposal
uv run --frozen python -m fraud_workbench integrity --db output/dataset2/warehouse.duckdb --schema-map output/dataset2/schema_map.yaml --output output/dataset2
```

The one-command offline demo is `.\scripts\demo.ps1`.

Open investigation, scripted offline loop:

```powershell
uv run --frozen python -m fraud_workbench investigate-question --question "What is the overall fraud rate?" --db output/demo/warehouse.duckdb --schema-map output/demo/schema_map.yaml --scripted
```

Saved MCP analyst walkthroughs, labeled as such, live in `examples/open-investigations/`.
