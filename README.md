# Rain Bird zónavezérlés

Magyar nyelvű öntözésvezérlés egy Rain Bird vezérlőhöz, külön Home Assistant oldalsávpanellel. **0.1.8 tesztverzió.** Az első beállítás után téli zárral indul, üres heti programmal. Fizikai vezérlővel még nem ellenőrzött kiadás.

## Telepítés

1. A Home Assistantban állítsd be a hivatalos [Rain Bird integrációt](https://www.home-assistant.io/integrations/rainbird/). Ellenőrizd az összes zónakapcsolót és a napi előrejelzést támogató időjárás-entitást. A tesztelt Core verzió 2026.12.3.
2. [Tároló hozzáadása a HACS-hoz](https://my.home-assistant.io/redirect/hacs_repository/?owner=cia1977&repository=casa-smart-irrigation&category=integration) vagy HACS → ⋮ → Egyéni tárolók → https://github.com/cia1977/casa-smart-irrigation → Integration.
3. Töltsd le a Rain Bird zónavezérlés integrációt a main ágról. Indítsd újra a Home Assistantot.
4. Beállítások → Eszközök és szolgáltatások → Integráció hozzáadása → Rain Bird zónavezérlés. Válaszd ki ugyanannak a vezérlőnek az összes zónáját és az időjárást.
5. Rendszergazdaként nyisd meg a **Rain Bird zónavezérlés** panelt. Ha kell, frissítsd a böngészőt. Az oldalsáv szerkesztésében húzd a Fűtési statisztika alá. Külön Lovelace-erőforrás és YAML nem szükséges.

## Zónanevek

A beállítási ablak magyar zónaszámokat és az elérhető egyedi neveket mutatja. A panel induláskor a kijelölt és az alapértelmezett műszerfal kártyáiban keres azonos entitásazonosítóhoz rendelt egyszerű neveket. A Beállítás → Nevek keresése gombbal újraolvashatod őket. Ellentmondó nevek és sablonok esetén a legutóbbi egyértelmű név vagy az entitás neve marad. A Saját név mező elsőbbséget élvez. A Mentés gomb helyben tárolja a változtatásokat. Az eredeti kapcsolók neve változatlan.

## Első próba

Az Otthon lapon a Próbaszámítás téli zár mellett is használható. A Naplóban látható a számítás vagy a kihagyás oka. A Beállítások alatt a Szimuláció a heti programot is naplózza szelepindítás nélkül. Módosítás után nyomd meg a Mentés gombot. A beállítás és az utolsó 1000 esemény a HA helyi tárhelyén marad. Az integráció eltávolítása törli ezeket.

- Zónák – sorrend, 1–60 perc, egyéni korrekció, opcionális egész liter/perc. Nulla esetén ismeretlen vízhozam.
- Időzítés – minden napra két külön kapcsolható időpont. A reggeli kör napkeltekor is indítható. Az esti kapcsoló önálló, a 20:00 szerkeszthető alapérték. A régi program déltől az esti, egyébként a reggeli helyre kerül. Mindkét kör az engedélyezett zónákat járja végig. Az ütköző vagy kihagyott indításokat a rendszer nem pótolja. A következő időpont számításánál csak az első ismert napkelte áll rendelkezésre. A kézi indítás külön ciklus.
- Időjárás – a mai napi előrejelzés minimuma, maximuma, csapadéka és az aktuális hőmérséklet szükséges °C és mm egységekben (a hüvelykben kapott csapadékot a panel átszámítja). Hiányos adatoknál nincs indítás. Az esőhatár előrejelzésre vonatkozik. Opcionális bináris érzékelőnél az on vagy ismeretlen állapot tilt. A korrekció kikapcsolása nem oldja fel a tiltásokat.
- Napló – a havi adatok az elindított zónák tervezett időtartamából készülnek. A tényleges vízhozamot és a megszakításokat nem mérik. A próba nem számít bele.
- Értesítés – opcionális mobile_app szolgáltatás. A küldés a mentett naplóeseményekhez kapcsolódik.

## Éles használat előtt

Kapcsold ki a Rain Bird saját időzítéseit és a párhuzamos automatizálásokat. A panel téli zárja nem akadályozza meg az Apple Otthon, a gyári alkalmazás vagy más HA-művelet közvetlen indítását. Ne használj egyidejű vezérlést. A Leállítás és zár gomb a vezérlő aktív öntözését is megállíthatja. Hálózati kiesésnél ellenőrizd helyben a szelepeket.

A téli zár feloldását csak üzembe helyezett rendszeren végezd. Először egyetlen zónát próbálj ki felügyelettel, egy percre, korrekció nélkül. Az Éles mód mentése külön megerősítést kér és újraindítás után is megmarad. Minden indítás időkorlátos Rain Bird parancs. Megszakított saját ciklus után a vezérlés téli zárra vált és leállítást kér. A zónák között ellenőrzi a kapcsolóállapotot. Ha a visszajelzés késik vagy hibás, a ciklus megszakadhat. A felület nem helyettesít fizikai vészleállítót.

## Fejlesztés

A vezérlés a kiszolgálón fut. A panel kizárólag rendszergazdáknak elérhető. Az algoritmus tesztjei a tároló gyökeréből futtathatók a `python -m unittest discover tests` paranccsal.
