# OMSI Tools Sync 0.2.0 – Windows

**0.2.0:** SHA-256 ellenőrzésű, adatmegőrző casefold-csoportok; eltérő fájlok kihagyása és naplózása; ütköző profilok blokkolása, felhőmentésnél eltérő ütközés elutasítása. A Windows EXE saját Python/Tk futtatórendszerét tartalmazza.

Különálló, magyar nyelvű asztali alkalmazás az OMSI Tools programcsomaghoz. Nem igényli a böngészős OMSI Tools indítását.

## Indítás
- A Windows buildből az **OMSIToolsSync.exe** futtatható (64 bites Windows 10/11, nincs szükség Python telepítésére). Az EXE nincs kódaláírva.
- Forrásból: Python 3.11+ (Tcl/Tk-val), `python app.py`.
- Készíts külön biztonsági másolatot a játékodról a próba előtt. Zárd be az OMSI-t, openOMSI-t és a launchert mindkét oldalon.

## Helyi szinkron
1. Add meg a két meglévő OMSI-/openOMSI-tartalomgyökeret. A Maps, Splines, Sceneryobjects, Vehicles, Weather mappákat alapértelmezésben figyeli, a Drivers és Personnel külön választható.
2. Válassz A→B, B→A vagy kétirányú (újabb fájl) működést. Kétirányú üzemnél az egyoldali fájl bekerül a másik oldalra, eltérő fájlnál a nagyobb módosítási idő az elsődleges. Azonos időbélyeg és eltérő tartalom ütközés; kimarad, nem írjuk felül.
3. Az SHA-256 tartalom-ellenőrzés az alapértelmezés, nagy állománynál kikapcsolható: azonos méret és időbélyeg esetén ekkor gyorsított egyezést használunk. Minden tényleges másolás ellenőrzött.
4. Adott esetben add meg a két OpenOMSI felhasználói mappát is. Az alapértelmezett hely `%USERPROFILE%\.openomsi`, vagy az `OMSI_USER_DIR` változó. Lehet két külön meghajtón lévő állomány is.
5. Elemezd az előnézetet és hagyd jóvá a végrehajtást. A fájlművelet alatt van folyamatos napló, haladásjelző és megszakítás. Felülírás előtt ellenőrzött biztonsági másolat kerül a `%LOCALAPPDATA%\OMSITools\Sync\backups` mappába. Másolatok nem törlődnek automatikusan; nem tükröző törlés, hanem konzervatív egyesítés.
6. A pontosság érdekében tartsd szinkronban a gépek óráját. A fájlok közbeni változását méret/időbélyeg alapján a program ellenőrzi. Az elvégzett műveletek külön atomi fájlműveletek; egy sikertelen művelet nem gördíti vissza az összes korábbit.

## OpenOMSI összefésülés
- `settings.cfg`: kulcsonként, külön beállítások megmaradnak. Korábbi közös helyi állapotból a ténylegesen módosult kulcs előnyt kap, mindkét oldali módosításnál az újabb fájl időbélyege dönt. Ismeretlen kulcsok megmaradnak.
- `Inputs/profiles.json` és `Inputs/profiles/<név>/...`: név szerinti profilok és busz-hozzárendelések, az aktív profil kiválasztása gépenként marad meg. A futó profil frissebb fájlja a profil saját mappájába is bekerül. A névtelen aktív profil és névvel ellátott profil összekeverése helyett figyelmeztet.
- `gamectrler.cfg`: [ctrl] blokkok egyesítése, elsődlegesen OpenOMSI.GUID alapján. Azonos eszköznél a frissebb definíció nyer, az új eszköz megmarad. Egyértelmű névvel és hiányzó GUID-dal régi beállítás is egyesíthető; eltérő GUID-jú azonos nevű eszközök külön maradnak (két azonos típusú vezérlő miatt ez nem dönthető el megbízhatóan).
- `keyboard.cfg`: felismert név szerinti billentyűblokkoknál egyesítés, ismeretlen formátumnál teljes újabb fájl, mentéssel. A grafikaprofilok JSON-objektumai és az ülésbeállítások is egyesíthetők.
- `sessions/*.json`: külön futásállományok megmaradnak, azonos fájlnál újabb. Az esetleges `.odr` karrierszámlálóknál nincs automatikus összeadás (dupla könyvelés veszélye); a Drivers/Personnel mappákban egész fájlok szinkronizálódnak.
- Nem szinkronizál belépési tokeneket, logokat, cache-t, futtatható fájlokat a felhasználói profilból. Egyedi profilfájlok és eltérő OpenOMSI-verziók támogatása később bővíthető.
- Kulcsok törlése nem tükröződik; a hiányt nem tekinti automatikus törlésnek. Az időbélyeg önmagában nem egyes beállítások pontos módosítási dátuma; a helyi közös alap segít, az első vagy felhős egyesítésnél a fájldátum dönt.

