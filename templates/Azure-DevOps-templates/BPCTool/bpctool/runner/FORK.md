# Azure DevOps utilities for this fork

Run these commands from the BPCTool `bpctool/runner` directory in its Python environment.
Both tools prompt for a PAT or read `BPC_ADO_PAT`. Keep workbooks and previews outside Git.
The BPCTool UI and its normal catalog import retain Microsoft's create-only behavior.

## Export a project

Use a read-only PAT with access to the project and process configuration.

```sh
python export_guideline.py --ado-org-url https://dev.azure.com/ORG --ado-project PROJECT --output ~/project.xlsx
```

The default template is the November 2026 workbook. The exporter rebuilds seven setup
sheets and adds hidden metadata. Review defaults, custom fields, team settings and
layouts before running a rehearsal. Process rules are outside the export. Area paths
over four levels fail. The team query reads up to 1,000 teams.

## Update existing catalog items

Use the original import's ado-id-map.csv and the same guideline used for the project.
Run a BPCTool rehearsal first. Resolve validation issues before proceeding.

```sh
python update_catalog.py --org https://dev.azure.com/ORG --project PROJECT \
  --template ~/guideline.xlsx --catalog ~/catalog --id-map ~/ado-id-map.csv \
  --field System.Title --preview ~/review.json
```

Review every before and after value and the unmapped keys. To write the reviewed
changes, repeat the command with `--apply ~/review.json` in place of
`--preview ~/review.json` using a PAT with Work Items read/write access.
Repeat --field to select additional reference names. Empty cells, retired rows,
unmapped rows and parent links are skipped. Team-owned fields and identity keys
are protected. Missing or ambiguous mappings require manual reconciliation.
Each matched item must have the expected project, type and Microsoft ID.

Apply recomputes the entire plan and checks the item revision on each write.
A failure stops the run. Earlier successful updates remain in Azure DevOps.
Generate a fresh preview after any partial run. Try a disposable project first.
