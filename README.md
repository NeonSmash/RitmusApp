# Ritmus App

A Ritmus App egy magyar nyelvű, mobilbarát étkezési, edzés- és bevásárlási napló. Nem fogyókúrás alkalmazásként pozicionálja magát: a cél az étkezési és aktivitási szokások, valamint a hosszabb távú trendek átlátható követése.

## Fő funkciók

- Étkezések naplózása és napi energia-/makróösszesítés.
- Kézi tápértékbevitel és keresés a beépített ételtáblázatban.
- Ételfotó csatolása és opcionális AI-alapú étel-/adag-/tápértékbecslés.
- Edzésnapló PUSH / PULL / LEG bontásban, gyakorlatokkal, sorozatokkal és súlyokkal.
- Testsúly- és heti aktivitási előzmények.
- Bevásárlási blokkok mentése fotóval, OCR-felismeréssel és felismert tételekkel.
- Adatok exportálása és visszaállítása JSON-fájlból.

## Működési módok

### GitHub Pages – statikus mód

Az `index.html` fájl build folyamat nélkül megnyitható, és GitHub Pages-en is publikálható. Ebben a módban a naplózás, a képek helyi csatolása és a kézi tápértékbevitel működik. Az AI-elemzéshez szükséges backend nem fut GitHub Pages-en.

### VPS – teljes mód

A FastAPI backend ugyanazon a domainen szolgálja ki az `index.html` fájlt és az AI-végpontokat:

- `POST /api/analyze/food`: ételfotó elemzése a Groq Qwen Vision modellel.
- `POST /api/analyze/receipt`: blokk OCR az OCR.space szolgáltatással, Tesseract tartalékkal, majd a szöveg strukturálása a Groq GPT-OSS modellel.
- `GET /api/health`: szolgáltatás- és konfigurációállapot, API-kulcsok felfedése nélkül.

A jelenlegi alapértelmezett modellek:

- Vision: `qwen/qwen3.8-27b`
- Szöveges értelmezés: `openai/gpt-oss-120b`
- OCR.space: Engine 3, hiba esetén Engine 2, majd helyi Tesseract (`hun+eng`).

A Qwen 3.8 jelenleg Preview modell; a Groq szolgáltatói modell-elérhetősége és kvótái változhatnak. Az OCR.space ingyenes Engine 3 kerete külön kvótás. A szolgáltatói ingyenes keret nem garantált rendelkezésre állás.

## Adatkezelés és adatvédelem

- A naplóadatok és a csatolt képek a használt böngésző helyi tárhelyén (`localStorage`) maradnak.
- A képeket az alkalmazás feltöltéskor kisebb JPEG-előnézetté tömöríti.
- AI-elemzéskor a kiválasztott képet a VPS továbbítja a Groq vagy az OCR.space szolgáltatásnak. A Ritmus backend nem menti tartósan a feltöltött képeket vagy a felismerési eredményeket.
- Az AI-szolgáltatók a saját adatkezelési feltételeik szerint dolgozzák fel a kéréseket.
- Nincs felhasználói fiók vagy felhőszinkronizálás. Másik böngészőben vagy eszközön az adatok nem jelennek meg automatikusan.
- A GitHub Pages és a VPS eltérő webes eredetnek számít: a böngészőben tárolt adatok nem kerülnek át automatikusan. Hosztváltás előtt exportálj JSON-mentést, majd az új címen importáld.
- A böngészőadatok törlése adatvesztést okozhat. Rendszeresen készíts JSON-mentést a Haladás fül → Adatmentés résznél.
- A helyi böngészőtárhely korlátozott méretű; sok nagy kép esetén exportálj, és töröld a régi bejegyzéseket.

## Korlátok és pontosság

- Az ételfotó alapján készült adag- és tápértékbecslés nem pontos mérés. A rejtett összetevők, olajok, szószok és a tényleges adagméret nem feltétlenül látható.
- Minden AI-val felismert adatot ellenőrizz és szükség esetén javíts a naplóba mentés előtt.
- A blokk OCR félreolvashat számokat, termékneveket vagy kedvezményeket. A végösszeget és a tételeket mentés előtt ellenőrizd.
- Az ételtáblázatban nem szereplő ételek tápértékeit kézzel kell megadni.
- Az aktivitási és energiafelhasználási számítások becslések.
- A BMI és a becsült energiaigény tájékoztató jellegű; nem orvosi vagy dietetikai diagnózis.
- Az értékek nem helyettesítik az orvosi vagy dietetikai tanácsadást.

## Helyi fejlesztés és tesztelés

Python 3.11 vagy újabb ajánlott.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
cp backend/.env.example backend/.env
```

A `backend/.env` fájlban állítsd be a saját Groq- és opcionális OCR.space-kulcsodat. A kulcsokat ne töltsd fel GitHubra.

Indítás:

```bash
set -a
source backend/.env
set +a
uvicorn backend.app:app --host 127.0.0.1 --port 8020
```

Ellenőrzés:

```bash
curl http://127.0.0.1:8020/api/health
```

Tesztfüggőségek és tesztek:

```bash
pip install -r backend/requirements-dev.txt
pytest -q
```

A blokk OCR helyi tartalékához a szerveren Tesseract és a magyar/angol nyelvi adatok szükségesek. Ubuntu alatt:

```bash
sudo apt install tesseract-ocr tesseract-ocr-hun tesseract-ocr-eng
```

## VPS telepítési fájlok

A példakonfigurációk a `deploy/` könyvtárban találhatók:

- `ritmus-api.service.example`: systemd szolgáltatás, amely a 8020-as porton, csak localhoston figyel.
- `ritmus-nginx.conf.example`: Nginx reverse proxy példa és alapvető kéréskorlátozás.
- `backend/.env.example`: szerveroldali konfigurációs sablon.

Javasolt telepítési könyvtár: `/opt/ritmus-app`. A systemd sablon a titkos értékeket a `/etc/ritmus-app.env` fájlból olvassa. A fájlt root tulajdonossal, korlátozott jogosultsággal kell létrehozni; valódi kulcsot ne tárolj a repositoryban. A domain DNS-ét és a HTTPS-t (például Certbottal) a telepítés előtt be kell állítani.

A backend alapértelmezésben a 8020-as portot használja, nem módosítja a Trading Agent 8010/8011 portjait. A szolgáltatást külön Linux-felhasználóval és külön systemd unitként futtasd.

## Használati limitek és költségvédelem

A backend alapértelmezésben legfeljebb 3 kérést enged percenként IP-címenként, 10-et naponta IP-címenként és 40-et naponta összesen. A kérések számlálása a futó API-folyamat memóriájában történik, ezért újraindításkor nullázódik; egy Uvicorn workert használj. Az Nginx példakonfiguráció további per-IP korlátozást tartalmaz.

Ezek az alkalmazásszintű limitek csökkentik a visszaélések kockázatát, de nem garantálnak nulla API-költséget. A Groq-fiókban maradj az ingyenes használati kereten belül, ne engedélyezz automatikus fizetős túlhasználatot, és ellenőrizd a szolgáltatói költési limiteket. Ha a Groq kvótája elfogy vagy a modell nem elérhető, az AI-funkció hibaüzenetet ad; nincs fizetős modellre történő automatikus átváltás.

## Adatforrások és licenc

Az ételtáblázat referenciaadatai és a purinadatok külső forrásokból származnak; az alkalmazásban feltüntetett források felhasználási feltételeit a nyilvános terjesztés előtt ellenőrizni kell. A repository egyelőre nem tartalmaz nyílt forráskódú licencet, ezért a kód újrafelhasználási feltételei nincsenek külön engedélyezve.
