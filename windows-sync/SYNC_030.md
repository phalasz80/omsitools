# OMSI Tools Sync 0.3.0 — 2026-12-24

A Windows 10/11 x64 csomaghoz nem kell külön Python. A futtató és a Tcl/Tk együtt jár. A 0.2.0 tartalmi/mappa-, OpenOMSI-profil- és ZIP/7z Drive funkciója változatlanul elérhető. Új lap: **OpenOMSI ↔ neoOMSI**.

## Telepítés, főprogramból indítás
- Az OMSITools Desktop teljes 0.6.2 csomagjában a Sync062 mappát cseréli. Az eredeti OMSITools.exe változatlan, ezért a felület régi 0.2.0 feliratot mutat; a menü ugyanazon az elérési úton az új 0.3.0 ablakot indítja. A főprogram többi modulja megmarad.
- A különálló változatban a teljes ZIP-et bontsd ki, majd OMSIToolsSync.exe; a runtime könyvtárnak mellette kell lennie.
- Windows SmartScreen a nem aláírt, új indítót figyelmeztetheti. A csomag mellé adott SHA-256 listával az integritás ellenőrizhető. Windows alatt nem volt futtatva, az indító PE32+ architektúrája és importtáblája statikusan ellenőrzött.
- A Go-újrafordításhoz elérhető a frissített launcher/runtime.zip és launcher/main.go is. A kiadott indító a forrásként mellékelt winlaunch.S és build_pe.py alapján készült, a korábbi beágyazott runtime-ot könyvtárként szállítjuk. A főprogram forrása a régi kiadásból származik.

## 1. Helyben, ugyanazon a gépen
1. Zárd be mindkét játékot és launchert.
2. OpenOMSI ↔ neoOMSI → Motorbeállítások szinkronizálása.
3. Ellenőrizd az automatikusan felismert settings.cfg / settings.toml útvonalakat.
4. A közös profil neve alapból OMSI. A Drive kapcsoló maradhat kikapcsolva.
5. Opcionálisan jelöld be a helyi grafikát/hangot/kamerát. Ezek a mezők csak ezen a gépen szinkronizálódnak, nem utaznak a felhőbe.
6. Elemzés. Az első alkalommal a különböző meglévő értékek konfliktusként jelennek meg; válassz értéket egyenként vagy az összeshez az egyik motort. A ki nem választott ütközéseket a program megőrzi.
7. Jóváhagyás után az új értékeket mezőszinten írja be, mentéssel. A következő elemzés már a közös előzményt használja.

## 2. Két vagy több, egymást váltva használt gép
- Mindegyik gépen telepítsd az új Syncet. A közös profilazonosító egyezzen (pl. OMSI).
- A Google Drive asztali kliensében olyan közös könyvtárat válassz, amelyet mindkét gép elér és helyben is rendelkezésre áll (tükrözés vagy offline elérhetővé tett mappa). Az útvonalak eltérhetnek.
- A Drive eseménycsere kapcsolóval add át a szinkronizációt. A program a mappán belül OMSI-EngineSync-v1/<profil>/events alatt tárolja az append-only, SHA-256 azonosítójú eseményeket. Nem írja felül a másik gép eseményét, nem használja a rendszerórát döntéshez.
- A gép leállítása előtt várd meg, hogy a Google Drive szerint a feltöltés befejeződött. A másik gépen várd meg a letöltést, majd elemzés/jóváhagyás. Egyidejű bekapcsolás nem szükséges.
- Offline: kapcsoló ki, helyi előnézet és jóváhagyás. Az események helyben megmaradnak. Amikor újra van Drive, ugyanazon profilban bekapcsolva elemzés és jóváhagyás átadja az előzményeket. A kliens internetes átadását az alkalmazás nem tudja igazolni.
- Ha ugyanaz a beállítás két helyen eltérően változott, nincs automatikus utolsó-író-nyer elv. Mindkét ág megmarad; a kijelölt érték új, mindkét ágat összekapcsoló eseményt hoz létre.
- A különböző mezők szinkronja nem akad meg egy másik mező konfliktusán. Hiányos előzmény vagy időközben változott fájl esetén a művelet megáll, új előnézet szükséges.
- A helyi állapot a LOCALAPPDATA/OMSITools/Sync/EngineSync mappában van. Ezt ne tedd közös Drive-ra és ne töröld. A közös eseményeket sem töröld. A program nem rendszerszolgáltatás; indítás és jóváhagyás szükséges.

## Hatókör
A csak biztosan megfeleltethető mezők listája engine_sync.py FIELDS. Az ismeretlen vagy eltérő értékkészletű paramétereket nem írja felül. A motorok eltérő verziói között hiányzó mezőnél nincs automatikus kulcslétrehozás. A vezérlők, billentyűk, gépútvonalak, grafikai módok, GPU memóriakeret, frissítési csatorna, plugin engedélyek és telemetria érintetlenek; a neoOMSI natív billentyű/vezérlő importja használható. A régi OpenOMSI-profil funkció külön választható, nem azonos a motorok közti mezőszintű szinkronnal.
A 0.2.0 tartalmi szinkron továbbra is időbélyeg/ellenőrzőösszeg és kézi snapshot-választás alapú. A 0.3.0 eseményrendszer a motorbeállításokra vonatkozik. A tartalmi snapshotot a Drive kliens egyik gépről a másikra viszi, a másik gépen visszaállítási előnézet szükséges. A két rendszert ne futtasd egyszerre.
