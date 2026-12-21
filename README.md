# Edzés + Kalória

Egyfájlos, magyar nyelvű edzés- és kalórianapló. Első indításkor elkéri az adataidat, és azokból becsüli a napi célokat.

## Futtatás
Nyisd meg az `index.html` fájlt böngészőben. GitHub Pages: Settings → Pages → Deploy from a branch → `main`, `/ (root)`.

## Adatok
Minden adat a böngésződben marad (localStorage). Mentés és visszatöltés: Haladás fül → Adatmentés. A betűtípus a Google Fontsról töltődik be.

## Korlátok
- Az ételtáblázatban nem szereplő ételek értékeit kézzel kell beírni.
- A fotófelismerés, a blokkolvasás és a vitaminbecslés csak Claude artifactként futva működik.
- Az értékek becslések, nem orvosi vagy dietetikai tanácsok.
- Purinértékek forrása: https://dieta-abc.hu/purin-tablazat-hugysav/
