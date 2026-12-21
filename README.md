# Ritmus App

A Ritmus App egy magyar nyelvű, mobilbarát étkezési, edzés- és bevásárlási napló. Nem fogyókúrás alkalmazásként pozicionálja magát: a cél az étkezési és aktivitási szokások, valamint a hosszabb távú trendek átlátható követése.

## Fő funkciók

- Étkezések naplózása és napi energia-/makróösszesítés.
- Kézi tápértékbevitel és keresés a beépített ételtáblázatban.
- Opcionális ételfotó csatolása az étkezési bejegyzéshez.
- Edzésnapló PUSH / PULL / LEG bontásban, gyakorlatokkal, sorozatokkal és súlyokkal.
- Testsúly- és heti aktivitási előzmények.
- Bevásárlási blokkok rögzítése, végösszeggel, megjegyzéssel és opcionális blokkfotóval.
- Adatok exportálása és visszaállítása JSON-fájlból.

## Futtatás

Nyisd meg az `index.html` fájlt egy modern böngészőben. Build folyamat és backend nem szükséges.

GitHub Pages beállítása:
1. Repository → Settings → Pages.
2. Source: Deploy from a branch.
3. Branch: `main`, Folder: `/ (root)`.
4. Save.

## Adatkezelés

- A naplóadatok és a csatolt képek a használt böngésző helyi tárhelyén (`localStorage`) maradnak.
- A képeket az alkalmazás feltöltéskor kisebb JPEG-előnézetté tömöríti.
- Nincs felhasználói fiók, felhőszinkronizálás vagy automatikus szerveroldali adattovábbítás.
- Másik böngészőben vagy eszközön az adatok nem jelennek meg automatikusan.
- A böngészőadatok törlése adatvesztést okozhat. Rendszeresen készíts JSON-mentést a Haladás fül → Adatmentés résznél.
- A helyi böngészőtárhely korlátozott méretű; sok nagy kép esetén exportálj, és töröld a régi bejegyzéseket.

## Korlátok és pontosság

- Az ételtáblázatban nem szereplő ételek tápértékeit kézzel kell megadni.
- Az ételfotók és blokképek csak csatolmányként tárolódnak; a képek automatikus felismerése és a blokkok OCR-feldolgozása nem része ennek a verziónak.
- Az aktivitási és energiafelhasználási számítások becslések.
- A BMI és a becsült energiaigény tájékoztató jellegű; nem orvosi vagy dietetikai diagnózis.
- Az értékek nem helyettesítik az orvosi vagy dietetikai tanácsadást.

## Adatforrások és licenc

Az ételtáblázat referenciaadatai és a purinadatok külső forrásokból származnak; az alkalmazásban feltüntetett források felhasználási feltételeit a nyilvános terjesztés előtt ellenőrizni kell. A repository egyelőre nem tartalmaz nyílt forráskódú licencet, ezért a kód újrafelhasználási feltételei nincsenek külön engedélyezve.
