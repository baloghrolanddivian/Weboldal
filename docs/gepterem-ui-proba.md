# Gépterem – görgethető szabásfüzet, napok közötti lapozás

A 1000001044.jpg és 1000001048.jpg fotók elrendezését követő, működő próba.
A cél a teljes napi munkalap együttes áttekintése, a normál méretek és a leesők
egymás melletti elhelyezése, valamint a papíron használt közös táblajelölés és
pipa digitalizálása.

## Megnyitás

- Helyi előnézet: `http://localhost:5076/preview.html`.
- Önálló fájl: `pycode/cutting_plan/preview.html`.
- A fő alkalmazásban: `/apps/szabasterv/proba`.

A meglévő Gépterem felületét és az éles gyártási adatokat nem módosítja.
A böngészős próba állapota a `divian-gepterem-tablet-trial-v3` localStorage-kulcson
marad; a megelőző tabletes próba módosításai megmaradnak.

## A lap felépítése

- A színek a füzet eredeti sorrendjében, egymás alatt jelennek meg. Egy szín
  bal oldali sávjában a neve, táblamennyisége és kiküldőgombja áll; mellette
  a méretsorok, jobbra a leesők.
- Az adott nap összes színe egyetlen, folyamatosan görgethető lapon van.
  Nincsenek lapszámok vagy napon belüli lapozógombok.
- A dátum melletti Előző nap és Következő nap gomb egy naptári nappal vált.
  A dátum közvetlenül is kiválasztható. A napváltás nem módosítja a terveket.
- A görgetési helyzet szerkesztéskor és a napok közötti visszalépéskor megmarad.
- A szín bal oldalán az összes tábla látszik. Alatta balra a normál méretek,
  jobbra a leesők, ugyanúgy, mint a fotókon.
- A közös táblából készülő sorokat függőleges összekötő jel fogja össze.
  A táblaszám egyetlen, több sorra kiterjedő cellában áll, nem ismétlődik meg
  minden méretnél. A darabokat halvány kiemelés különíti el.
- A méretsorok 32 px-es sortávolságúak, a nagy mezős szerkesztő érintésre nyílik.
  A felső dátumválasztó görgetés közben is elérhető. Fizikai tablet ellenőrzése
  még szükséges.
- Nagyon kis kijelzőn, erős böngészőnagyításnál vagy jelentősen több felvett
  sornál görgethető tartalom biztosítja, hogy adatok ne vágódjanak le. 700 px
  alatt a telefonos nézet egyhasábos, normál oldalgörgetéssel.

## Beírás és javítás

A méretsor megérintése nagy mezős szerkesztőt nyit: szélesség, magasság,
tábla, darab, leeső jelölés, +100 mm csík. A Beírás a füzetbe gomb menti a
módosítást és visszaadja a teljes lapot. Nincs a lapot széthúzó állandó űrlap.
Sor törölhető és visszavonható; az új sor a szín alatti + Sor gombbal vehető fel.

Az érinthető színnév közvetlenül nyit egy kereshető, nagy gombos választót.
Egy érintés menti az új színt. Új szín és blokkmásolás is ezzel indul; megszakítás
nem hoz létre üres tervet. A keresés ékezet nélkül is működik. Már létező napi
szín kiválasztása nem készít duplikált üres sort. A hárompontos színmenüben az
opcionális vágásnév, blokkmentés és törlés maradt. Az alapértelmezett név üres.
Az azonos napi, azonos színű piszkozatok színváltáskor összeolvadnak.

Minden színnek saját kiküldőgombja van. Kiküldés előtt ellenőrizzük a méreteket,
a mennyiségeket és a normál méretek táblacsoportjait. A többi szín piszkozat
marad. A kiküldött szín a lapon is megmarad, munkakörjelzéssel.

## Dolgozói pipa

A dolgozó szintén a füzet elrendezését látja: teljes szín, normál méretek és
leesők egymás mellett. A sor megérintése készre jelöl, zöld hátteret és pipát ad.
Ismételt érintés nem vonja vissza a kész állapotot. A szabásznál a vágás készre
jelölése és a raklapra pakolás külön lépés. Az utolsó vágási pipa nem adja át
automatikusan a színt. Fóliázásnál és elpakolásnál megmaradt az automatikus
lezárás az utolsó kész sor után.

## Mozgatható raklapablak

A próba a meglévő `worker_pallets.js` raklapablakának viselkedését követi,
elkülönített, böngészőben mentett adatokkal. Az eredeti éles komponens és annak
API-jai változatlanok; a próba nem küld adatot az éles raklapkezelőnek.

A levágott sor Raklapra gombja a szabad darabokat az aktív raklaphoz adja.
A lebegő ablak a fejlécénél fogva egérrel vagy érintéssel húzható, nyílbillentyűkkel
is mozgatható, összecsukható és a képernyőn belül marad. Pozíciója újratöltés után
megmarad. Egy napon több szín is kerülhet egy raklapra; egy méret több raklapra
is szétosztható. A meglévő 505×724 / 144 db és 330×720 / 216 db korlát érvényes.

A raklapablakban a mennyiség módosítható, a tétel levehető. Túlallokálás nem
engedélyezett. Raklapra tett sor vágási mennyisége és pipája addig nem írható át,
amíg a darabok a raklapon vannak. A lezárás a tényleges raklap tartalmából hozza
létre a fóliázási feladatot. A szabászati szín csak akkor kerül ki a munkasorból,
ha minden levágott darab lezárt raklapra került. A raklapfeladatok nem duplázzák
meg a szabászmester napi táblamennyiségét vagy színeit.

