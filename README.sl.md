# ShotNote

Zajemi zaslon in posnetek takoj označi: puščice, oblački, oštevilčeni koraki, besedilo,
poudarki, zameglitev in pikselizacija. Puščice in besedilo ostanejo urejljivi tudi pozneje,
posnetke pa lahko zbiraš v skupinah, na primer korake navodil.

Za Linux z GNOME (Wayland in X11). English: [README.md](README.md).

![Urejevalnik ShotNote](data/screenshots/editor.png)

## Namestitev

Iz izvorne kode (Ubuntu, Zorin OS, Debian):

```sh
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-3.0 wl-clipboard
git clone https://github.com/sistemleon/ShotNote.git
cd ShotNote
./install.sh
```

ShotNote se namesti samo zate (v `~/.local`). `./uninstall.sh` ga odstrani; posnetki in
nastavitve ostanejo.

Flatpak: prenesi `ShotNote.flatpak` iz [zadnje izdaje](https://github.com/sistemleon/ShotNote/releases/latest)
in ga odpri s Software ali zaženi `flatpak install --user ShotNote.flatpak`. Runtime GNOME se
prenese s Flathuba sam. ShotNote na Flathubu ni, zato za posodobitev namesti datoteko novejše izdaje.

## Uporaba

```
shotnote              zajem območja ali okna: shrani in kopira
shotnote --full       zajem celega zaslona
shotnote --delay 5    zajem z zamikom 5 s
shotnote slika.png    uredi sliko ali projekt .shotnote
shotnote --home       začetni zaslon z nedavnimi posnetki in skupinami
```

Ikona ShotNote v meniju aplikacij odpre začetni zaslon. Vse bližnjice so v programu pod
**Pomoč › Bližnjice**.

**Po zajemu.** PrtSc posnetek shrani in kopira v odložišče, urejevalnik pa ostane zaprt.
Za urejanje klikni sliko z desnim gumbom v Datotekah ali pregledovalniku slik in izberi
**Uredi v ShotNote**. Če naj se urejevalnik odpre po vsakem zajemu, vklopi **Možnosti ›
Odpri urejevalnik takoj po PrtSc** (tudi na začetnem zaslonu).

**Meni na desni klik.** `./install.sh` doda *Uredi v ShotNote* v Datoteke (potrebuje
`sudo apt install python3-nautilus`) in v pregledovalnik slik (Eye of GNOME). Flatpak tega ne
more sam: v mapi z izvorno kodo zaženi `python3 build-aux/install.py --menus`. Ukaz se v
Datotekah pokaže po ponovnem zagonu z `nautilus -q`. Brez tega uporabi **Odpri z… › ShotNote**.

**Nazaj in naprej.** Stranska gumba miške nazaj/naprej (ali Alt+← / Alt+→) te premikata med
posnetki, ki si jih odprl v urejevalniku, kot v brskalniku. Nazaj s prvega te pelje na začetni
zaslon, naprej od tam pa nazaj v urejevalnik.

**Tipka PrtSc.** Vklopi **Možnosti › Tipka PrtSc odpre ShotNote** (ali stikalo na začetnem
zaslonu). GNOME-ov zajem ostane na Shift+PrtSc in Alt+PrtSc; ko stikalo izklopiš, dobi
PrtSc nazaj. V različici Flatpak program sistemskih bližnjic ne more spreminjati, zato jo
dodaj sam v **Nastavitve › Tipkovnica › Bližnjice po meri** z ukazom
`flatpak run io.github.sistemleon.ShotNote`.

**Oblikovano besedilo.** V oknu za besedilo (dvoklik na oblaček ali besedilo) izberi del
besedila in ga oblikuj: krepko (Ctrl+B), ležeče (Ctrl+I), podčrtano (Ctrl+U), prečrtano,
barva, velikost.

**Izbor več objektov.** Ctrl+klik ali Shift+klik doda objekt v izbor ali ga odstrani;
Ctrl+klik deluje v vsakem orodju.

### Skupine posnetkov

Skupino ustvariš v meniju **Skupina › Nova skupina…** ali na začetnem zaslonu. Dokler je
skupina aktivna, gre vsak nov posnetek (tudi s PrtSc) na njen konec.

- Skupina je mapa: `~/Pictures/Screenshots/ShotNote/<skupina>/`.
- Vsak posnetek je shranjen dvakrat: `01 Ime.shotnote` (urejljiv) in `01 Ime.png` (za
  deljenje). Številka določa vrstni red.
- Na plošči levo v urejevalniku: klik odpre, Ctrl+klik in Shift+klik izbereta več,
  vlečenje preuredi, vlečenje na drugo skupino premakne (s Ctrl kopira), F2 preimenuje,
  Del pošlje v smeti.
- Na začetnem zaslonu: Ctrl+klik in Shift+klik izbereta več ploščic ali skupin; ploščico
  povlečeš na skupino, več skupin pa z desnim klikom združiš.
- Pod posnetek lahko napišeš **opis**, na primer besedilo koraka. V PDF-ju je izpisan pod sliko.
- Spremembe se shranijo same. **Izvozi PDF** da celo skupino v en PDF.
- Posnetek je lahko odprt v dveh oknih: okno brez sprememb prevzame novo različico, če sta ga
  spremenili obe, pa se druga shrani kot kopija na koncu skupine.
- Datoteke `.shotnote` z zakritimi podatki ne deli: pod zameglitvijo hrani izvirnik. Deli PNG ali PDF.
- ShotNote enkrat na dan na GitHubu preveri številko zadnje verzije. Izklop: **Možnosti ›
  Preverjaj nove verzije**.

### Jezik

**Možnosti › Jezik / Language** ali izbirnik na začetnem zaslonu: samodejno (jezik
sistema), slovenščina ali angleščina. Sprememba velja takoj v vseh odprtih oknih.

## Razvoj

Zagon iz mape z izvorno kodo brez namestitve: `python3 -m shotnote --home`.
Testi: `python3 -m unittest discover -s tests -v`. Po spremembi besedil v kodi:
`python3 tools/update_po.py`, nato dopolni prevode v `po/sl.po`.

Licenca: GPL-3.0-or-later, glej [LICENSE](LICENSE).
