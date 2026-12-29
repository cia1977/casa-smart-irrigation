# Rain Bird zónavezérlés

**0.5.0 · Casa Glass**

Casa Glass megjelenés, zöld kiemelés az éppen öntöző zónákon. A téli zár, az időzítések és a vezérlés változatlanok.

HACS-frissítés után indítsd újra a Home Assistantot, majd töltsd újra a panelt.

Magyar nyelvű öntözésvezérlés egy Rain Bird vezérlőhöz, külön Home Assistant oldalsávpanellel. **0.5.0 kiadás.** Az első beállítás után téli zárral indul, üres heti programmal. Fizikai vezérlővel még nem ellenőrzött kiadás.

## Telepítés

1. A Home Assistantban állítsd be a hivatalos [Rain Bird integrációt](https://www.home-assistant.io/integrations/rainbird/). Ellenőrizd az összes zónakapcsolót és a napi előrejelzést támogató időjárás-entitást. A 0.4.0 változatot szimulációval ellenőriztük.
2. [Tároló hozzáadása a HACS-hoz](https://my.home-assistant.io/redirect/hacs_repository/?owner=cia1977&repository=casa-smart-irrigation&category=integration) vagy HACS → ⋮ → Egyéni tárolók → https://github.com/cia1977/casa-smart-irrigation → Integration.
3. Töltsd le a Rain Bird zónavezérlés integráció legújabb kiadását. Indítsd újra a Home Assistantot.
4. Beállítások → Eszközök és szolgáltatások → Integráció hozzáadása → Rain Bird zónavezérlés. Válaszd ki ugyanannak a vezérlőnek az összes zónáját és az időjárást.
5. Rendszergazdaként nyisd meg a **Rain Bird zónavezérlés** panelt. Ha kell, frissítsd a böngészőt. Az oldalsáv szerkesztésében húzd a Fűtési statisztika alá. Külön Lovelace-erőforrás és YAML nem szükséges.

## Frissítés és időjárási szabályok

A vezérlés és a felület egyetlen HACS-integrációban érkezik. A mentett beállítások módosítása azonnal érvényesül. Frissítéskor kövesd a HACS újraindítási kérését, majd töltsd újra az oldalt.

Az időjáráshoz igazított zónák alapidejét a napi maximum módosítja. 20 °C alatt 50%, 20-tól 75%, 25-től 100%, 32-től 120% a szorzó. Ezt az időt a várható napi csapadék arányosan csökkenti. A saját esőhatár 0 esetén a közös határt követi, egyébként a szigorúbb érvényes. Például 28 °C-os maximum, 4 mm-es határ és 2 mm várható eső mellett 10 percből 5 perc lesz. A rendszer egész percre kerekít, fél perc alatt kihagyja a zónát. A felső korlát 60 perc. Kézi módban a százalékos csúszka érvényesül. A közös időjárási tiltások ilyenkor is megmaradnak.

A vezérlés a zóna kikapcsolásának visszajelzése és a szünet után újra lekéri a napi előrejelzést. A helyi határt elérő zónát kihagyja. A közös tiltás megszakítja a kört. Futás közben az aktuális állapotot öt másodpercenként ellenőrzi, hosszabb öntözésnél az előrejelzést is újrakéri körülbelül ötpercenként. Az adatok frissessége a szolgáltatótól függ. A napi előrejelzés nem helyi csapadékmérés. A próbaszámítás az adott pillanat adataival számol.

## Zónanevek

A beállítási ablak magyar zónaszámokat és az elérhető egyedi neveket mutatja. A panel induláskor a kijelölt és az alapértelmezett műszerfal kártyáiban keres azonos entitásazonosítóhoz rendelt egyszerű neveket. A Beállítás → Nevek keresése gombbal újraolvashatod őket. Ellentmondó nevek és sablonok esetén a legutóbbi egyértelmű név vagy az entitás neve marad. A Saját név mező elsőbbséget élvez. A Mentés gomb helyben tárolja a változtatásokat. Az eredeti kapcsolók neve változatlan.

## Első próba

Az Otthon lapon a Próbaszámítás téli zár mellett is használható. A Naplóban látható a számítás vagy a kihagyás oka. A Beállítások alatt a Szimuláció a heti programot is naplózza szelepindítás nélkül. Módosítás után nyomd meg a Mentés gombot. A beállítás és az utolsó 1000 esemény a HA helyi tárhelyén marad. Az integráció eltávolítása törli ezeket.

- Zónák – sorrend, 1–60 perc, egyéni korrekció, opcionális egész liter/perc. Nulla esetén ismeretlen vízhozam.
- Időzítés – minden napra két külön kapcsolható időpont. A reggeli kör napkeltekor is indítható. Az esti kapcsoló önálló, a 20:00 szerkeszthető alapérték. A régi program déltől az esti, egyébként a reggeli helyre kerül. Mindkét kör az adott dátumhoz és napszakhoz engedélyezett zónákat járja végig. Az ütköző vagy kihagyott indításokat a rendszer nem pótolja. A következő időpont számításánál csak az első ismert napkelte áll rendelkezésre. A kézi indítás külön ciklus.
- Időjárás – a mai napi előrejelzés minimuma, maximuma, csapadéka és az aktuális hőmérséklet szükséges °C és mm egységekben (a hüvelykben kapott csapadékot a panel átszámítja). Hiányos adatoknál nincs indítás. Az esőhatár előrejelzésre vonatkozik. Opcionális bináris érzékelőnél az on vagy ismeretlen állapot tilt. A korrekció kikapcsolása nem oldja fel a tiltásokat.
- Napló – a befejezett szakaszok tervezett perceit összesíti. A becsült vízmennyiséghez add meg a zónák vízhozamát. A napi, heti és havi érték a befejezés napjához tartozik, a hét hétfőn kezdődik. A megtakarítás a teljes zónamenetek alapidejéhez viszonyít, a kihagyott zónákat nem számolja. A régi, kizárólag indulást rögzítő sorok megmaradnak, az új összesítésből kimaradnak. Az 1000 eseményes határ miatt az adatsor hiányos lehet.
- Értesítés – válassz mobile_app célpontot és külön jelöld be a kívánt eseményeket. A kapcsolati jelzés a zónák HA-állapotából származik. A zárlatot, a készülék újraindulását és a hibás órát az integráció nem tudja igazolni. A gyári hibajelzéseket hagyd bekapcsolva.

## Újdonságok a 0.4.0 változatban

Készíts mentést, majd a HACS-ban frissítsd a Rain Bird zónavezérlést a 0.4.0 verzióra. A Python-kód miatt egyszer indítsd újra a Home Assistantot, majd frissítsd a böngészőt. A korábbi mód és program megmarad. Frissítés előtt ellenőrizd a téli zárat. Első alkalommal használd a Próbaszámítást.

1. **Zónák** – képhez tegyél JPG, PNG vagy WebP fájlt a config/www/kert mappába. A mezőbe például `/local/kert/terasz.jpg` kerül. Egyszerű, ékezet és szóköz nélküli fájlnevet használj. A /local képei bejelentkezés nélkül elérhetők lehetnek, ezért csak megosztható képet válassz.
2. **Szűrés** – a heti programhoz zónánként válassz reggelt, estét és napokat. A páros/páratlan dátum vagy az 1–31 napos ismétlés tovább szűri ezeket. A kézi indítás kihagyja a naptári szűrést. A halasztás a megadott nap kezdetéig minden panelindítást tilt. A naptár hét napra előre a körök indulását mutatja, az időjárás később módosíthatja a tervet.
3. **Szakaszos öntözés** – például 10 perc, 4 perces szakaszok és 3 perc szünet esetén 4 + 4 + 2 percet öntözünk. A szünetben másik zóna sem indul. Minden szakasz előtt újra ellenőrizzük a feltételeket. Nulla szakaszhossz mellett folyamatos a zóna öntözése.
4. **Korrekció** – kapcsold ki az időjárás szerinti időtartamot a −100 és +100% közötti kézi beállításhoz. A felső korlát 60 perc a teljes zónamenetre. A dupla korrekció megelőzésére a gyári alkalmazásban maradjon 0% és kikapcsolt automatikus korrekció.
5. **Eszköz** – a cím és verzió a HA által elérhető adatokból származik. A verzió eltérhet a Wi-Fi-modulétól. Az óra szinkronizálásához engedélyezd a Rain Bird eszköz Sync time gombját, ha van. A zónajelentés ideje a HA utolsó állapotközlésére vonatkozik.

A panel egyetlen vezérlőt kezel. A gyári programokat nem írja át. A Rain Bird-fiók, a hálózati beállítások, a firmware frissítése és a megosztások kezelése a gyári alkalmazásban marad.

## Éles használat előtt

Kapcsold ki a Rain Bird saját időzítéseit és a párhuzamos automatizálásokat. A panel téli zárja nem akadályozza meg az Apple Otthon, a gyári alkalmazás vagy más HA-művelet közvetlen indítását. Ne használj egyidejű vezérlést. A Leállítás és zár gomb a vezérlő aktív öntözését is megállíthatja. Hálózati kiesésnél ellenőrizd helyben a szelepeket.

A téli zár feloldását csak üzembe helyezett rendszeren végezd. Először egyetlen zónát próbálj ki felügyelettel, egy percre, korrekció nélkül. Az Éles mód mentése külön megerősítést kér és újraindítás után is megmarad. Minden indítás időkorlátos Rain Bird parancs. Megszakított saját ciklus után a vezérlés téli zárra vált és leállítást kér. A zónák között ellenőrzi a kapcsolóállapotot. Ha a visszajelzés késik vagy hibás, a ciklus megszakadhat. A felület nem helyettesít fizikai vészleállítót.

## Fejlesztés

A vezérlés a kiszolgálón fut. A panel kizárólag rendszergazdáknak elérhető. Az algoritmus tesztjei a tároló gyökeréből futtathatók a `python -m unittest discover tests` paranccsal.

A hat lap tartalmi próbája a `node tests/render_v4.cjs` paranccsal fut. A böngészős próbához Playwright és Chromium szükséges.
