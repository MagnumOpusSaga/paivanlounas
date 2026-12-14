# Päivän lounas – paivanlounas.fi

Helsingin lounaslistat kartalla. Listat haetaan joka arkiaamu automaattisesti ketjujen rajapinnoista (Compass, Sodexo, UniCafe), Raflaamon julkiselta lounassivulta ja ravintoloiden omilta sivuilta.

## Päivittäinen ajo
`.github/workflows/daily.yml` ajaa ma–pe klo 04:07 ja 08:37 UTC:
`pipeline/daily.py` → `build/build_site.py` → `wrangler pages deploy` (Cloudflare Pages -projekti `paivanlounas`).

Tarvitaan:
- Salaisuus `CLOUDFLARE_API_TOKEN` (Cloudflare Pages: Edit)
- Muuttuja `CLOUDFLARE_ACCOUNT_ID`
- Muuttuja `PUBLIC=1`, kun esikatselutila (noindex) poistetaan.

Käsin ajo: Actions → Daily update → Run workflow.

## Paikallisesti
```
npm install --no-save leaflet@1.9.4
python3 -I pipeline/daily.py 2026-11-24
npx wrangler@3 pages deploy dist --project-name paivanlounas --branch main
```

## Data
- `data/registry_helsinki.json` – 3 233 lounaspaikkaa (Oiva + OpenStreetMap + ketjut), rakennetaan `pipeline/build_registry.py`:llä.
- Oiva / Ruokavirasto, Helsingin kaupunki (osoitteet, kaupunginosat, CC BY 4.0), © OpenStreetMapin tekijät (ODbL).
- lounaat.infon tietoja ei käytetä.

## Website discovery
`pipeline/find_websites.py data/registry_helsinki.json data/websites_found.json` tries likely domains (name.fi, name.com, ravintola-name.fi …) for venues without a website and keeps a site only if its front page shows the venue's street or postal code and its name. Results were merged into the registry (field `website_found: "guess"`).

## Indeksivahti (T06)
Build kirjoittaa `dist/data/index_watch.json`:n (indeksoitavat sivut nyt / edellinen julkaistu sivukartta, tiedostot, ohjaukset). Savutesti estää koodimuutoksen julkaisun (push), jos indeksoitavia sivuja on yli 10 % vähemmän kuin edellisessä julkaisussa, ja kaikki julkaisut, jos robots.txt kieltää koko sivun. Listojen ajossa (ajastus, aamuvahti) pudotus antaa vain varoituksen, koska se tulee datasta (esim. joulun suljetut paikat), eikä eilisiä listoja saa jäädä verkkoon. Paikallinen testi: `LOUNAS_INDEX_WATCH=block`. Estetty build ei korvaa tallennettua tilaa (`data/lastmod.json`), joten seuraava ajo vertaa samaan julkaistuun sivukarttaan. Vertailukohta tallennetaan omaan välimuistiinsa (`sitemap-`) vasta onnistuneen julkaisun jälkeen (9.12.), joten myöskään savutestin tai laatuportin pysäyttämä ajo ei muuta sitä. Branun päättämä pudotus: `LOUNAS_INDEX_DROP_OK: "1"` daily.yml:n build-askeleeseen yhdeksi ajoksi. Varoitukset: tiedostoja ≥ 15 000 (Cloudflare Pages -raja 20 000), ohjauksia ≥ 1 600 (raja 2 000).

## Omien sivujen haun järjestys (T05, 14.12.)
Omien sivujen haulla on 22 minuutin takaraja (`LOUNAS_FETCH_MAX_MIN`). Jos se tulee vastaan, hakematta jäävät ne sivut, jotka olisivat vuorossa viimeisinä. 14.12. keskipäivän ajo (käynnistyi 19.33) jätti 884 / 1 925 sivua hakematta, ja ne olivat rekisterin häntä: Espoon listat putosivat 63 → 34 ja Vantaan 72 → 42, Helsinki ei muuttunut. Nyt `fetch_independent.fetch_order` päättää järjestyksen: (0) käsin tarkistetut osoitteet ja lomakkeelta tulleet, (1) sivut, joilta oli lista tällä viikolla (lukijan välimuisti `last:<id>`), (2) loput. Kussakin ryhmässä kaupungit sekoitetaan kokonsa suhteessa, joten katko vie saman osuuden jokaisesta kaupungista eikä uusi kaupunki joudu aina viimeiseksi. Ilman katkoa järjestys ei vaikuta mihinkään: kaikki sivut haetaan. Varoitus kertoo hakematta jääneet kaupungeittain.

