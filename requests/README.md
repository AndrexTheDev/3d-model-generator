# Build requests (no-token path)

Pushing a recipe JSON file here triggers the **Generate 3D Model** workflow
on `main`. The most recently modified `*.json` file in this folder is used.

Easiest flow (from the website):

1. Design your model on the site and click **Recipe (.json)** to download it.
2. In GitHub, open this folder → **Add file → Upload files**.
3. Upload the recipe as **`latest.json`** and commit to `main`.
4. Watch **Actions → Generate 3D Model**; when it finishes, the model is in
   the website gallery.

You can also create a recipe from the command line:

```bash
python3 tools/make_recipe.py --generator character --preset medium \
  --name "My Hero" --seed 42 --animation walk --out requests/latest.json
```

See `schema/recipe.schema.json` for the format and `examples/` for samples.
