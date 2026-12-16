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

1. Build and run the Flatpak locally (see README, Development) and try capturing,
   saving, groups, printing and copying.
2. Run the Flathub linter on the manifest and the build:
   ```sh
   flatpak run --command=flatpak-builder-lint org.flatpak.Builder manifest build-aux/flatpak/io.github.sistemleon.ShotNote.yml
   flatpak run --command=flatpak-builder-lint org.flatpak.Builder repo repo
   ```
   (`repo` is created with `--repo=repo` on the flatpak-builder command line.)
3. Fork https://github.com/flathub/flathub, start a branch from its `new-pr` branch and add
   `io.github.sistemleon.ShotNote.yml`: a copy of the manifest in which the `shotnote`
   module's source is the release instead of the local folder:
   ```yaml
       sources:
         - type: git
           url: https://github.com/sistemleon/ShotNote.git
           tag: v1.0.0
           commit: <the commit the tag points to: git rev-parse v1.0.0>
   ```
4. Open a pull request against `new-pr` and answer the reviewers. They usually ask why the
   app needs each permission in `finish-args`; the comments in the manifest give the reasons.
5. After the app is accepted you get a repository `flathub/io.github.sistemleon.ShotNote`;
   new versions are released by updating the tag and commit there.
6. Verify the app on flathub.org (log in with the GitHub account `sistemleon`), so that
   Software shows it as verified.

## 3. For every new version

1. Raise `VERSION` in `shotnote/config.py` and `__version__` in `shotnote/__init__.py`.
2. Add a `<release>` with the date and changes at the top of `<releases>` in the metainfo file.
3. `python3 tools/update_po.py`, complete the translations, run the tests.
4. Commit, tag `vX.Y.Z`, push, and update the tag and commit in the Flathub repository.