## Kuluvahti (T04)
Jokainen tekoälyvaihe (`ai_reader`, `ai_info`, `find_sites_ai`) kirjaa kulunsa päiväkirjaan `data/ai_spend.json` (`pipeline/ai_spend.py`, Suomen päivä). Kirja on omassa Actions-välimuistissaan (`ai-spend-*`), ja se tallennetaan jokaisen main-ajon jälkeen, myös kaatuneen. Laatuportti kirjoittaa status.json:iin päivän ja kuukauden kokonaiskulun (`ai_usd_day`, `ai_usd_month`, `ai_usd_cap_month`, `ai_usd_parts`) ja avaa yhden issuen päivässä, jos päivän kulu ylittää 2 $ (`LOUNAS_AI_DAY_ALERT`), ja yhden kuukaudessa, jos kuukausi ylittää 55 $ (`LOUNAS_AI_MONTH_CAP`, L-016). test/**-haarat eivät aja verkkosivujen etsijää, eikä niiden kulu tallennu kirjaan.

## Kuukausikatto ajossa (T38)
Kuluvahti (T04) ei enää vain hälytä: `ai_spend.allowed()` pysäyttää uuden tekoälykulun, kun kuukausi lähestyy kattoa (L-016: "kun katto tulee vastaan, laajennuksen etsijä pysähtyy ensin ja perusajo viimeisenä"). Verkkosivujen etsijä (`find_sites_ai.py`) ei aja, kun sen oma kuukausiosuus (23 $, `LOUNAS_AI_SITES_SHARE`) on käytetty tai kuukausi on 80 %:ssa katosta (44 $). Lounastiedot (`ai_info.py`) lukevat vain välimuistista, kun kuukausi ylittää 55 $. Lounaslistojen lukija (`ai_reader.py`) ei pysähdy tässä, koska tyhjä päivä on pahempi kuin ylitys: katon ylitys avaa issuen ja päätös on Branun. Välimuistissa olevat lukemat ovat ilmaisia kaikissa vaiheissa. Rikkinäinen kirja päästää vaiheen läpi. Yhden ajon ohitus: `LOUNAS_AI_MONTH_GATE=off`. Kirja alkoi tyhjänä 10.12., joten joulukuun luku aliarvioi kulun, ja pysäytys tulee voimaan vasta, kun kirja on täyttynyt. Kaupunkikohtainen lukijakatto (09 E5, L-018) on tehty 14.12.: lounaslistojen lukijalla on oma budjetti kaupunkia kohti. Helsinki saa perusbudjetin (`LOUNAS_AI_BUDGET`, 0,23 $), jokainen muu kaupunki oman osansa (`LOUNAS_AI_CITY_BUDGET`, 0,05 $), maanantaina kolminkertaisena kuten ennenkin. Uusi kaupunki ei siis voi viedä Helsingin budjettia eikä Helsinki sitä. Kaupunki tunnetaan rekisteristä (`data/registry_*.json`); paikka, jota rekisterissä ei ole (käsin tarkistetut osoitteet `sug:…`), kuuluu Helsingin osuuteen. `data/ai_stats.json` näyttää kaupunkikohtaisen kulun (`usd_by_city`), ohitetut luvut (`skipped_budget_by_city`) ja osuudet (`pool_usd`). Ajon enimmäiskulu on osuuksien summa, eli nykyisillä kaupungeilla (Helsinki, Espoo, Vantaa, Kauniainen) enintään 0,23 + 3 × 0,05 = 0,38 $ ja maanantaina kolminkertaisesti; tavallinen aamu on ollut 0,05–0,23 $ (välimuistin ansiosta).
