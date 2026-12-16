# Publishing a release

## 1. GitHub

```sh
git init -b main
git add .
git commit -m "ShotNote 1.0.0"
gh repo create sistemleon/ShotNote --public --source . --push
git tag v1.0.0 && git push origin v1.0.0
gh release create v1.0.0 --title "ShotNote 1.0.0" --notes "First public release."
```

After the push, check that the screenshots in `data/screenshots/` open at the URLs in
`data/io.github.sistemleon.ShotNote.metainfo.xml`; Software and Flathub load them from there.

## 2. Flathub (GNOME Software, KDE Discover)

Read Flathub's requirements before submitting, especially the
[Generative AI policy](https://docs.flathub.org/docs/for-app-authors/requirements#generative-ai-policy)
and the [development history requirements](https://docs.flathub.org/docs/for-app-authors/requirements#insufficient-development-history).

- Much of ShotNote's code, documentation, translations and local packaging was written with
  the help of an AI assistant. Flathub requires disclosing this in the submission, naming
  the affected parts and their approximate extent.
- Flathub manifests must not contain AI-generated or AI-assisted content, and the submission
  pull request, its description and the replies to reviewers must be written by hand. The
  manifest in `build-aux/flatpak/` is for local builds only and must not be copied into the
  submission; write the Flathub manifest yourself.
- Flathub generally does not accept applications that have only existed for a short time.
  Build up a history of real use, releases and maintenance before submitting.
- Machine-generated translations are not accepted; have a native speaker review `po/*.po`.

Before submitting, build the Flatpak locally (see README, Development), try capturing,
saving, groups, printing and copying, and run the Flathub linter:

```sh
flatpak run --command=flatpak-builder-lint org.flatpak.Builder repo repo
```

(`repo` is created with `--repo=repo` on the flatpak-builder command line.) Then follow the
[submission guide](https://docs.flathub.org/docs/for-app-authors/submission).

## 3. For every new version

1. Raise `VERSION` in `shotnote/config.py` and `__version__` in `shotnote/__init__.py`.
2. Add a `<release>` with the date and changes at the top of `<releases>` in the metainfo file.
3. `python3 tools/update_po.py`, complete the translations, run the tests.
4. Commit, tag `vX.Y.Z` and push.