A Mennyiség / visszavonás gombnál választható ki az eltérő méret. A darabszám és
selejt nagy számbillentyűzettel módosítható. Ismeretlen darabszám nem válik
automatikusan nullává: a sor első érintése ilyenkor a számbillentyűzetet nyitja.
Elpakoláskor a teljes raklap külön gombbal egy lépésben is lezárható.

## Az adatok forrása

A `preview_sample_199.json` a 2026-11-12-i éles terv egyszeri, csak olvasható
SQLite-kapcsolaton készített másolata. Ugyanez a JSON be van ágyazva a HTML-be.
Fehér 88, Kasmír 20, San Remo 15, Canyon 32, Sonoma 8, Fehér fényes evogloss 12,
Etna 24: összesen 199 tábla. A próba ezt a mai lapra másolja, a forrásnap és az
eredeti azonosítók megőrzésével.

A fotók áthúzott, javított vagy bizonytalanul olvasható számaiból nem találtunk
ki új mennyiségeket. A mintában az eredeti éles terv számai, üres leeső
darabszámai és +100 jelölései szerepelnek.

## Ellenőrzés és határok

`node pycode/cutting_plan/test_preview.cjs`: a beágyazott app valódi kódját
DOM-helyettesítőn futtató állapot- és eseménytesztek. Ellenőrzött a 199 tábla,
a forrásmásolat egyezése, az összes szín együttes megjelenítése és sorrendje,
a napon belüli lapozás hiánya, az előző/következő nap, az évváltás és a szökőnap,
a görgetési helyzet megtartása, a közös 4/16 táblás csoportok,
sorszerkesztés és érvényesség, színenkénti kiküldés és visszavonás,
egyérintéses dolgozói folyamat, ismeretlen darabszám, selejthatár,
blokkmásolás, színösszevonás, újratöltés és mentési hiba.

Chrome-ban korábban megtekintve az egymás alatti színek,
a közös táblacsoportok és a színenkénti műveletgombok. A görgetésre és napléptetésre
váltást az eseménytesztek ellenőrzik. A dolgozói nézet
elrendezését ez a módosítás nem változtatja meg; annak korábbi vizuális és
működési ellenőrzései továbbra is érvényesek. A böngészős vizsgálat nem
helyettesíti a tényleges gyári tablet érintési és olvashatósági próbáját.

Továbbra is helyi interakciós prototípus. Nyomtatás, képfeltöltés,
készletkönyvelés és többfelhasználós éles adatkapcsolat nincs bekötve.
A színválasztás és a raklapkezelés új működését az eseménytesztek ellenőrzik:
keresés, megszakítás, közvetlen módosítás, összevonás, külön vágás/pakolás,
lezárás, vegyes és osztott raklap, kapacitás, mennyiségi javítás, pozíciókorlát.
## Legutóbbi finomítás és böngészős teszt

A felület egységesebb papír- és zöld árnyalatokat, olvashatóbb kiküldött sorokat,
nagyobb vezérlőket és egybefogott dátumléptetőt kapott. A görgethető sorrend és
a meglévő működés megmaradt. A raklapablak fejlécén fogójel mutatja a mozgatást.

Elkülönített Chrome inkognitóablakban, a felhasználó saját próbaadatainak
módosítása nélkül végigpróbálva:

- Előző napra váltás, üres napi lap, visszatérés a 199 táblás tervre.
- Színkeresés, Kasmír kiválasztása, duplikált üres terv létrehozása nélkül.
- Füzet görgetése, Kasmír kiküldése, vágási sor készre jelölése.
- 24 darab a raklapra, a raklapablak tényleges elhúzása egérrel,
  összecsukás és visszanyitás, megmaradó tartalommal.
- RK-001 lezárása, a 24 darab ellenőrzése a fóliázónál, fóliázás,
  átadás elpakolásra, teljes raklap elpakolása.
- Újratöltés: megmaradt a mentett állapot, a napi összesítés továbbra is 199 tábla.

A tesztablak lezárva. A böngészős próbában észlelt hibás ékezetű húzási súgó
javítva; az új szín gomb kiemelése és a raklapfeladatok akadálymentes felirata
szintén javítva. A működési regressziótesztek ezek után is sikeresek.

## 2026-11-27-i funkciópróba és javítás

A helyi előnézet HTTP 200 választ adott. A működési tesztek sikeresek.
Új, elkülönített Chrome inkognitóablakban ellenőrizve: előző nap és visszatérés
a november 27-i tervre, Kasmír szín keresése és kiválasztása duplikálás nélkül,
színenkénti kiküldés, egy vágási sor pipálása és 24 darab raklapra helyezése.

A negatív böngészős teszt hibát mutatott: a legfeljebb 24 darabos raklapmezőbe
beírt 25 mellett aktív maradt a lezárógomb, miközben a modellben továbbra is
24 szerepelt. Javítva: hibás vagy függőben lévő mennyiségnél a gomb tiltott,
a lezáró művelet külön is ellenőrzi a függő szerkesztést. Az érintett mező
hibajelzést kap, és a készre jelölés vagy újabb pakolás is vár a javításra.
Enterrel vagy a mező elhagyásával menthető az érvényes változtatás.

Új regressziótesztek: túl nagy és még nem mentett mennyiség tiltja a lezárást;
másik, változatlan mező nem tudja megkerülni a tiltást; érvényes módosítás után
újra engedélyezett a lezárás. Mindegyik sikeres, a teljes korábbi tesztsorral együtt.
A raklapablak a hibaüzenet megjelenésekor is a képernyőn belül marad.

A javítás böngészős újraellenőrzése közben az elkülönített ablak bezárult;
ezt a részt a célzott automatikus teszt igazolja, új böngészős ellenőrzés még
szükséges. A felhasználó normál böngészőjének próbaadatait nem módosítottuk.