## Google Drive
A felhő fül az A oldali könyvtárakat használja. Alapértelmezésben **csak a kisméretű OpenOMSI-profilokat** választja ki, a játékfájlok külön jelölhetők. Opcionális szűrő: pl. `Maps/Berlin;Vehicles/MAN_SD200` (a felső kategóriákat jelöld be). A program nem oldja fel automatikusan a pályák összes függőségét. Csak olyan tartalmat helyezz privát Drive-ba, amelyről jogszerűen készíthetsz másolatot.

Két összeköttetés:
- **Drive asztali mappa**: telepített Google Drive for desktop klienssel jelentkezz be, válaszd ki a tényleges Drive mappát, pl. G:\My Drive\OMSI-Sync. A program helyi SHA-256 ellenőrzést követően helyezi ide a csomagot; a kliens végzi a felhőre továbbítást, a kliens online állapotát ellenőrizd. Offline is sorba állítható.
- **rclone (közvetlen online)**: külön telepített rclone, `rclone config` paranccsal hozz létre saját Google Drive remote-ot, pl. `gdrive`, aztán írj `gdrive:OMSI-Sync` útvonalat. A hitelesítést az rclone kezeli; nincs beépített kulcs, a program nem kér jelszót. A feltöltés végén a távoli fájl méretét és MD5 hashét ellenőrzi (a Drive ezt adja vissza). 

ZIP alapértelmezésben; a **7z** natív 7-Zip tömörítés a külön telepített 7-Zip programmal (7z.exe). A 7z-ben ellenőrizhető, tömörítetlen belső payload.zip és SHA-256 manifest található. Mindkét típusnál a csomagból csak engedélyezett fájlok kerülhetnek ki, külön ideiglenes mappába, hash-ellenőrzéssel.

Mentés előtt előnézet, majd jóváhagyás. Új, gépnév+dátum+azonosító szerinti csomag készül; régi mentést nem ír felül.
Másik gépen: frissítsd a Drive-listát, válaszd ki a másik gép legfrissebb snapshotját, kérj letöltési előnézetet, majd hagyd jóvá. Az összefésült új csomagot a program újra feltöltheti. Több gép egyidejű, automatikus háttérszinkronizálása nincs, a kiválasztott snapshotokat sorban érdemes egyesíteni. Régi snapshotok takarítása szándékosan manuális. Nagy tartalomnál számolj az ideiglenes teljes ZIP és 7z számára szükséges tárhellyel, valamint a Drive kvótával.

## Teszt és build
`python -m unittest discover -s tests -v`. A GitHub Actions Windows workflow a tesztek után PyInstallerrel egyetlen EXE-t épít, futtat egy GUI-indítási próbát és letölthető artifactot ad. A teljes online használat saját Drive-fiókkal ellenőrizendő. Forrásformátumok: [openOMSI Controls](https://openomsi.org/docs/launcher/controls/), [Settings](https://openomsi.org/docs/launcher/settings/), [Profile](https://openomsi.org/docs/launcher/profile/); a formátumok viselkedését az openOMSI upstream input_profiles.rs és controllers/cfg.rs fájljai alapján határoztuk meg, saját implementációval.


## 0.3.0 kiegészítés
Az új **OpenOMSI ↔ neoOMSI** lapon mezőszintű, offline-first szinkron érhető el.
A telepítés, két gép közötti eseménycsere és korlátozások leírása: SYNC_030.md.
A régi tartalmi és profilfunkciók megmaradtak.

## 0.3.1
Az új csoportonkénti motorbeállítás-szinkron, Weather-fájlszinkron és választható neoOMSI eszközprofil leírása: SYNC_031.md. Ez felülírja a 0.3.0 korábbi hatókör-leírását.
